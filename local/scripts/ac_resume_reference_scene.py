"""Recover the observed post-login Hive overlay on the owned reference VM.

Only after successful original login and final initialization, bring the
existing game Activity forward once. No account UI clicks or memory writes.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time

import ac_capture_lab_runtime as capture
from ac_gateway_relay import ORIGIN


def completed(events,api):
    return any(e.get('api')==api and e.get('protocol_code')==100
               and e.get('result_code')==100 and e.get('http_status')==200 for e in events)


def recovery_ready(events,activity):
    return (completed(events,'FishingReqLogin') and completed(events,'FishingReqDotSaveList')
            and not completed(events,'FishingReqMainTitleEnter')
            and activity==capture.PACKAGE+'/com.hive.ui.HiveUiActivity')


def resumed_activity(text):
    for line in text.splitlines():
        if 'mResumedActivity:' in line:
            for part in line.split():
                if '/' in part and not part.startswith('{'):return part
    return None


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--folder',type=Path,required=True)
    parser.add_argument('--seconds',type=int,default=600);args=parser.parse_args()
    if not 10<=args.seconds<=600:raise ValueError('Expected a bounded startup observation')
    capture.select_memu_compat('compat')
    root=(capture.DEST/'hybrid-reference').resolve();folder=args.folder.resolve()
    if not folder.is_relative_to(root):raise ValueError('Unexpected original reference folder')
    trial=json.loads((folder/'trial.json').read_text(encoding='utf8'))
    if trial.get('created_by_this_task') is not True or trial.get('instance_index')!=1 or trial.get('upstream')!=ORIGIN:
        raise ValueError('Reference ownership mismatch')
    pid=trial['game_pid'];began=time.monotonic();changed=False;reason='observation_expired'
    while time.monotonic()-began<args.seconds:
        if pid not in capture.pids():reason='owned_game_exited';break
        path=folder/'events.jsonl'
        if path.exists():
            if path.stat().st_size>1024*1024:reason='event_log_limit';break
            events=[]
            for line in path.read_text(encoding='utf8').splitlines():
                try:events.append(json.loads(line))
                except json.JSONDecodeError:pass  # A worker may be appending its final line.
            if completed(events,'FishingReqMainTitleEnter'):reason='main_title_entry_verified';break
            # Let login callbacks close their UI normally before intervening.
            if not changed and time.time()-path.stat().st_mtime>=6:
                activity=resumed_activity(capture.shell('dumpsys activity activities'))
                if recovery_ready(events,activity):
                    capture.shell('am start -n '+capture.PACKAGE+'/.MainActivity -f 0x00020000')
                    changed=True
        time.sleep(2)
    result={'utc':datetime.now(timezone.utc).isoformat(),'reason':reason,
            'existing_game_activity_brought_forward':changed,'game_memory_modified':False,
            'account_credentials_entered':False,'official_resource_payloads_modified':False}
    (folder/'scene-resume.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps(result),flush=True)


if __name__=='__main__':main()
