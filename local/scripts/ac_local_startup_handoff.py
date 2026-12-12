"""Early, owned-process local bootstrap handoff; no official endpoint allowed."""
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import ac_capture_lab_runtime as capture

ROOT=Path(__file__).resolve().parents[1]
STAGE=Path('D:/GameRip/acefishing/build/android-probes')
GUEST='/data/local/tmp/acefishing-fast-probe'
HELPERS=('af-local-bootstrap-entry','af-gateway-url-lease')


def local_port(url):
    match=re.fullmatch(r'http://127\.0\.0\.1:([1-9][0-9]{0,4})/gwx*',url)
    if not match or not 1<=int(match[1])<=65535:
        raise ValueError('Expected the independent loopback gateway')
    port=int(match[1])
    if url!=f'http://127.0.0.1:{port}/gw'.ljust(48,'x'):
        raise ValueError('Gateway must keep the reviewed string length')
    return port


def prepare_helpers(url,seconds):
    local_port(url)
    if capture.MEMU_INDEX!=1 or capture.MEMU_NAME!='AceFishing-Compat':
        raise ValueError('Early handoff is restricted to compatibility instance 1')
    if seconds!=0 and not 30<=seconds<=600:raise ValueError('Unexpected local lease duration')
    expected={name:hashlib.sha256((STAGE/name).read_bytes()).hexdigest() for name in HELPERS}
    actual=capture.shell('su -c '+shlex.quote('sha256sum '+' '.join(GUEST+'/'+name for name in HELPERS)))
    for name,digest in expected.items():
        if not any(line.split()==[digest,GUEST+'/'+name] for line in actual.splitlines()):
            raise RuntimeError('Early bootstrap helper deployment fingerprint mismatch')
    return expected


def start_helpers(pid,url,seconds,receipt_path,fingerprints):
    port=local_port(url)
    if type(pid) is not int or pid<100:raise ValueError('Expected the observed original game PID')
    receipt_path=Path(receipt_path).resolve()
    if not receipt_path.is_relative_to((ROOT/'artifacts').resolve()) or receipt_path.name!='early-local-helpers.json':
        raise ValueError('Unexpected bootstrap receipt path')
    entry_log=GUEST+f'/local-entry-{pid}.jsonl'
    gateway_log=GUEST+f'/local-gateway-lease-{port}.jsonl'
    lifetime=' --process-lifetime' if seconds==0 else ''
    script=(f'trap "" HUP; umask 077; {GUEST}/{HELPERS[0]} {pid} >{entry_log} 2>&1 </dev/null & '
            f'entry=$!; {GUEST}/{HELPERS[1]} {pid} {url} {seconds} --idle-same-length --wait-ready{lifetime} '
            f'>{gateway_log} 2>&1 </dev/null & lease=$!; '
            'printf \'{"entry_pid":%s,"lease_pid":%s}\\n\' "$entry" "$lease"')
    response=json.loads(capture.shell('su -c '+shlex.quote(script)))
    if any(type(response.get(key)) is not int or response[key]<100 for key in ('entry_pid','lease_pid')):
        raise RuntimeError('Early bootstrap did not publish helper identities')
    receipt={'created_by_this_task':True,'instance_index':1,'game_pid':pid,'url':url,'upstream':None,
             'entry_log':entry_log,'gateway_log':gateway_log,'fingerprints':fingerprints,**response}
    temporary=receipt_path.with_suffix('.tmp')
    temporary.write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf8')
    os.replace(temporary,receipt_path)
    return receipt


def validate_receipt(receipt,pid,url):
    port=local_port(url)
    if (receipt.get('created_by_this_task') is not True or receipt.get('instance_index')!=1
            or receipt.get('game_pid')!=pid or receipt.get('url')!=url or receipt.get('upstream') is not None
            or receipt.get('entry_log')!=GUEST+f'/local-entry-{pid}.jsonl'
            or receipt.get('gateway_log')!=GUEST+f'/local-gateway-lease-{port}.jsonl'
            or any(type(receipt.get(k)) is not int or receipt[k]<100 for k in ('entry_pid','lease_pid'))):
        raise ValueError('Early bootstrap receipt does not belong to this local client')
    return receipt
