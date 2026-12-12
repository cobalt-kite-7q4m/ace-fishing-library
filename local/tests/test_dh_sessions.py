import pytest
from ace_local import dh


def test_active_session_survives_half_hour_but_idle_session_expires(monkeypatch):
    now=[100.0]
    monkeypatch.setattr(dh.time,'monotonic',lambda:now[0])
    sessions=dh.Sessions()
    item=sessions.begin()
    for _ in range(12):
        now[0]+=300
        assert sessions.get(item.device_id) is item
    assert now[0]-item.created>1800
    now[0]+=1800
    with pytest.raises(ValueError,match='expired'):
        sessions.get(item.device_id)
    sessions.begin()
    assert item.device_id not in sessions.items


def test_checkpoint_recovers_negotiated_session_across_process_clock_reset(monkeypatch, tmp_path):
    clock = {'monotonic': 100.0, 'wall': 1000.0}
    monkeypatch.setattr(dh.time, 'monotonic', lambda: clock['monotonic'])
    monkeypatch.setattr(dh.time, 'time', lambda: clock['wall'])
    sessions = dh.Sessions()
    item = sessions.begin()
    sessions.complete(item.device_id, dh.public_key(17))
    item.master_secret = item.secret + '1234567890'
    clock['monotonic'] += 60
    sessions.get(item.device_id)
    clock['monotonic'] += 5
    path, profile = tmp_path / 'sessions.private.json', tmp_path / 'profile.json'
    sessions.save(path, profile)

    clock.update(monotonic=7.0, wall=1009.0)
    restored = dh.Sessions.load(path, profile)
    resumed = restored.items[item.device_id]
    assert resumed.public == item.public
    assert resumed.secret == item.secret and resumed.master_secret == item.master_secret
    assert resumed.created == clock['monotonic'] - 74
    assert resumed.last_used == clock['monotonic'] - 14
    assert restored.get(item.device_id) is resumed
    assert restored.complete(item.device_id, dh.public_key(17)) is resumed
    assert resumed.master_secret == item.master_secret
    with pytest.raises(ValueError, match='different peer'):
        restored.complete(item.device_id, dh.public_key(19))
    clock['monotonic'] += 1800
    with pytest.raises(ValueError, match='expired'):
        restored.get(item.device_id)
    clock['wall'] = 3000.0
    assert dh.Sessions.load(path, profile).items == {}


def test_checkpoint_rejects_another_profile_and_clock_rollback_expires_sessions(monkeypatch, tmp_path):
    sessions = dh.Sessions()
    item = sessions.begin()
    profile = tmp_path / 'profile.json'
    path = tmp_path / 'sessions.private.json'
    sessions.save(path, profile)
    with pytest.raises(ValueError, match='checkpoint'):
        dh.Sessions.load(path, tmp_path / 'another-profile.json')
    old_wall = dh.time.time()
    monkeypatch.setattr(dh.time, 'time', lambda: old_wall - 60)
    assert dh.Sessions.load(path, profile).items == {}
