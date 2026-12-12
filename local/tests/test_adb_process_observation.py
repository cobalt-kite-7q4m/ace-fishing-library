from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.mark.parametrize('returncode,stdout,stderr,expected', [
    (0, b'15228 15464 15468\n', b'', [15228, 15464, 15468]),
    (1, b'', b'', []),
])
def test_missing_package_is_distinct_from_a_transport_failure(monkeypatch, returncode, stdout, stderr, expected):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import ac_capture_lab_runtime as capture
    monkeypatch.setattr(capture, 'run_captured_process', lambda *a, **k: SimpleNamespace(
        returncode=returncode, stdout=stdout, stderr=stderr))
    assert capture.pids() == expected


@pytest.mark.parametrize('returncode,stdout,stderr', [
    (1, b'', b'adb.exe: device offline'),
    (2, b'', b''),
    (0, b'not a process list', b''),
])
def test_uncertain_observation_cannot_be_reported_as_game_stopped(monkeypatch, returncode, stdout, stderr):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import ac_capture_lab_runtime as capture
    monkeypatch.setattr(capture, 'run_captured_process', lambda *a, **k: SimpleNamespace(
        returncode=returncode, stdout=stdout, stderr=stderr))
    with pytest.raises(RuntimeError, match='unknown'):
        capture.pids()
