"""Start and clean up one bounded, original-account VM1 combat experiment.

The dedicated instance, original gateway, fresh pre-combat process and native
entry bytes must all match. Local-resource clients remain excluded. An
independent cleanup worker bounds translated execution as well as code bytes.
"""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
import io
from PIL import Image

import ac_capture_lab_runtime as capture
from ac_gateway_relay import ORIGIN
from ac_start_environment_trial import GUEST,STAGE

ROOT=Path(__file__).resolve().parents[1]
STOP=GUEST+'/reference-damage-stop'


def result_controls_visible(raw):
    picture=Image.open(io.BytesIO(raw)).convert('RGB')
    if picture.size!=(720,1280):return False
    # Original sale/aquarium blue controls, away from labels and highlights.
    for point in ((420,1160),(480,1220),(570,1160),(630,1220)):
        r,g,b=picture.getpixel(point)
        if not (r<40 and 60<g<180 and b>g*1.2):return False
    return True


def story_dialog_kind(raw):
    picture=Image.open(io.BytesIO(raw)).convert('RGB')
    if picture.size!=(720,1280):return None
    header=picture.getpixel((350,270));body=picture.getpixel((350,400))
    if min(header)<170 or max(body)>45:return None
    def blue(point):
        r,g,b=picture.getpixel(point)
        return r<60 and 60<g<190 and b>g*1.2
    red=sum(r>100 and r>g*1.3 and r>b*1.3
        for x in range(450,660,8) for y in range(330,440,8)
        for r,g,b in [picture.getpixel((x,y))])
    if red>=8 and blue((260,970)):return 'completed'
    if blue((120,970)) and blue((590,970)):
        # Quest windows have the tall original NPC portrait frame at the left;
        # ordinary purchase/communication confirmations do not use this layout.
        edge=sum(b>r+25 and g>r+15 for y in range(500,850,20)
                 for r,g,b in [picture.getpixel((273,y))])
        if edge>=8:return 'notice'
    return None


def battle_events(folder,offset):
    with (folder/'events.jsonl').open('rb') as stream:
        stream.seek(offset);raw=stream.read(512*1024)
    events=[]
    for line in raw.splitlines():
        try:events.append(json.loads(line))
        except (ValueError,UnicodeDecodeError):pass
    return events


def run_ui_flow(folder,target,trial,touch):
    from ac_local_fishing_ui_trial import tension
    rows=[];landing=False;sale=False;settled=False;saw_battle=False
    result_seen=None;last_sale=0;sale_attempts=0;reel_stopped=False;last_story=0;story_actions=0
    began=time.monotonic()
    try:
        capture.shell('input tap 360 1057');time.sleep(.5)
        capture.shell('input tap 360 1057')
        while time.monotonic()-began<90:
            events=battle_events(folder,trial['event_log_offset'])
            landing=any(e.get('api')=='FishingReqFishLandingSuccess' and e.get('result_code')==100 for e in events)
            rewards=[e for e in events if e.get('api')=='FishingReqFishReward2']
            if rewards:
                settled=rewards[-1].get('result_code')==100 and rewards[-1].get('http_status')==200
                break
            raw=capture.command('exec-out','screencap','-p')
            filename=f'frame-{len(rows):03}.private.png';(target/filename).write_bytes(raw)
            value=tension(raw)
            row={'elapsed':round(time.monotonic()-began,2),'image':filename,'tension_fraction':value}
            rows.append(row)
            if landing:
                if not reel_stopped:
                    capture.shell('touch '+GUEST+'/reference-reel-stop');reel_stopped=True
                touch.set(False)
                now=time.monotonic()
                story=story_dialog_kind(raw)
                if story is not None:
                    if now-last_story>=5 and story_actions<6:
                        capture.shell('input tap '+('360 978' if story=='completed' else '500 978'))
                        last_story=now;story_actions+=1;row['action']='original-story-'+story
                    else:row['action']='wait-original-story-response'
                    continue
                visible=result_controls_visible(raw)
                if visible and result_seen is None:result_seen=now
                # Native result controls appear before their counter/reveal
                # animation unlocks input. Wait, then retry the same sale only
                # while its original controls remain visible and no reply came.
                if (visible and now-result_seen>=5 and now-last_sale>=6 and sale_attempts<3):
                    capture.shell('input tap 445 1190');sale=True;sale_attempts+=1;last_sale=now
                    row['action']='sell-original-catch';row['sale_attempt']=sale_attempts
                else:row['action']='wait-original-catch-animation'
            elif value is not None:
                saw_battle=True;row['action']='native-tension-input-driver'
            elif not saw_battle and time.monotonic()-began<25:
                row['action']='native-cast-or-hook-input-driver'
            else:
                touch.set(False);row['action']='observe'
    finally:
        touch.set(False)
        (target/'ui-flow.json').write_text(json.dumps({'saw_visual_battle':saw_battle,
            'landing_api_verified':landing,'sale_control_clicked':sale,'official_settlement_verified':settled,
            'sale_attempts':sale_attempts,
            'native_story_dialog_actions':story_actions,
            'game_memory_modified_by_ui_controller':False,'rows':rows},indent=2)+'\n',encoding='utf8')
    return settled


