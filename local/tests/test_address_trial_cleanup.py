"""Cleanup must work during a failed wrapper's live restart loop."""
import json
from pathlib import Path

import pytest


@pytest.mark.parametrize('already_removed', [False, True])
def test_remove_wrapper_does_not_require_stopped_game(monkeypatch, tmp_path, already_removed):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_prepare_local_address_trial as trial
    meta = tmp_path/'trial.json'
    meta.write_text(json.dumps({'created_by_this_task': True, 'property': trial.PROP,
                                'value': trial.VALUE, 'previous_value': ''}), encoding='utf8')
    monkeypatch.setattr(trial, 'META', meta)
    monkeypatch.setattr('sys.argv', ['trial', '--remove'])
    selected = []
    monkeypatch.setattr(trial.capture, 'select_memu_compat', selected.append)
    def forbidden():
        raise AssertionError('Launch-property cleanup must not require stopped game/library inspection')
    monkeypatch.setattr(trial, 'checked_library', forbidden)
    monkeypatch.setattr(trial.capture, 'pids', forbidden)
    value = ['' if already_removed else trial.VALUE]
    def shell(command):
        if command == 'getprop '+trial.PROP:
            return value[0]
        assert command == f'su -c \'setprop {trial.PROP} ""\''
        value[0] = ''
        return ''
    monkeypatch.setattr(trial.capture, 'shell', shell)
    trial.main()
    assert selected == ['compat']
    assert json.loads(meta.read_text(encoding='utf8'))['wrapper_removed_verified'] is True


def test_remove_refuses_a_wrapper_replaced_by_another_operation(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_prepare_local_address_trial as trial
    meta = tmp_path/'trial.json'
    meta.write_text(json.dumps({'created_by_this_task': True, 'property': trial.PROP,
                                'value': trial.VALUE, 'previous_value': ''}), encoding='utf8')
    monkeypatch.setattr(trial, 'META', meta)
    monkeypatch.setattr('sys.argv', ['trial', '--remove'])
    monkeypatch.setattr(trial.capture, 'select_memu_compat', lambda profile: None)
    calls = []
    def shell(command):
        calls.append(command)
        assert command == 'getprop '+trial.PROP
        return '/different/owner/wrapper'
    monkeypatch.setattr(trial.capture, 'shell', shell)
    with pytest.raises(ValueError, match='belongs to another operation'):
        trial.main()
    assert calls == ['getprop '+trial.PROP]
