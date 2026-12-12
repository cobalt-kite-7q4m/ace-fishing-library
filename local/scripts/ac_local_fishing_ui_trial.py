"""Bounded original-UI fishing check on an identified task-owned VM.

Uses the visible tension meter to press/release the existing reel control.
Does not alter memory or invent a catch. Both VM profiles default to the
independent local service. Original reference transport requires an explicit flag.
"""
import argparse
import io
import json
import struct
import subprocess
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image
import ac_capture_lab_runtime as capture


def run_area(profile, transport):
    if transport == 'reference':
        if profile != 'compat':
            raise ValueError('Reference transport is available only on its compat profile')
        return 'hybrid-reference'
    if transport != 'local' or profile not in {'local', 'compat'}:
        raise ValueError('Unknown UI trial scope')
    return 'local-environment-compat' if profile == 'compat' else 'local-environment'


def verify_local_run(trial, control, health, pids, index):
    if (trial.get('created_by_this_task') is not True or trial.get('instance_index') != index
            or trial.get('game_pid') not in pids or trial.get('upstream') is not None
            or trial.get('relay_port') != control.get('port')
            or control.get('created_by_this_task') is not True
            or health.get('mode') != 'local-staged' or health.get('upstream') is not None
            or health.get('ready') is not True):
        raise RuntimeError('Independent local UI trial identity mismatch')


def verify_clear_native_ui(state):
    """FSM Ready alone is insufficient: a story popup can cover the reel."""
    if (state.get('local_only') is not True or state.get('read_only') is not True
            or state.get('blocked') != 0 or state.get('lock_count') != 0
            or state.get('popup_stack') != [] or state.get('npc_dialog_shown',0)):
        raise RuntimeError('Clear the original popup or introduction before casting')


class LocalTouch:
    """Measured MEmu local touchscreen and its portrait viewport transform."""
    def __init__(self):
        spec = capture.shell('su -c "getevent -pl /dev/input/event6"')
        viewport = capture.shell('dumpsys input')
        if ('User Input' not in spec or 'max 1280' not in spec or 'max 800' not in spec
                or 'physicalFrame=[415, 0, 865, 800]' not in viewport
                or 'logicalFrame=[0, 0, 720, 1280]' not in viewport):
            raise RuntimeError('Local touchscreen or measured viewport changed')
        self.pressed = False

    def set(self, pressed):
        if pressed == self.pressed:
            return
        rows = ([(3,47,0),(3,57,42),(3,53,640),(3,54,661),(3,48,5),(3,58,5),(0,0,0)]
                if pressed else [(3,47,0),(3,57,-1),(0,0,0)])
        command = '; '.join(f'sendevent /dev/input/event6 {a} {b} {value}' for a,b,value in rows)
        capture.shell('su -c "' + command + '"')
        self.pressed = pressed

    def pulse(self, milliseconds=180):
        """Release in the same guest command, before the next screenshot.

        Host screenshot latency must not extend a reel press for seconds.
        The finally path also releases a partially delivered input command.
        """
        if type(milliseconds) is not int or not 10 <= milliseconds <= 1500:
            raise ValueError('Expected a 10..1500 ms reel pulse')
        self.set(False)
        self.pressed=True
        try:
            # InputDispatcher supplies a complete touchscreen DOWN/MOVE/UP
            # sequence in logical portrait coordinates, as used by manual taps.
            capture.shell(f'input touchscreen swipe 360 1057 360 1057 {milliseconds}')
            self.pressed=False
        finally:
            self.set(False)


def terminal_fishing_event(event, transport):
    verified=(event.get('status')==200 and not event.get('local_error') if transport=='local'
              else event.get('http_status')==200 and event.get('protocol_code')==100
                   and event.get('result_code')==100)
    if verified:
        if event.get('api')=='FishingReqFishLandingSuccess':return 'landed'
        if event.get('api')=='fighting_fail':return 'failed'
    return None


def decode_raw_screen(raw):
    """Measured Android screencap RGBA frames, with 12/16-byte headers."""
    if len(raw)<12:raise ValueError('Truncated raw screen header')
    width,height,pixel_format=struct.unpack_from('<3I',raw)
    if not 1<=width<=2560 or not 1<=height<=2560 or pixel_format!=1:
        raise ValueError('Unsupported raw screen layout')
    pixels=width*height*4
    header=len(raw)-pixels
    if header not in (12,16):raise ValueError('Truncated or oversized raw screen pixels')
    return Image.frombytes('RGBA',(width,height),raw[header:]).convert('RGB')


