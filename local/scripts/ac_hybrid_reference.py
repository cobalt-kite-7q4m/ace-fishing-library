"""Original-login reference adapter for the user's owned test client.

Only the fixed original HTTPS gateway is contacted. DH transport keys are
translated; serialized game payloads are forwarded unchanged. No local grants
or purchase/receipt requests are sent upstream. Game initialization snapshots
exclude authentication fields and are saved privately for offline adapters.
"""
import argparse
from dataclasses import dataclass,field
from datetime import datetime,timezone
import gzip
from http.cookiejar import CookieJar
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import io
import json
import math
from pathlib import Path
import re
import secrets
import sys
import threading
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from ace_local.dh import private_from_bytes,public_key,shared_secret
from ace_local.packet_v5 import (parse_request_header,decode_request_frame,decode_response_frame,
                                 request_frame,request_dh_frame,response_frame)
from ace_local.upstream_guard import reject_local_identity
from ace_local.backend import gameplay_diagnostics
from ac_gateway_relay import ORIGIN,NoRedirect,HOP

MAX_BODY=8*1024*1024


def client_timing(value):
    """Bounded loading diagnostics; never include identities or free text."""
    result={}
    scene=value.get('scene')
    if isinstance(scene,str) and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,63}',scene):
        result['scene']=scene
    for key,limit in (('t_scale',100),('now_delta',60),('old_delta',60),('mem_usage_mb',131072)):
        item=value.get(key)
        if type(item) in (int,float) and 0<=item<=limit and math.isfinite(item):
            result[key]=item
    return result


@dataclass
class ReferenceSession:
    private:int=field(repr=False)
    server_public:str=field(repr=False)
    client_secret:str|None=field(default=None,repr=False)
    upstream_secret:str|None=field(default=None,repr=False)
    client_master:str|None=field(default=None,repr=False)
    upstream_master:str|None=field(default=None,repr=False)
    login_confirmed:bool=False


def unpack_json(payload,zipped):
    if zipped:
        with gzip.GzipFile(fileobj=io.BytesIO(payload)) as stream:payload=stream.read(MAX_BODY+1)
    if len(payload)>MAX_BODY:raise ValueError('Reference payload limit exceeded')
    value=json.loads(payload)
    if not isinstance(value,dict) or not isinstance(value.get('api'),str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,100}',value['api']):raise ValueError('Invalid original API label')
    return value


def scrub(value):
    if isinstance(value,dict):
        result={}
        for key,item in value.items():
            normalized=key.lower().replace('-','_')
            if any(term in normalized for term in ('password','token','secret','session','signature','phone','email','seed64','unique_client_id','duid','hub_id','hub_uid')):continue
            result[key]=scrub(item)
        return result
    if isinstance(value,list):return [scrub(item) for item in value]
    return value


