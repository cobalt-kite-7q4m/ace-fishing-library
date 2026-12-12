"""Reload the owned loopback service while preserving its Android session."""
import json
from pathlib import Path
import urllib.request

import ac_capture_lab_runtime as capture


def main():
    capture.select_memu_compat('local')
    root=(capture.DEST/'local-environment').resolve()
    folder=Path(json.loads((root/'latest-run.json').read_text(encoding='utf8'))['folder']).resolve()
    if not folder.is_relative_to(root):raise ValueError('Unexpected local service folder')
    report=json.loads((folder/'trial.json').read_text(encoding='utf8'))
    control=json.loads((folder/'local-control.private.json').read_text(encoding='utf8'))
    if (report.get('created_by_this_task') is not True or report.get('instance_index')!=2
            or report.get('relay_port')!=control.get('port') or report.get('game_pid') not in capture.pids()):
        raise ValueError('Current owned local session was not verified')
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    base=f'http://127.0.0.1:{control["port"]}'
    with opener.open(base+'/health',timeout=3) as response:
        if json.load(response).get('upstream') is not None:raise ValueError('Unexpected upstream transport')
    request=urllib.request.Request(base+'/local/reload',data=b'',headers={'X-Local-Control':control['token']})
    with opener.open(request,timeout=30) as response:result=json.load(response)
    if not result.get('sessions_preserved'):raise ValueError('Live session preservation was not confirmed')
    (folder/'backend-reload-proof.json').write_text(json.dumps(result,indent=2),encoding='utf8')
    print(json.dumps(result))


if __name__=='__main__':main()
