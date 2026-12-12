from pathlib import Path
from types import SimpleNamespace
import subprocess

import pytest


def test_transient_pid_query_timeout_rechecks_same_device(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_capture_lab_runtime as capture
    calls=[]
    def run(command,**kwargs):
        calls.append(command)
        if len(calls)==1:raise subprocess.TimeoutExpired(command,10)
        return SimpleNamespace(returncode=0,stdout=b'1234\n',stderr=b'')
    monkeypatch.setattr(capture,'run_captured_process',run)
    assert capture.pids()==[1234]
    assert calls[0]==calls[1]


def test_repeated_pid_timeouts_are_unknown_not_an_empty_process_list(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_capture_lab_runtime as capture
    calls=[]
    def run(command,**kwargs):
        calls.append(command)
        raise subprocess.TimeoutExpired(command,10)
    monkeypatch.setattr(capture,'run_captured_process',run)
    with pytest.raises(subprocess.TimeoutExpired):capture.pids()
    assert len(calls)==2


@pytest.mark.parametrize('script',['ac_start_local_client_trial','ac_launch_repaired_client'])
def test_mapping_trial_rejects_other_instance_before_any_device_action(monkeypatch,script):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    module=__import__(script)
    monkeypatch.setattr('sys.argv',[script,'--profile','local','--initial-image-map32-trial'])
    def forbidden(*args,**kwargs):raise AssertionError('Other instance touched')
    monkeypatch.setattr(module.capture,'select_memu_compat',forbidden)
    with pytest.raises(ValueError,match='compatibility'):module.main()