def jerk_direction(picture):
    """Read the measured white chevron; do not infer a gesture from fish ID."""
    if picture.size!=(720,1280):return None
    r,g,b=picture.getpixel((450,35))
    if not (b>r+35 and b>g+30):return None
    centers=[]
    for rows in (range(540,553),range(565,588),range(602,615)):
        xs=[]
        for y in rows:
            for x in range(280,421):
                color=picture.getpixel((x,y))
                if min(color)>205 and max(color)-min(color)<50:xs.append(x)
        if len(xs)<100:return None
        centers.append(sum(xs)/len(xs))
    direction=centers[1]-(centers[0]+centers[2])/2
    return 'right' if direction>10 else 'left' if direction<-10 else None


def tension(raw):
    picture = raw if isinstance(raw,Image.Image) else Image.open(io.BytesIO(raw)).convert('RGB')
    if picture.size != (720, 1280):
        raise ValueError('This measured UI trial expects the 720 by 1280 local display')
    # The preparation screen's experience bar can be orange at sunset too.
    # Require the original gold battle gauge before interpreting its tension.
    # The small bar above it changes to purple on a jump; its color does not
    # indicate whether a fishing battle is active.
    gold_pixels = 0
    for x in range(95, 195, 5):
        for y in range(40, 150, 5):
            r, g, b = picture.getpixel((x, y))
            gold_pixels += r > 190 and g > 140 and b < 80
    if gold_pixels < 15:
        return None
    edge = 220
    dark = 0
    for x in range(240, 650):
        r, g, b = picture.getpixel((x, 65))
        if r > 180 and r - g > 20 and b < 180:
            edge, dark = x, 0
        else:
            dark += 1
            if dark >= 6:
                break
    return (edge - 220) / 460


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--seconds', type=int, default=40)
    parser.add_argument('--start', action='store_true')
    parser.add_argument('--dismiss-tutorial', action='store_true')
    parser.add_argument('--profile',choices=['local','compat'],default='local')
    parser.add_argument('--transport', choices=['local', 'reference'], default='local')
    args = parser.parse_args()
    if not 1 <= args.seconds <= 55:
        raise ValueError('UI trial is bounded to 55 seconds')
    capture.select_memu_compat(args.profile)
    if not capture.pids():
        raise RuntimeError('The owned local client is not running')
    area=run_area(args.profile,args.transport)
    root=(capture.DEST/area).resolve()
    latest = json.loads((root/'latest-run.json').read_text(encoding='utf8'))
    run=Path(latest['folder']).resolve()
    if not run.is_relative_to(root):raise RuntimeError('Unexpected owned UI trial folder')
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    if args.transport=='local':
        trial=json.loads((run/'trial.json').read_text(encoding='utf8'))
        control=json.loads((run/'local-control.private.json').read_text(encoding='utf8'))
        with opener.open(f"http://127.0.0.1:{control['port']}/health",timeout=3) as response:
            health=json.load(response)
        verify_local_run(trial,control,health,capture.pids(),capture.MEMU_INDEX)
    else:
        trial=json.loads((run/'trial.json').read_text(encoding='utf8'))
        control=json.loads((run/'reference-control.private.json').read_text(encoding='utf8'))
        from ac_gateway_relay import ORIGIN
        if trial.get('instance_index')!=1 or trial.get('game_pid') not in capture.pids() or control.get('upstream')!=ORIGIN:
            raise RuntimeError('Original reference run identity mismatch')
        with opener.open(f"http://127.0.0.1:{control['port']}/health",timeout=3) as response:health=json.load(response)
        if health.get('mode')!='original-login-reference' or health.get('upstream')!=ORIGIN:
            raise RuntimeError('Original reference transport identity mismatch')
    folder = run / ('fishing-ui-' + datetime.now(timezone.utc).strftime('%H%M%S'))
    folder.mkdir()
    touch = LocalTouch()
    event_path=run/'events.jsonl'
    event_offset=event_path.stat().st_size if event_path.exists() else 0
    if args.dismiss_tutorial:
        capture.shell('input tap 360 1057')
    if args.start:
        capture.shell('input tap 360 1057')
        time.sleep(0.5)
        capture.shell('input tap 360 1057')
    started = time.monotonic()
    saw_battle = False
    landing_verified = False
    failure_verified = False
    missing = 0
    rows = []
    observation_error=None
    pending_error=None
    try:
      while time.monotonic() - started < args.seconds:
        picture=decode_raw_screen(capture.command('exec-out','screencap'))
        value = tension(picture)
        filename = f'frame-{len(rows):03}.private.png'
        picture.save(folder/filename,format='PNG',compress_level=1)
        elapsed = round(time.monotonic() - started, 2)
        row = {'elapsed': elapsed, 'tension_fraction': value, 'image': filename}
        rows.append(row)
        if event_path.exists():
            # A small fish can finish between screenshots. Do not keep casting
            # at its result screen merely because the visual battle was missed.
            with event_path.open('rb') as events:
                events.seek(event_offset);tail=events.read(256*1024)
            for line in tail.splitlines():
                try:event=json.loads(line)
                except (ValueError,UnicodeDecodeError):continue
                outcome=terminal_fishing_event(event,args.transport)
                landing_verified |= outcome=='landed'
                failure_verified |= outcome=='failed'
            if landing_verified or failure_verified:
                touch.set(False)
                row['action']='original-landing-response-verified' if landing_verified else 'original-failure-response-verified'
                break
        if value is not None:
            saw_battle = True
            missing = 0
            direction=jerk_direction(picture)
            if direction:
                touch.set(False)
                x=600 if direction=='right' else 125
                capture.shell(f'input touchscreen swipe 360 1057 {x} 1057 400')
                row['action']=f'original-arrow-jerk-{direction}'
            elif value < 0.50:
                milliseconds=1200 if value<0.25 else 700 if value<0.40 else 300
                touch.pulse(milliseconds)
                row['action']=f'reel-pulse-{milliseconds}ms'
            else:
                touch.set(False)
                row['action']='release'
        elif not saw_battle and elapsed < 20:
            # The same observed control handles the cast and hook prompt.
            touch.pulse(400)
            row['action'] = 'cast-or-hook-pulse-400ms'
        elif saw_battle:
            touch.set(False)
            missing += 1
            row['action'] = 'observe-result'
            if missing >= 4:
                break
        else:
            break
    except (OSError,RuntimeError,subprocess.TimeoutExpired,ValueError) as exc:
        pending_error=exc
        observation_error={'type':type(exc).__name__,'stage':'screen-or-input',
                           'timeout_seconds':getattr(exc,'timeout',None)}
    finally:
        try:touch.set(False)
        except (OSError,RuntimeError,subprocess.TimeoutExpired) as exc:
            if pending_error is None:pending_error=exc
            observation_error={'type':type(exc).__name__,'stage':'touch-release',
                               'timeout_seconds':getattr(exc,'timeout',None)}
    if rows and rows[-1]['tension_fraction'] is not None and observation_error is None:
        try:
            capture.shell('input tap 37 92')
            time.sleep(0.7)
            (folder / 'paused.private.png').write_bytes(capture.command('exec-out', 'screencap', '-p'))
        except (OSError,RuntimeError,subprocess.TimeoutExpired) as exc:
            pending_error=exc
            observation_error={'type':type(exc).__name__,'stage':'pause-observation',
                               'timeout_seconds':getattr(exc,'timeout',None)}
    (folder / 'trial.json').write_text(json.dumps({'profile':args.profile,'transport':args.transport,'game_memory_modified':False,
        'input_source':'visible-ui-tension-meter','saw_battle': saw_battle,
        'landing_api_verified':landing_verified,'failure_api_verified':failure_verified,
        'observation_error':observation_error,'rows': rows}, indent=2), encoding='utf8')
    print(json.dumps({'folder': str(folder), 'saw_battle': saw_battle, 'frames': len(rows),
                      'landing_api_verified':landing_verified,'failure_api_verified':failure_verified,'observation_error':observation_error,
                      'last_frame': str(folder / rows[-1]['image']) if rows else None}))
    if pending_error is not None:raise pending_error


if __name__ == '__main__':
    main()
