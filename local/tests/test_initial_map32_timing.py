from pathlib import Path
import pytest


@pytest.mark.parametrize('fails',[False,True])
def test_early_mapping_trial_always_resumes_same_game(monkeypatch,fails):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_initial_map32_trial as trial
    events=[]
    def shell(command):
        events.append(command)
        return 'State:\tT (stopped)\nTracerPid:\t0' if 'kill -STOP' in command else ''
    monkeypatch.setattr(trial.capture,'shell',shell)
    def apply(pid):
        events.append(('apply',pid))
        if fails:raise RuntimeError('source mismatch')
        return ['verified']
    monkeypatch.setattr(trial,'apply_to_paused_game',apply)
    if fails:
        with pytest.raises(RuntimeError,match='source mismatch'):trial.apply_before_image_loading(1234)
    else:assert trial.apply_before_image_loading(1234)==['verified']
    assert events[0].startswith('su -c "kill -STOP 1234; ')
    assert events[1:]==[('apply',1234),'su -c "kill -CONT 1234"']


@pytest.mark.parametrize('status',['State:\tS (sleeping)\nTracerPid:\t1235',
                                  'State:\tt (tracing stop)\nTracerPid:\t1235',''])
def test_mapping_write_is_refused_unless_stop_is_proven(monkeypatch,status):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_initial_map32_trial as trial
    calls=[]
    monkeypatch.setattr(trial.capture,'shell',lambda command:calls.append(command) or status)
    def forbidden(pid):raise AssertionError('Do not write executable pages in a running or traced process')
    monkeypatch.setattr(trial,'apply_to_paused_game',forbidden)
    with pytest.raises(RuntimeError,match='confirmed stopped'):trial.apply_before_image_loading(1234)
    assert calls[-1]=='su -c "kill -CONT 1234"'


def test_stop_observation_timeout_still_attempts_resume(monkeypatch):
    import subprocess
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_initial_map32_trial as trial
    calls=[]
    def shell(command):
        calls.append(command)
        if 'kill -STOP' in command:raise subprocess.TimeoutExpired(['status'],15)
        return ''
    monkeypatch.setattr(trial.capture,'shell',shell)
    with pytest.raises(subprocess.TimeoutExpired):trial.apply_before_image_loading(1234)
    assert calls[-1]=='su -c "kill -CONT 1234"'
