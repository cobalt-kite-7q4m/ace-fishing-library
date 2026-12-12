"""Bounded UI trial from the original preparation screen; no invented catch."""
import argparse
import hashlib
import io
import json
import math
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import time
import urllib.request
from PIL import Image

import ac_capture_lab_runtime as capture
from ac_local_fishing_ui_trial import (LocalTouch, verify_local_run, verify_clear_native_ui,
                                     decode_raw_screen, jerk_direction)

ROOT=Path(__file__).resolve().parents[1]
STAGE=Path('D:/GameRip/acefishing/build/android-probes')


def read_cast(profile):
    return json.loads(profile.read_text(encoding='utf8')).get('current_cast')


def cast_scope(prior,resume):
    previous=prior['cast_id'] if prior else 0
    if resume:
        if not prior or prior['status']!='fighting':
            raise ValueError('Only the current fighting cast can be resumed')
        return previous,previous
    if prior and prior['status'] in {'fighting','landed'}:
        raise ValueError('Finish the existing catch before starting another trial')
    return previous,None


def cast_in_scope(state,previous,target):
    return bool(state and (state['cast_id']==target if target is not None else state['cast_id']>previous))


def capture_picture():
    """Bounded observations; a failed screenshot is not a failed battle."""
    errors=[]
    for kind in ('png','raw'):
        try:
            args=('exec-out','screencap','-p') if kind=='png' else ('exec-out','screencap')
            raw=capture.command(*args,timeout=4)
            picture=Image.open(io.BytesIO(raw)).convert('RGB') if kind=='png' else decode_raw_screen(raw)
            if picture.size!=(720,1280):raise ValueError('Unexpected original viewport size')
            return picture,errors
        except (OSError,RuntimeError,subprocess.TimeoutExpired,ValueError) as exc:
            errors.append({'format':kind,'type':type(exc).__name__,'timeout_seconds':4})
    return None,errors


def stop_controller(child,touch,guest):
    """Do not overlap the physical reel press with a synthetic drag."""
    try:
        capture.shell(f'su -c "touch {guest}/reel-stop"')
        child.wait(timeout=5)
    finally:
        touch.pressed=True
        touch.set(False)


def perform_visible_jerk(child,touch,guest,pid,direction):
    if direction not in {'left','right'}:
        raise ValueError('Only a visible left/right chevron authorizes a jerk')
    stop_controller(child,touch,guest)
    state=json.loads(capture.shell(f'su -c "{guest}/af-read-fishing-state {pid}"'))
    # A screenshot may be older than the state transition. Do not drag on the
    # result screen if landing has already begun while the controller stopped.
    if not state.get('fsm_state_known') or state.get('fsm_state') not in {10,11}:
        return False
    x=600 if direction=='right' else 125
    try:
        capture.shell(f'input touchscreen swipe 360 1057 {x} 1057 350')
    finally:
        touch.pressed=True
        touch.set(False)
    return True


