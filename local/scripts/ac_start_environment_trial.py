"""Start the exact original game in the dedicated lab with one temporary fix.

No injection, APK editing, imported save editing, account access or purchases.
The successful process is left open for the user; a fresh start is required on
each run because the policy experiment only exists in process memory.
"""
from datetime import datetime, timezone
import argparse
import hashlib
import json
import shlex
from pathlib import Path
import subprocess
import time
from ac_capture_lab_runtime import command,shell,pids,maps,DEST,PACKAGE,CONSOLE

STAGE=Path(r'D:\GameRip\acefishing\build\android-probes')
GUEST='/data/local/tmp/acefishing-fast-probe'
EXPECTED_APK='63292d3b68df60f66aefec11878e7f73efc2006af310c49be8b5cc4faf80c972'


def require_original_pid(owned, original=None):
    if not owned or (original is not None and original not in owned):
        raise RuntimeError('Original game process ended; a package background process is not a replacement')
    return min(owned) if original is None else original


def guest_guard_verified(rows, *, live=False):
    if not live:
        return any(row.get('verified') is True and row.get('written_bytes')==32
                   and row.get('compact_event_block') is True and row.get('hidden_event_retained')==50 for row in rows)
    matched=False
    for row in rows:
        if (row.get('matched') is True and row.get('baseline_read_only') is True
                and row.get('written_bytes')==0):
            matched=True
        if (matched and row.get('verified') is True and row.get('written_bytes')==4
                and row.get('drop_detection_callbacks') is True
                and row.get('initialization_events_unchanged') is True):
            return True
    return False


def prepare_guest_guard_coordinator(*, live=False):
    script=Path(__file__).with_name('ac_guest_guard_coordinator.sh')
    digest=hashlib.sha256(script.read_bytes()).hexdigest()
    remote=GUEST+'/ac-guest-guard-coordinator.sh'
    command('push',str(script),remote)
    if shell(f'su -c "sha256sum {remote}"').split()[0]!=digest:
        raise RuntimeError('Guest startup coordinator fingerprint mismatch')
    test_mode='--self-test-live' if live else '--self-test'
    raw=command('exec-out',f'su -c "timeout 45 /system/bin/sh {remote} {test_mode}"',timeout=55)
    rows=[json.loads(line) for line in raw.decode().splitlines() if line.startswith('{')]
    if not (any(row.get('guest_coordinator_self_test') is True
                and (row.get('read_only_first') is True and row.get('live_mode') is True if live else row.get('paused_and_resumed') is True)
                and row.get('probe_found_no_game_dex') is True and row.get('plan_fixture_verified') is True for row in rows)
            and any(row.get('control_cleanup_verified') is True for row in rows)):
        raise RuntimeError('Guest startup coordinator self-test failed: '+raw.decode(errors='replace')[-1000:])
    return {'sha256':digest,'self_test_verified':True,'maximum_seconds':50,'live_mode':live}


