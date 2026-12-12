import json
from pathlib import Path
import sqlite3
import subprocess
import sys


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/local_rare_catch.py'


def run(save, *args, expected=0):
    result = subprocess.run(
        # This CLI uses only the standard library; avoid the venv redirector's
        # extra process when checking independent-process persistence.
        [sys._base_executable, '-X', 'utf8', str(SCRIPT), '--db', str(save), *map(str, args)],
        encoding='utf-8', capture_output=True, check=False, timeout=30,
    )
    assert result.returncode == expected, result.stderr
    return json.loads(result.stdout if not expected else result.stderr)


def test_landing_reward_and_fish_survive_process_exit(tmp_path):
    save = tmp_path / 'rare.sqlite'
    fish = run(save, 'hook')['id']
    premature = run(save, 'keep', fish, expected=2)
    assert premature['error'] == 'landing_required'
    assert '先模拟上岸' in premature['message']
    assert run(save, 'status')['landed'] == 0

    run(save, 'land', fish)
    assert run(save, 'land', fish)['already_applied'] is True
    status = run(save, 'status')
    assert status['landed'] == 1 and status['pending_rewards'] == [fish]
    assert status['tank']['fish'] == []

    run(save, 'keep', fish)
    assert run(save, 'keep', fish)['already_applied'] is True
    assert run(save, 'exchange', fish, expected=2)['error'] == 'invalid_transition'
    status = run(save, 'status')
    assert status['pending_rewards'] == [] and status['keepsakes'] == 0
    assert [(row['id'], row['state']) for row in status['tank']['fish']] == [(fish, 'kept')]


def test_full_tank_keeps_pending_reward_and_escape_yields_nothing(tmp_path):
    save = tmp_path / 'rare.sqlite'
    fish = [run(save, 'hook')['id'] for _ in range(4)]
    for catch in fish[:2]:
        run(save, 'land', catch)
        run(save, 'keep', catch)
    run(save, 'land', fish[2])
    error = run(save, 'keep', fish[2], expected=2)
    assert error['error'] == 'tank_full' and '仍待领奖' in error['message']
    assert run(save, 'status')['pending_rewards'] == [fish[2]]
    run(save, 'exchange', fish[2])
    assert run(save, 'exchange', fish[2])['already_applied'] is True
    run(save, 'escape', fish[3])
    assert run(save, 'land', fish[3], expected=2)['error'] == 'invalid_transition'
    status = run(save, 'status')
    assert status['landed'] == 3
    assert len(status['tank']['fish']) == 2
    assert status['pending_rewards'] == [] and status['keepsakes'] == 1


def test_refuses_an_unrelated_save(tmp_path):
    save = tmp_path / 'other.sqlite'
    with sqlite3.connect(save) as db:
        db.execute('CREATE TABLE existing (body TEXT)')
        db.execute("INSERT INTO existing VALUES ('keep me')")
    before = save.read_bytes()
    assert run(save, 'hook', expected=2)['error'] == 'wrong_save'
    assert save.read_bytes() == before
