from pathlib import Path
from types import SimpleNamespace
import subprocess
import pytest


def test_noninteractive_guest_shell_uses_raw_stream(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_capture_lab_runtime as capture
    calls=[]
    def command(*args):
        calls.append(args)
        return b'-N AFACELOCAL_10066\n-A OUTPUT -j AFACELOCAL_10066\n'
    monkeypatch.setattr(capture,'command',command)
    expression="su -c 'ip6tables -S AFACELOCAL_10066; ip6tables -S OUTPUT'"
    assert capture.shell(expression).endswith('-A OUTPUT -j AFACELOCAL_10066')
    assert calls==[('exec-out',expression)]


@pytest.mark.parametrize('timeouts',[1,2])
def test_read_retry_is_bounded_and_preserves_unknown_state(monkeypatch,timeouts):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_capture_lab_runtime as capture
    calls=[]
    def shell(expression):
        calls.append(expression)
        if len(calls)<=timeouts:raise subprocess.TimeoutExpired(['read'],15)
        return 'ready'
    monkeypatch.setattr(capture,'shell',shell)
    if timeouts==1:
        assert capture.read_shell('getprop sys.boot_completed')=='ready'
    else:
        with pytest.raises(subprocess.TimeoutExpired):capture.read_shell('getprop sys.boot_completed')
    assert len(calls)==2


def test_cached_version_uses_raw_transport_and_retains_validation(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_start_local_client_trial as launcher
    calls=[]
    def command(*args):
        calls.append(args)
        return b'd10310_eight_pvp_011\n'
    monkeypatch.setattr(launcher.capture,'command',command)
    assert launcher.read_cached_content_version('/storage/emulated/0/test/ver.txt')=='d10310_eight_pvp_011'
    assert calls==[('exec-out','su','-c','cat /storage/emulated/0/test/ver.txt')]


@pytest.mark.parametrize('body',[b'',b'cat: file missing\n',b'bad version'])
def test_guest_read_errors_are_not_accepted_as_versions(monkeypatch,body):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_start_local_client_trial as launcher
    monkeypatch.setattr(launcher.capture,'command',lambda *args:body)
    with pytest.raises(RuntimeError,match='version'):launcher.read_cached_content_version('/test/ver.txt')


@pytest.mark.parametrize('code,out,err',[(1,b'',b'error: device offline'),
                                     (0,b'/system/bin/sh: pidof: not found',b'')])
def test_raw_pid_transport_errors_never_report_game_exit(monkeypatch,code,out,err):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_capture_lab_runtime as capture
    monkeypatch.setattr(capture,'run_captured_process',lambda *args,**kwargs:SimpleNamespace(returncode=code,stdout=out,stderr=err))
    with pytest.raises(RuntimeError):capture.pids()
