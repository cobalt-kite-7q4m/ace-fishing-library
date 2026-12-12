import json
from pathlib import Path
import pytest


@pytest.mark.parametrize('url',['https://example.com/gw','http://127.0.0.1:80/gw',
                               'http://127.0.0.1:65536/gw'.ljust(48,'x'),
                               'http://localhost:1234/gw'.ljust(48,'x')])
def test_handoff_rejects_noncanonical_or_nonlocal_url(monkeypatch,url):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    from ac_local_startup_handoff import local_port
    with pytest.raises(ValueError):local_port(url)


def test_early_receipt_is_published_and_validated_without_restarting_helpers(monkeypatch,tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_local_startup_handoff as handoff
    monkeypatch.setattr(handoff,'ROOT',tmp_path)
    calls=[]
    monkeypatch.setattr(handoff.capture,'shell',lambda expression:calls.append(expression) or '{"entry_pid":500,"lease_pid":501}')
    path=tmp_path/'artifacts/native/early-local-helpers.json';path.parent.mkdir(parents=True)
    url='http://127.0.0.1:12345/gw'.ljust(48,'x')
    receipt=handoff.start_helpers(30116,url,0,path,{'entry':'test'})
    assert json.loads(path.read_text())==receipt
    assert not path.with_suffix('.tmp').exists()
    assert receipt['game_pid']==30116 and receipt['instance_index']==1
    assert handoff.validate_receipt(receipt,30116,url) is receipt
    assert len(calls)==1
    assert '--process-lifetime' in calls[0]
    assert '--wait-ready' in calls[0]
    for key,value in [('game_pid',30178),('url',url.replace('12345','12346')),('upstream','official'),
                      ('gateway_log','/different/path'),('lease_pid',True)]:
        changed={**receipt,key:value}
        with pytest.raises(ValueError):handoff.validate_receipt(changed,30116,url)


def test_handoff_does_not_write_outside_owned_artifacts(monkeypatch,tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_local_startup_handoff as handoff
    monkeypatch.setattr(handoff,'ROOT',tmp_path)
    monkeypatch.setattr(handoff.capture,'shell',lambda expression:pytest.fail('Guest process must not start'))
    with pytest.raises(ValueError,match='receipt path'):
        handoff.start_helpers(30116,'http://127.0.0.1:12345/gw'.ljust(48,'x'),0,
                              tmp_path/'elsewhere/early-local-helpers.json',{})
