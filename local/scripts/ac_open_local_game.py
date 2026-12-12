"""Local game entry and process supervisor for the task-owned emulator.

An icon launch creates a new process without the temporary startup repairs.
While this entry is active, such launches are replaced with the same verified
local bootstrap. Only the UUID/guest-marker-pinned local VM is controlled.
"""
import argparse
import ctypes
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET

import ac_capture_lab_runtime as capture
from ac_switch_compat_renderer import console

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / '.cache/local-launcher'
REQUEST = STATE / 'open.request'
STOP = STATE / 'stop.request'
STATUS = STATE / 'status.json'
PROFILE, INSTANCE_INDEX, INSTANCE_NAME = 'local', 2, 'AceFishing-Local'
RUN_AREA = 'local-environment'
PROFILE_PATH = None
RULES_PATH = None


def configure_launcher(profile='local', profile_path=None, rules_path=None):
    global PROFILE, INSTANCE_INDEX, INSTANCE_NAME, RUN_AREA
    global STATE, REQUEST, STOP, STATUS, PROFILE_PATH, RULES_PATH
    if profile not in {'local', 'compat'}:
        raise ValueError('Unknown owned launcher profile')
    progress = Path(profile_path).resolve() if profile_path is not None else None
    if progress is not None and (not progress.is_relative_to((ROOT/'artifacts/local-game').resolve())
                                 or progress.suffix != '.json'):
        raise ValueError('Unexpected independent launcher save path')
    rules = Path(rules_path).resolve() if rules_path is not None else None
    if rules is not None:
        sys.path.insert(0, str(ROOT/'src'))
        from ace_local.rules import Ruleset
        Ruleset.load(rules)
    PROFILE = profile
    INSTANCE_INDEX, INSTANCE_NAME = (2, 'AceFishing-Local') if profile == 'local' else (1, 'AceFishing-Compat')
    RUN_AREA = 'local-environment' if profile == 'local' else 'local-environment-compat'
    STATE = ROOT / ('.cache/local-launcher' if profile == 'local' else '.cache/local-launcher-compat')
    REQUEST, STOP, STATUS = (STATE/name for name in ('open.request', 'stop.request', 'status.json'))
    PROFILE_PATH, RULES_PATH = progress, rules


def launch_options():
    options = ['--profile', PROFILE]
    if PROFILE_PATH is not None:
        options += ['--profile-path', str(PROFILE_PATH)]
    if RULES_PATH is not None:
        options += ['--rules-path', str(RULES_PATH)]
    return options


def run_pointer():
    return capture.DEST / RUN_AREA / 'latest-run.json'


def status(message, **extra):
    value = {'utc': datetime.now(timezone.utc).isoformat(), 'message': message,
             'supervisor_pid': os.getpid(), 'instance': INSTANCE_NAME,
             'launcher_profile': PROFILE, 'profile_path': str(PROFILE_PATH) if PROFILE_PATH else None,
             'rules_path': str(RULES_PATH) if RULES_PATH else None, **extra}
    temporary = STATUS.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf8')
    os.replace(temporary, STATUS)


