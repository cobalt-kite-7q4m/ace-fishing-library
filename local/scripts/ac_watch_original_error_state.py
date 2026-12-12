"""Observe the original ARM64 client's error state in the owned MEmu lab.

The default trial does not change game memory. Optional compact routing reuses
the separately reviewed temporary event-32 trial and records it explicitly.
No screen input, account credentials, or phone imports. Optional bounded guest
traffic capture and transient kernel uprobes are explicitly recorded.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

import ac_capture_lab_runtime as capture
from ac_start_environment_trial import EXPECTED_APK, GUEST, STAGE


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--seconds', type=int, default=110)
    parser.add_argument('--compact-event32', action='store_true')
    parser.add_argument('--capture-network', action='store_true')
    parser.add_argument('--observe-mutex-destroy', action='store_true')
    parser.add_argument('--observe-arm-context', action='store_true')
    parser.add_argument('--suppress-delayed-exit-worker', action='store_true')
    parser.add_argument('--keep-game-open', action='store_true')
    parser.add_argument('--enable-hive-web-debug', action='store_true')
    args = parser.parse_args()
    if not 30 <= args.seconds <= 900:
        parser.error('Observation must be between 30 and 900 seconds')
    capture.select_memu_compat()
    if capture.pids():
        raise RuntimeError('A fresh owned game process is required')
    details = capture.shell('dumpsys package ' + capture.PACKAGE)
    if 'primaryCpuAbi=arm64-v8a' not in details or 'versionName=10.3.1' not in details:
        raise RuntimeError('Expected the source-matched original ARM64 game')
    apk = capture.shell('pm path ' + capture.PACKAGE).removeprefix('package:')
    if not apk.startswith('/data/app/') or not apk.endswith('/base.apk') or any(
            c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._/-+=' for c in apk):
        raise ValueError('Unexpected original APK path')
    digest = capture.shell(f'su -c "sha256sum {apk}"').split()[0]
    if digest != EXPECTED_APK:
        raise ValueError('Installed APK differs from the verified original')
    folder = capture.DEST / 'client-error-state' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    folder.mkdir(parents=True)
    report = {
        'started_utc': datetime.now(timezone.utc).isoformat(), 'instance': 'AceFishing-Compat',
        'abi': 'arm64-v8a', 'apk_sha256': digest, 'apk_modified': False,
        'observer_writes_game_memory': False, 'game_memory_modified': args.compact_event32,
        'mode': 'compact_event32_comparison' if args.compact_event32 else 'unmodified_baseline',
        'ptrace_used': False, 'ui_input_used': False, 'phone_imported': False,
        'personal_account_used': False, 'observations': [], 'guest_login_verified': False,
        'stable_gameplay_verified': False, 'resource_modification_verified': False,
    }
    helper = STAGE / 'af-observe-client-error-state'
    report['observer_sha256'] = hashlib.sha256(helper.read_bytes()).hexdigest()
    if args.enable_hive_web_debug:
        binary = STAGE / 'af-enable-hive-web-debug'
        capture.command('push', str(binary), GUEST + '/' + binary.name)
        capture.shell(f'su -c "chmod 755 {GUEST}/{binary.name}"')
        report['hive_web_debug_trial'] = {'helper_sha256': hashlib.sha256(binary.read_bytes()).hexdigest(),
            'process_local_only': True, 'written_bytes_expected': 14, 'execution_requires_debug_socket': True}
    if args.suppress_delayed_exit_worker:
        binary = STAGE / 'af-suppress-native-exit-worker'
        capture.command('push', str(binary), GUEST + '/' + binary.name)
        capture.shell(f'su -c "chmod 755 {GUEST}/{binary.name}"')
        report['native_exit_worker_trial'] = {'helper_sha256': hashlib.sha256(binary.read_bytes()).hexdigest(),
            'process_local_only': True, 'expected_original_prefix_bytes': 128, 'expected_terminal_block_bytes': 48,
            'writes_game_memory': True, 'execution_requires_marker': 23153}
    for name in ('af-observe-client-error-state', 'af-perf-exit-observer'):
        capture.command('push', str(STAGE / name), GUEST + '/' + name)
        capture.shell(f'su -c "chmod 755 {GUEST}/{name}"')
    if args.observe_mutex_destroy or args.observe_arm_context:
        binary = STAGE / 'af-observe-mutex-destroy'
        control = json.loads((capture.DEST / 'mutex-lifecycle/uprobe-control.json').read_text())
        if control.get('verified') is not True or control['helper_sha256'] != hashlib.sha256(binary.read_bytes()).hexdigest():
            raise ValueError('The exact mutex observer must pass its own control first')
        digest = capture.shell('su -c "sha256sum /system/lib64/libc.so"').split()[0]
        if digest != 'd7fce54b652cb6e0e6ea8647827b9922b8a5162416092f47418a57cef5cd9be7':
            raise ValueError('Host libc differs from the verified function-offset source')
        capture.command('push', str(binary), GUEST + '/' + binary.name)
        capture.shell(f'su -c "chmod 755 {GUEST}/{binary.name}"')
        report['mutex_destroy_observer'] = {'helper_sha256': control['helper_sha256'],
            'kernel_pmu': control['kernel_uprobe_pmu'], 'function_file_offset': '0x96cb0',
            'maximum_seconds': 180, 'maximum_records': 8192, 'control_verified': True,
            'mechanism': 'Temporary kernel uprobes on host libc; no injected agent or ptrace.',
            'observation_can_change_timing_or_protection_response': True}
        if args.observe_arm_context:
            arm = json.loads((capture.DEST / 'mutex-lifecycle/arm-context-control.json').read_text())
            if not arm.get('verified') or arm['helper_sha256'] != control['helper_sha256'] or arm['libc_sha256'] != digest:
                raise ValueError('Exact context trace must pass its register-fetch control')
            if arm.get('created_by_this_task') is not True or not arm['group'].startswith('aflab_'):
                raise ValueError('Expected an owned trace event')
            active = int(capture.shell(f'su -c "cat /sys/kernel/debug/tracing/events/{arm["event"]}/id"'))
            if active != arm['event_id']:
                raise ValueError('Owned event identity changed')
            report['arm_context_observer'] = arm
    event = int(capture.shell('su -c "cat /sys/kernel/debug/tracing/events/syscalls/sys_enter_exit_group/id"'))
    abort_event = int(capture.shell('su -c "cat /sys/kernel/debug/tracing/events/syscalls/sys_enter_tgkill/id"'))
    streams, observers, launcher, network_pid = [], [], None, None
    network_guest = GUEST + '/startup-' + folder.name + '.private.pcap'
    log_file = (folder / 'logcat.private.txt').open('wb'); streams.append(log_file)
    log = subprocess.Popen([*capture.adb_prefix(), '-s', capture.SERIAL, 'logcat', '-v', 'threadtime', '-T', '1', '*:I', 'Unity:D'],
                           stdout=log_file, stderr=subprocess.STDOUT)
    started = False
    try:
        if args.capture_network:
            # Dedicated lab only; no ADB traffic or host/browser interception.
            # Quote the complete su command so its parent shell cannot expand $!.
            cmd = (f"su -c 'trap \"\" HUP; umask 077; /system/xbin/tcpdump -i any -s 2048 -U -c 3000 "
                   f'-w {network_guest} "port 53 or tcp port 80 or tcp port 443" '
                   f'>{network_guest}.log 2>&1 </dev/null & echo $!\'')
            response = capture.shell(cmd)
            if not response.isdigit():
                raise ValueError('Capture process did not return a numeric identity')
            network_pid = int(response)
            report['network_capture'] = {'dedicated_guest_only': True, 'pid': network_pid,
                'filter': 'port 53 or tcp port 80 or tcp port 443', 'maximum_packets': 3000,
                'maximum_snapshot_bytes_per_packet': 2048, 'host_proxy_or_certificate_changed': False,
                'scope': 'Startup connection diagnosis; no claim of decrypted game messages or resource operation capture.'}
        begin = time.monotonic()
        if args.compact_event32:
            stream = (folder / 'launcher.private.txt').open('wb'); streams.append(stream)
            launcher = subprocess.Popen([sys.executable, '-u', str(Path(__file__).with_name('ac_start_environment_trial.py')),
                                         '--compat-memu'], stdout=stream, stderr=subprocess.STDOUT)
        else:
            capture.shell('am start -n ' + capture.PACKAGE + '/.MainActivity')
        started = True
        process_deadline = time.monotonic() + (100 if launcher is not None else 20)
        while time.monotonic() < process_deadline:
            owned = capture.pids()
            if owned:
                break
            if launcher is not None and launcher.poll() is not None:
                raise RuntimeError('Launcher ended before the fresh process was observed')
            time.sleep(0.5)
        else:
            raise RuntimeError('Fresh game process did not appear')
        pid = min(owned); report['initial_pid'] = pid
        report['observer_start_seconds_after_launch_request'] = round(time.monotonic() - begin, 3)
        specs = [
            ('client-state.private.jsonl', f'{GUEST}/af-observe-client-error-state {pid}'),
            (f'perf-exit-{pid}.private.jsonl', f'{GUEST}/af-perf-exit-observer {pid} {event}'),
            (f'perf-abort-{pid}.private.jsonl', f'{GUEST}/af-perf-exit-observer {pid} {abort_event} --only-sigabrt'),
        ]
        if args.suppress_delayed_exit_worker:
            specs.insert(0, ('native-exit-worker.private.jsonl', f'{GUEST}/af-suppress-native-exit-worker {pid}'))
        if args.enable_hive_web_debug:
            specs.insert(0, ('hive-web-debug.private.jsonl', f'{GUEST}/af-enable-hive-web-debug {pid}'))
        if args.observe_arm_context:
            raw, entries = capture.maps(pid)
            (folder / f'maps-{pid}-before-context.private.txt').write_text(raw, encoding='utf-8')
            base = next(x['start'] for x in entries if x['path'] == '/system/lib64/libhoudini.so' and x['offset'] == 0)
            caller = base + 0x3256c7
            report['arm_context_observer']['filtered_caller'] = hex(caller)
            event_id = report['arm_context_observer']['event_id']
            specs.append((f'mutex-destroy-{pid}.private.jsonl',
                f'{GUEST}/af-observe-mutex-destroy {pid} 2 {event_id:x} --arm-context {caller:x}'))
            if 'exit_event_id' in report['arm_context_observer']:
                exit_id = report['arm_context_observer']['exit_event_id']
                specs.append((f'exit-entry-{pid}.private.jsonl',
                    f'{GUEST}/af-observe-mutex-destroy {pid} 2 {exit_id:x} --arm-context'))
            if 'arm_exit_source_event_id' in report['arm_context_observer']:
                source_id = report['arm_context_observer']['arm_exit_source_event_id']
                specs.append((f'arm-exit-source-{pid}.private.jsonl',
                    f'{GUEST}/af-observe-mutex-destroy {pid} 2 {source_id:x} --arm-context'))
        elif args.observe_mutex_destroy:
            pmu = report['mutex_destroy_observer']['kernel_pmu']
            specs.append((f'mutex-destroy-{pid}.private.jsonl', f'{GUEST}/af-observe-mutex-destroy {pid} {pmu} 96cb0'))
        for name, cmd in specs:
            stream = (folder / name).open('wb'); streams.append(stream)
            observers.append(subprocess.Popen([*capture.adb_prefix(), '-s', capture.SERIAL, 'shell', f'su -c "{cmd}"'],
                                               stdout=stream, stderr=subprocess.STDOUT))
        print(json.dumps({'report': str(folder / 'result.json'), 'pid': pid, 'mode': report['mode']}), flush=True)
        map_saved = False
        later_map_saved = False
        while time.monotonic() - begin < args.seconds:
            if launcher is not None:
                code = launcher.poll()
                report['startup_helper_completed_successfully'] = code == 0
                if code is not None and code != 0:
                    raise RuntimeError('Startup helper failed; process liveness is not a valid client trial')
            current = capture.pids()
            row = {'seconds_after_launch_request': round(time.monotonic() - begin, 3), 'pids': current}
            report['observations'].append(row)
            if pid not in current:
                report['natural_process_exit_observed'] = True
                break
            if not map_saved and time.monotonic() - begin >= 12:
                try:
                    raw, _ = capture.maps(pid)
                    (folder / f'maps-{pid}.private.txt').write_text(raw, encoding='utf-8')
                    (folder / f'maps-{pid}-early.private.txt').write_text(raw, encoding='utf-8')
                    map_saved = True
                except Exception as exc:
                    row['map_observation_error'] = type(exc).__name__
            if (args.observe_mutex_destroy or args.observe_arm_context) and not later_map_saved and time.monotonic() - begin >= 70:
                try:
                    raw, _ = capture.maps(pid)
                    (folder / f'maps-{pid}.private.txt').write_text(raw, encoding='utf-8')
                    later_map_saved = True
                except Exception as exc:
                    row['later_map_observation_error'] = type(exc).__name__
            if len(report['observations']) % 10 == 1:
                print(json.dumps({'seconds': row['seconds_after_launch_request'], 'game_alive': True}), flush=True)
            (folder / 'result.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
            time.sleep(2)
        if capture.pids():
            try:
                guest = GUEST + '/error-state-screen.png'
                capture.command('shell', 'screencap -p ' + guest)
                temp = STAGE / 'error-state-screen.png'
                capture.command('pull', guest, str(temp))
                (folder / 'screen.png').write_bytes(temp.read_bytes()); temp.unlink()
            except Exception as exc:
                report['screenshot_error'] = type(exc).__name__
        report['game_alive_before_cleanup'] = pid in capture.pids()
    except Exception as exc:
        report['error'] = {'type': type(exc).__name__, 'message': str(exc)}
    finally:
        if network_pid is not None:
            try:
                identity = capture.shell(f'su -c "cat /proc/{network_pid}/cmdline"')
                if '/system/xbin/tcpdump' in identity and network_guest in identity:
                    capture.shell(f'su -c "kill -INT {network_pid}"')
                    time.sleep(1)
                capture.shell(f'su -c "chown 2000:2000 {network_guest} {network_guest}.log && chmod 600 {network_guest} {network_guest}.log"')
                for suffix in ('', '.log'):
                    temp = STAGE / ('startup-capture.private.pcap' + suffix)
                    capture.command('pull', network_guest + suffix, str(temp))
                    if temp.stat().st_size > 8 * 1024 * 1024:
                        raise ValueError('Capture exceeded the bounded size')
                    (folder / temp.name).write_bytes(temp.read_bytes()); temp.unlink()
                report['network_capture']['copied_to_private_artifact'] = True
            except Exception as exc:
                report['network_capture_error'] = {'type': type(exc).__name__, 'message': str(exc)}
        if launcher is not None:
            try:
                launcher.wait(timeout=5)
            except subprocess.TimeoutExpired:
                launcher.terminate(); launcher.wait(timeout=5)
            report['launcher_return_code'] = launcher.returncode
        if started and not (args.keep_game_open and report.get('game_alive_before_cleanup') and not report.get('error')):
            capture.shell('am force-stop ' + capture.PACKAGE)
            report['own_game_stopped_after_observation'] = True
        elif started and args.keep_game_open:
            report['own_game_left_running_for_login_inspection'] = True
        for proc in observers:
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.terminate(); proc.wait(timeout=3)
        log.terminate(); log.wait(timeout=5)
        for stream in streams:
            stream.close()
        rows = []
        path = folder / 'client-state.private.jsonl'
        if path.exists():
            for line in path.read_text(errors='replace').splitlines():
                if line.startswith('{'):
                    rows.append(json.loads(line))
        states = [x for x in rows if 'state' in x]
        report['observer_matched_original_arm64_layout'] = any(x.get('matched_original_arm64_layout') is True for x in rows)
        report['state_sample_count'] = len(states)
        report['state_transitions'] = []
        previous = None
        for row in states:
            state = dict(row['state'])
            if 'last_error_utf16le_hex' in state:
                state['last_error_text'] = bytes.fromhex(state.pop('last_error_utf16le_hex')).decode('utf-16-le')
            if state != previous:
                report['state_transitions'].append({'monotonic_ns': row['monotonic_ns'], 'state': state})
                previous = state
        (folder / 'result.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        (capture.DEST / 'client-error-state' / 'latest.json').write_text(json.dumps({'report': str(folder / 'result.json')}) + '\n', encoding='utf-8')
        print(json.dumps({'report': str(folder / 'result.json'), 'layout_matched': report['observer_matched_original_arm64_layout'],
                          'state_samples': report['state_sample_count'], 'natural_exit': report.get('natural_process_exit_observed', False),
                          'error': report.get('error')}), flush=True)
    return 1 if report.get('error') else 0


if __name__ == '__main__':
    raise SystemExit(main())
