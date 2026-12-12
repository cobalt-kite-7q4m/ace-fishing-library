"""Launch the owned online-compatible client through a reference adapter.

Uses the original account login and original gateway response semantics.
No local resource replies or local-only bootstrap patches are applied here.
The optional chat startup connection is skipped in memory so an unavailable
chat service cannot block the scene used for the fishing reference capture.
"""
from datetime import datetime,timezone
import json
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
import ac_capture_lab_runtime as capture
from ac_start_environment_trial import GUEST,STAGE
from ac_gateway_relay import ORIGIN

ROOT=Path(__file__).resolve().parents[1]


def main():
    capture.select_memu_compat('compat')
    if capture.pids():raise RuntimeError('Original online reference process already running; inspect before replacing')
    folder=capture.DEST/'hybrid-reference'/datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S%fZ')
    folder.mkdir(parents=True)
    service_log=(folder/'service.private.txt').open('wb')
    service=subprocess.Popen([sys.executable,'-u',str(ROOT/'scripts/ac_hybrid_reference.py'),'--folder',str(folder)],
                            stdout=service_log,stderr=subprocess.STDOUT,cwd=ROOT,creationflags=subprocess.CREATE_NO_WINDOW)
    service_log.close()
    report={'created_by_this_task':True,'utc':datetime.now(timezone.utc).isoformat(),'instance_index':1,
            'upstream':ORIGIN,'server_pid':service.pid,'official_resource_payloads_modified':False,
            'local_resource_replies_enabled':False,'local_entry_patch_applied':False,'request_authentication_fields_retained':False}
    report.update({'runtime_compatibility_patches_requested': True,
                   'runtime_compatibility_startup_launched': False,
                   'official_detection_absence_verified': False, 'official_account_ban_immunity_verified': False,
                   'known_independent_local_identities_blocked_before_upstream': True})
    try:
        deadline=time.monotonic()+90
        while time.monotonic()<deadline:
            control_path=folder/'reference-control.private.json'
            if control_path.exists():break
            if service.poll() is not None:raise RuntimeError('Reference service failed to start')
            time.sleep(.1)
        else:raise RuntimeError('Reference service control record not ready')
        control=json.loads(control_path.read_text());port=control['port'];url=control['gateway_url']
        if control['upstream']!=ORIGIN or url!=f'http://127.0.0.1:{port}/gw'.ljust(48,'x'):raise RuntimeError('Reference endpoint identity mismatch')
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f'http://127.0.0.1:{port}/health',timeout=3) as response:
            if json.load(response)['upstream']!=ORIGIN:raise RuntimeError('Reference upstream changed')
        existing=capture.command('reverse','--list').decode()
        if any(f'tcp:{port}' in row.split() for row in existing.splitlines()):raise RuntimeError('Reference reverse port already exists')
        capture.command('reverse',f'tcp:{port}',f'tcp:{port}')
        binary=STAGE/'af-gateway-url-lease'
        capture.command('push',str(binary),GUEST+'/'+binary.name)
        capture.shell(f"su -c 'chmod 755 {GUEST}/{binary.name}'")
        chat=STAGE/'af-skip-optional-chat-connect'
        capture.command('push',str(chat),GUEST+'/'+chat.name)
        capture.shell(f"su -c 'chmod 755 {GUEST}/{chat.name}'")
        startup_log=(folder/'startup.private.txt').open('wb')
        startup=subprocess.Popen([sys.executable,'-u',str(ROOT/'scripts/ac_launch_repaired_client.py'),'--profile','compat'],
                                 stdout=startup_log,stderr=subprocess.STDOUT,cwd=ROOT,creationflags=subprocess.CREATE_NO_WINDOW)
        report['runtime_compatibility_startup_launched'] = True
        report['startup_pid']=startup.pid
        (folder/'trial.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
        startup_log.close()
        deadline=time.monotonic()+150
        while time.monotonic()<deadline:
            pids=capture.pids()
            if pids:break
            if startup.poll() is not None:raise RuntimeError('Original reference startup failed')
            time.sleep(.25)
        else:raise RuntimeError('Original reference game process not seen')
        pid=min(pids);guest_log=GUEST+f'/hybrid-reference-lease-{port}.jsonl'
        report['game_pid']=pid
        (folder/'trial.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
        resumed=[s for s in capture.shell('dumpsys activity activities').splitlines() if 'mResumedActivity:' in s]
        if not any(capture.PACKAGE+'/' in s for s in resumed):
            capture.shell('am start -n '+capture.PACKAGE+'/.MainActivity')
        chat_log=GUEST+f'/optional-chat-skip-{pid}.jsonl'
        capture.shell(f"su -c 'trap \"\" HUP; umask 077; {GUEST}/{chat.name} {pid} >{chat_log} 2>&1 </dev/null &'")
        command=f"su -c 'trap \"\" HUP; umask 077; {GUEST}/{binary.name} {pid} {url} 0 --idle-same-length --wait-ready --process-lifetime >{guest_log} 2>&1 </dev/null & echo $!'"
        guest_pid=capture.shell(command)
        if not guest_pid.isdigit():raise RuntimeError('Reference gateway watcher identity missing')
        report.update({'game_pid':pid,'relay_port':port,'guest_helper_pid':int(guest_pid),'guest_log':guest_log,
                       'guest_stop_file':GUEST+f'/gateway-stop-{port}','startup_pid':startup.pid,
                       'optional_chat_startup_skip':True,'optional_chat_log':chat_log})
        (folder/'trial.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
        with (folder/'scene-resume.private.txt').open('wb') as resume_log:
            resume=subprocess.Popen([sys.executable,'-u',str(ROOT/'scripts/ac_resume_reference_scene.py'),
                '--folder',str(folder)],stdout=resume_log,stderr=subprocess.STDOUT,cwd=ROOT,
                creationflags=subprocess.CREATE_NO_WINDOW)
        report['bounded_scene_resume_observer_pid']=resume.pid
        (capture.DEST/'hybrid-reference/latest-run.json').write_text(json.dumps({'folder':str(folder)},indent=2)+'\n')
        print(json.dumps({'run_folder':str(folder),'game_pid':pid,'local_port':port,'mode':'original-login-reference'}),flush=True)
    finally:(folder/'trial.json').write_text(json.dumps(report,indent=2)+'\n')


if __name__=='__main__':main()
