"""Service continuation must reject stale PIDs and unrelated command lines."""
from pathlib import Path
import subprocess
import sys

import psutil
import pytest


def test_inspect_real_service_process_without_wmi(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import ac_start_local_client_trial as launcher
    monkeypatch.setattr(launcher, 'ROOT', tmp_path)
    script = tmp_path / 'scripts/ac_local_backend_server.py'
    script.parent.mkdir()
    script.write_text('import sys\nprint("ready",flush=True)\nsys.stdin.read()\n')
    folder = tmp_path / 'run-with-spaces'
    profile = tmp_path / '独立存档.json'
    child = subprocess.Popen([sys.executable, '-u', str(script), '--folder', str(folder),
                              '--profile-path', str(profile)], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == 'ready'
        launcher.verify_retained_service(child.pid, folder, profile)
        with pytest.raises(RuntimeError, match='path does not match'):
            launcher.verify_retained_service(child.pid, folder / 'another', profile)
        with pytest.raises(RuntimeError, match='path does not match'):
            launcher.verify_retained_service(child.pid, folder, profile.with_name('other.json'))
    finally:
        child.communicate('', timeout=10)
    with pytest.raises(RuntimeError, match='cannot be inspected|process ended'):
        launcher.verify_retained_service(child.pid, folder, profile)


@pytest.mark.parametrize('variant', ['payload', 'missing-profile', 'duplicate-folder'])
def test_reject_unrelated_or_ambiguous_service(monkeypatch, tmp_path, variant):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import ac_start_local_client_trial as launcher
    from types import SimpleNamespace
    script = str(launcher.ROOT / 'scripts/ac_local_backend_server.py')
    args = [sys.executable, '-u', script, '--folder', str(tmp_path),
            '--profile-path', str(tmp_path / 'save.json')]
    if variant == 'payload': args[1:2] = ['-c', 'print(1)']
    elif variant == 'missing-profile': args = args[:-2]
    else: args += ['--folder', str(tmp_path)]
    monkeypatch.setattr(psutil, 'Process', lambda _: SimpleNamespace(
        cmdline=lambda: args, is_running=lambda: True))
    with pytest.raises(RuntimeError, match='different entry point|arguments do not match'):
        launcher.verify_retained_service(1234, tmp_path, tmp_path / 'save.json')


def test_access_denied_is_not_a_live_service(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import ac_start_local_client_trial as launcher
    def denied(_): raise psutil.AccessDenied(1234)
    monkeypatch.setattr(psutil, 'Process', denied)
    with pytest.raises(RuntimeError, match='cannot be inspected'):
        launcher.verify_retained_service(1234, tmp_path, tmp_path / 'save.json')