def probe_guard_snapshot(pid, owned, *, no_pause, folder, attempt_index, mode, paused):
    """Keep the same process paused throughout its map/plan/probe transaction.

    Reading maps and transferring the plan can take seconds on a busy host.
    Pausing only afterward let the game exit between the snapshot and probe.
    The caller retains the paused list if cleanup itself fails.
    """
    paused[:]=[] if no_pause else owned
    try:
        if paused:shell('su -c "kill -STOP '+' '.join(map(str,paused))+'"')
        map_started=time.monotonic();map_text,entries=maps(pid)
        map_seconds=round(time.monotonic()-map_started,3)
        candidates=[e for e in entries if e['permissions'].startswith('r') and 4096<=e['end']-e['start']<=1024*1048576
                    and not e['path'].startswith(('/system/','/vendor/','/dev/kgsl'))
                    and not any(x in e['path'] for x in ['libil2cpp.so','libunity.so','/base.vdex'])
                    and e['end']-e['start']!=20930560]
        candidates.sort(key=lambda e:('dalvik-large object' not in e['path'],e['end']-e['start']))
        plan=''.join(f'{e["start"]:x} {e["end"]-e["start"]:x} 0\n' for e in candidates)
        if len(plan.encode('ascii'))>=262143:raise RuntimeError('运行时映射数量超出检查范围。')
        planfile=STAGE/'guard-plan.txt';planfile.write_text(plan,encoding='ascii')
        if attempt_index<3:
            (folder/f'candidate-maps-{attempt_index}.private.txt').write_text(map_text,encoding='utf8')
        command('push',str(planfile),GUEST+'/plan.txt')
        output=command('exec-out',f'su -c "{GUEST}/af-guard-policy-probe {pid} {GUEST}/plan.txt{mode}"',timeout=15).decode(errors='replace')
        rows=[json.loads(s) for s in output.splitlines() if s.strip().startswith('{')]
        return {'maps_seconds':map_seconds,'candidate_count':len(candidates),
                'candidate_bytes':sum(e['end']-e['start'] for e in candidates),'probe':rows}
    finally:
        live=set(pids());resume=[value for value in paused if value in live]
        if resume:shell('su -c "kill -CONT '+' '.join(map(str,resume))+'"')
        paused.clear()


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--native-report-only',action='store_true')
    parser.add_argument('--native-report-all',action='store_true')
    parser.add_argument('--cold-appguard-quit',action='store_true')
    parser.add_argument('--watch-native-policy',action='store_true')
    parser.add_argument('--watch-quit-delegates',action='store_true')
    parser.add_argument('--disable-sdk-exit-workers',action='store_true')
    parser.add_argument('--compat-memu',action='store_true')
    parser.add_argument('--java-only',action='store_true')
    parser.add_argument('--control-exit-seven',action='store_true')
    parser.add_argument('--no-pause',action='store_true')
    parser.add_argument('--no-screenshot',action='store_true')
    parser.add_argument('--disable-policy-getter',action='store_true')
    parser.add_argument('--initial-image-map32-trial',action='store_true')
    parser.add_argument('--guest-guard-coordinator',action='store_true')
    parser.add_argument('--guest-guard-live',action='store_true')
    parser.add_argument('--local-bootstrap-url')
    parser.add_argument('--local-bootstrap-seconds',type=int,default=0)
    parser.add_argument('--local-bootstrap-receipt',type=Path)
    parser.add_argument('--drop-detected',action='store_true');args=parser.parse_args()
    if bool(args.local_bootstrap_url)!=bool(args.local_bootstrap_receipt) or (args.local_bootstrap_url and not args.compat_memu):
        raise ValueError('Early local bootstrap requires the compatibility instance and its receipt path')
    if args.guest_guard_live and not args.guest_guard_coordinator:
        raise ValueError('Live guard trial requires the explicit guest coordinator')
    if args.guest_guard_coordinator and args.initial_image_map32_trial and not args.guest_guard_live:
        raise ValueError('Combined mapping trial requires the verified live guard mode')
    if args.guest_guard_coordinator and (not args.compat_memu or any((args.no_pause,args.java_only,
            args.disable_policy_getter,args.control_exit_seven,
            args.drop_detected,args.disable_sdk_exit_workers))):
        raise ValueError('Guest coordinator requires a separate standard compatibility-instance startup')
    if args.initial_image_map32_trial and (not args.compat_memu or args.no_pause or args.java_only):
        raise ValueError('Early mapping trial requires paused native compatibility-instance startup')
    if args.java_only and any((args.native_report_only,args.native_report_all,args.cold_appguard_quit,args.watch_quit_delegates,args.watch_native_policy)):
        raise ValueError('Java-only compatibility trial cannot use ARM64-native experiments')
    if args.control_exit_seven and any((args.drop_detected,args.disable_sdk_exit_workers,args.native_report_only,args.native_report_all)):
        raise ValueError('Execution calibration is a separate fresh-process trial')
    if args.no_pause and ((not args.drop_detected and not args.disable_policy_getter) or args.control_exit_seven):
        raise ValueError('No-pause mode is limited to the detection-return experiment')
    if args.disable_policy_getter and any((args.drop_detected,args.disable_sdk_exit_workers,args.control_exit_seven,args.native_report_only,args.native_report_all)):
        raise ValueError('The policy getter is a separate fresh-process trial')
    timestamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    folder=DEST/'environment-startup'/timestamp;folder.mkdir(parents=True,exist_ok=False)
    report={'started_utc':datetime.now(timezone.utc).isoformat(),'version':'10.3.1','emulator_index':1,
            'emulator_name':'AceFishing-Lab','apk_patched':False,'imported_save_edited':False,
            'normal_client_preferences_may_change':True,'agent_injected':False,'attempts':[],
            'gameplay_verified':False,'resource_changes_verified':False}
    started=False;success=False;paused=[];original_pid=None
    try:
        if args.compat_memu:
            from ac_capture_lab_runtime import select_memu_compat
            select_memu_compat()
            import ac_capture_lab_runtime as selected
            report['emulator_name']=selected.MEMU_NAME;report['emulator_index']=selected.MEMU_INDEX
            row=[str(selected.MEMU_INDEX),selected.MEMU_NAME,'','','1']
        else:
            listing=subprocess.run([CONSOLE,'list2'],capture_output=True,timeout=10).stdout.decode(errors='replace')
            row=next((x.split(',') for x in listing.splitlines() if x.startswith('1,AceFishing-Lab,')),None)
            if row is None:raise RuntimeError('找不到专用测试实例 AceFishing-Lab，未操作其他实例。')
        if row[4]!='1':
            print('正在启动专用测试模拟器……',flush=True)
            subprocess.run([CONSOLE,'launch','--index','1'],check=True,timeout=15)
            for _ in range(40):
                subprocess.run([CONSOLE,'adb','--index','1','--command','shell id'],capture_output=True,timeout=10)
                try:
                    if shell('getprop sys.boot_completed')=='1':break
                except RuntimeError:pass
                time.sleep(1)
            else:raise RuntimeError('测试模拟器尚未启动完成，请稍后重试。')
        if pids():raise RuntimeError('测试实例中的游戏已经运行。请先退出该游戏，再运行本工具。')
        package_path=shell('pm path '+PACKAGE)
        if not package_path.startswith('package:/data/app/') or not package_path.endswith('/base.apk'):
            raise RuntimeError('未找到预期的测试安装包。')
        package_path=package_path.removeprefix('package:')
        if any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._/-+=' for c in package_path):
            raise RuntimeError('测试安装路径格式不符。')
        digest=shell(f'su -c "sha256sum {package_path}"').split()[0]
        if digest!=EXPECTED_APK:raise RuntimeError('安装包与已核验的 10.3.1 原版不一致，未应用修改。')
        report['installed_apk_sha256']=digest
        report['installed_primary_cpu_abi']=shell('dumpsys package '+PACKAGE+' | grep primaryCpuAbi')
        report['java_only_trial']=args.java_only
        helper=STAGE/'af-guard-policy-probe'
        report['helper_sha256']=hashlib.sha256(helper.read_bytes()).hexdigest()
        shell(f'su -c "mkdir -p {GUEST} && chown 2000:2000 {GUEST} && chmod 700 {GUEST}"')
        command('push',str(helper),GUEST+'/af-guard-policy-probe')
        shell(f'su -c "chmod 755 {GUEST}/af-guard-policy-probe"')
        if args.guest_guard_coordinator:
            report['guest_guard_coordinator']=prepare_guest_guard_coordinator(live=args.guest_guard_live)
        if args.initial_image_map32_trial:
            from ac_initial_map32_trial import prepare
            report['initial_image_map32_trial']=prepare()
        if args.local_bootstrap_url:
            from ac_local_startup_handoff import prepare_helpers
            early_fingerprints=prepare_helpers(args.local_bootstrap_url,args.local_bootstrap_seconds)
        print('正在启动游戏，并等待安全组件展开……',flush=True)
        shell('am start -n '+PACKAGE+'/.MainActivity');started=True
        beginning=time.monotonic()
        for target in (0.1,0.3,0.5,0.8,1.2,1.8,2.5,3.5,5,7,9,11,13):
            wait=beginning+target-time.monotonic()
            if wait>0:time.sleep(wait)
            owned=pids()
            if not owned:
                if target<5:continue
                raise RuntimeError('游戏在准备完成前退出，本次未完成修复。')
            pid=require_original_pid(owned,original_pid)
            original_pid=pid
            report['game_pid']=pid
            if args.initial_image_map32_trial and 'initial_image_map32_trial_apply' not in report:
                from ac_initial_map32_trial import apply_before_image_loading
                report['initial_image_map32_trial_apply']=apply_before_image_loading(pid)
            if args.local_bootstrap_url and 'early_local_helpers' not in report:
                from ac_local_startup_handoff import start_helpers
                report['early_local_helpers']=start_helpers(pid,args.local_bootstrap_url,args.local_bootstrap_seconds,
                                                           args.local_bootstrap_receipt,early_fingerprints)
            if args.guest_guard_coordinator:
                mode=' --live-local' if args.guest_guard_live else ''
                inner=(f'timeout 50 /system/bin/sh {GUEST}/ac-guest-guard-coordinator.sh {pid}{mode}; '
                       'status=$?; printf \'\\n{"guest_coordinator_exit_status":%s}\\n\' "$status"')
                raw=command('exec-out','su -c '+shlex.quote(inner),timeout=65)
                (folder/'guest-coordinator.private.txt').write_bytes(raw)
                rows=[json.loads(line) for line in raw.decode().splitlines() if line.startswith('{')]
                report['attempts'].append({'elapsed_seconds':round(time.monotonic()-beginning,3),
                                           'mode':'guest_coordinator','probe':rows})
                success=guest_guard_verified(rows,live=args.guest_guard_live)
                if not success:raise RuntimeError('Bounded guest startup coordinator did not verify the original guard method: '+raw.decode(errors='replace')[-800:])
                break
            report['game_paused_for_patch']=not args.no_pause
            mode=' --drop-detected-and-exit-workers' if args.disable_sdk_exit_workers else (' --drop-detected' if args.drop_detected else '')
            if args.control_exit_seven:mode=' --control-exit-seven'
            if args.disable_policy_getter:mode=' --disable-policy-getter'
            attempt=probe_guard_snapshot(pid,owned,no_pause=args.no_pause,folder=folder,
                                         attempt_index=len(report['attempts']),mode=mode,paused=paused)
            rows=attempt['probe']
            report['attempts'].append({'elapsed_seconds':round(time.monotonic()-beginning,3),**attempt})
            success=any(r.get('verified') is True and
                        ((args.disable_policy_getter and r.get('policy_disable_all') is True and r.get('written_bytes')==4)
                         or (args.control_exit_seven and r.get('execution_control_exit_status')==7 and r.get('written_bytes')==18)
                         or ((args.drop_detected or args.disable_sdk_exit_workers) and r.get('written_bytes')==4 and r.get('drop_detection_callbacks') is True)
                         or (not args.drop_detected and not args.disable_sdk_exit_workers and r.get('written_bytes')==32 and r.get('compact_event_block') is True and r.get('hidden_event_retained')==50)) for r in rows)
            if success:break
        if not success:raise RuntimeError('没有匹配到已核验的安全组件，本次未应用修改。')
        report['runtime_policy_method_verified']=True
        if args.native_report_only or args.native_report_all:
            _,entries=maps(min(pids()))
            native_base=next(e['start'] for e in entries if e['offset']==0 and e['path'].endswith('/libcompatible.so'))
            native_helper=STAGE/'af-native-policy-probe'
            command('push',str(native_helper),GUEST+'/af-native-policy-probe')
            shell(f'su -c "chmod 755 {GUEST}/af-native-policy-probe"')
            native_mode='--report-only-all' if args.native_report_all else '--report-only-event32'
            native_output=command('shell',f'su -c "{GUEST}/af-native-policy-probe {min(pids())} {native_base:x} {native_mode}"').decode(errors='replace')
            native_rows=[json.loads(s) for s in native_output.splitlines() if s.strip().startswith('{')]
            report['native_policy_probe']=native_rows
            if not any(r.get('verified') is True and r.get('event32_report_only_bit_set') is True for r in native_rows):
                raise RuntimeError('原生策略试验未通过核验，已停止本次测试。')
            if args.watch_native_policy:
                watch_mode='--watch-report-only-all' if args.native_report_all else '--watch-report-only-event32'
                watch_output=shell(f'su -c "trap \'\' HUP; umask 077; {GUEST}/af-native-policy-probe {min(pids())} {native_base:x} {watch_mode} >{GUEST}/native-policy-watch.log 2>&1 </dev/null & echo $!"')
                report['native_policy_watch']={'maximum_seconds':300,'pid_response':watch_output,'log':GUEST+'/native-policy-watch.log'}
        print('本次启动的临时修复已写入并核验。正在观察游戏是否继续运行……',flush=True)
        wait=beginning+35-time.monotonic()
        if wait>0:time.sleep(wait)
        remaining=pids()
        require_original_pid(remaining,original_pid)
        if args.cold_appguard_quit:
            _,entries=maps(min(remaining))
            bases=[e['start'] for e in entries if e['offset']==0 and e['path'].endswith('/libil2cpp.so')]
            cold=STAGE/'af-cold-quit-probe'
            command('push',str(cold),GUEST+'/af-cold-quit-probe')
            shell(f'su -c "chmod 755 {GUEST}/af-cold-quit-probe"')
            trials=[]
            for base in bases:
                raw=command('shell',f'su -c "{GUEST}/af-cold-quit-probe {min(remaining)} {base:x}"').decode(errors='replace')
                rows=[json.loads(s) for s in raw.splitlines() if s.strip().startswith('{')]
                trials.extend(rows)
                if any(r.get('verified') is True for r in rows):break
            report['cold_appguard_quit_probe']=trials
            if not any(r.get('verified') is True for r in trials):raise RuntimeError('冷调用定位试验未匹配，已停止本次测试。')
        if args.watch_quit_delegates:
            _,entries=maps(min(remaining))
            bases=[e['start'] for e in entries if e['offset']==0 and e['path'].endswith('/libil2cpp.so')]
            helper=STAGE/'af-quit-delegate-watch'
            command('push',str(helper),GUEST+'/af-quit-delegate-watch')
            shell(f'su -c "chmod 755 {GUEST}/af-quit-delegate-watch"')
            for index,base in enumerate(bases):
                # Each bounded watcher validates the exact game metadata GOT.
                response=shell(f'su -c "trap \'\' HUP; umask 077; {GUEST}/af-quit-delegate-watch {min(remaining)} {base:x} >{GUEST}/quit-delegate-watch-{index}.log 2>&1 </dev/null & echo $!"')
                report.setdefault('quit_delegate_watchers',[]).append({'base':base,'pid_response':response,'log':f'{GUEST}/quit-delegate-watch-{index}.log'})
        if not args.no_screenshot:
            try:
                command('shell','screencap -p '+GUEST+'/startup.png')
                screenshot=STAGE/'startup-latest.png'
                command('pull',GUEST+'/startup.png',str(screenshot));(folder/'startup.png').write_bytes(screenshot.read_bytes());screenshot.unlink()
            except Exception as exc:
                report['screenshot_observation_error']={'type':type(exc).__name__,'message':str(exc)}
                if not pids():raise RuntimeError('Game exited while the startup screenshot was being observed')
        report['running_pids']=remaining
        report['left_open_for_user']=True
        report['visual_result_requires_review']=True
        print('游戏已保持运行，请在 '+report['emulator_name']+' 窗口继续操作。',flush=True)
        print('此修复只作用于本次运行；下次请仍从本工具启动。',flush=True)
    except Exception as exc:
        success=False;report['error']={'type':type(exc).__name__,'message':str(exc)}
        report['observation_timeout_requires_same_process_inspection']=isinstance(exc,subprocess.TimeoutExpired)
        print(str(exc),flush=True)
    finally:
        try:
            if paused:
                live=set(pids());resume=[pid for pid in paused if pid in live]
                if resume:shell('su -c "kill -CONT '+' '.join(map(str,resume))+'"')
            if started and not success and not report.get('observation_timeout_requires_same_process_inspection'):
                shell('am force-stop '+PACKAGE)
            if started:shell(f'su -c "rm -f {GUEST}/plan.txt {GUEST}/startup.png"')
        except Exception as cleanup:report['cleanup_error']={'type':type(cleanup).__name__,'message':str(cleanup)}
        (folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        (DEST/'environment-startup/latest.json').write_text(json.dumps({'report':str(folder/'result.json'),'success':success},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return 0 if success else 1


if __name__=='__main__':raise SystemExit(main())
