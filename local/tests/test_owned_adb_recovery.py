from pathlib import Path
from types import SimpleNamespace
import pytest


@pytest.mark.parametrize('first,expected',[(b'device\n',False),(b'',False),(b'offline',True)])
def test_reconnect_only_explicit_offline_transport(monkeypatch,first,expected):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_capture_lab_runtime as capture
    monkeypatch.setattr(capture,'ADB_PORT',5039)
    calls=[]
    def run(command,**kwargs):
        calls.append(command)
        if len(calls)==1:
            return SimpleNamespace(returncode=0 if first==b'device\n' else 1,
                stdout=first if first!=b'offline' else b'',
                stderr=b'error: device offline\n' if first==b'offline' else b'')
        return SimpleNamespace(returncode=0,stdout=b'device\n',stderr=b'')
    monkeypatch.setattr(capture,'run_captured_process',run)
    assert capture.recover_owned_offline_transport('127.0.0.1:21513') is expected
    if expected:
        assert calls[1][-2:]==['disconnect','127.0.0.1:21513']
        assert calls[2][-2:]==['connect','127.0.0.1:21513']
        assert calls[3]==calls[0]
    else:assert len(calls)==1


@pytest.mark.parametrize('port,serial',[(5037,'127.0.0.1:21513'),(5039,'physical-phone')])
def test_unowned_transport_is_rejected_before_any_command(monkeypatch,port,serial):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_capture_lab_runtime as capture
    monkeypatch.setattr(capture,'ADB_PORT',port)
    def forbidden(*args,**kwargs):raise AssertionError('Unowned transport touched')
    monkeypatch.setattr(capture,'run_captured_process',forbidden)
    with pytest.raises(ValueError,match='pinned'):capture.recover_owned_offline_transport(serial)
