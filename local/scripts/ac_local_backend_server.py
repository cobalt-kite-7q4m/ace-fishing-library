"""Loopback-only local backend. No official account/server integration.

It exposes verified internal payloads and the staged PacketV5 login adapter.
Unknown APIs fail explicitly; this is not yet a complete offline game server.
"""
import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import sys
import threading
import tempfile
import importlib
import re
from urllib.parse import urlsplit,unquote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ace_local.backend import LocalBackend, UnsupportedAPI
from ace_local.catalog import existing_catalog
from ace_local.dh import Sessions
from ace_local.rules import Ruleset


ASSET_FAMILIES = (
    ('asset_root', 'patch_version', 'patch_asset_2021357_1', r'(?:android\.zip|[\w.-]+\.unity3d)'),
    ('patch_data_root', 'data_version', 'patch_data',
     r'(?:(?:first|_pack)\.zip|'
     r'(?:(?:data[0-9]?|chatword(?:_v2)?|replacekey)\.txt|[\w.-]+\.(?:jpg|png))(?:\.zip)?)'),
    ('patch_font_root', 'font_version', 'patch_font',
     r'(?:(?:font|chatword)[0-9]+\.txt|bm_[\w.-]+\.txt(?:_[0-9]+\.alpha)?)(?:\.zip)?'),
)
DEFAULT_FONT_VERSION = 'f6187'  # Imported Simplified Chinese and English resources for 10.3.1.


def publish_control_file(path, control):
    """Readers see either the prior complete control record or the new one."""
    fd,name=tempfile.mkstemp(prefix=path.name+'.',suffix='.tmp',dir=path.parent)
    temporary=Path(name)
    try:
        with os.fdopen(fd,'w',encoding='utf8') as output:
            output.write(json.dumps(control,indent=2)+'\n')
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary,path)
    finally:
        temporary.unlink(missing_ok=True)


def cache_version(root):
    try:
        with (Path(root) / 'ver.txt').open(encoding='utf-8-sig') as source:
            value = source.read(128).strip()
    except (OSError, UnicodeError):
        return None
    return value if re.fullmatch(r'[A-Za-z0-9_]{1,64}', value) else None


def snapshot_cache_root(cache, root, directory):
    """Prefer a matching immutable revision over a mutable collection folder."""
    root = Path(root)
    version = cache_version(root)
    if version:
        snapshot = Path(cache) / 'revisions' / directory / version
        if cache_version(snapshot) == version:
            try:
                if (snapshot/'hash.txt').read_bytes() == (root/'hash.txt').read_bytes():
                    return snapshot
            except OSError:
                pass
    return root


