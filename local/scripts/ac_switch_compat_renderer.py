"""Compare DirectX in the owned MEmu instance after a recorded host GL crash."""
from datetime import datetime,timezone
import json
from pathlib import Path
import shutil
import subprocess
import time
import uuid
from ac_capture_lab_runtime import DEST,ADB,NO_WINDOW

CONSOLE=r'D:\Program Files\Microvirt\MEmu\memuc.exe'
STAGE=Path(r'D:\GameRip\acefishing\build\android-probes\transfers')

def console(*args,timeout=45):
    path=STAGE/('memu-render-'+uuid.uuid4().hex+'.private.txt')
    try:
        with path.open('wb') as out:subprocess.run([CONSOLE,*args],stdout=out,stderr=out,timeout=timeout,check=True,creationflags=NO_WINDOW)
        value=path.read_text(errors='replace')
        if 'ERROR:' in value:raise RuntimeError(value[-600:])
        return value
    finally:
        try:path.unlink(missing_ok=True)
        except PermissionError:pass

def main():
    STAGE.mkdir(exist_ok=True)
    listed=console('listvms')
    row=next((x.split(',') for x in listed.splitlines() if x.startswith('1,AceFishing-Compat,')),None)
    if row is None:raise RuntimeError('Expected owned instance identity absent')
    config=Path(r'D:\Program Files\Microvirt\MEmu\MemuHyperv VMs\MEmu_1\MEmu_1.memu')
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    folder=DEST/'renderer-comparison'/stamp;folder.mkdir(parents=True)
    shutil.copyfile(config,folder/'before.private.memu')
    log=config.parent/'Logs/MEmu.log';text=log.read_text(errors='replace')
    lines=text.splitlines();matches=[i for i,x in enumerate(lines) if 'ExceptionCode=0xc0000005' in x]
    excerpts=[lines[max(0,i-2):i+3] for i in matches]
    report={'started_utc':datetime.now(timezone.utc).isoformat(),'instance':'AceFishing-Compat','index':1,
        'before':console('getconfigex','-i','1','graphics_render_mode').strip(),
        'host_crash_excerpts':excerpts,'fault_module':'igxelpgicd64.dll',
        'fault_module_attribution':'Fault address 0x7ff92cc3a55a lies within logged module 0x7ff92cb70000..0x7ff92e0c8fff',
        'configuration_reference':'https://www.xyaz.cn/blog/20240116-231686.html',
        'other_emulator_instances_changed':False,'phone_used':False,'stable_gameplay_verified':False}
    path=folder/'result.json'
    try:
        report['stop']=console('stop','-i','1') if row[3]=='1' else 'Owned instance was already stopped'
        report['set']=console('setconfigex','-i','1','graphics_render_mode','1')
        report['after']=console('getconfigex','-i','1','graphics_render_mode').strip()
        if 'Value: 1' not in report['after']:raise RuntimeError('DirectX setting readback did not match')
        report['start']=console('start','-i','1','-t')
        path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print('DirectX selected for the owned compatibility instance; waiting for Android.',flush=True)
        beginning=time.monotonic()
        while time.monotonic()-beginning<90:
            subprocess.run([ADB,'connect','127.0.0.1:21513'],capture_output=True,timeout=10,creationflags=NO_WINDOW)
            value=subprocess.run([ADB,'-s','127.0.0.1:21513','shell','getprop','sys.boot_completed'],capture_output=True,timeout=10,creationflags=NO_WINDOW)
            if value.returncode==0 and value.stdout.strip()==b'1':report['boot_completed']=True;break
            time.sleep(2)
        if not report.get('boot_completed'):raise RuntimeError('Android boot not confirmed within the observation window')
    except Exception as exc:
        report['error']={'type':type(exc).__name__,'message':str(exc)}
    finally:
        path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');print(json.dumps({'report':str(path),'boot_completed':report.get('boot_completed'),'error':report.get('error')}),flush=True)

if __name__=='__main__':main()
