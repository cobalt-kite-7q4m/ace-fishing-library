from pathlib import Path
import subprocess

import pytest


@pytest.mark.parametrize('timeout_at',[None,'maps','probe'])
def test_process_cannot_run_between_snapshot_and_probe(monkeypatch,tmp_path,timeout_at):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_start_environment_trial as startup
    monkeypatch.setattr(startup,'STAGE',tmp_path)
    stopped=set()
    calls=[]
    def shell(expression):
        calls.append(expression)
        if 'kill -STOP' in expression:stopped.update([1234,5678])
        else:
            assert expression=='su -c "kill -CONT 1234"'
            stopped.discard(1234)
        return ''
    def maps(pid):
        assert pid in stopped
        if timeout_at=='maps':raise subprocess.TimeoutExpired(['maps'],15)
        return 'snapshot',[{'start':4096,'end':8192,'permissions':'rw-p','path':'[anon:dalvik-large object space]'}]
    def command(*args,**kwargs):
        assert 1234 in stopped
        if args[0]=='push':
            assert Path(args[1]).read_text()=='1000 1000 0\n'
            return b''
        assert args[0]=='exec-out'
        if timeout_at=='probe':raise subprocess.TimeoutExpired(['probe'],15)
        return b'{"matched":false}\n'
    monkeypatch.setattr(startup,'shell',shell)
    monkeypatch.setattr(startup,'maps',maps)
    monkeypatch.setattr(startup,'command',command)
    monkeypatch.setattr(startup,'pids',lambda:[1234])
    paused=[]
    def run():return startup.probe_guard_snapshot(1234,[1234,5678],no_pause=False,folder=tmp_path,
                                                 attempt_index=0,mode='',paused=paused)
    if timeout_at:
        with pytest.raises(subprocess.TimeoutExpired):run()
    else:
        assert run()['probe']==[{'matched':False}]
    assert paused==[]
    assert 1234 not in stopped
    assert calls==['su -c "kill -STOP 1234 5678"','su -c "kill -CONT 1234"']
