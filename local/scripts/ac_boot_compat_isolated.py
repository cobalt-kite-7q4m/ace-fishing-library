"""Boot only the UUID-pinned VM 1, isolate it, and leave the game stopped."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import subprocess
import time
import xml.etree.ElementTree as ET
import psutil

import ac_capture_lab_runtime as capture
from ac_switch_compat_renderer import console
from ac_isolate_local_client import enforce

ROOT=Path(__file__).resolve().parents[1]


def owned_instance_processes(machine_uuid):
    owners=[]
    for process in psutil.process_iter(['pid','name']):
        if (process.info.get('name') or '').lower() not in {'memu.exe','memuheadless.exe'}:
            continue
        try:command=process.cmdline()
        except (psutil.NoSuchProcess,psutil.AccessDenied):continue
        if any(value in {'MEmu_1',machine_uuid.strip('{}')} for value in command[1:]):
            owners.append(process.pid)
    return owners


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--frontend',action='store_true',help='Use the instance-specific frontend after console startup failed')
    parser.add_argument('--hold',action='store_true',help='Retain this launch session while the owned VM is running')
    args=parser.parse_args()
    metadata=json.loads((ROOT/'.cache/emulator-analysis/memu-instance.json').read_text(encoding='utf8'))
    config=Path('D:/Program Files/Microvirt/MEmu/MemuHyperv VMs/MEmu_1/MEmu_1.memu')
    machine=next(x for x in ET.parse(config).iter() if x.tag.rsplit('}',1)[-1]=='Machine')
    if (metadata.get('created_by_this_task') is not True or metadata.get('index')!=1
            or metadata.get('name')!='AceFishing-Compat'
            or machine.attrib.get('uuid')!=metadata.get('host_machine_uuid')):
        raise ValueError('Owned VM identity mismatch')
    report={'instance_index':1,'instance_name':'AceFishing-Compat',
            'started_at':datetime.now(timezone.utc).isoformat(),'game_launched':False,
            'other_instances_changed':False,'phone_used':False}
    path=ROOT/'artifacts/local-game/compat-isolated-boot-20261128.json'
    try:
        status=console('isvmrunning','-i','1',timeout=20).strip()
        report['before']=status
        if status=='Not Running':
            owned_processes=owned_instance_processes(metadata['host_machine_uuid'])
            if owned_processes:
                raise RuntimeError('Owned instance already has a startup process; inspect it before another launch')
            report['start_requested']=True
            report['start_method']='instance_frontend' if args.frontend else 'console'
            path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
            if args.frontend:
                process=subprocess.Popen(['D:/Program Files/Microvirt/MEmu/MEmu.exe','MEmu_1'],
                    stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=capture.NO_WINDOW)
                report['frontend_pid']=process.pid
                path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
            else:
                try:console('start','-i','1','-t',timeout=30)
                except (RuntimeError,subprocess.TimeoutExpired) as exc:
                    report['start_command_observation_error']=str(exc)[:500]
        elif status!='Running':
            raise RuntimeError('Unrecognized owned VM state: '+status)
        deadline=time.monotonic()+120
        while time.monotonic()<deadline:
            try:
                capture.select_memu_compat('compat')
                break
            except (RuntimeError,subprocess.TimeoutExpired) as exc:
                if 'mismatch' in str(exc).lower():raise
                report['last_boot_observation']=str(exc)[:400]
                time.sleep(1)
        else:
            raise RuntimeError('Owned VM boot remains pending; inspect the same instance before another start')
        capture.shell('am force-stop '+capture.PACKAGE)
        isolation=enforce('compat')
        report['outbound_isolation_verified']=all(x['verified'] for x in isolation['rules'])
        report['boot_id']=capture.shell('cat /proc/sys/kernel/random/boot_id')
        report['game_pids']=capture.pids()
        report['ready_for_explicit_trial']=report['outbound_isolation_verified'] and not report['game_pids']
    finally:
        path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print(json.dumps({'boot_ready':report['ready_for_explicit_trial'],'report':str(path)}),flush=True)
    if args.hold:
        report['launch_session_retained']=True
        import os
        report['launch_session_pid']=os.getpid()
        path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
        while True:
            if not owned_instance_processes(metadata['host_machine_uuid']):break
            time.sleep(5)


if __name__=='__main__':main()
