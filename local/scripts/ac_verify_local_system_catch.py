"""One bounded catch using Android's input service rather than raw evdev.

Run only from the visually verified local preparation screen. Repeated short
presses generate fresh down/up events through casting, hooking and reeling.
Memory, fish results and rewards are never changed by this trial.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import time
import urllib.request

import ac_capture_lab_runtime as capture
from ac_local_fishing_ui_trial import LocalTouch, tension


def main():
    capture.select_memu_compat('local')
    LocalTouch()  # Verify the measured viewport before any input.
    area=(capture.DEST/'local-environment').resolve()
    run=Path(json.loads((area/'latest-run.json').read_text(encoding='utf8'))['folder']).resolve()
    trial=json.loads((run/'trial.json').read_text(encoding='utf8'))
    if (not run.is_relative_to(area) or trial.get('instance_index')!=2
            or trial.get('created_by_this_task') is not True
            or trial['game_pid'] not in capture.pids()):
        raise ValueError('Current owned local client was not verified')
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f'http://127.0.0.1:{trial["relay_port"]}/health',timeout=3) as reply:
        if json.load(reply)['upstream'] is not None:raise ValueError('Unexpected upstream')
    profile=Path(__file__).resolve().parents[1]/'artifacts/local-game/local-profile.json'
    prior=json.loads(profile.read_text(encoding='utf8')).get('current_cast')
    if prior and prior['status'] in {'fighting','landed'}:
        raise ValueError('Finish the existing catch before starting a trial')
    cast_id=prior['cast_id'] if prior else 0
    folder=run/('system-catch-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    folder.mkdir()
    rows=[]
    start=time.monotonic()
    state=None
    while time.monotonic()-start<45:
        state=json.loads(profile.read_text(encoding='utf8')).get('current_cast')
        if state and state['cast_id']>cast_id and state['status'] in {'landed','failed'}:
            break
        raw=capture.command('exec-out','screencap','-p')
        value=tension(raw)
        name=f'frame-{len(rows):03}.private.png'
        (folder/name).write_bytes(raw)
        row={'elapsed':round(time.monotonic()-start,2),'tension':value,'frame':name}
        if value is None or value<.65:
            capture.shell('input swipe 360 1057 360 1057 400')
            row['action']='android-system-short-press'
        else:
            time.sleep(.15)
            row['action']='release'
        rows.append(row)
    time.sleep(.3)
    (folder/'result.private.png').write_bytes(capture.command('exec-out','screencap','-p'))
    state=json.loads(profile.read_text(encoding='utf8')).get('current_cast')
    report={'local_only':True,'input_provider':'Android input service',
            'memory_modified':False,'game_pid':trial['game_pid'],
            'status':state['status'] if state else None,
            'cast_id':state['cast_id'] if state else None,
            'new_cast':bool(state and state['cast_id']>cast_id),'rows':rows}
    (folder/'proof.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print(json.dumps({'folder':str(folder),**{k:report[k] for k in ['status','cast_id','new_cast']}}))
    if not report['new_cast'] or report['status']!='landed':raise SystemExit(1)


if __name__=='__main__':main()
