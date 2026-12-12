"""Start the isolated original client against its independent local backend.

The service and gateway override last for this game process by default. Only
the owned local clone is isolated; imported assets and online account stay intact.
"""
from datetime import datetime,timezone
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
import psutil

import ac_capture_lab_runtime as capture
from ac_start_environment_trial import GUEST,STAGE
from ac_isolate_local_client import enforce

ROOT=Path(__file__).resolve().parents[1]
LOCAL_PROFILE = ROOT / 'artifacts/local-game/local-profile.json'


def read_pending_service_control(path):
    try:
        value=json.loads(path.read_text(encoding='utf8'))
    except (FileNotFoundError,json.JSONDecodeError):
        return None
    if not isinstance(value,dict):
        raise ValueError('Local service control record must be an object')
    return value


def native_startup_attempt_paths(folder):
    """Allocate fresh diagnostic names when continuing a retained service."""
    index=1
    while True:
        name='native-startup' if index==1 else f'native-startup-{index:03d}'
        native=folder/name
        log=folder/('startup.private.txt' if index==1 else name+'.private.txt')
        if not native.exists() and not log.exists():return native,log
        index+=1


def read_cached_content_version(path):
    # Version files are small ASCII records; avoid the slow su terminal relay.
    value=capture.command('exec-out','su','-c','cat '+path).decode('ascii').strip()
    if not value or len(value)>128 or any(char not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_' for char in value):
        raise RuntimeError('Unexpected cached content version')
    return value


def verify_retained_service(pid, folder, profile_path):
    """Inspect this exact process directly, without a WMI/PowerShell startup."""
    if type(pid) is not int or pid <= 0:
        raise ValueError('Invalid retained service PID')
    try:
        process = psutil.Process(pid)
        arguments = process.cmdline()
        if not process.is_running():
            raise RuntimeError('Retained local service process ended')
    except (psutil.NoSuchProcess, psutil.AccessDenied) as exc:
        raise RuntimeError('Retained local service process cannot be inspected') from exc
    expected_script = (ROOT / 'scripts/ac_local_backend_server.py').resolve()
    if (len(arguments) < 3 or arguments[1] != '-u'
            or Path(arguments[2]).resolve() != expected_script):
        raise RuntimeError('Retained local service process has a different entry point')
    for option, expected in [('--folder', folder), ('--profile-path', profile_path)]:
        if arguments.count(option) != 1:
            raise RuntimeError('Retained local service arguments do not match')
        index = arguments.index(option) + 1
        if index >= len(arguments) or Path(arguments[index]).resolve() != Path(expected).resolve():
            raise RuntimeError('Retained local service path does not match')


def local_service_command(folder, seconds, profile_path=None, rules_path=None):
    command = [sys.executable, '-u', str(ROOT / 'scripts/ac_local_backend_server.py'),
            '--folder', str(folder), '--seconds', str(seconds + 120 if seconds else 0),
            '--same-length-path', '--profile-path', str(profile_path if profile_path is not None else LOCAL_PROFILE)]
    if rules_path is not None:
        command.extend(['--rules-path', str(rules_path)])
    return command


def clear_owned_store_anr():
    """Close only the observed Store ANR hiding this task's game window."""
    if capture.MEMU_INDEX != 1 or capture.MEMU_NAME != 'AceFishing-Compat':
        return False
    rows = capture.shell('dumpsys window windows').splitlines()
    blocked = any('mCurrentFocus=' in row and
                  'Application Not Responding: com.android.vending}' in row for row in rows)
    owned = any('mFocusedApp=' in row and capture.PACKAGE+'/.MainActivity' in row for row in rows)
    if not (blocked and owned):
        return False
    capture.shell('am force-stop com.android.vending')
    remaining = capture.shell('dumpsys window windows').splitlines()
    if any('mCurrentFocus=' in row and 'Application Not Responding: com.android.vending}' in row
           for row in remaining):
        raise RuntimeError('Owned Store ANR remains; inspect focus without restarting the game')
    return True


def foreground_owned_client():
    """Require both resumed Activity and actual window focus, not an ANR overlay."""
    clear_owned_store_anr()
    def focused():
        activity = capture.shell('dumpsys activity activities').splitlines()
        windows = capture.shell('dumpsys window windows').splitlines()
        return (any('mResumedActivity:' in row and capture.PACKAGE+'/' in row for row in activity)
                and any('mCurrentFocus=' in row and capture.PACKAGE+'/' in row for row in windows))
    ready=focused()
    if not ready:
        capture.shell('am start -n '+capture.PACKAGE+'/.MainActivity')
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            ready=focused()
            if ready:break
            time.sleep(.5)
    return ready


def verify_native_startup(startup, pid, *, timeout=180):
    """Require the same original client and its startup verifier to succeed."""
    deadline = time.monotonic() + timeout
    while True:
        result = startup.poll()
        if result is not None and result != 0:
            raise RuntimeError('Original client startup verification failed; inspect this attempt before retrying')
        if pid not in capture.pids():
            raise RuntimeError('Original game process ended; an SDK background process is not a replacement')
        if result == 0:
            return
        if time.monotonic() >= deadline:
            raise RuntimeError('Original startup verifier is still pending; retained it without relaunching')
        time.sleep(.5)


def verify_native_resume(report_path, pid, instance_index):
    proof=json.loads(Path(report_path).read_text(encoding='utf8'))
    if (proof.get('game_pid')!=pid or proof.get('emulator_index')!=instance_index
            or proof.get('startup_helper_return_code')!=0
            or proof.get('runtime_compatibility_patches_applied') is not True
            or proof.get('native_write_verified') is not True
            or proof.get('game_left_open') is not True):
        raise RuntimeError('Existing native startup proof does not verify this original game process')


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--seconds',type=int,default=0)
    parser.add_argument('--profile',choices=['local','compat'],default='local')
    parser.add_argument('--profile-path',type=Path,help='Separate local progress file within artifacts/local-game')
    parser.add_argument('--rules-path',type=Path,help='Validated standalone balance rules JSON')
    parser.add_argument('--resume-service',type=Path,help='Continue an owned service whose parent startup ended before launching the game')
    parser.add_argument('--resume-client',action='store_true',help='Complete that same attempt after its verified client appeared late')
    parser.add_argument('--initial-image-map32-trial',action='store_true',help='Explicit private-COW compatibility-instance mapping experiment')
    parser.add_argument('--guest-guard-coordinator',action='store_true',help='Bounded guest-only guard snapshot/probe coordination')
    parser.add_argument('--guest-guard-live',action='store_true',help='Explicit read-only-first four-byte local startup adapter')
    parser.add_argument('--early-local-handoff',action='store_true',help='Experimental guest-side gateway/bootstrap handoff before guard completion')
    args=parser.parse_args()
    if args.early_local_handoff and (args.profile!='compat' or args.resume_client):
        raise ValueError('Early local handoff requires a fresh compatibility-instance startup')
    if args.guest_guard_live and not args.guest_guard_coordinator:
        raise ValueError('Live guard trial requires the explicit guest coordinator')
    if args.guest_guard_coordinator and (args.profile!='compat' or args.resume_client or (args.initial_image_map32_trial and not args.guest_guard_live)):
        raise ValueError('Guest coordinator requires a separate fresh compatibility-instance startup')
    if args.initial_image_map32_trial and (args.profile!='compat' or args.resume_client):
        raise ValueError('Mapping experiment requires fresh compatibility-instance startup')
    if args.resume_client and not args.resume_service:raise ValueError('Client continuation requires its retained service folder')
    if args.seconds!=0 and not 30<=args.seconds<=600:raise ValueError('Expected 0 or 30..600 seconds')
    profile_path=(args.profile_path or (LOCAL_PROFILE if args.profile=='local' else ROOT/'artifacts/local-game/compat-validation-profile.json')).resolve()
    if not profile_path.is_relative_to((ROOT/'artifacts/local-game').resolve()) or profile_path.suffix!='.json':
        raise ValueError('Unexpected independent local profile path')
    rules_path = args.rules_path.resolve() if args.rules_path is not None else None
    if rules_path is not None:
        sys.path.insert(0,str(ROOT/'src'))
        from ace_local.rules import Ruleset
        Ruleset.load(rules_path)
    os.environ['ACEFISHING_LAB_PROFILE']=args.profile
    isolation=enforce(args.profile)
    instance_index=capture.MEMU_INDEX
    current_pids=capture.pids()
    if current_pids and not args.resume_client:raise RuntimeError('Local game is already running; inspect before restarting')
    if args.resume_client:
        start_root=(capture.DEST/'environment-startup').resolve()
        proof_path=Path(json.loads((start_root/'latest.json').read_text(encoding='utf8'))['report']).resolve()
        if not proof_path.is_relative_to(start_root):raise ValueError('Unexpected startup proof path')
        proof=json.loads(proof_path.read_text(encoding='utf8'))
        if (proof.get('game_pid') not in current_pids or proof.get('game_pid') not in proof.get('running_pids',[])
                or proof.get('error') or proof.get('emulator_index')!=instance_index
                or proof.get('installed_apk_sha256')!='63292d3b68df60f66aefec11878e7f73efc2006af310c49be8b5cc4faf80c972'):
            raise RuntimeError('Existing client does not match the successful owned startup')
    area=(capture.DEST/('local-environment' if args.profile=='local' else 'local-environment-compat')).resolve()
    folder=(args.resume_service.resolve() if args.resume_service else
            area/datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S%fZ'))
    if not folder.is_relative_to(area) or folder==area:raise ValueError('Unexpected local run folder')
    if not args.resume_service:folder.mkdir(parents=True)
    versions={}
    cache='/storage/emulated/0/Android/data/'+capture.PACKAGE+'/files'
    for key,directory in [('data_version','patch_data'),('font_version','patch_font'),('patch_version','patch_asset_2021357_1')]:
        value=read_cached_content_version(f'{cache}/{directory}/ver.txt')
        versions[key]=value
    bootstrap_path=folder/'local-bootstrap-config.json'
    if args.resume_service and bootstrap_path.exists():
        versions={**json.loads(bootstrap_path.read_text()),**versions}
        retained=versions.get('balance_rules_path')
        if rules_path is not None and (retained is None or Path(retained).resolve()!=rules_path):
            raise ValueError('Resume must keep the existing rules path; use authenticated reload to apply tuning')
    if rules_path is not None:
        versions['balance_rules_path']=str(rules_path)
    else:
        rules_path=versions.get('balance_rules_path')
    bootstrap_path.write_text(json.dumps(versions,indent=2)+'\n')
    service=None
    if args.resume_service:
        report=json.loads((folder/'trial.json').read_text(encoding='utf8'))
        if (report.get('created_by_this_task') is not True or report.get('instance_index')!=instance_index
                or report.get('upstream') is not None or report.get('game_pid') is not None
                or Path(report.get('service_profile_path','')).resolve()!=profile_path
                or report.get('lease_seconds')!=args.seconds or (folder/'server-finished.json').exists()):
            raise ValueError('Existing service is not an unfinished owned local startup')
        # Verify the exact live process before trusting an old PID/control file.
        verify_retained_service(report['server_pid'], folder, profile_path)
        report['service_resumed_without_restart']=True
    else:
        service_log=(folder/'service.private.txt').open('wb')
        service_command=local_service_command(folder, args.seconds, profile_path, rules_path)
        service=subprocess.Popen(service_command,stdout=service_log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW,cwd=ROOT)
        service_log.close()
        report={'created_by_this_task':True,'utc':datetime.now(timezone.utc).isoformat(),'instance_index':instance_index,'emulator_profile':args.profile,
                'upstream':None,'phone_reimported':False,'server_pid':service.pid,'isolation_verified':all(r['verified'] for r in isolation['rules']),
                'lease_seconds':args.seconds,'service_profile_path':str(profile_path),
                'service_rules_path':str(rules_path) if rules_path is not None else None,
                'android_local_resource_inventory_verified':False}
    (folder/'trial.json').write_text(json.dumps(report,indent=2)+'\n')
    try:
        control_path=folder/'local-control.private.json'
        deadline=time.monotonic()+90
        while time.monotonic()<deadline:
            control=read_pending_service_control(control_path)
            if control is not None and control.get('port'):break
            if service is not None and service.poll() is not None:raise RuntimeError('Local service did not start')
            time.sleep(.1)
        else:raise RuntimeError('Local service readiness still pending; inspect this service before resuming it, do not start a duplicate')
        port=control['port'];url=control['gateway_url']
        if url!=f'http://127.0.0.1:{port}/gw'.ljust(48,'x'):raise RuntimeError('Local endpoint identity mismatch')
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f'http://127.0.0.1:{port}/health',timeout=3) as response:
            if json.load(response)['upstream'] is not None:raise RuntimeError('Local service unexpectedly has an upstream')
        existing=capture.command('reverse','--list').decode()
        mappings=[line.split()[-2:] for line in existing.splitlines() if f'tcp:{port}' in line.split()]
        if mappings and (not args.resume_service or mappings!=[[f'tcp:{port}',f'tcp:{port}']]):
            raise RuntimeError('Reverse port already exists with an unexpected owner or mapping')
        if not mappings:capture.command('reverse',f'tcp:{port}',f'tcp:{port}')
        binary=STAGE/'af-gateway-url-lease'
        capture.command('push',str(binary),GUEST+'/'+binary.name)
        capture.shell(f"su -c 'chmod 755 {GUEST}/{binary.name}'")
        entry=STAGE/'af-local-bootstrap-entry'
        capture.command('push',str(entry),GUEST+'/'+entry.name)
        capture.shell(f"su -c 'chmod 755 {GUEST}/{entry.name}'")
        if args.resume_client:
            pids=current_pids
            report['client_resumed_without_restart']=True
            report['client_startup_proof']=str(proof_path)
        else:
            native_folder,startup_log_path=native_startup_attempt_paths(folder)
            startup_log=startup_log_path.open('xb')
            report['native_startup_report']=str(native_folder/'result.json')
            report['startup_log']=str(startup_log_path)
            startup_args=[sys.executable,'-u',str(ROOT/'scripts/ac_launch_repaired_client.py'),'--profile',args.profile,
                          '--report-folder',str(native_folder)]
            if args.initial_image_map32_trial:startup_args.append('--initial-image-map32-trial')
            if args.guest_guard_coordinator:startup_args.append('--guest-guard-coordinator')
            if args.guest_guard_live:startup_args.append('--guest-guard-live')
            if args.early_local_handoff:
                startup_args.extend(['--local-bootstrap-url',url,'--local-bootstrap-seconds',str(args.seconds)])
                report['early_local_helpers_receipt']=str(native_folder/'early-local-helpers.json')
            report['early_local_handoff_requested']=args.early_local_handoff
            report['initial_image_map32_trial_requested']=args.initial_image_map32_trial
            report['guest_guard_coordinator_requested']=args.guest_guard_coordinator
            report['guest_guard_live_requested']=args.guest_guard_live
            startup=subprocess.Popen(startup_args,
                stdout=startup_log,stderr=subprocess.STDOUT,cwd=ROOT,creationflags=subprocess.CREATE_NO_WINDOW)
            startup_log.close()
            report['startup_pid']=startup.pid
            (folder/'trial.json').write_text(json.dumps(report,indent=2)+'\n')
            deadline=time.monotonic()+150
            while time.monotonic()<deadline:
                pids=capture.pids()
                if pids:break
                if startup.poll() is not None:raise RuntimeError('Original client startup failed before a process appeared')
                time.sleep(.25)
            else:raise RuntimeError('Original client still pending; inspect recorded startup PID before continuing, do not relaunch')
        receipt=None
        if report.get('early_local_helpers_receipt'):
            receipt_path=Path(report['early_local_helpers_receipt']).resolve()
            if not receipt_path.is_relative_to(folder):raise ValueError('Early bootstrap receipt escaped its local run')
            deadline=time.monotonic()+20
            while time.monotonic()<deadline:
                receipt=read_pending_service_control(receipt_path)
                if receipt is not None:break
                if not args.resume_client and startup.poll() is not None:break
                time.sleep(.1)
            if receipt is None:raise RuntimeError('Early local bootstrap receipt remains pending; retain this original startup')
        pid=(proof['game_pid'] if args.resume_client else receipt['game_pid'] if receipt else min(pids))
        if pid not in pids:raise RuntimeError('Original local process ended; background processes cannot replace it')
        guest_log=GUEST+f'/local-gateway-lease-{port}.jsonl'
        entry_log=GUEST+f'/local-entry-{pid}.jsonl'
        if receipt is not None:
            from ac_local_startup_handoff import validate_receipt
            validate_receipt(receipt,pid,url)
            guest_pid=str(receipt['lease_pid'])
            report['early_local_helpers_reused']=True
        else:
            capture.shell(f"su -c 'trap \"\" HUP; umask 077; {GUEST}/{entry.name} {pid} >{entry_log} 2>&1 </dev/null &'")
            lifetime=' --process-lifetime' if not args.seconds else ''
            command=f"su -c 'trap \"\" HUP; umask 077; {GUEST}/{binary.name} {pid} {url} {args.seconds} --idle-same-length --wait-ready{lifetime} >{guest_log} 2>&1 </dev/null & echo $!'"
            guest_pid=capture.shell(command)
        if not guest_pid.isdigit():raise RuntimeError('Local gateway watcher did not return its identity')
        report.update({'relay_port':port,'reverse_created_by_this_task':True,'game_pid':pid,
            'guest_helper_pid':int(guest_pid),'guest_log':guest_log,'guest_stop_file':GUEST+f'/gateway-stop-{port}',
            'helper_sha256':hashlib.sha256(binary.read_bytes()).hexdigest(),
            'local_entry_log':entry_log,'local_entry_helper_sha256':hashlib.sha256(entry.read_bytes()).hexdigest()})
        # A spawned process and a URL-watcher PID do not prove usable startup.
        # An earlier restart lost its foreground window during EGL startup;
        # the watcher expired before PhpManager existed, leaving a grey screen.
        report['owned_game_activity_foreground_verified']=foreground_owned_client()
        (folder/'trial.json').write_text(json.dumps(report,indent=2)+'\n')
        # Publish the owned live attempt even when readiness later fails, so
        # inspection/stop cannot accidentally target the previous run instead.
        (area/'latest-run.json').write_text(json.dumps({'folder':str(folder)},indent=2)+'\n')
        deadline=time.monotonic()+105
        gateway_ready=False;entry_ready=False;ui_ready=False
        next_focus_check=time.monotonic()+5
        while time.monotonic()<deadline:
            if pid not in capture.pids():raise RuntimeError('Owned client exited during startup verification')
            if time.monotonic()>=next_focus_check:
                if clear_owned_store_anr():
                    report['owned_store_anr_closed']=True
                next_focus_check=time.monotonic()+5
            gateway_rows=capture.shell(f"su -c 'cat {guest_log} 2>/dev/null'")
            entry_rows=capture.shell(f"su -c 'cat {entry_log} 2>/dev/null'")
            parsed=[]
            for line in gateway_rows.splitlines():
                try:parsed.append(json.loads(line))
                except ValueError:pass
            gateway_ready=any(x.get('lease_applied') is True and x.get('readback_verified') is True for x in parsed)
            entry_ready='"local_entry_write_verified":true' in entry_rows
            ui_ready='"local_worldmap_ready_adapter_verified":true' in entry_rows
            if gateway_ready and entry_ready and ui_ready:break
            if any('preflight_failure' in x for x in parsed):break
            time.sleep(.5)
        report['local_gateway_write_verified']=gateway_ready
        report['local_entry_write_verified']=entry_ready
        report['local_worldmap_ready_adapter_verified']=ui_ready
        report['native_login_completed']=False
        if not gateway_ready or not entry_ready or not ui_ready:
            report['startup_requires_inspection_without_automatic_restart']=True
            raise RuntimeError('Local bootstrap did not become ready; inspect this live client and its helper logs before retrying')
        try:
            if not args.resume_client:
                verify_native_startup(startup, pid)
            proof=Path(report.get('native_startup_report',folder/'native-startup/result.json')).resolve()
            if not proof.is_relative_to(folder):
                raise RuntimeError('Native startup proof must belong to this local attempt')
            verify_native_resume(proof,pid,instance_index)
        except (RuntimeError,OSError,ValueError):
            report['startup_requires_inspection_without_automatic_restart']=True
            if not args.resume_client:report['native_startup_verifier_returncode']=startup.poll()
            report['original_client_startup_verified']=False
            raise
        report['original_client_startup_verified']=True
        print(json.dumps({'run_folder':str(folder),'game_pid':pid,'local_service_port':port,'upstream':None}),flush=True)
    finally:
        (folder/'trial.json').write_text(json.dumps(report,indent=2)+'\n')


if __name__=='__main__':main()
