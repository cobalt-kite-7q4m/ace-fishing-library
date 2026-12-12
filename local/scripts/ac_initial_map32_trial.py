"""Deployment/apply boundary for the explicitly requested early mapping trial."""
import hashlib
import json
from pathlib import Path

import ac_capture_lab_runtime as capture
from ac_start_environment_trial import STAGE,GUEST

ROOT=Path(__file__).resolve().parents[1]


def prepare():
    if capture.MEMU_INDEX!=1 or capture.MEMU_NAME!='AceFishing-Compat':
        raise ValueError('Mapping trial is restricted to owned compatibility instance 1')
    meta=json.loads((ROOT/'artifacts/local-game/initial-map32-build-20261128.json').read_text(encoding='utf8'))
    binary=STAGE/'af-trial-initial-map32'
    if (meta.get('experimental') is not True or meta.get('control',{}).get('selected_request_flags_only') is not True
            or hashlib.sha256(binary.read_bytes()).hexdigest()!=meta['binary_sha256']):
        raise ValueError('Mapping trial build/control fingerprint mismatch')
    if capture.shell('su -c "sha256sum /system/lib64/libhoudini.so"').split()[0]!=meta['library_sha256']:
        raise ValueError('Original host bridge fingerprint changed')
    capture.command('push',str(binary),GUEST+'/'+binary.name)
    capture.shell(f'su -c "chmod 755 {GUEST}/{binary.name}"')
    if capture.shell(f'su -c "sha256sum {GUEST}/{binary.name}"').split()[0]!=meta['binary_sha256']:
        raise ValueError('Mapping trial deployment fingerprint mismatch')
    return {'experimental':True,'binary_sha256':meta['binary_sha256'],
            'library_sha256':meta['library_sha256'],'selected_request':meta['selected_request'],
            'trial_flags':meta['trial_flags'],'offline_execution_cases':meta['control']['cases']}


def apply_to_paused_game(pid):
    raw=capture.command('exec-out',f'su -c "{GUEST}/af-trial-initial-map32 {pid}"',timeout=15)
    rows=[json.loads(line) for line in raw.decode().splitlines() if line.startswith('{')]
    if not any(r.get('initial_map32_applied') is True and r.get('source_matched') is True
               and r.get('entry_bytes')==7 and r.get('stub_bytes')==79 for r in rows):
        raise RuntimeError('Early map32 experiment did not pass source/readback verification')
    return rows


def apply_before_image_loading(pid):
    """Pause before expensive map enumeration and plan transfer can load the image."""
    try:
        status=capture.shell(f'su -c "kill -STOP {pid}; grep -E \'^(State|TracerPid):\' /proc/{pid}/status"')
        # A successful kill command alone is insufficient: the game's own
        # tracer can consume SIGSTOP. Never rewrite bridge instructions live.
        fields=dict(line.split(':',1) for line in status.splitlines() if ':' in line)
        if (fields.get('State','').strip().split()[:1]!=['T']
                or fields.get('TracerPid','').strip()!='0'):
            raise RuntimeError('Mapping trial requires a confirmed stopped, untraced original process')
        return apply_to_paused_game(pid)
    finally:
        # Resume the same freshly observed process, including failed trials.
        capture.shell(f'su -c "kill -CONT {pid}"')