def ensure_booted():
    metadata = json.loads((ROOT / '.cache/emulator-analysis' / ('memu-local-instance.json' if PROFILE == 'local' else 'memu-instance.json')).read_text(encoding='utf8'))
    config = Path(r'D:\Program Files\Microvirt\MEmu\MemuHyperv VMs') / f'MEmu_{INSTANCE_INDEX}' / f'MEmu_{INSTANCE_INDEX}.memu'
    machine = next(x for x in ET.parse(config).iter() if x.tag.rsplit('}', 1)[-1] == 'Machine')
    if (metadata.get('created_by_this_task') is not True or metadata.get('index') != INSTANCE_INDEX
            or metadata.get('name') != INSTANCE_NAME
            or machine.attrib.get('uuid') != metadata.get('host_machine_uuid')):
        raise RuntimeError('本地模拟器身份核验失败')
    try:
        capture.select_memu_compat(PROFILE)
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        if 'mismatch' in str(exc).lower():
            raise
        # An already-booted guest can have Wi-Fi disabled while its separate
        # MEmu control channel still works. Do not mistake this for a stopped VM.
        boot_probe = STATE / 'boot-without-adb.private.txt'
        try:
            with boot_probe.open('wb') as output:
                probe = subprocess.run([r'D:\Program Files\Microvirt\MEmu\memuc.exe',
                    '-i', str(INSTANCE_INDEX), 'execcmd', 'getprop sys.boot_completed'],
                    stdout=output, stderr=subprocess.STDOUT, timeout=15,
                    creationflags=subprocess.CREATE_NO_WINDOW)
            already_booted = probe.returncode == 0 and boot_probe.read_text(
                encoding='utf8', errors='replace').strip() == '1'
        except (OSError, subprocess.TimeoutExpired):
            already_booted = False
        if already_booted:
            status('安卓已启动，正在核验隔离并恢复本地控制连接')
            run('ac_restore_local_control.py', '--profile', PROFILE)
            capture.select_memu_compat(PROFILE)
            return
        status('正在启动本地模拟器')
        console('start', '-i', str(INSTANCE_INDEX), '-t')
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            try:
                capture.select_memu_compat(PROFILE)
                break
            except (RuntimeError, subprocess.TimeoutExpired) as failure:
                if 'mismatch' in str(failure).lower():
                    raise
                time.sleep(2)
        else:
            raise RuntimeError('本地模拟器尚未启动完成')


def run(name, *options):
    with (STATE / 'launcher.private.log').open('ab') as output:
        result = subprocess.run([str(ROOT / '.venv/Scripts/python.exe'), '-u', str(ROOT / 'scripts' / name), *options],
                                cwd=ROOT, stdout=output, stderr=subprocess.STDOUT,
                                creationflags=subprocess.CREATE_NO_WINDOW, timeout=360)
    if result.returncode:
        raise RuntimeError('本地启动步骤未通过，诊断记录已保存')


def stop_game():
    pointer = run_pointer()
    if pointer.exists():
        run('ac_stop_local_client_trial.py', '--profile', PROFILE)
    elif capture.pids():
        capture.shell('am force-stop ' + capture.PACKAGE)


def start_game():
    status('正在准备本地存档和启动修复')
    stop_game()
    # Activate the owned emulator before Unity starts allocating its window.
    # Changing foreground windows during EGL initialization can leave a grey
    # client even though the process and temporary startup patches are present.
    console('activate', '-i', str(INSTANCE_INDEX))
    run('ac_start_local_client_trial.py', *launch_options())
    pointer = run_pointer()
    folder = Path(json.loads(pointer.read_text(encoding='utf8'))['folder'])
    report = json.loads((folder / 'trial.json').read_text(encoding='utf8'))
    status('原版客户端正在加载，请稍候', game_pid=report['game_pid'], run_folder=str(folder))
    return report['game_pid'], folder


def ensure_local_tunnel(folder, pid):
    """Restore only the owned current loopback route after ADB reconnects."""
    area=(capture.DEST/RUN_AREA).resolve()
    folder=Path(folder).resolve()
    if not folder.is_relative_to(area):raise ValueError('Unexpected local tunnel owner')
    trial=json.loads((folder/'trial.json').read_text(encoding='utf8'))
    if (trial.get('created_by_this_task') is not True or trial.get('instance_index')!=INSTANCE_INDEX
            or trial.get('upstream') is not None or trial.get('game_pid')!=pid
            or pid not in capture.pids()):
        raise ValueError('Current local tunnel ownership was not verified')
    port=trial['relay_port']
    if type(port) is not int or not 1024<=port<=65535:raise ValueError('Unexpected local port')
    expected=[f'tcp:{port}',f'tcp:{port}']
    def mappings():
        return [line.split()[-2:] for line in capture.command('reverse','--list').decode().splitlines()]
    rows=mappings()
    if expected in rows:return ensure_local_service(folder, trial)
    # Revalidate the full guest marker on a detected disconnect before writing.
    capture.select_memu_compat(PROFILE)
    rows=mappings()
    if expected in rows:return ensure_local_service(folder, trial)
    if any(row and row[0]==expected[0] for row in rows):
        raise RuntimeError('Local port has a conflicting mapping; preserved it')
    ensure_local_service(folder, trial)
    capture.command('reverse',*expected)
    if expected not in mappings():raise RuntimeError('Local route readback did not match')
    with (folder/'tunnel-recovery.jsonl').open('a',encoding='utf8') as out:
        out.write(json.dumps({'utc':datetime.now(timezone.utc).isoformat(),
            'game_pid':pid,'port':port,'guest_identity_revalidated':True,
            'upstream':None,'restored':True,'game_restarted':False})+'\n')
    return True