class Reference:
    def __init__(self,folder):
        self.folder,self.sessions,self.events=folder,{},[]
        self.menu_context=None  # Ephemeral owned-client transport context only.
        self.menu_stage='not_requested'
        self.opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPCookieProcessor(CookieJar()))
        self.lock=threading.RLock()

    def upstream(self,body,headers):
        allowed={key:value for key,value in headers.items() if key.lower() not in HOP|{'origin'}}
        request=urllib.request.Request(ORIGIN,data=body,headers=allowed,method='POST')
        with self.opener.open(request,timeout=30) as response:
            if not 200<=response.status<300:raise ValueError('Unexpected original gateway status')
            data=response.read(MAX_BODY+1)
            if len(data)>MAX_BODY:raise ValueError('Original gateway response limit exceeded')
            return data

    def capture(self,api,reply):
        # Snapshot response data only; request account credentials never persist.
        if api!='first_data' and not api.startswith('FishingReq'):return False
        cleaned=scrub(reply)
        path=self.folder/'game-reference.private'/f'{api}.json'
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(cleaned,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        return True

    def menu_reference(self,api):
        # These are the original menu-entry APIs, with no local inventory,
        # price, reward, purchase or currency fields accepted from a caller.
        if api not in {'FishingReqWorldMapEnter','FishingReqCompLobbyInfo'}:
            raise ValueError('Only the named menu references are allowed')
        with self.lock:
            self.menu_stage='context'
            if self.menu_context is None:raise ValueError('Original game session not ready')
            duid,uid,did,zipped,headers,common=self.menu_context
            session=self.sessions[duid]
            if not session.upstream_master or not session.login_confirmed:raise ValueError('Original game login not confirmed')
            self.menu_stage='common_fields'
            fields=dict(common)
            fields.update({'api':api,'date':datetime.now().strftime('%Y%m%d%H%M%S')})
            if 'user_uid' not in fields:fields['user_uid']=int(uid)
            if 'seq' in fields:fields['seq']+=1
            if api=='FishingReqWorldMapEnter':
                fields.update({'use_level_up_reward_data':False,'use_guildbattle_update':False})
            self.menu_stage='encode'
            payload=json.dumps(fields,separators=(',',':')).encode()
            if zipped:payload=gzip.compress(payload,mtime=0)
            frame=request_frame(payload,session.upstream_master,secrets.randbelow(1000000000),
                simple=False,first=False,duid=duid,user_uid=uid,user_did=did,gzip_flag=zipped)
            self.menu_stage='upstream'
            upstream=self.upstream(frame,headers)
            self.menu_stage='decode'
            decoded=decode_response_frame(upstream,session.upstream_master,gzip_flag=zipped)
            reply=json.loads(decoded.payload)
            self.menu_stage='save'
            saved=self.capture(api,reply)
            if decoded.code==100 and reply.get('result',{}).get('code')==100 and 'seq' in fields:
                common['seq']=fields['seq']
            event={'utc':datetime.now(timezone.utc).isoformat(),'api':api,'protocol_code':decoded.code,
                'result_code':reply.get('result',{}).get('code'),'game_reference_saved':saved,
                'request_source':'owned-session-menu-reference','game_payload_forwarded_unchanged':False,
                'local_resource_fields_sent':False}
            with (self.folder/'events.jsonl').open('a',encoding='utf8') as out:out.write(json.dumps(event)+'\n')
            return event

    def handle(self,frame,headers,event_out=None):
        # Each HTTP worker owns this context. A shared events[-1] can point at
        # another completed request after the transport lock is released.
        context=event_out if event_out is not None else {}
        context['request_stage']='parse_header'
        header=parse_request_header(frame)
        reject_local_identity(header)
        mode,zipped=header.mode,header.gzip_flag
        with self.lock:
            if mode=='C':
                value=unpack_json(header.body,zipped)
                reject_local_identity(header,value)
                api=value['api']
                context.update(api=api,mode=mode,request_stage='upstream_handshake')
                if api=='dh_server_pub_key':
                    upstream=self.upstream(frame,headers)
                    decoded=decode_response_frame(upstream,'',is_dh=True,gzip_flag=zipped)
                    reply=json.loads(decoded.payload)
                    if decoded.code==100 and reply.get('code')==100:
                        data=reply['data'];duid=data['duid']
                        if not isinstance(duid,str) or len(duid)>512:raise ValueError('Invalid original transport identity')
                        session=ReferenceSession(private_from_bytes(secrets.token_bytes(32)),data['server_public'])
                        if len(self.sessions)>=16:self.sessions.clear()
                        self.sessions[duid]=session
                        data['server_public']=str(public_key(session.private))
                elif api=='dh_client_pub_key':
                    session=self.sessions[header.device_id]
                    if value.get('duid')!=header.device_id:raise ValueError('Original DH identity mismatch')
                    session.client_secret=shared_secret(value['client_public'],session.private)
                    session.upstream_secret=shared_secret(session.server_public,session.private)
                    value['client_public']=str(public_key(session.private))
                    payload=json.dumps(value,ensure_ascii=False,separators=(',',':')).encode('utf8')
                    if zipped:payload=gzip.compress(payload,mtime=0)
                    upstream=self.upstream(request_dh_frame(payload,header.seed,duid=header.device_id,gzip_flag=zipped),headers)
                    decoded=decode_response_frame(upstream,'',is_dh=True,gzip_flag=zipped);reply=json.loads(decoded.payload)
                else:raise ValueError('Unexpected DH reference operation')
                client_shared=''
            else:
                session=self.sessions[header.device_id]
                if session.client_secret is None or session.upstream_secret is None:raise ValueError('Original reference handshake is incomplete')
                context['request_stage']='decode_request'
                payload=decode_request_frame(frame,session.client_secret,session.client_master or '').payload
                value=unpack_json(payload,zipped);api=value['api']
                context.update(api=api,mode=mode,request_stage='validate_request')
                timing=client_timing(value)
                if timing:context['client_timing']=timing
                reject_local_identity(header,value)
                if re.search(r'Buy|Purchase|Gacha|Payment|Receipt|ConsumeCash',api,re.I):raise ValueError('Purchase APIs are outside initialization reference capture')
                fields=frame.split(b'\n',2)[1].decode('utf8').split(',')
                user_uid,user_did=(fields[0],fields[1]) if mode=='game' else ('','')
                if mode=='game':
                    # Exact common request fields selected by the original
                    # SendSeqAfterV5 coroutine. Secrets remain in RAM only;
                    # inventory, prices and arbitrary caller fields are absent.
                    keys={'user_uid','date','seq','sid','signature','lang_code','guild_uid',
                          'guild_member_grade','chat_channel','apksg','prev_api','prev_delay',
                          'scene','t_scale','mem_usage_mb','now_delta','old_delta'}
                    common={key:item for key,item in value.items() if key in keys and isinstance(item,(str,int,float,bool))}
                    self.menu_context=(header.device_id,user_uid,user_did,zipped,dict(headers),common)
                upstream_shared=session.upstream_secret if header.simple or header.first else session.upstream_master
                client_shared=session.client_secret if header.simple or header.first else session.client_master
                if upstream_shared is None or client_shared is None:raise ValueError('Original reference master session is incomplete')
                upstream_body=request_frame(payload,upstream_shared,header.seed,simple=header.simple,first=header.first,
                                            duid=header.device_id,user_uid=user_uid,user_did=user_did,gzip_flag=zipped)
                context['request_stage']='official_gateway'
                upstream_reply=self.upstream(upstream_body,headers)
                context['request_stage']='decode_response'
                decoded=decode_response_frame(upstream_reply,upstream_shared,gzip_flag=zipped)
                reply=json.loads(decoded.payload)
                if api=='FishingReqLogin' and decoded.code==100 and reply.get('result',{}).get('code')==100:
                    session.login_confirmed=True
                if api=='FishingReqHubSession' and decoded.code==100 and reply.get('result',{}).get('code')==100:
                    timestamp=str(reply['res']['timestamp_for_master_session_key'])
                    session.client_master=session.client_secret+timestamp
                    session.upstream_master=session.upstream_secret+timestamp
            context['request_stage']='capture_response'
            captured=self.capture(api,reply) if decoded.code==100 else False
            event = {'api': api, 'mode': mode, 'protocol_code': decoded.code,
                     'game_reference_saved': captured, 'game_payload_forwarded_unchanged': mode != 'C'}
            result = reply.get('result', {})
            if isinstance(result, dict) and type(result.get('code')) is int:
                event['result_code'] = result['code']
            elif type(reply.get('code')) is int:
                # Simple B-mode operations such as equip_change use top-level
                # code. Transport success alone does not prove equip success.
                event['result_code'] = reply['code']
            if api in {'FishingReqFish2', 'FishingReqFishLandingSuccess', 'FishingReqFishReward2', 'fighting_fail'}:
                # Bounded request measurements only. Do not save authentication
                # fields, input scripts, raw request bodies or alter their bytes.
                measured = gameplay_diagnostics(value)
                if measured: event['gameplay'] = measured
            output=json.dumps(reply,ensure_ascii=False,separators=(',',':')).encode('utf8')
            context['request_stage']='encode_response'
            encoded=response_frame(output,client_shared,str(secrets.randbelow(1_000_000_000)),code=decoded.code,is_dh=mode=='C',gzip_flag=zipped)
            context.update(event,request_stage='complete')
            self.events.append(dict(context));self.events=self.events[-100:]
            return encoded


class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,folder):
        self.reference=Reference(folder);self.folder=folder;self.token=secrets.token_urlsafe(32)
        super().__init__(('127.0.0.1',0),Handler)
        self.url=f'http://127.0.0.1:{self.server_port}/gw'.ljust(48,'x')
        self.path=self.url.split(f':{self.server_port}',1)[1]


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send(self,code,body):
        self.send_response(code);self.send_header('Content-Type','application/octet-stream');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    def do_GET(self):
        if self.path=='/health':self.send(200,json.dumps({'ready':True,'mode':'original-login-reference','upstream':ORIGIN}).encode())
        else:self.send(404,b'')
    def do_POST(self):
        if self.headers.get('Origin') or self.headers.get('Transfer-Encoding'):self.send(403,b'');return
        if self.path=='/__stop':
            if not secrets.compare_digest(self.headers.get('X-Local-Control',''),self.server.token):self.send(403,b'');return
            self.send(200,b'{}');threading.Thread(target=self.server.shutdown,daemon=True).start();return
        if self.path=='/__menu_reference':
            if not secrets.compare_digest(self.headers.get('X-Local-Control',''),self.server.token):self.send(403,b'');return
            try:
                size=int(self.headers.get('Content-Length','-1'))
                if not 0<size<=1024:raise ValueError('Control request size')
                value=json.loads(self.rfile.read(size))
                if set(value)!={'api'}:raise ValueError('Only a menu API name is accepted')
                self.send(200,json.dumps(self.server.reference.menu_reference(value['api'])).encode())
            except Exception as error:self.send(400,json.dumps({'error_type':type(error).__name__,
                'error_stage':self.server.reference.menu_stage,
                'menu_context_ready':self.server.reference.menu_context is not None}).encode())
            return
        if self.path!=self.server.path:self.send(404,b'');return
        event={'utc':datetime.now(timezone.utc).isoformat()}
        try:
            size=int(self.headers.get('Content-Length','-1'))
            if not 0<=size<=MAX_BODY:raise ValueError('Reference request limit')
            self.connection.settimeout(35)
            frame=self.rfile.read(size)
            if len(frame)!=size:raise ValueError('Truncated reference request')
            output=self.server.reference.handle(frame,dict(self.headers.items()),event_out=event)
            event['http_status']=200
            self.send(200,output)
        except Exception as error:
            event.update({'http_status':502,'error_type':type(error).__name__})
            self.send(502,b'{"error":"original_reference_failed"}')
        finally:
            with self.server.reference.lock:
                with (self.server.folder/'events.jsonl').open('a',encoding='utf8') as stream:stream.write(json.dumps(event)+'\n')


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--folder',type=Path,required=True);args=parser.parse_args()
    folder=args.folder.resolve()
    if not folder.is_relative_to((ROOT/'artifacts').resolve()) or not folder.is_dir():raise ValueError('Expected an existing reference artifact folder')
    server=Server(folder)
    control={'created_by_this_task':True,'port':server.server_port,'gateway_url':server.url,'token':server.token,'upstream':ORIGIN,
             'request_authentication_fields_retained':False,'official_resource_payloads_modified':False}
    (folder/'reference-control.private.json').write_text(json.dumps(control,indent=2)+'\n')
    print(json.dumps({'ready':True,'port':server.server_port,'mode':'original-login-reference','official_resource_payloads_modified':False}),flush=True)
    try:server.serve_forever(poll_interval=.2)
    finally:
        server.server_close();(folder/'server-finished.json').write_text(json.dumps({'stopped':True})+'\n')


if __name__=='__main__':main()
