"""Bounded local fishing trial: read native FSM, inject system touch separately.

No game-memory writes or invented catches. --probe only starts/exits the input
provider; it sends no motion events. A real trial requires native Ready state.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import queue
import subprocess
import threading
import time
import struct
import urllib.request

import ac_capture_lab_runtime as capture
from ac_start_environment_trial import GUEST, STAGE
from ac_local_fishing_ui_trial import LocalTouch

ROOT=Path(__file__).resolve().parents[1]


def drain(stream, target, ready=None):
    for line in stream:
        try: row=json.loads(line)
        except ValueError: continue
        target.put(row)
        if ready is not None and row.get('ready'):ready.set()


def cast_never_started(elapsed, observations, previous_cast, current_cast):
    """Stop waiting behind tutorials; unknown states never prove no cast."""
    return (elapsed >= 12 and current_cast <= previous_cast
            and len(observations) >= 10
            and all(row.get('state_known') == 1 and row.get('state') == 3
                    for row in observations))


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--probe',action='store_true')
    parser.add_argument('--power-ready',action='store_true',help='Visually observed casting-power meter is already open')
    args=parser.parse_args()
    capture.select_memu_compat('local')
    area=(capture.DEST/'local-environment').resolve()
    run=Path(json.loads((area/'latest-run.json').read_text(encoding='utf8'))['folder']).resolve()
    trial=json.loads((run/'trial.json').read_text(encoding='utf8'));pid=trial['game_pid']
    if (not run.is_relative_to(area) or trial.get('instance_index')!=2
            or trial.get('created_by_this_task') is not True or pid not in capture.pids()):
        raise ValueError('Current owned local client mismatch')
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f'http://127.0.0.1:{trial["relay_port"]}/health',timeout=3) as reply:
        if json.load(reply)['upstream'] is not None:raise ValueError('Unexpected upstream')
    jar=ROOT/'.cache/android-input/af-local-system-input.jar'
    build=json.loads((jar.parent/'build.json').read_text(encoding='utf8'))
    if hashlib.sha256(jar.read_bytes()).hexdigest()!=build['output_sha256']:
        raise ValueError('Input helper build identity mismatch')
    capture.command('push',str(jar),GUEST+'/af-local-system-input.jar')
    if not args.probe:
        LocalTouch()
        state=json.loads(capture.shell(f'su -c "{GUEST}/af-read-fishing-state {pid}"'))
        if state.get('fsm_state_known')!=1 or state.get('fsm_state')!=3:
            raise ValueError('Observe and return to the original preparation screen first')
        capture.command('push',str(STAGE/'af-local-reel-trial'),GUEST+'/af-local-reel-trial')
        capture.shell(f'su -c "chmod 755 {GUEST}/af-local-reel-trial"')
    folder=run/('managed-input-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    folder.mkdir();acks=queue.Queue();samples=queue.Queue();ready=threading.Event()
    errors=(folder/'provider.private.txt').open('w',encoding='utf8')
    cmd=f'su -c "CLASSPATH={GUEST}/af-local-system-input.jar app_process /system/bin AfLocalSystemInput {pid} {5 if args.probe else 60}"'
    provider=subprocess.Popen([*capture.adb_prefix(),'-s',capture.SERIAL,'shell',cmd],
        stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=errors,text=True,encoding='utf8',
        bufsize=1,creationflags=subprocess.CREATE_NO_WINDOW)
    reader=threading.Thread(target=drain,args=(provider.stdout,acks,ready),daemon=True);reader.start()
    observer=None;events=[];input_events=[];pressed=False;status=None
    profile=ROOT/'artifacts/local-game/local-profile.json'
    prior=json.loads(profile.read_text(encoding='utf8')).get('current_cast') or {}
    previous_cast=prior.get('cast_id',0)

    def send(down):
        nonlocal pressed
        if down!=pressed:
            provider.stdin.write('down\n' if down else 'up\n');provider.stdin.flush()
            pressed=down
            input_events.append({'time':round(time.monotonic()-began,3),'pressed':down})

    began=time.monotonic()
    try:
        if not ready.wait(4):raise RuntimeError('System input provider did not become ready; inspect private diagnostic')
        if args.probe:
            print(json.dumps({'provider_ready':True,'motion_events_sent':0,'folder':str(folder)}),flush=True)
            return
        if prior.get('status') in {'fighting','landed'}:raise ValueError('Existing catch must be completed first')
        observer=subprocess.Popen([*capture.adb_prefix(),'-s',capture.SERIAL,'shell',
            f'su -c "{GUEST}/af-local-reel-trial {pid} 55"'],stdout=subprocess.PIPE,
            stderr=errors,text=True,encoding='utf8',bufsize=1,creationflags=subprocess.CREATE_NO_WINDOW)
        threading.Thread(target=drain,args=(observer.stdout,samples),daemon=True).start()
        send(True);time.sleep(.18);send(False)
        # Both opening and choosing casting power occur inside native Ready
        # state 3. Waiting for state 4 before the second press deadlocks here.
        if not args.power_ready:
            time.sleep(.65);send(True);time.sleep(.18);send(False)
        last_state=999
        while time.monotonic()-began<50:
            current=json.loads(profile.read_text(encoding='utf8')).get('current_cast') or {}
            if current.get('cast_id',0)>previous_cast and current.get('status') in {'landed','failed'}:
                status=current['status'];break
            if provider.poll() is not None:raise RuntimeError('Input provider exited during the trial')
            try: row=samples.get(timeout=.3)
            except queue.Empty: continue
            events.append(row)
            if cast_never_started(time.monotonic()-began, events, previous_cast,
                                  current.get('cast_id', 0)):
                send(False);status='not_started';break
            known=row.get('state_known');state=row.get('state',999)
            tension=struct.unpack('<f',struct.pack('<I',row['tension_bits']))[0]
            if not known:send(False);continue
            if state!=last_state:send(False)
            if 7<=state<=12:
                if tension>.72:send(False)
                elif tension<.5:send(True)
            else:send(False)
            last_state=state
    finally:
        try:
            send(False)
            if provider.poll() is None:
                provider.stdin.write('quit\n');provider.stdin.flush();provider.stdin.close()
                provider.wait(timeout=5)
        finally:
            if observer is not None and observer.poll() is None:
                # Read-only observer has its own 55-second lease; terminate only
                # this host transport after the system touch has been released.
                observer.terminate();observer.wait(timeout=3)
            reader.join(timeout=1);errors.close()
            ack_rows=[]
            while not acks.empty():ack_rows.append(acks.get_nowait())
            report={'local_only':True,'game_memory_modified':False,'provider':'Android InputManager',
                'game_pid':pid,'probe_only':args.probe,'status':status,
                'provider_returncode':provider.poll(),'input_commands':input_events,
                'input_acknowledgments':ack_rows,'native_observations':events}
            (folder/'proof.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    if not args.probe:
        (folder/'result.private.png').write_bytes(capture.command('exec-out','screencap','-p'))
        print(json.dumps({'status':status,'folder':str(folder),'native_known_states':sorted({r['state'] for r in events if r.get('state_known')})}))
        if status!='landed':raise SystemExit(1)


if __name__=='__main__':main()
