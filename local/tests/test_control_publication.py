import json
from pathlib import Path
import pytest


def modules(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_local_backend_server as server
    import ac_start_local_client_trial as launcher
    return server,launcher


def test_control_is_complete_before_it_becomes_visible(monkeypatch,tmp_path):
    server,launcher=modules(monkeypatch)
    path=tmp_path/'local-control.private.json'
    path.write_text(json.dumps({'port':11111}),encoding='utf8')
    replacement={'port':22222,'gateway_url':'local-only'}
    original_replace=server.os.replace
    seen=[]
    def replace(source,target):
        seen.append(json.loads(path.read_text(encoding='utf8')))
        assert json.loads(Path(source).read_text(encoding='utf8'))==replacement
        assert Path(source).parent==path.parent
        original_replace(source,target)
    monkeypatch.setattr(server.os,'replace',replace)
    server.publish_control_file(path,replacement)
    assert seen==[{'port':11111}]
    assert launcher.read_pending_service_control(path)==replacement
    assert list(tmp_path.glob('*.tmp'))==[]


@pytest.mark.parametrize('partial',['','{','{"port":'])
def test_startup_can_observe_then_continue_past_an_old_partial_writer(monkeypatch,tmp_path,partial):
    server,launcher=modules(monkeypatch)
    path=tmp_path/'local-control.private.json'
    path.write_text(partial,encoding='utf8')
    assert launcher.read_pending_service_control(path) is None
    server.publish_control_file(path,{'port':22222})
    assert launcher.read_pending_service_control(path)=={'port':22222}


def test_failed_atomic_replace_keeps_prior_control_and_cleans_staging(monkeypatch,tmp_path):
    server,launcher=modules(monkeypatch)
    path=tmp_path/'local-control.private.json'
    path.write_text('{"port":11111}',encoding='utf8')
    def fail(*args):raise OSError('simulated publish failure')
    monkeypatch.setattr(server.os,'replace',fail)
    with pytest.raises(OSError):server.publish_control_file(path,{'port':22222})
    assert launcher.read_pending_service_control(path)=={'port':11111}
    assert list(tmp_path.glob('*.tmp'))==[]
