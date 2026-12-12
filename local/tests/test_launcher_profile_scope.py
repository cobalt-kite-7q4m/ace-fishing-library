import json
from pathlib import Path

import pytest


@pytest.fixture
def launcher(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import ac_open_local_game as app
    for name in ('PROFILE', 'INSTANCE_INDEX', 'INSTANCE_NAME', 'RUN_AREA', 'STATE',
                 'REQUEST', 'STOP', 'STATUS', 'PROFILE_PATH', 'RULES_PATH'):
        monkeypatch.setattr(app, name, getattr(app, name))
    monkeypatch.setattr(app, 'ROOT', tmp_path)
    monkeypatch.setattr(app.capture, 'DEST', tmp_path/'artifacts')
    return app


def test_compat_launcher_uses_separate_state_run_and_explicit_save(launcher, tmp_path):
    save = tmp_path/'artifacts/local-game/deep.json'
    launcher.configure_launcher('compat', save)
    assert launcher.INSTANCE_INDEX == 1 and launcher.INSTANCE_NAME == 'AceFishing-Compat'
    assert launcher.STATE == tmp_path/'.cache/local-launcher-compat'
    assert launcher.STOP != tmp_path/'.cache/local-launcher/stop.request'
    assert launcher.run_pointer() == tmp_path/'artifacts/local-environment-compat/latest-run.json'
    assert launcher.launch_options() == ['--profile', 'compat', '--profile-path', str(save.resolve())]


def test_legacy_launcher_defaults_keep_existing_instance_and_save_selection(launcher, tmp_path):
    launcher.configure_launcher()
    assert launcher.INSTANCE_INDEX == 2 and launcher.INSTANCE_NAME == 'AceFishing-Local'
    assert launcher.STATE == tmp_path/'.cache/local-launcher'
    assert launcher.run_pointer() == tmp_path/'artifacts/local-environment/latest-run.json'
    assert launcher.launch_options() == ['--profile', 'local']


@pytest.mark.parametrize('profile,path', [('official', None), ('compat', 'outside.json'),
                                         ('compat', 'artifacts/local-game/progress.txt')])
def test_invalid_launcher_scope_does_not_replace_active_configuration(launcher, tmp_path, profile, path):
    launcher.configure_launcher('local')
    previous = launcher.launch_options(), launcher.STATE
    with pytest.raises(ValueError):
        launcher.configure_launcher(profile, tmp_path/path if path else None)
    assert (launcher.launch_options(), launcher.STATE) == previous


def test_compat_route_recovery_cannot_accept_another_instances_trial(launcher, monkeypatch, tmp_path):
    launcher.configure_launcher('compat')
    run = tmp_path/'artifacts/local-environment-compat/run-test'
    run.mkdir(parents=True)
    (run/'trial.json').write_text(json.dumps({'created_by_this_task': True, 'instance_index': 2,
        'upstream': None, 'game_pid': 123, 'relay_port': 40000}), encoding='utf8')
    monkeypatch.setattr(launcher.capture, 'pids', lambda: [123])
    monkeypatch.setattr(launcher.capture, 'command', lambda *args: pytest.fail('No cross-instance mutation'))
    with pytest.raises(ValueError, match='ownership'):
        launcher.ensure_local_tunnel(run, 123)


def test_compat_route_recovery_preserves_other_forwardings(launcher, monkeypatch, tmp_path):
    launcher.configure_launcher('compat')
    run = tmp_path/'artifacts/local-environment-compat/run-test'
    run.mkdir(parents=True)
    (run/'trial.json').write_text(json.dumps({'created_by_this_task': True, 'instance_index': 1,
        'upstream': None, 'game_pid': 123, 'relay_port': 40000}), encoding='utf8')
    monkeypatch.setattr(launcher.capture, 'pids', lambda: [123])
    actions = []
    rows = ['other tcp:33000 tcp:33000']
    monkeypatch.setattr(launcher.capture, 'select_memu_compat', lambda p: actions.append(('identity', p)))
    monkeypatch.setattr(launcher, 'ensure_local_service', lambda *args: False)
    def command(*args):
        if args == ('reverse', '--list'):
            return '\n'.join(rows).encode()
        actions.append(args)
        rows.append('compat tcp:40000 tcp:40000')
        return b''
    monkeypatch.setattr(launcher.capture, 'command', command)
    assert launcher.ensure_local_tunnel(run, 123)
    assert rows[0] == 'other tcp:33000 tcp:33000'
    assert actions == [('identity', 'compat'), ('reverse', 'tcp:40000', 'tcp:40000')]
    assert not launcher.ensure_local_tunnel(run, 123)
