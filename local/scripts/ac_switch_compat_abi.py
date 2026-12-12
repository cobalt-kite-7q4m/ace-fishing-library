"""Select an ABI already present in the unchanged original lab APK."""
import argparse
from datetime import datetime,timezone
import json
import re
import ac_capture_lab_runtime as capture
from ac_start_environment_trial import EXPECTED_APK

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--abi',choices=['arm64-v8a','armeabi-v7a'],required=True);args=parser.parse_args()
    capture.select_memu_compat()
    if capture.pids():raise RuntimeError('Close the owned game before changing its ABI')
    package=capture.shell('pm path '+capture.PACKAGE).removeprefix('package:')
    if not re.fullmatch(r'/data/app/[A-Za-z0-9_./+=-]+/base\.apk',package):raise ValueError('Unexpected original package path')
    digest=capture.shell(f'su -c "sha256sum {package}"').split()[0]
    if digest!=EXPECTED_APK:raise ValueError('Installed APK is not the verified original')
    before=capture.shell('dumpsys package '+capture.PACKAGE+' | grep primaryCpuAbi')
    raw=capture.command('shell',f'su -c "pm install -r --abi {args.abi} {package}"',timeout=90).decode(errors='replace')
    if 'Success' not in raw:raise RuntimeError('Package manager did not confirm ABI selection: '+raw[-500:])
    after=capture.shell('dumpsys package '+capture.PACKAGE+' | grep primaryCpuAbi')
    if 'primaryCpuAbi='+args.abi not in after:raise ValueError('Package manager did not select the requested ABI')
    report={'started_utc':datetime.now(timezone.utc).isoformat(),'instance':'AceFishing-Compat','version':'10.3.1',
        'original_apk_sha256':digest,'apk_bytes_modified':False,'phone_used':False,'before':before,'after':after,
        'scope':'Reinstall the same APK with Android package manager ABI selection; preserve dedicated emulator app data.'}
    folder=capture.DEST/'abi-comparison';folder.mkdir(exist_ok=True)
    path=folder/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
    path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');print(json.dumps(report),flush=True)

if __name__=='__main__':main()
