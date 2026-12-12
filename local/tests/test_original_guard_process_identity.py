from pathlib import Path

import pytest


@pytest.mark.parametrize('owned,original,expected',[([5043,5291],None,5043),
                                                   ([5043,5291],5043,5043),
                                                   ([4000,5043,5291],5043,5043)])
def test_guard_verifier_keeps_first_original_process(monkeypatch,owned,original,expected):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    from ac_start_environment_trial import require_original_pid
    assert require_original_pid(owned,original)==expected


@pytest.mark.parametrize('owned',[[],[5291,5292]])
def test_background_service_cannot_make_dead_client_pass(monkeypatch,owned):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    from ac_start_environment_trial import require_original_pid
    with pytest.raises(RuntimeError,match='background process'):require_original_pid(owned,5043)
