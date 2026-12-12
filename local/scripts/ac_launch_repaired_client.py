"""Repeat the verified original-client startup trial, leaving the game open.

No WebView debugging, traffic capture, logcat collection, screenshots, account
credentials, imported-save changes or resource grants in this entry point.
"""
from datetime import datetime, timezone
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import ac_capture_lab_runtime as capture
from ac_start_environment_trial import STAGE, GUEST
from ac_switch_compat_renderer import console

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--profile',choices=['compat','local'],default='compat')
    parser.add_argument('--report-folder',type=Path)
    parser.add_argument('--initial-image-map32-trial',action='store_true')
    parser.add_argument('--guest-guard-coordinator',action='store_true')
    parser.add_argument('--guest-guard-live',action='store_true')
    parser.add_argument('--local-bootstrap-url')
    parser.add_argument('--local-bootstrap-seconds',type=int,default=0)
    args=parser.parse_args()
    if args.local_bootstrap_url:
        from ac_local_startup_handoff import local_port
        local_port(args.local_bootstrap_url)
        if args.profile!='compat':raise ValueError('Early local bootstrap requires compatibility instance 1')
    if args.guest_guard_live and not args.guest_guard_coordinator:
        raise ValueError('Live guard trial requires the explicit guest coordinator')
    if args.guest_guard_coordinator and (args.profile!='compat' or (args.initial_image_map32_trial and not args.guest_guard_live)):
        raise ValueError('Guest coordinator requires a separate compatibility-instance startup')
    if args.initial_image_map32_trial and args.profile!='compat':
        raise ValueError('Mapping experiment is restricted to compatibility instance 1')
    os.environ['ACEFISHING_LAB_PROFILE']=args.profile
    index,name=(2,'AceFishing-Local') if args.profile=='local' else (1,'AceFishing-Compat')
    metadata = json.loads((ROOT / '.cache/emulator-analysis' / ('memu-local-instance.json' if args.profile=='local' else 'memu-instance.json')).read_text(encoding='utf-8'))
    config = Path(r'D:\Program Files\Microvirt\MEmu\MemuHyperv VMs')/f'MEmu_{index}'/f'MEmu_{index}.memu'
    machine = next(x for x in ET.parse(config).iter() if x.tag.rsplit('}', 1)[-1] == 'Machine')
    if metadata.get('created_by_this_task') is not True or metadata.get('index') != index or metadata.get('name') != name \
            or machine.attrib.get('uuid') != metadata.get('host_machine_uuid'):
        raise RuntimeError('专用测试实例身份不符，已停止。')
    print('正在连接专用测试模拟器……', flush=True)
    boot_requested = False
    try:
        capture.select_memu_compat()
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        if 'mismatch' in str(exc).lower():
            raise
        boot_requested = True
        try:
            console('start', '-i', str(index), '-t')
        except RuntimeError:
            pass  # Android may already be booting; verify the exact guest below.
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            try:
                capture.select_memu_compat(); break
            except (RuntimeError, subprocess.TimeoutExpired) as failure:
                if 'mismatch' in str(failure).lower(): raise
                time.sleep(2)
        else:
            raise RuntimeError('测试模拟器尚未完成启动。')
    if boot_requested:
        # A newly booted VM can restore package services before the foreground
        # launch. Stop only the owned test package to require a fresh trial.
        capture.shell('am force-stop ' + capture.PACKAGE)
    if args.profile=='local':
        from ac_isolate_local_client import enforce
        enforce()
    if capture.pids():
        print('专用实例中的游戏已经运行；如需重新应用启动试改，请先退出该游戏。', flush=True)
        return
    binary = STAGE / 'af-suppress-native-exit-worker'
    plan = json.loads((capture.OUT / 'exit-route-audit-20261029/native-exit-worker-plan.json').read_text())
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    if plan.get('helper_sha256') != digest:
        raise RuntimeError('启动工具与已核验版本不符。')
    capture.command('push', str(binary), GUEST + '/' + binary.name)
    capture.shell(f'su -c "chmod 755 {GUEST}/{binary.name}"')
    folder = (args.report_folder.resolve() if args.report_folder else
              capture.DEST / 'repaired-startup' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    if not folder.resolve().is_relative_to((ROOT/'artifacts').resolve()):
        raise ValueError('Unexpected native startup report folder')
    folder.mkdir(parents=True)
    log = (folder / 'launcher.private.txt').open('wb')
    child_args=[sys.executable, '-u', str(Path(__file__).with_name('ac_start_environment_trial.py')),
                '--compat-memu', '--no-screenshot']
    if args.initial_image_map32_trial:child_args.append('--initial-image-map32-trial')
    if args.guest_guard_coordinator:child_args.append('--guest-guard-coordinator')
    if args.guest_guard_live:child_args.append('--guest-guard-live')
    if args.local_bootstrap_url:
        child_args.extend(['--local-bootstrap-url',args.local_bootstrap_url,
                           '--local-bootstrap-seconds',str(args.local_bootstrap_seconds),
                           '--local-bootstrap-receipt',str(folder/'early-local-helpers.json')])
    child = subprocess.Popen(child_args, stdout=log, stderr=subprocess.STDOUT,
                             cwd=ROOT, creationflags=subprocess.CREATE_NO_WINDOW)
    (folder/'pending.json').write_text(json.dumps({'emulator_index':index,'verifier_pid':child.pid,
        'status':'waiting_for_original_game_process'},indent=2)+'\n')
    print('正在打开原版游戏并应用本次启动试改……', flush=True)
    deadline = time.monotonic() + 100
    while time.monotonic() < deadline:
        owned = capture.pids()
        if owned: break
        if child.poll() is not None: raise RuntimeError('游戏启动未完成，诊断记录已保存。')
        time.sleep(0.5)
    else:
        raise RuntimeError('尚未观察到游戏启动；核验子进程已保留，请检查本轮记录。')
    game_pid=min(owned)
    marker_log = (folder / 'native-worker.private.jsonl').open('wb')
    observer = subprocess.Popen([*capture.adb_prefix(), '-s', capture.SERIAL, 'shell',
                                  f'su -c "{GUEST}/{binary.name} {min(owned)}"'],
                                 stdout=marker_log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
    child.wait(timeout=120); log.close(); marker_log.close()
    verified = False; native_rows = []
    deadline = time.monotonic() + 65
    while time.monotonic() < deadline:
        native_rows = [json.loads(line) for line in (folder / 'native-worker.private.jsonl').read_text(errors='replace').splitlines()
                       if line.startswith('{') and line.endswith('}')]
        verified = any(row.get('readback_verified') is True and row.get('written_bytes') == 48 for row in native_rows)
        if verified or observer.poll() is not None: break
        time.sleep(0.25)
    report = {'emulator_index':index,'emulator_name':name,'game_pid':game_pid,
              'original_apk_modified': False, 'game_left_open': game_pid in capture.pids(),
              'startup_helper_return_code': child.returncode, 'bounded_worker_observer_host_pid': observer.pid,
              'worker_observer_maximum_seconds': 240, 'web_debug_enabled': False, 'traffic_captured': False,
              'credentials_entered': False, 'guest_login_verified': False, 'fishing_verified': False,
              'native_write_verified': verified, 'native_execution_marker_already_seen': any(row.get('execution_verified') for row in native_rows)}
    report.update({'runtime_compatibility_patches_requested': True,
                   'runtime_compatibility_patches_applied': child.returncode == 0 and verified,
                   'runtime_patch_purposes': ['Java startup exit policy', 'native error exit worker'],
                   'official_detection_absence_verified': False, 'official_account_ban_immunity_verified': False})
    report['initial_image_map32_trial_requested']=args.initial_image_map32_trial
    report['guest_guard_coordinator_requested']=args.guest_guard_coordinator
    report['guest_guard_live_requested']=args.guest_guard_live
    (folder / 'result.json').write_text(json.dumps(report, indent=2) + '\n')
    if child.returncode or not report['game_left_open'] or not verified:
        raise RuntimeError('本次启动未保持运行，诊断记录已保存。')
    print('测试游戏已打开。此入口仅修复已定位的启动退出，登录和可玩性仍待验证。', flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(str(error), flush=True)
        raise SystemExit(1)
