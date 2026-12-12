"""Validate a real local HTTP exchange against original native functions.

Synthetic local state only. Executes original V5 request/response flow and
the currency/identity prefix of the original login web-response converter.
The complete Android login handler and bootstrap are not executed.
"""
from datetime import datetime, timezone
import gc
import http.client
import importlib.util
import json
from pathlib import Path
import struct
import sys
import threading

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from ace_local.backend import LocalBackend
from ace_local.catalog import existing_catalog
from ac_native_metadata import NativeMetadata,BASE
from ac_probe_native_login_reply import Fixture,STACK
from ac_probe_native_packet_v5 import V5Fixture,SHARED,GAME_SHARED
from unicorn import UC_HOOK_CODE
from unicorn.arm64_const import UC_ARM64_REG_X0,UC_ARM64_REG_SP

spec=importlib.util.spec_from_file_location('ac_local_backend_server',ROOT/'scripts/ac_local_backend_server.py')
server_module=importlib.util.module_from_spec(spec);spec.loader.exec_module(server_module)


class WireLoginFixture(Fixture):
    def __init__(self,native):
        super().__init__(native)
        for rva in (0x3ae6248,0x3ae624c,0x3ae6250,0x3ae6254):
            self.uc.hook_add(UC_HOOK_CODE,self.boundary,begin=BASE+rva,end=BASE+rva)
        self.reached=False
        def stop(uc,*_):self.reached=True;uc.emu_stop()
        self.uc.hook_add(UC_HOOK_CODE,stop,begin=BASE+0x21171ac,end=BASE+0x21171ac)

    def boundary(self,uc,address,size,_):
        rva=address-BASE
        a=[uc.reg_read(UC_ARM64_REG_X0+i) for i in range(4)]
        if rva in (0x3ae6248,0x3ae624c,0x3ae6250,0x3ae6254):
            value=self.objects[a[0]]['value']
            self.ret(self.alloc('string',value) if rva==0x3ae6254 else int(value))
        else:return super().boundary(uc,address,size,_)

    def convert_prefix(self,res,code):
        report=json.loads((self.native.folder/'annotated-local-login-send-body.json').read_text(encoding='utf8'))
        for usage in report['functions'][0]['metadata_usages']:
            if 0x2116e74<=int(usage['site_rva'],16)<0x21171ac and usage['kind']==5:
                self.uc.mem_write(int(usage['address_chain'][-1],16),struct.pack('<Q',self.alloc('string',usage['string'])))
        output=self.instance('FishingResLogin')
        state,closure=self.alloc('state',size=0x80),self.alloc('closure',size=0x30)
        self.uc.mem_write(closure+0x10,struct.pack('<Q',output))
        self.uc.mem_write(state+0x40,struct.pack('<Q',closure))
        self.uc.mem_write(state+0x50,struct.pack('<Qi',self.json_node(res),code))
        self.uc.reg_write(UC_ARM64_REG_X0+20,state)
        self.uc.reg_write(UC_ARM64_REG_SP,STACK+0x1ff000)
        self.uc.emu_start(BASE+0x2116e74,BASE+0x21171b0,count=50000,timeout=3_000_000)
        if not self.reached or self.error:raise ValueError(str(self.error or 'Native login prefix did not reach its bound'))
        return self.semantic_snapshot(output)


def main():
    native=NativeMetadata()
    folder=native.folder.parent/'local-backend-validation'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    folder.mkdir(parents=True)
    source=Path(r'D:\GameRip\acefishing\src\phone')
    catalog,provenance=existing_catalog([source/'data2_plain.txt',source/'data3_plain.txt'])
    path=folder/'local-profile.json'
    backend=LocalBackend(path,catalog,SHARED,GAME_SHARED)
    backend.profile.gold=1234567890123;backend.profile.cash=12345;backend.profile.save(path)
    backend.grant('Ro_0001_01',1);backend.grant('Re_0001_01',1)
    bait=backend.grant('Ba_0001_01',9999);backend.consume(bait.uid,3)
    # Reconstruct the service from disk, exercising persistence before HTTP.
    backend=LocalBackend(path,catalog,SHARED,GAME_SHARED)
    server=server_module.Server(backend,'SYNTHETIC_LOCAL_CONTROL')
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    cases=[]
    try:
        for zipped in (False,True):
            import gzip
            raw=json.dumps({'api':'FishingReqLogin'}).encode()
            payload=gzip.compress(raw,mtime=0) if zipped else raw
            outgoing=V5Fixture(native,zipped).encode(payload,321,False,False)
            conn=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=10)
            try:
                conn.request('POST','/gateway5',outgoing,{'Content-Type':'application/octet-stream'})
                response=conn.getresponse();frame=response.read();status=response.status
            finally:conn.close()
            fixture=V5Fixture(native,zipped)
            code,text=fixture.decode(frame,False,False,False)
            result=json.loads(text)
            decoded=WireLoginFixture(native).convert_prefix(result['res'],code)
            expected={'return_code':100,'gold':1234567890123,'cash':12345,'user_uid':1,
                      'experience':0,'gacha_ticket':0,'gacha_gold_ticket':0,'gacha_cash_ticket':0,
                      'main_aquarium_id':'','need_sync_device':False,'need_sync_friend':False,'age_range_verifying':False}
            passed=status==200 and code==100 and all(decoded[k]==v for k,v in expected.items())
            items=result['res']['item_list']
            passed=passed and len(items)==3 and items[2]['item_count']==9996
            cases.append({'gzip':zipped,'http_status':status,'original_v5_response_accepted':code==100,
                          'native_login_identity_currency_prefix_matches':all(decoded[k]==v for k,v in expected.items()),
                          'local_wire_item_count':len(items),'bait_after_consume_and_restart':items[2]['item_count'],'passed':passed})
            gc.collect()
    finally:server.shutdown();thread.join(3);server.server_close()
    report={'utc':datetime.now(timezone.utc).isoformat(),'all_passed':all(c['passed'] for c in cases),'cases':cases,
            'local_http_service_exists':True,'source_catalogs_read_only':provenance,
            'original_credentials_or_account_saves_accessed':False,'official_service_accessed':False,
            'original_native_web_login_prefix':['0x2116e74','0x21171ac'],
            'original_android_client_connected':False,'complete_login_handler_executed':False,
            'equipment_stats_slots_or_aquarium_initialization_complete':False,
            'dh_negotiation_implemented':False,'other_game_apis_implemented':False,
            'limitation':'HTTP test uses synthetic DH/session secrets. Native login currency/identity prefix executes; item wire list is checked as JSON, not fully converted by the Android login handler.'}
    (folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(json.dumps({'report':str(folder/'result.json'),'all_passed':report['all_passed'],'cases':len(cases),'android_connected':False}))
    if not report['all_passed']:raise SystemExit(1)


if __name__=='__main__':main()
