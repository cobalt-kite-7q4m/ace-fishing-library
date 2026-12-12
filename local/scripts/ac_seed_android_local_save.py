"""Seed a separate local HubUID folder from two owned game-only snapshots."""
import base64
import hashlib
import json
from pathlib import Path
import sys
import ac_capture_lab_runtime as capture
from ac_inspect_saved_state import decode_save,source_key

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from ace_local.profile import LocalProfile
from ace_local.protocol import login_payload


def encode_save(value,key):
    plain=json.dumps(value,ensure_ascii=False,separators=(',',':')).encode('utf8')
    data=bytearray(plain);position=0;seed=37
    for index in range(len(data)):
        position=(position+index+seed)%256;data[index]^=key[position]
    return (hashlib.md5(plain).hexdigest()+str(seed)+base64.b64encode(data).decode()).encode('ascii')


def main():
    capture.select_memu_compat('local')
    capture.shell('am force-stop '+capture.PACKAGE)
    if capture.pids():raise RuntimeError('Local game must be stopped')
    source_root=(capture.DEST/'reference-save-private').resolve()
    folder=Path(json.loads((source_root/'latest.json').read_text(encoding='utf8'))['folder']).resolve()
    if not folder.is_relative_to(source_root):raise ValueError('Unexpected game snapshot folder')
    profile=LocalProfile.load(ROOT/'artifacts/local-game/local-profile.json');key=source_key()
    user=decode_save((folder/'save2.txt').read_bytes(),key)
    play=decode_save((folder/'play2.txt').read_bytes(),key)
    if any(v.get('user_uid')!=profile.user_uid for v in [user,play]):raise ValueError('Snapshot does not match local game UID')
    user['m5']=login_payload(profile)['m25']
    target=ROOT/'artifacts/local-game/android-seed.private'
    if target.exists() and any(target.iterdir()):raise RuntimeError('Android seed exists; preserve it and inspect before replacement')
    target.mkdir(exist_ok=True)
    guest='/storage/emulated/0/Android/data/'+capture.PACKAGE+'/files/1031'
    capture.shell('mkdir -p '+guest)
    report={'local_hub_uid':1031,'files':[],'original_account_files_modified':False,'phone_reimported':False}
    for name,value in [('save2.txt',user),('play2.txt',play)]:
        existing=capture.shell('if test -e '+guest+'/'+name+'; then echo present; else echo absent; fi')
        if existing.strip()=='present':raise RuntimeError('Local seed file already exists; not overwriting it')
        raw=encode_save(value,key)
        assert decode_save(raw,key)==value
        path=target/name;path.write_bytes(raw)
        capture.command('push',str(path),guest+'/'+name)
        readback=capture.command('exec-out','cat',guest+'/'+name)
        if readback!=raw:raise RuntimeError('Local Android save readback mismatch')
        report['files'].append({'file':name,'sha256':hashlib.sha256(raw).hexdigest(),'md5_json_and_readback_verified':True})
    (target/'manifest.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print(json.dumps(report))


if __name__=='__main__':main()
