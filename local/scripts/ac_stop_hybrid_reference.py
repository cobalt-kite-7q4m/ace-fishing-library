"""Stop only the owned original reference run and its transport adapter."""
from datetime import datetime,timezone
import json
from pathlib import Path
import time
import urllib.request
import ac_capture_lab_runtime as capture
from ac_gateway_relay import ORIGIN


def main():
    capture.select_memu_compat('compat')
    root=(capture.DEST/'hybrid-reference').resolve()
    folder=Path(json.loads((root/'latest-run.json').read_text(encoding='utf8'))['folder']).resolve()
    if not folder.is_relative_to(root):raise ValueError('Unexpected original reference folder')
    report=json.loads((folder/'trial.json').read_text(encoding='utf8'))
    control=json.loads((folder/'reference-control.private.json').read_text(encoding='utf8'))
    port=control['port']
    if report.get('created_by_this_task') is not True or report.get('instance_index')!=1 or report.get('relay_port')!=port or control.get('upstream')!=ORIGIN:
        raise ValueError('Reference run ownership mismatch')
    stop=f'/data/local/tmp/acefishing-fast-probe/gateway-stop-{port}'
    if report.get('guest_stop_file')!=stop:raise ValueError('Unexpected gateway stop path')
    capture.shell('touch '+stop)
    restored=False
    for _ in range(10):
        log=capture.shell('cat '+report['guest_log'])
        restored=any(json.loads(line).get('original_url_restored') is True for line in log.splitlines() if line.startswith('{'))
        if restored:break
        time.sleep(.2)
    capture.shell('am force-stop '+capture.PACKAGE)
    if capture.pids():raise RuntimeError('Owned reference game did not stop')
    reverse=capture.command('reverse','--list').decode(errors='replace')
    if any(line.split()[-2:]==[f'tcp:{port}',f'tcp:{port}'] for line in reverse.splitlines()):
        capture.command('reverse','--remove',f'tcp:{port}')
    req=urllib.request.Request(f'http://127.0.0.1:{port}/__stop',data=b'',headers={'X-Local-Control':control['token']})
    try:
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=3).close();stopped=True
    except OSError:stopped=(folder/'server-finished.json').exists()
    result={'utc':datetime.now(timezone.utc).isoformat(),'original_url_restored':restored,
            'owned_game_stopped':True,'reference_service_stop_requested':stopped,
            'original_apk_modified':False,'official_resource_payloads_modified':False,
            'local_grants_applied_to_official_account':False,'normal_gameplay_may_update_account':True}
    (folder/'stop-report.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps(result))


if __name__=='__main__':main()
