"""Navigate the fresh owned original reference through existing game controls.

Wait for original menu/region replies; no synthetic game requests or purchases.
Unexpected UI remains open with a screenshot instead of restarting the game.
"""
import json
import argparse
from pathlib import Path
import time

import ac_capture_lab_runtime as capture
from ac_reference_damage_control import owned_run,story_dialog_kind


def events(folder):
    path=folder/'events.jsonl'
    if not path.exists():return []
    result=[]
    for line in path.read_text(encoding='utf8').splitlines():
        try:result.append(json.loads(line))
        except ValueError:pass
    return result


def success(rows,api):
    return any(e.get('api')==api and e.get('http_status')==200 and e.get('result_code')==100 for e in rows)


def wait_for(folder,pid,api,seconds):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        if pid not in capture.pids():raise RuntimeError('Owned original game exited')
        if success(events(folder),api):return
        time.sleep(2)
    raise RuntimeError('Expected original scene response not observed: '+api)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--region',choices=['waikiki','dinosaur-bay'],default='waikiki')
    args=parser.parse_args()
    capture.select_memu_compat('compat')
    folder=Path(json.loads((capture.DEST/'hybrid-reference/latest-run.json').read_text(encoding='utf8'))['folder'])
    trial,_=owned_run(folder);pid=trial['game_pid'];rows=events(folder)
    if any(e.get('api')=='FishingReqFish2' for e in rows):
        raise RuntimeError('Preparation expects a fresh reference before combat')
    result={'game_pid':pid,'game_memory_modified':False,'phase':'wait_main','region':args.region}
    try:
        wait_for(folder,pid,'FishingReqMainTitleEnter',240)
        wait_for(folder,pid,'FishingReqEventShopItemList',45)
        time.sleep(3)
        result['phase']='world_map'
        for attempt in range(3):
            if success(events(folder),'FishingReqWorldMapEnter'):break
            capture.shell('input tap 563 931')
            try:wait_for(folder,pid,'FishingReqWorldMapEnter',15);break
            except RuntimeError:
                if attempt==2:raise
        time.sleep(10)
        result['phase']='region_entry'
        capture.shell('input tap '+('400 744' if args.region=='waikiki' else '163 500'));time.sleep(2)
        capture.shell('input tap 360 950')
        wait_for(folder,pid,'FishingReqGetFriendMainPearl',60)
        time.sleep(5)
        story_actions=[]
        for _ in range(6):
            kind=story_dialog_kind(capture.command('exec-out','screencap','-p'))
            if kind is None:break
            capture.shell('input tap '+('360 978' if kind=='completed' else '500 978'))
            story_actions.append(kind);time.sleep(2)
        result['native_story_dialog_actions']=story_actions
        result.update(phase='prepared',fishery_entry_api_verified=True)
    except Exception as error:
        result.update(error_type=type(error).__name__,fishery_entry_api_verified=False)
        raise
    finally:
        picture=folder/'prepared-fishery.private.png'
        picture.write_bytes(capture.command('exec-out','screencap','-p'))
        result['screenshot']=str(picture)
        (folder/'fishery-preparation.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
        print(json.dumps(result),flush=True)


if __name__=='__main__':main()
