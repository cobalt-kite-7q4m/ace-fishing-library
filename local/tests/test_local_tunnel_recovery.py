import io
import json
from pathlib import Path
from types import SimpleNamespace
import urllib.error

import pytest


def setup_tunnel(monkeypatch, tmp_path, rows, upstream=None):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import ac_open_local_game as launcher
    monkeypatch.setattr(launcher, 'ROOT', tmp_path)
    area = tmp_path / 'artifacts'
    run = area / 'local-environment/run-owned'
    run.mkdir(parents=True)
    (run / 'trial.json').write_text(json.dumps({
        'created_by_this_task': True, 'instance_index': 2, 'upstream': None,
        'game_pid': 15228, 'relay_port': 27634, 'server_pid': 11624,
        'lease_seconds': 0, 'service_profile_path': str(area / 'local-game/local-profile.json'),
    }), encoding='utf8')
    capture = launcher.capture
    monkeypatch.setattr(capture, 'DEST', area)
    monkeypatch.setattr(capture, 'pids', lambda: [15228])
    actions = []
    monkeypatch.setattr(capture, 'select_memu_compat', lambda profile: actions.append(('identity', profile)))

    def command(*args):
        if args == ('reverse', '--list'):
            return '\n'.join('owned ' + ' '.join(row) for row in rows).encode()
        assert args == ('reverse', 'tcp:27634', 'tcp:27634')
        assert actions[-1] == ('identity', 'local')
        actions.append(args)
        rows.append(list(args[1:]))
        return b''

    monkeypatch.setattr(capture, 'command', command)
    monkeypatch.setattr(launcher.urllib.request, 'build_opener', lambda *a: SimpleNamespace(
        open=lambda *a, **k: io.BytesIO(json.dumps({'ready': True, 'upstream': upstream}).encode())))
    return launcher, run, actions


def test_missing_owned_route_is_restored_without_touching_other_routes(monkeypatch, tmp_path):
    rows = [['tcp:15893', 'tcp:15893']]
    launcher, run, actions = setup_tunnel(monkeypatch, tmp_path, rows)
    assert launcher.ensure_local_tunnel(run, 15228) is True
    assert rows == [['tcp:15893', 'tcp:15893'], ['tcp:27634', 'tcp:27634']]
    assert actions == [('identity', 'local'), ('reverse', 'tcp:27634', 'tcp:27634')]
    assert launcher.ensure_local_tunnel(run, 15228) is False
    assert len((run / 'tunnel-recovery.jsonl').read_text(encoding='utf8').splitlines()) == 1


@pytest.mark.parametrize('rows,upstream', [
    ([['tcp:27634', 'tcp:40000']], None),
    ([], 'https://official.example/'),
])
def test_conflicting_route_or_nonlocal_service_is_preserved(monkeypatch, tmp_path, rows, upstream):
    before = [r[:] for r in rows]
    launcher, run, actions = setup_tunnel(monkeypatch, tmp_path, rows, upstream)
    with pytest.raises(RuntimeError):
        launcher.ensure_local_tunnel(run, 15228)
    assert rows == before
    assert actions == [('identity', 'local')]
    assert not (run / 'tunnel-recovery.jsonl').exists()


def test_dead_local_service_recovers_even_when_its_route_is_still_present(monkeypatch, tmp_path):
    rows = [['tcp:27634', 'tcp:27634']]
    launcher, run, actions = setup_tunnel(monkeypatch, tmp_path, rows)
    rules = tmp_path/'custom-rules.json'
    trial = json.loads((run/'trial.json').read_text())
    trial['service_rules_path'] = str(rules)
    (run/'trial.json').write_text(json.dumps(trial))
    health_calls = []

    def health(*args, **kwargs):
        health_calls.append(args[0])
        if len(health_calls) == 1:
            raise urllib.error.URLError('Local service exited')
        return io.BytesIO(b'{"ready":true,"upstream":null}')

    monkeypatch.setattr(launcher.urllib.request, 'build_opener', lambda *a: SimpleNamespace(open=health))
    monkeypatch.setattr(launcher, 'process_running', lambda pid: False)
    spawned = []

    def popen(command, **kwargs):
        spawned.append(command)
        return SimpleNamespace(pid=24160, poll=lambda: None)

    monkeypatch.setattr(launcher.subprocess, 'Popen', popen)
    assert launcher.ensure_local_tunnel(run, 15228) is True
    assert len(spawned) == 1 and actions == []
    assert spawned[0][spawned[0].index('--port') + 1] == '27634'
    assert spawned[0][spawned[0].index('--folder') + 1] == str(run)
    assert spawned[0][spawned[0].index('--profile-path') + 1] == str(
        tmp_path / 'artifacts/local-game/local-profile.json')
    assert spawned[0][spawned[0].index('--rules-path') + 1] == str(rules)
    assert json.loads((run/'trial.json').read_text())['server_pid'] == 24160
    assert json.loads((run/'service-recovery.jsonl').read_text())['game_restarted'] is False


@pytest.mark.parametrize('observable', [True, False])
def test_unresponsive_live_or_unobservable_service_cannot_start_a_duplicate(monkeypatch, tmp_path, observable):
    launcher, run, actions = setup_tunnel(monkeypatch, tmp_path, [['tcp:27634', 'tcp:27634']])
    before = (run/'trial.json').read_bytes()

    def health(*args, **kwargs):
        raise urllib.error.URLError('No response yet')

    def observe(pid):
        if not observable:
            raise OSError('Process observation unavailable')
        return True

    def popen(*args, **kwargs):
        pytest.fail('An observation failure must not start another service')

    monkeypatch.setattr(launcher.urllib.request, 'build_opener', lambda *a: SimpleNamespace(open=health))
    monkeypatch.setattr(launcher, 'process_running', observe)
    monkeypatch.setattr(launcher.subprocess, 'Popen', popen)
    with pytest.raises(RuntimeError if observable else OSError):
        launcher.ensure_local_tunnel(run, 15228)
    assert actions == [] and (run/'trial.json').read_bytes() == before