def wait_terminal_cast(profile,previous_cast_id,seconds):
    """Native LandingState precedes the actual LandingSuccess API animation."""
    end=time.monotonic()+seconds
    while True:
        state=read_cast(profile)
        if (state and state['cast_id']>previous_cast_id
                and state['status'] in {'landed','failed'}):
            return state
        if time.monotonic()>=end:return state
        time.sleep(.2)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--profile',choices=['compat'],default='compat')
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--arm-only',action='store_true',help='Observe/control the next combat; leave casting to the user')
    mode.add_argument('--resume-cast',action='store_true',help='Continue only the current fighting cast without casting again')
    parser.add_argument('--ready-screen-confirmed',action='store_true',
                        help='Automatic casting requires a visual check of the original fishery screen; its FSM can survive scene changes')
    parser.add_argument('--seconds',type=int,default=45)
    parser.add_argument('--assist-jerks',action=argparse.BooleanOptionalAction,default=True)
    args=parser.parse_args()
    if not args.arm_only and not args.ready_screen_confirmed:
        parser.error('Visually verify the original fishery screen, then pass --ready-screen-confirmed')
    if not 10<=args.seconds<=55:parser.error('--seconds must be in 10..55')
    capture.select_memu_compat(args.profile)
    touch = LocalTouch()  # require the measured touchscreen/viewport before any input
    root = (capture.DEST / 'local-environment-compat').resolve()
    run = Path(json.loads((root / 'latest-run.json').read_text(encoding='utf8'))['folder']).resolve()
    trial = json.loads((run / 'trial.json').read_text(encoding='utf8'))
    control=json.loads((run/'local-control.private.json').read_text(encoding='utf8'))
    pid = trial['game_pid']
    if (not run.is_relative_to(root) or trial.get('instance_index') != 1
            or trial.get('created_by_this_task') is not True or pid not in capture.pids()):
        raise ValueError('Current owned local client was not verified')
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f'http://127.0.0.1:{trial["relay_port"]}/health', timeout=3) as response:
        health=json.load(response)
    verify_local_run(trial,control,health,capture.pids(),1)
    profile=Path(trial['service_profile_path']).resolve()
    if not profile.is_relative_to((ROOT/'artifacts/local-game').resolve()) or profile.suffix!='.json':
        raise ValueError('Unexpected independent profile path')
    prior = read_cast(profile)
    previous_cast_id,target_cast_id=cast_scope(prior,args.resume_cast)
    folder = run / ('catch-trial-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    folder.mkdir()
    build_path=ROOT/'artifacts/local-game/fishing-state-source-audit-20261103.json'
    build=json.loads(build_path.read_text(encoding='utf8'))
    for name,expected in build['source_sha256'].items():
        if hashlib.sha256((ROOT/'scripts'/name).read_bytes()).hexdigest()!=expected:
            raise ValueError('Rebuild the state-pinned controller after editing its source')
    guest = '/data/local/tmp/acefishing-fast-probe'
    for name in ('af-read-fishing-state','af-local-reel-trial'):
        expected=build['binary_sha256'][name]
        if hashlib.sha256((STAGE/name).read_bytes()).hexdigest()!=expected:
            raise ValueError('Native controller build fingerprint mismatch')
        capture.command('push',str(STAGE/name),guest+'/'+name)
        capture.shell(f'chmod 755 {guest}/{name}')
        if capture.shell(f'sha256sum {guest}/{name}').split()[0]!=expected:
            raise ValueError('Native controller deployment fingerprint mismatch')
    (folder/'controller-build.json').write_text(json.dumps(build,indent=2)+'\n',encoding='utf8')
    initial=json.loads(capture.shell(f'su -c "{guest}/af-read-fishing-state {pid}"'))
    expected_states={10,11} if args.resume_cast else {3}
    if not args.arm_only and (initial.get('fsm_state_known')!=1 or initial.get('fsm_state') not in expected_states):
        raise ValueError('Original fishery state does not match this cast mode')
    if not args.arm_only:
        ui_build=json.loads((ROOT/'artifacts/local-game/local-ui-observer-build-20261128.json').read_text(encoding='utf8'))
        if (hashlib.sha256((ROOT/'scripts/ac_read_local_ui.c').read_bytes()).hexdigest()!=ui_build['source_sha256']
                or hashlib.sha256((STAGE/'af-read-local-ui').read_bytes()).hexdigest()!=ui_build['binary_sha256']):
            raise ValueError('Rebuild the read-only UI observer before casting')
        capture.command('push',str(STAGE/'af-read-local-ui'),guest+'/af-read-local-ui')
        capture.shell(f'chmod 755 {guest}/af-read-local-ui')
        if capture.shell(f'sha256sum {guest}/af-read-local-ui').split()[0]!=ui_build['binary_sha256']:
            raise ValueError('UI observer deployment fingerprint mismatch')
        verify_clear_native_ui(json.loads(capture.shell(f'su -c "{guest}/af-read-local-ui {pid}"')))
    if capture.shell('pidof af-local-reel-trial || true').strip():
        raise ValueError('An existing native reel trial is still running')
    log = (folder / 'verified-catch-input.private.jsonl').open('wb')
    def launch(seconds):
        capture.shell(f'su -c "rm -f {guest}/reel-stop"')
        if capture.shell('pidof af-local-reel-trial || true').strip():
            raise RuntimeError('Previous native controller did not stop before a gesture restart')
        return subprocess.Popen([*capture.adb_prefix(),'-s',capture.SERIAL,'shell',
            f'su -c "{guest}/af-local-reel-trial {pid} {seconds} --reel"'],
            stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    state=None;child=None;gestures=[];started=time.monotonic();end=started+args.seconds
    last_capture=0;last_jerk=0;observation_errors=[];consecutive_capture_failures=0
    try:
        child=launch(args.seconds)
        # Arm before casting: native hooking/fighting recreates the reel
        # control. The guest worker releases/represses on each state change.
        if not args.arm_only and not args.resume_cast:
            capture.shell('input tap 360 1057')
            time.sleep(1.5)
            capture.shell('input tap 360 1057')
        while child.poll() is None and time.monotonic() < end:
            state = read_cast(profile)
            if target_cast_id is not None and state and state['cast_id']!=target_cast_id:
                raise RuntimeError('The resumed fish changed; stop this input trial')
            if cast_in_scope(state,previous_cast_id,target_cast_id) and state['status'] in {'landed','failed'}:
                break
            now=time.monotonic()
            if args.assist_jerks and now-last_capture>=1.5 and now-last_jerk>=3:
                native=json.loads(capture.shell(f'su -c "{guest}/af-read-fishing-state {pid}"'))
                last_capture=time.monotonic()
                if not native.get('fsm_state_known') or native.get('fsm_state') not in {10,11}:
                    time.sleep(.2)
                    continue
                picture,errors=capture_picture()
                observation_errors.extend({'elapsed':round(time.monotonic()-started,2),**row} for row in errors)
                if picture is None:
                    consecutive_capture_failures+=1
                    if consecutive_capture_failures>=2:break
                    continue
                consecutive_capture_failures=0
                direction=jerk_direction(picture)
                if direction:
                    name=f'jerk-{len(gestures):02}-{direction}.private.png'
                    picture.save(folder/name,format='PNG')
                    performed=perform_visible_jerk(child,touch,guest,pid,direction)
                    gestures.append({'elapsed':round(time.monotonic()-started,2),
                                     'direction':direction,'image':name,'performed':performed})
                    if not performed:break
                    last_jerk=time.monotonic()
                    remaining=min(55,math.ceil(end-time.monotonic()))
                    if remaining<1:break
                    child=launch(remaining)
            time.sleep(.2)
    finally:
        try:
            if child is not None:stop_controller(child,touch,guest)
        finally:
            log.close()
            # Release even when waiting for the helper fails.
            touch.pressed = True
            touch.set(False)
    try:
        native=json.loads(capture.shell(f'su -c "{guest}/af-read-fishing-state {pid}"'))
    except (OSError,RuntimeError,subprocess.TimeoutExpired,ValueError) as exc:
        native={}
        observation_errors.append({'stage':'terminal-native-state','type':type(exc).__name__})
    grace=10 if native.get('fsm_state_known') and native.get('fsm_state') in {13,14} else 2
    state=wait_terminal_cast(profile,target_cast_id-1 if target_cast_id is not None else previous_cast_id,grace)
    picture,errors=capture_picture()
    observation_errors.extend({'stage':'final-screen',**row} for row in errors)
    if picture is not None:picture.save(folder/'verified-catch-landed.private.png',format='PNG')
    report = {'status': state['status'] if state else None,
              'cast_id': state['cast_id'] if state else None,
              'new_cast_observed': bool(state and state['cast_id'] > previous_cast_id),
              'resumed_same_cast':bool(args.resume_cast and cast_in_scope(state,previous_cast_id,target_cast_id)),
              'resume_target_cast_id':target_cast_id,
              'helper_exit_code': child.returncode if child else None, 'game_pid': pid, 'folder': str(folder),
              'instance_index':1,'profile_path':str(profile),'upstream':None,
              'game_memory_modified':False,'native_state_and_tension_sample_ms':20,
              'visible_jerks':gestures,'terminal_grace_seconds':grace,
              'last_native_state':native.get('fsm_state'),'observation_errors':observation_errors,
              'final_screenshot_saved':picture is not None}
    (folder / 'proof.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf8')
    print(json.dumps(report))
    if not cast_in_scope(state,previous_cast_id,target_cast_id) or report['status'] != 'landed': raise SystemExit(1)


if __name__ == '__main__':
    main()
