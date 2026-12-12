"""Stop only this task's current isolated local client and loopback service."""
import json
import argparse
import urllib.request
import time
from pathlib import Path
import ac_capture_lab_runtime as capture


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--profile',choices=['local','compat'],default='local');args=parser.parse_args()
    capture.select_memu_compat(args.profile)
    root=(capture.DEST/('local-environment' if args.profile=='local' else 'local-environment-compat')).resolve()
    folder=Path(json.loads((root/'latest-run.json').read_text(encoding='utf8'))['folder']).resolve()
    if not folder.is_relative_to(root):raise ValueError('Unexpected local run folder')
    report=json.loads((folder/'trial.json').read_text(encoding='utf8'))
    control=json.loads((folder/'local-control.private.json').read_text(encoding='utf8'))
    port=control['port']
    if report.get('created_by_this_task') is not True or report.get('instance_index')!=capture.MEMU_INDEX or report.get('relay_port')!=port:
        raise ValueError('Local trial ownership mismatch')
    expected=f'/data/local/tmp/acefishing-fast-probe/gateway-stop-{port}'
    if report.get('guest_stop_file')!=expected:raise ValueError('Unexpected stop path')
    capture.shell('touch '+expected)
    capture.shell('am force-stop '+capture.PACKAGE)
    deadline=time.monotonic()+5
    while capture.pids() and time.monotonic()<deadline:
        time.sleep(.2)
    if capture.pids():raise RuntimeError('Owned local game did not stop')
    reverse=capture.command('reverse','--list').decode(errors='replace')
    if any(line.split()[-2:]==[f'tcp:{port}',f'tcp:{port}'] for line in reverse.splitlines()):
        capture.command('reverse','--remove',f'tcp:{port}')
    req=urllib.request.Request(f'http://127.0.0.1:{port}/__stop',data=b'',headers={'X-Local-Control':control['token']})
    try:
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=3).close()
        stopped=True
    except OSError:
        stopped=(folder/'server-finished.json').exists()
    result={'local_game_stopped':True,'local_service_stop_requested':stopped,'save_preserved':True}
    (folder/'stop-report.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps(result))


if __name__=='__main__':main()