def owned_run(folder):
    root=(capture.DEST/'hybrid-reference').resolve();folder=folder.resolve()
    if not folder.is_relative_to(root):raise ValueError('Unexpected reference run folder')
    trial=json.loads((folder/'trial.json').read_text(encoding='utf8'))
    control=json.loads((folder/'reference-control.private.json').read_text(encoding='utf8'))
    if (trial.get('created_by_this_task') is not True or trial.get('instance_index')!=1
            or trial.get('upstream')!=ORIGIN or control.get('upstream')!=ORIGIN
            or trial.get('local_resource_replies_enabled') is not False
            or trial.get('local_entry_patch_applied') is not False):
        raise ValueError('Expected original-account reference run')
    return trial,control


def start():
    capture.select_memu_compat('compat')
    folder=Path(json.loads((capture.DEST/'hybrid-reference/latest-run.json').read_text(encoding='utf8'))['folder'])
    trial,control=owned_run(folder);pids=capture.pids();pid=trial['game_pid']
    if pid not in pids:raise ValueError('Original reference process is no longer live')
    events=[json.loads(z) for z in (folder/'events.jsonl').read_text(encoding='utf8').splitlines()]
    if any(e.get('api')=='FishingReqFish2' for e in events):
        raise ValueError('A fresh process before its first combat is required')
    if not any(e.get('api')=='FishingReqMainTitleEnter' and e.get('result_code')==100 for e in events):
        raise ValueError('Original login and scene entry must finish first')
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f"http://127.0.0.1:{control['port']}/health",timeout=3) as response:health=json.load(response)
    if health.get('mode')!='original-login-reference' or health.get('upstream')!=ORIGIN:
        raise ValueError('Original transport changed')
    target=folder/datetime.now(timezone.utc).strftime('default-damage-2x-%H%M%S')
    target.mkdir()
    for name in ('af-reference-damage-trial','af-read-reference-fight','af-reference-reel-trial'):
        capture.command('push',str(STAGE/name),GUEST+'/'+name)
        capture.shell(f'su -c "chmod 755 {GUEST}/{name}"')
    before=capture.shell(f'su -c "{GUEST}/af-reference-damage-trial {pid} 0"')
    source=json.loads(before)
    if source.get('original_damage_bytes_matched') is not True:raise ValueError('Native damage preflight failed')
    from ac_local_fishing_ui_trial import LocalTouch
    touch=LocalTouch()  # Complete input/viewport discovery before arming the lease.
    capture.shell('rm -f '+STOP)
    capture.shell('rm -f '+GUEST+'/reference-reel-stop')
    result={'created_by_this_task':True,'game_pid':pid,'initial_package_pids':pids,
            'reference_folder':str(folder.resolve()),'started_epoch':time.time(),
            'event_log_offset':(folder/'events.jsonl').stat().st_size,
            'combat_requests_before_patch':0,'source_preflight':source,
            'maximum_seconds':120,'local_resource_fields_sent':False,
            'native_diagnostic_collection_requested':True,
            'official_modified_battle_verified':False,'official_detection_absence_verified':False}
    record=target/'trial.json';record.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    # Arm cleanup before mutation so a later host exception cannot leave a
    # translated two-times combat routine running indefinitely.
    with (target/'cleanup.private.txt').open('wb') as log:
        cleanup=subprocess.Popen([sys.executable,'-u',str(Path(__file__)),
            '--cleanup',str(target)],stdout=log,stderr=subprocess.STDOUT,cwd=ROOT,
            stdin=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    result['cleanup_host_pid']=cleanup.pid
    with (target/'damage-samples.private.jsonl').open('wb') as log:
        observer=subprocess.Popen([*capture.adb_prefix(),'-s',capture.SERIAL,'shell',
            f'su -c "{GUEST}/af-read-reference-fight {pid} 120"'],stdout=log,stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    result['damage_observer_host_pid']=observer.pid
    helper=None;reel=None
    try:
        with (target/'damage-lease.private.jsonl').open('wb') as log:
            helper=subprocess.Popen([*capture.adb_prefix(),'-s',capture.SERIAL,'shell',
                f'su -c "{GUEST}/af-reference-damage-trial {pid} 2"'],stdout=log,stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
        result['helper_host_pid']=helper.pid
        record.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
        deadline=time.monotonic()+12
        while time.monotonic()<deadline:
            text=(target/'damage-lease.private.jsonl').read_text(encoding='utf8',errors='replace')
            ready=[json.loads(z) for z in text.splitlines() if z.startswith('{') and z.endswith('}')]
            if (any(z.get('double_default_damage_bytes_verified') is True for z in ready)
                    and any(z.get('original_chart_initialization_enabled') is True for z in ready)):
                with (target/'reel-input.private.jsonl').open('wb') as log:
                    reel=subprocess.Popen([*capture.adb_prefix(),'-s',capture.SERIAL,'shell',
                        f'su -c "{GUEST}/af-reference-reel-trial {pid}"'],stdout=log,stderr=subprocess.STDOUT,
                        stdin=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
                result['reel_driver_host_pid']=reel.pid
                print(json.dumps({'trial_folder':str(target),'game_pid':pid,
                    'patch_readback_verified':True,'translated_execution_verified':False,'ui_flow_starting':True}),flush=True)
                result['patch_verified_epoch']=time.time()
                record.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
                settled=run_ui_flow(folder,target,result,touch)
                print(json.dumps({'official_settlement_returned_success':settled,
                    'measured_multiplier_verification_pending':True}),flush=True)
                break
            if helper.poll() is not None:raise RuntimeError('Reference damage preflight or write failed')
            time.sleep(.15)
        else:raise RuntimeError('Reference damage helper readback not observed')
    except BaseException:
        capture.shell('touch '+STOP)
        if pid in capture.pids():capture.shell('am force-stop '+capture.PACKAGE)
        raise
    finally:
        capture.shell('touch '+GUEST+'/reference-reel-stop')
        if reel is not None:
            try:reel.wait(timeout=4)
            except subprocess.TimeoutExpired:pass
        capture.shell('touch '+STOP)
        if helper is not None:
            try:helper.wait(timeout=8)
            except subprocess.TimeoutExpired:
                if pid in capture.pids():capture.shell('am force-stop '+capture.PACKAGE)
        try:observer.wait(timeout=5)
        except subprocess.TimeoutExpired:pass
        samples=[]
        for line in (target/'damage-samples.private.jsonl').read_text(encoding='utf8',errors='replace').splitlines():
            try:sample=json.loads(line)
            except ValueError:continue
            if sample.get('damage_report',{}).get('ordinary_comparison',{}).get('records',0)>0:samples.append(sample)
        if samples:
            sample=max(reversed(samples),key=lambda s:s['damage_report']['ordinary_comparison']['records'])
            (target/'damage-measured.private.json').write_text(json.dumps({'game_pid':pid,'sample':sample},indent=2)+'\n',encoding='utf8')


def cleanup(target):
    capture.select_memu_compat('compat');target=target.resolve()
    trial=json.loads((target/'trial.json').read_text(encoding='utf8'))
    folder=Path(trial['reference_folder']).resolve();parent,_=owned_run(folder)
    if target.parent!=folder or not target.name.startswith('default-damage-2x-') or parent['game_pid']!=trial['game_pid']:
        raise ValueError('Unexpected bounded trial cleanup')
    deadline=trial['started_epoch']+128
    while time.time()<deadline:
        log=target/'damage-lease.private.jsonl'
        if log.exists():
            lines=log.read_text(encoding='utf8',errors='replace').splitlines()
            if any('"original_damage_bytes_restored"' in z for z in lines):break
        time.sleep(1)
    capture.shell('touch '+STOP)
    pids=capture.pids();stopped=False
    known=set(trial['initial_package_pids'])
    if trial['game_pid'] in pids or (pids and set(pids)<=known):
        capture.shell('am force-stop '+capture.PACKAGE);stopped=True
    remaining=capture.pids()
    result={'owned_trial_process_stopped':trial['game_pid'] not in remaining,
            'owned_package_force_stopped':stopped,'other_new_game_process_left_untouched':bool(remaining),
            'translated_execution_ended':trial['game_pid'] not in remaining,
            'official_detection_absence_verified':False}
    (target/'cleanup.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps(result),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--apply',action='store_true')
    parser.add_argument('--cleanup',type=Path);args=parser.parse_args()
    if args.apply and args.cleanup is None:start()
    elif args.cleanup is not None and not args.apply:cleanup(args.cleanup)
    else:parser.error('Select exactly one bounded experiment action')