def cached_asset(config, path):
    parts = path.removeprefix('/assets/').split('/')
    if not parts or any(not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,200}', part) for part in parts):
        return None
    name, folders = parts[-1], parts[:-1]
    scoped = [entry for entry in ASSET_FAMILIES
              if entry[2] in folders or config.get(entry[1]) in folders]
    if len(scoped) > 1:
        return None
    control_file = name in {'ver.txt', 'hash.txt'}
    if control_file and folders and not scoped:
        return None
    families = scoped or (ASSET_FAMILIES[:1] if control_file or folders else ASSET_FAMILIES)
    for root_key, version_key, directory, pattern in families:
        if scoped and root_key != 'asset_root' and any(
            folder not in {directory, config.get(version_key)} for folder in folders
        ):
            continue
        if not config.get(root_key) or not (control_file or re.fullmatch(pattern, name)):
            continue
        root = Path(config[root_key]).resolve()
        target = (root / name).resolve()
        if target.is_relative_to(root) and target.is_file():
            return target
    return None


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, backend, token, port=0, same_length_path=False, folder=None):
        self.backend, self.token = backend, token
        self.count, self.events, self.lock = 0, [], threading.Lock()
        self.lifecycle_lock = threading.RLock()
        super().__init__(('127.0.0.1', port), Handler)
        self.gateway_path=urlsplit(f'http://127.0.0.1:{self.server_port}/gw'.ljust(48,'x')).path if same_length_path else '/gateway5'
        self.folder=folder
        self.session_path = Path(folder) / 'local-sessions.private.json' if folder is not None else None
        if self.session_path is not None and self.session_path.exists():
            backend.sessions = Sessions.load(self.session_path, backend.path)
        config = backend.bootstrap_config
        config['asset_url'] = f'http://127.0.0.1:{self.server_port}/assets/'
        for root_key, version_key, _, _ in ASSET_FAMILIES:
            if config.get(root_key) and (version := cache_version(config[root_key])):
                config[version_key] = version
        if cached_asset(config, '/assets/dynamic_font.unity3d'):
            config.setdefault('dynamic_font_name', 'SourceHanSansM')
            config.setdefault('dynamic_font_scale', 1.25)
            config.setdefault('npc_material_name', 'NpcMaterial')
        self.record_rules(backend.rules)

    def record_rules(self, rules):
        if self.folder is not None:
            directory = Path(self.folder) / 'rules-snapshots'
            directory.mkdir(exist_ok=True)
            path = directory / (rules.info()['sha256'] + '.json')
            if not path.exists():
                temporary = path.with_suffix('.tmp')
                temporary.write_text(json.dumps(rules.to_mapping(), indent=2)+'\n', encoding='utf8')
                os.replace(temporary, path)

    def capabilities(self):
        backend = self.backend
        return {'schema_version': 1, 'upstream': None, 'multiplayer_enabled': False,
                'rules': backend.rules.info(), 'optional_services': backend.services.manifest(),
                'fish_selection_factory': getattr(backend.regional_factory, '__qualname__',
                                                 type(backend.regional_factory).__name__),
                'unknown_apis': 'explicit_error', 'rules_apply_to': 'next_cast',
                'inventory_rules_apply_to': 'next_login', 'starter_tackle': 'original_virtual_items',
                'native_scene_and_fishing_verified': False}

    def reload_backend(self):
        with self.lifecycle_lock:
            return self._reload_backend()

    def _reload_backend(self):
        """Reload this workspace's own service modules without losing local DH.

        Called only through the authenticated loopback control route. The
        Android process, account identity, port and current sessions stay live.
        """
        previous=self.backend
        path = previous.bootstrap_config.get('balance_rules_path')
        prepared_rules = Ruleset.load(path) if path else (previous.rules if previous.rules_from_object else None)
        names = ('profile', 'protocol', 'balance', 'inventory', 'rules', 'initialization', 'services', 'shop', 'regions', 'size_modifiers',
                 'accessory', 'fishing', 'aquarium', 'progression', 'equipment', 'presets', 'tutorial', 'backend')
        for name in names:
            path=ROOT/'src/ace_local'/f'{name}.py'
            compile(path.read_text(encoding='utf8'),str(path),'exec')
        with previous.lock:
            for name in names:
                module=importlib.import_module('ace_local.'+name)
                importlib.reload(module)
            module=importlib.import_module('ace_local.backend')
            candidate=module.LocalBackend(previous.path,previous.catalog,previous.initial_secret,
                                          previous.game_secret,previous.bootstrap_config,
                                          rules=prepared_rules,
                                          services=previous.services if previous.custom_services else None,
                                          regional_factory=previous.regional_factory if previous.custom_regional_factory else None)
            candidate.lock=previous.lock
            candidate.sessions=previous.sessions
            candidate.events=previous.events
            self.record_rules(candidate.rules)
            self.backend=candidate
            globals()['UnsupportedAPI']=module.UnsupportedAPI
            globals()['Ruleset']=importlib.import_module('ace_local.rules').Ruleset
        return {'reloaded':True,'sessions_preserved':True,'android_restart_required':False,
                'rules':candidate.rules.info()}

    def record(self, status, event=None):
        with self.lock:
            self.count += 1
            self.events.append({'status': status})
            self.events = self.events[-100:]
            if self.folder is not None:
                entry={'status':status,'utc':datetime.now(timezone.utc).isoformat()}
                if event is not None:entry.update(event)
                with (self.folder/'events.jsonl').open('a',encoding='utf8') as out:out.write(json.dumps(entry)+'\n')

    def handle_game_frame(self, body, event):
        with self.lifecycle_lock, self.backend.lock:
            backend = self.backend
            reply = backend.handle_frame(body, event_out=event)
            if self.session_path is not None and backend.sessions.items:
                backend.sessions.save(self.session_path, backend.path)
            return reply


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args): pass

    def send(self, status, body, content_type='application/json', event=None):
        self.server.record(status,event)
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_asset(self, target, asset_path):
        with target.open('rb') as source:
            size = os.fstat(source.fileno()).st_size
            start, stop = 0, size
            status = 200
            span = re.fullmatch(r'bytes=([0-9]{0,20})-([0-9]{0,20})', self.headers.get('Range', ''), re.I)
            if span and any(span.groups()):
                first, last = span.groups()
                start = int(first) if first else max(0, size - int(last))
                if first and last:
                    stop = min(size, int(last) + 1)
                status = 206 if start < stop else 416
            self.server.record(status, {'asset_path': asset_path[:1024], 'asset_found': True})
            self.send_response(status)
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Content-Type', 'application/octet-stream')
            remaining = 0 if status == 416 else stop - start
            self.send_header('Content-Length', str(remaining))
            if status == 416:
                self.send_header('Content-Range', f'bytes */{size}')
            elif status == 206:
                self.send_header('Content-Range', f'bytes {start}-{stop - 1}/{size}')
            self.end_headers()
            if remaining:
                source.seek(start)
            while remaining:
                chunk = source.read(min(remaining, 128 * 1024))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def do_GET(self):
        if self.headers.get('Origin'):
            self.send(403, b'{}'); return
        path=unquote(urlsplit(self.path).path)
        if path.startswith('/assets/'):
            target = cached_asset(self.server.backend.bootstrap_config, path)
            if target is None:
                self.send(404, b'{}', event={'asset_path': path[:1024], 'asset_found': False})
                return
            self.send_asset(target, path)
        elif self.path == '/health':
            self.send(200, json.dumps({'ready': True, 'mode': 'local-staged',
                'original_client_bootstrap_complete': False, 'upstream': None,
                'live_reload_supported':True,'local_shop_implemented':True,
                'rules':self.server.backend.rules.info(),
                'regional_fish_enabled':self.server.backend.regional_fish is not None}).encode())
        elif self.path == '/local/capabilities':
            if not secrets.compare_digest(self.headers.get('X-Local-Control',''), self.server.token):
                self.send(403,b'{}');return
            self.send(200,json.dumps(self.server.capabilities()).encode())
        elif self.path in {'/protocol/45', '/protocol/81'}:
            self.send(200, json.dumps(self.server.backend.protocol_payload(int(self.path.rsplit('/',1)[1])),ensure_ascii=False).encode('utf8'))
        else:
            self.send(404, b'{}')

    def do_POST(self):
        if self.headers.get('Origin') or self.headers.get('Transfer-Encoding'):
            self.send(403, b'{}'); return
        try:
            size = int(self.headers.get('Content-Length', '-1'))
            if not 0 <= size <= 2 * 1024 * 1024: raise ValueError('Body size')
            self.connection.settimeout(10)
            body = self.rfile.read(size)
            if len(body) != size: raise ValueError('Truncated body')
            if self.path == '/__stop':
                if not secrets.compare_digest(self.headers.get('X-Local-Control',''),self.server.token):
                    self.send(403,b'{}');return
                self.send(200,b'{}');threading.Thread(target=self.server.shutdown,daemon=True).start()
            elif self.path == '/local/reload':
                if not secrets.compare_digest(self.headers.get('X-Local-Control',''),self.server.token):
                    self.send(403,b'{}');return
                self.send(200,json.dumps(self.server.reload_backend()).encode())
            elif self.path == self.server.gateway_path:
                event={}
                reply = self.server.handle_game_frame(body, event)
                self.send(200, reply, 'application/octet-stream',event=event)
            elif self.path in {'/local/grant', '/local/consume', '/local/resources'}:
                if not secrets.compare_digest(self.headers.get('X-Local-Control',''),self.server.token):
                    self.send(403,b'{}'); return
                value = json.loads(body)
                if self.path=='/local/resources':
                    self.send(200,json.dumps(self.server.backend.set_resources(value)).encode());return
                item = (self.server.backend.grant(value['template_id'],value['count']) if self.path.endswith('grant')
                        else self.server.backend.consume(value['uid'],value['count']))
                self.send(200,json.dumps({'uid':item.uid,'count':item.count}).encode())
            else: self.send(404,b'{}')
        except (ConnectionError, TimeoutError):
            # A lost response is retried by the client using the saved receipt.
            # The closed socket cannot carry another HTTP error response.
            return
        except UnsupportedAPI:
            self.send(501,b'{"error":"client_api_not_implemented"}')
        except (ValueError,KeyError,TypeError,UnicodeError,EOFError,OSError):
            self.send(400,b'{"error":"invalid_local_request"}')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--folder',type=Path,default=ROOT/'artifacts/local-backend')
    parser.add_argument('--port',type=int)
    parser.add_argument('--seconds',type=int,default=300)
    parser.add_argument('--same-length-path',action='store_true')
    parser.add_argument('--profile-path',type=Path)
    parser.add_argument('--reference-folder',type=Path)
    parser.add_argument('--rules-path',type=Path)
    args=parser.parse_args()
    folder=args.folder.resolve()
    if not folder.is_relative_to((ROOT/'artifacts').resolve()): raise ValueError('Expected an artifact folder')
    if args.seconds!=0 and not 5 <= args.seconds <= 3600: raise ValueError('Expected 0 or a bounded 5..3600 second run')
    folder.mkdir(parents=True,exist_ok=True)
    control_path=folder/'local-control.private.json'
    if control_path.exists():
        control=json.loads(control_path.read_text(encoding='utf8'))
    else:
        control={'created_by_this_task':True,'token':secrets.token_urlsafe(32),
                 'initial_secret':str(secrets.randbits(512)),'game_secret':str(secrets.randbits(512))}
        publish_control_file(control_path,control)
    source=Path(r'D:\GameRip\acefishing\src\phone')
    catalog,provenance=existing_catalog([source/'data2_plain.txt',source/'data3_plain.txt'])
    bootstrap_path=folder/'local-bootstrap-config.json'
    bootstrap=json.loads(bootstrap_path.read_text()) if bootstrap_path.exists() else {}
    if args.rules_path is not None:
        bootstrap['balance_rules_path'] = str(args.rules_path.resolve())
    Ruleset.load(bootstrap.get('balance_rules_path'))
    if args.rules_path is not None:
        bootstrap_path.write_text(json.dumps(bootstrap,indent=2)+'\n',encoding='utf8')
    bootstrap['item_table_paths']=[str(source/'data2_plain.txt'),str(source/'data3_plain.txt')]
    current_cache = source.parents[1] / 'build/current-client-cache'
    for root_key, version_key, directory, _ in ASSET_FAMILIES:
        available = {}
        for cache in (current_cache, source / 'files_all/files'):
            root = cache / directory
            if version := cache_version(root):
                available.setdefault(version, root)
        requested = bootstrap.get(version_key, DEFAULT_FONT_VERSION if version_key == 'font_version' else None)
        if not isinstance(requested, str) or not re.fullmatch(r'[A-Za-z0-9_]{1,64}', requested):
            requested = None
        if requested and requested not in available:
            revision = current_cache / 'revisions' / directory / requested
            if cache_version(revision) == requested:
                available[requested] = revision
        if available:
            root = available.get(requested, next(iter(available.values())))
            bootstrap[root_key] = str(snapshot_cache_root(current_cache, root, directory))
    bootstrap['regional_fish'] = {
        'fish_path': str(source / 'data_plain.txt'),
        'map_fish_path': str(source / 'data1_plain.txt'),
        'asset_root': bootstrap.get('asset_root', str(source / 'files_all/files/patch_asset_2021357_1')),
    }
    source_fonts = source / 'patch_font/patch_font'
    for text_path in (Path(bootstrap.get('patch_font_root', source_fonts)) / 'font5.txt',
                      source_fonts / 'font5.txt'):
        if text_path.is_file():
            bootstrap['regional_fish']['bait_text_path'] = str(text_path)
            break
    if args.reference_folder:
        reference=args.reference_folder.resolve()
        if not reference.is_relative_to((ROOT/'artifacts').resolve()) or not reference.is_dir():raise ValueError('Expected local reference folder')
        bootstrap['reference_folder']=str(reference)
    profile_path=(args.profile_path or folder/'local-profile.json').resolve()
    if not profile_path.is_relative_to((ROOT/'artifacts').resolve()):raise ValueError('Expected local profile artifact')
    backend=LocalBackend(profile_path,catalog,control['initial_secret'],control['game_secret'],bootstrap)
    if backend.regional_fish:
        (folder/'regional-content-coverage.json').write_text(json.dumps(backend.regional_fish.summary(),indent=2),encoding='utf8')
    backend.initialize_starter()
    port = args.port if args.port is not None else control.get('port', 0)
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError('Invalid local service port')
    server=Server(backend,control['token'],port,args.same_length_path,folder)
    control.update({'port':server.server_port,'gateway_url':f'http://127.0.0.1:{server.server_port}'+server.gateway_path,'maximum_seconds':args.seconds})
    publish_control_file(control_path,control)
    public={'utc':datetime.now(timezone.utc).isoformat(),'port':server.server_port,'upstream':None,
            'original_client_connected':False,'client_bootstrap_complete':False,
            'catalog_sources_read_only':provenance,'catalog_templates':len(catalog),'seconds':args.seconds}
    (folder/'server-state.json').write_text(json.dumps(public,indent=2)+'\n')
    print(json.dumps({'ready':True,'port':server.server_port,'local_only':True,'original_client_connected':False}),flush=True)
    timer=threading.Timer(args.seconds,server.shutdown) if args.seconds else None
    if timer is not None:timer.daemon=True;timer.start()
    try:server.serve_forever(poll_interval=0.2)
    finally:
        if timer is not None:timer.cancel()
        server.server_close()
        (folder/'server-finished.json').write_text(json.dumps({'requests':server.count,'statuses':server.events},indent=2)+'\n')


if __name__=='__main__':main()
