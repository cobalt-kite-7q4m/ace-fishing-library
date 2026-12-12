from pathlib import Path
from types import SimpleNamespace
import json

import pytest


@pytest.mark.parametrize('index,name,focus,app,acts', [
    (1, 'AceFishing-Compat', 'Application Not Responding: com.android.vending', 'game', True),
    (2, 'AceFishing-Local', 'Application Not Responding: com.android.vending', 'game', False),
    (1, 'AceFishing-Compat', 'Application Not Responding: some.other.app', 'game', False),
    (1, 'AceFishing-Compat', 'Application Not Responding: com.android.vending', 'other', False),
])
def test_store_anr_recovery_requires_exact_owned_surface(monkeypatch,index,name,focus,app,acts):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_start_local_client_trial as launcher
    monkeypatch.setattr(launcher.capture, 'MEMU_INDEX', index)
    monkeypatch.setattr(launcher.capture, 'MEMU_NAME', name)
    calls=[]
    def shell(command):
        calls.append(command)
        if command=='dumpsys window windows':
            if 'am force-stop com.android.vending' in calls:
                return 'mCurrentFocus=Window{1 '+launcher.capture.PACKAGE+'/.MainActivity}'
            return ('mCurrentFocus=Window{1 '+focus+'}\n' +
                'mFocusedApp=AppWindowToken{2 '+(launcher.capture.PACKAGE if app=='game' else 'other')+'/.MainActivity}')
        assert command=='am force-stop com.android.vending'
        return ''
    monkeypatch.setattr(launcher.capture, 'shell', shell)
    assert launcher.clear_owned_store_anr() is acts
    assert ('am force-stop com.android.vending' in calls) is acts


def test_resumed_game_without_window_focus_is_not_ready(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_start_local_client_trial as launcher
    monkeypatch.setattr(launcher, 'clear_owned_store_anr', lambda: False)
    monkeypatch.setattr(launcher.time, 'monotonic', iter([0, 11]).__next__)
    calls=[]
    def shell(command):
        calls.append(command)
        return ('mResumedActivity: '+launcher.capture.PACKAGE+'/.MainActivity'
                if command=='dumpsys activity activities' else 'mCurrentFocus=Window{1 blocking.dialog}')
    monkeypatch.setattr(launcher.capture, 'shell', shell)
    assert launcher.foreground_owned_client() is False
    assert calls.count('am start -n '+launcher.capture.PACKAGE+'/.MainActivity') == 1


@pytest.mark.parametrize('returncode,pids,message', [
    (1, [1234], 'startup verification failed'),
    (0, [5678], 'SDK background process'),
    (None, [5678], 'SDK background process'),
    (None, [1234], 'still pending'),
])
def test_adapter_readback_cannot_hide_native_startup_failure(monkeypatch, returncode, pids, message):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_start_local_client_trial as launcher
    monkeypatch.setattr(launcher.capture, 'pids', lambda: pids)
    with pytest.raises(RuntimeError, match=message):
        launcher.verify_native_startup(SimpleNamespace(poll=lambda: returncode), 1234, timeout=0)


def test_startup_requires_the_successful_verifier_and_same_game(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_start_local_client_trial as launcher
    monkeypatch.setattr(launcher.capture, 'pids', lambda: [1234, 5678])
    launcher.verify_native_startup(SimpleNamespace(poll=lambda: 0), 1234, timeout=0)


@pytest.mark.parametrize('changed',[{}, {'game_pid':5678}, {'emulator_index':2},
    {'native_write_verified':False}, {'runtime_compatibility_patches_applied':False},
    {'startup_helper_return_code':1}, {'game_left_open':False}])
def test_resumed_client_requires_its_exact_completed_native_proof(monkeypatch,tmp_path,changed):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_start_local_client_trial as launcher
    data={'game_pid':1234,'emulator_index':1,'native_write_verified':True,
          'runtime_compatibility_patches_applied':True,'startup_helper_return_code':0,'game_left_open':True}
    data.update(changed)
    path=tmp_path/'result.json';path.write_text(json.dumps(data))
    if changed:
        with pytest.raises(RuntimeError,match='does not verify'):
            launcher.verify_native_resume(path,1234,1)
    else:
        launcher.verify_native_resume(path,1234,1)
