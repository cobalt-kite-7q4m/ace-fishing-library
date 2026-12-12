"""Watch a fresh owned startup without stopping it at an arbitrary time.

Only the already reviewed 456.5 MB asset-confirmation UI may be tapped, after
pixel comparison with a recorded screenshot. All other UI stays for review.
"""
import argparse
from datetime import datetime,timezone
import io
import json
from pathlib import Path
import subprocess
import sys
import time
from PIL import Image,ImageChops,ImageStat
from ac_capture_lab_runtime import command,shell,pids,maps,DEST,adb_prefix
from ac_probe_lab_runtime import ADB,SERIAL

STAGE=Path(r'D:\GameRip\acefishing\build\android-probes')
GUEST='/data/local/tmp/acefishing-fast-probe'


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--seconds',type=int,default=240)
    parser.add_argument('--drop-detected',action='store_true');parser.add_argument('--native-report-only',action='store_true')
    parser.add_argument('--native-report-all',action='store_true');parser.add_argument('--cold-appguard-quit',action='store_true')
    parser.add_argument('--watch-native-policy',action='store_true');parser.add_argument('--watch-quit-delegates',action='store_true')
    parser.add_argument('--disable-sdk-exit-workers',action='store_true');parser.add_argument('--compat-memu',action='store_true')
    parser.add_argument('--trace-native-exit',action='store_true');parser.add_argument('--perf-native-exit',action='store_true')
    parser.add_argument('--java-only',action='store_true');parser.add_argument('--control-exit-seven',action='store_true')
    parser.add_argument('--no-pause',action='store_true');parser.add_argument('--disable-policy-getter',action='store_true');args=parser.parse_args()
    if args.trace_native_exit and args.perf_native_exit:raise ValueError('Use one exit-observation mode per trial')
    assert 60<=args.seconds<=600
    folder=DEST/'guest-startup-watch'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');folder.mkdir(parents=True)
    reference=DEST/'guard-policy-compact-delay8-observe120/startup-95s.png'
    # The reviewed remaining-download size may change between runs.
    crops=[(90,300,630,620),(90,670,630,1000)]
    ref=Image.open(reference).convert('RGB')
    report={'started_utc':datetime.now(timezone.utc).isoformat(),'mode':vars(args),'observations':[],
            'stops_game_at_end':False,'auto_confirmed_asset_prompt':False,'phone_reimported':False,'account_credentials_used':False}
    if args.compat_memu:
        import ac_capture_lab_runtime as capture
        capture.select_memu_compat()
        global ADB,SERIAL
        ADB,SERIAL=capture.ADB,capture.SERIAL
    logstream=(folder/'live-log.private.txt').open('wb')
    specs=['*:V'] if args.control_exit_seven else ['Unity:D','ActivityManager:I','AndroidRuntime:E','libc:F','*:S']
    log=subprocess.Popen([*adb_prefix(),'-s',SERIAL,'logcat','-v','threadtime','-T','1',*specs],stdout=logstream,stderr=subprocess.STDOUT)
    traces=[]
    try:
        if args.perf_native_exit:
            event=int(shell('su -c "cat /sys/kernel/debug/tracing/events/syscalls/sys_enter_exit_group/id"'))
            raw=command('shell',f'su -c "{GUEST}/af-perf-exit-observer --self-test {event}"')
            (folder/'perf-observer-self-test.private.jsonl').write_bytes(raw)
            import struct
            samples=[bytes.fromhex(x['record_hex']) for x in (json.loads(s) for s in raw.decode().splitlines()) if 'record_hex' in x]
            assert len(samples)==1 and struct.unpack_from('<I',samples[0])[0]==9
            sample=samples[0];abi=struct.unpack_from('<Q',sample,24)[0];regs=struct.unpack_from('<9Q',sample,32)
            assert abi==2 and regs[5]==17 and regs[8]>4096
            report['perf_observer_self_test']={'exit_code_register':regs[5],'register_abi':abi,'instruction_pointer_nonzero':True,
                'ptrace_used':False,'kernel_settings_changed':False,'event_id':event}
            abort_event=int(shell('su -c "cat /sys/kernel/debug/tracing/events/syscalls/sys_enter_tgkill/id"'))
            report['perf_sigabrt_event_id']=abort_event
        cmd=[sys.executable,'-u',str(Path(__file__).with_name('ac_start_environment_trial.py'))]
        if args.drop_detected:cmd.append('--drop-detected')
        if args.native_report_only:cmd.append('--native-report-only')
        if args.native_report_all:cmd.append('--native-report-all')
        if args.cold_appguard_quit:cmd.append('--cold-appguard-quit')
        if args.watch_native_policy:cmd.append('--watch-native-policy')
        if args.watch_quit_delegates:cmd.append('--watch-quit-delegates')
        if args.disable_sdk_exit_workers:cmd.append('--disable-sdk-exit-workers')
        if args.compat_memu:cmd.append('--compat-memu')
        if args.java_only:cmd.append('--java-only')
        if args.control_exit_seven:cmd.append('--control-exit-seven')
        if args.no_pause:cmd.append('--no-pause')
        if args.disable_policy_getter:cmd.append('--disable-policy-getter')
        started=subprocess.run(cmd,capture_output=True,timeout=120)
        (folder/'launcher-output.private.bin').write_bytes(started.stdout+started.stderr)
        if started.returncode:raise RuntimeError('Launcher did not finish its verified patch trial')
        latest=json.loads((DEST/'environment-startup/latest.json').read_text(encoding='utf-8'))
        launch=json.loads(Path(latest['report']).read_text(encoding='utf-8'))
        expected=launch['running_pids'];report['launcher_report']=latest['report'];report['initial_pids']=expected
        if args.trace_native_exit:
            report['exit_trace_limitation']='Debugger attachment can change AppGuard detection; compare with the untraced trial.'
            for pid in expected:
                raw,entries=maps(pid);(folder/f'maps-{pid}.private.txt').write_text(raw,encoding='utf-8')
                plan=STAGE/f'perf-exec-{pid}.plan'
                plan.write_text(''.join(f'{e["start"]:x} {e["end"]:x}\n' for e in entries
                    if 'x' in e['permissions'] and not e['path']),encoding='ascii')
                command('push',str(plan),GUEST+'/'+plan.name)
                stream=(folder/f'exit-trace-{pid}.private.jsonl').open('wb')
                proc=subprocess.Popen([*adb_prefix(),'-s',SERIAL,'shell',f'su -c "{GUEST}/af-trace-native-exit {pid}"'],stdout=stream,stderr=subprocess.STDOUT)
                traces.append((proc,stream))
        if args.perf_native_exit:
            report['perf_observer_scope']='Exit-group and sig-6 tgkill tracepoints for the exact owned threads; user registers and up to 2048 stack bytes.'
            for pid in expected:
                raw,_=maps(pid);(folder/f'maps-{pid}.private.txt').write_text(raw,encoding='utf-8')
                stream=(folder/f'perf-exit-{pid}.private.jsonl').open('wb')
                proc=subprocess.Popen([*adb_prefix(),'-s',SERIAL,'shell',f'su -c "{GUEST}/af-perf-exit-observer {pid} {event}"'],stdout=stream,stderr=subprocess.STDOUT)
                traces.append((proc,stream))
                stream=(folder/f'perf-abort-{pid}.private.jsonl').open('wb')
                proc=subprocess.Popen([*adb_prefix(),'-s',SERIAL,'shell',f'su -c "{GUEST}/af-perf-exit-observer {pid} {abort_event} --only-sigabrt"'],stdout=stream,stderr=subprocess.STDOUT)
                traces.append((proc,stream))
        beginning=time.monotonic();next_sample=beginning
        while time.monotonic()-beginning<args.seconds:
            delay=next_sample-time.monotonic()
            if delay>0:time.sleep(delay)
            now=datetime.now(timezone.utc).isoformat();current=pids()
            row={'observed_utc':now,'seconds_after_launcher_return':round(time.monotonic()-beginning,2),'pids':current}
            if not current or min(current)!=min(expected):
                row['owned_process_exited']=True;report['observations'].append(row);break
            name=f'screen-{len(report["observations"]):03d}.png';temp=STAGE/'guest-watch.png'
            try:
                command('shell','screencap -p '+GUEST+'/guest-watch.png')
                command('pull',GUEST+'/guest-watch.png',str(temp));data=temp.read_bytes();temp.unlink();(folder/name).write_bytes(data)
            except Exception as exc:
                row['screenshot_observation_error']={'type':type(exc).__name__,'message':str(exc)}
                report['observations'].append(row)
                (folder/'result.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
                print(json.dumps({'pids':current,'screenshot_observation_error':type(exc).__name__}),flush=True)
                next_sample=time.monotonic()+10
                continue
            row['screenshot']=name
            image=Image.open(io.BytesIO(data)).convert('RGB')
            if image.size==(720,1280):
                differences=[sum(ImageStat.Stat(ImageChops.difference(image.crop(crop),ref.crop(crop))).mean)/3 for crop in crops]
                row['asset_prompt_pixel_mean_difference']=round(max(differences),4)
                if max(differences)<0.1 and not report['auto_confirmed_asset_prompt']:
                    shell('input tap 495 968');report['auto_confirmed_asset_prompt']=True
                    row['action']='Confirmed the reviewed 456.5 MB asset prompt after pixel match'
            if len(report['observations']) in (0,3,6) and not args.java_only:
                _,entries=maps(min(current));base=next(e['start'] for e in entries if e['offset']==0 and e['path'].endswith('/libcompatible.so'))
                native=command('shell',f'su -c "{GUEST}/af-native-policy-probe {min(current)} {base:x}"').decode(errors='replace')
                row['native_policy_read_only']=[json.loads(s) for s in native.splitlines() if s.strip().startswith('{')]
            report['observations'].append(row)
            (folder/'result.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
            print(json.dumps({'seconds_after_launcher_return':row['seconds_after_launcher_return'],'pids':current,'screenshot':str(folder/name),'action':row.get('action')}),flush=True)
            next_sample+=10
        report['pids_at_watch_end']=pids()
    except Exception as exc:
        report['error']={'type':type(exc).__name__,'message':str(exc)};print(json.dumps(report['error']),flush=True)
    finally:
        for proc,stream in traces:
            try:proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                # Closing the foreground shell also ends its tracer; the kernel
                # detaches tracees. No EXITKILL option is used by this helper.
                proc.terminate();proc.wait(timeout=5)
            stream.close()
        if args.perf_native_exit and report.get('initial_pids'):
            captures=[]
            for pid in report['initial_pids']:
                names=shell(f'su -c "ls {GUEST}/perf-code-{pid}-*.bin 2>/dev/null || true"').split()
                for guest in names:
                    name=guest.rsplit('/',1)[-1]
                    if not guest.startswith(GUEST+'/perf-code-'+str(pid)+'-') or not name.removeprefix('perf-code-'+str(pid)+'-').removesuffix('.bin').isdigit():
                        raise ValueError('Unexpected code capture path')
                    shell(f'su -c "chown 2000:2000 {guest} && chmod 600 {guest}"')
                    temp=STAGE/name;command('pull',guest,str(temp));data=temp.read_bytes();temp.unlink()
                    (folder/name).write_bytes(data);captures.append({'name':name,'bytes':len(data)})
            report['anonymous_executable_pages_captured']=captures
        log.terminate();log.wait(timeout=10);logstream.close()
        (folder/'result.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print(json.dumps({'report':str(folder/'result.json'),'game_left_running':bool(report.get('pids_at_watch_end'))}),flush=True)


if __name__=='__main__':main()