def process_running(pid):
    if type(pid) is not int or not 0 < pid < 2**32:
        raise ValueError('Invalid local service process ID')
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        error = ctypes.get_last_error()
        if error == 87:
            return False
        raise ctypes.WinError(error)
    try:
        code = ctypes.c_uint32()
        if not kernel.GetExitCodeProcess(handle, ctypes.byref(code)):
            raise ctypes.WinError(ctypes.get_last_error())
        return code.value == 259
    finally:
        kernel.CloseHandle(handle)


def ensure_local_service(folder, trial):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    url = f'http://127.0.0.1:{trial["relay_port"]}/health'

    def ready():
        with opener.open(url, timeout=3) as response:
            health = json.load(response)
        if health.get('ready') is not True or health.get('upstream') is not None:
            raise RuntimeError('Current independent local service is not ready')

    try:
        ready()
        return False
    except OSError:
        if process_running(trial.get('server_pid')):
            raise RuntimeError('Local service process is still running; waiting for its response')

    from ac_start_local_client_trial import local_service_command
    fallback = folder / 'local-profile.json'
    if not fallback.exists():
        fallback = ROOT / 'artifacts/local-game/local-profile.json'
    profile = Path(trial.get('service_profile_path', fallback)).resolve()
    if not profile.is_relative_to((ROOT / 'artifacts').resolve()):
        raise ValueError('Unexpected local recovery profile')
    command = local_service_command(folder, trial.get('lease_seconds', 0))
    command[command.index('--profile-path') + 1] = str(profile)
    if trial.get('service_rules_path') is not None:
        command.extend(['--rules-path', str(trial['service_rules_path'])])
    command.extend(['--port', str(trial['relay_port'])])
    with (folder / 'service.private.txt').open('ab') as output:
        service = subprocess.Popen(command, cwd=ROOT, stdout=output, stderr=subprocess.STDOUT,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
    previous_pid = trial['server_pid']
    trial.update(server_pid=service.pid, service_profile_path=str(profile),
                 service_recovery_utc=datetime.now(timezone.utc).isoformat())
    temporary = folder / 'trial.tmp'
    temporary.write_text(json.dumps(trial, indent=2)+'\n', encoding='utf8')
    os.replace(temporary, folder / 'trial.json')
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if service.poll() is not None:
            raise RuntimeError('Recovered local service exited; diagnostics were saved')
        try:
            ready()
            with (folder / 'service-recovery.jsonl').open('a', encoding='utf8') as output:
                output.write(json.dumps({'utc': trial['service_recovery_utc'],
                    'previous_server_pid': previous_pid, 'server_pid': service.pid,
                    'port': trial['relay_port'], 'profile_path': str(profile),
                    'game_restarted': False, 'upstream': None})+'\n')
            return True
        except OSError:
            time.sleep(.25)
    raise RuntimeError('Recovered local service is still starting; its process was retained')


def supervise(resume=False):
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    kernel.CreateMutexW.restype = ctypes.c_void_p
    mutex = kernel.CreateMutexW(None, 0, 'Local\\AceFishingLocalLauncher1031' + ('-Compat' if PROFILE == 'compat' else ''))
    if not mutex:
        raise ctypes.WinError(ctypes.get_last_error())
    if ctypes.get_last_error() == 183:
        return
    managed_pid = None
    folder = None
    empty = 0
    attempts = []
    opened = 0
    failed_open_stamp = None
    tunnel_checked_at = 0
    try:
        previous = json.loads(STATUS.read_text(encoding='utf8')) if resume else None
        ensure_booted()
        if resume:
            # Updating the host watcher must not relaunch the running game.
            pointer = run_pointer()
            folder = Path(json.loads(pointer.read_text(encoding='utf8'))['folder'])
            managed_pid = previous.get('game_pid')
            if (previous.get('instance') != INSTANCE_NAME
                    or previous.get('run_folder') != str(folder)
                    or managed_pid not in capture.pids()):
                raise RuntimeError('无法接回原游戏进程，已保留现场')
            opened = REQUEST.stat().st_mtime_ns if REQUEST.exists() else 0
            status('后台监护已静默接回当前游戏', game_pid=managed_pid, run_folder=str(folder))
        while not STOP.exists():
            request_stamp = REQUEST.stat().st_mtime_ns if REQUEST.exists() else 0
            try:
                pids = capture.pids()
                requested = request_stamp != opened
                if requested:
                    opened = request_stamp
                    attempts = []
                    failed_open_stamp = None
                if requested and managed_pid in pids:
                    console('activate', '-i', str(INSTANCE_INDEX))
                elif requested or (pids and managed_pid not in pids and request_stamp != failed_open_stamp):
                    now = time.monotonic()
                    attempts = [stamp for stamp in attempts if now - stamp < 600]
                    if len(attempts) >= 3:
                        status('启动修复连续失败，请保留窗口供排查', error=True)
                    else:
                        attempts.append(now)
                        managed_pid, folder = start_game()
                        empty = 0
                elif managed_pid is not None and not pids:
                    empty += 1
                    if empty >= 3:
                        stop_game()
                        managed_pid, folder = None, None
                        status('游戏已关闭；重新打开时会自动应用本地启动修复')
                elif managed_pid is not None:
                    empty = 0
                    if time.monotonic()-tunnel_checked_at>=15:
                        tunnel_checked_at=time.monotonic()
                        ensure_local_tunnel(folder,managed_pid)
                    # This reports data readiness, not an invented full-game claim.
                    events = folder / 'events.jsonl'
                    if events.exists() and 'FishingReqMainTitleEnter' in events.read_text(encoding='utf8'):
                        status('本地连接正常，请等游戏完成加载', game_pid=managed_pid, run_folder=str(folder))
                time.sleep(3)
            except (OSError, RuntimeError, subprocess.TimeoutExpired, ValueError) as exc:
                # A late process from this same failed startup is a scene to
                # inspect, not permission to stop it and repeat the attempt.
                # Only another explicit open request clears this failure.
                failed_open_stamp = opened
                status('本地启动尚未完成：' + str(exc)[:180], error=True)
                time.sleep(3)
        stop_game()
        status('本地版已关闭，存档已保留', stopped=True)
    except Exception as exc:
        status('本地启动失败：' + str(exc)[:180], error=True)
    finally:
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel.CloseHandle(mutex)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--profile', choices=['local', 'compat'], default='local')
    parser.add_argument('--profile-path', type=Path)
    parser.add_argument('--rules-path', type=Path)
    parser.add_argument('--watch', action='store_true')
    parser.add_argument('--resume', action='store_true', help='接回现有游戏，不重新启动')
    parser.add_argument('--stop', action='store_true')
    args = parser.parse_args()
    configure_launcher(args.profile, args.profile_path, args.rules_path)
    STATE.mkdir(parents=True, exist_ok=True)
    if args.watch:
        supervise(resume=args.resume)
    elif args.stop:
        STOP.write_text(str(time.time_ns()), encoding='ascii')
        print('正在关闭本地版，保留存档。')
    else:
        STOP.unlink(missing_ok=True)
        REQUEST.write_text(str(time.time_ns()), encoding='ascii')
        subprocess.Popen([str(ROOT / '.venv/Scripts/pythonw.exe'), str(Path(__file__).resolve()), '--watch', *launch_options()],
                         cwd=ROOT, creationflags=subprocess.CREATE_NO_WINDOW,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(f'正在打开 {INSTANCE_NAME}。加载需要一些时间，请等候。')
        print('此入口会在重新打开游戏时自动应用本地启动修复。')


if __name__ == '__main__':
    main()
