import os

import pytest
from ace_local.profile import LocalProfile
from ace_local.protocol import login_payload


def test_local_grant_consume_save_and_reload(tmp_path):
    path = tmp_path / 'local-profile.json'
    profile = LocalProfile(gold=(1 << 53) + 123, cash=123)
    first = profile.grant('LOCAL_TEST_BAIT', (1 << 33) + 7, {'LOCAL_TEST_BAIT'})
    profile.consume(first.uid, 3)
    profile.save(path)
    reopened = LocalProfile.load(path)
    second = reopened.grant('LOCAL_TEST_BAIT', 9, {'LOCAL_TEST_BAIT'})
    assert second.uid != first.uid
    reopened.save(path)
    assert login_payload(LocalProfile.load(path))['m25'] == [
        {'m1': 'LOCAL_TEST_BAIT', 'm2': (1 << 33) + 4, 'm3': '', 'm4': 1,
         'm5': 0, 'm6': [], 'm7': [], 'm8': False, 'm9': 0, 'm10': 0, 'm11': ''},
        {'m1': 'LOCAL_TEST_BAIT', 'm2': 9, 'm3': '', 'm4': 2,
         'm5': 0, 'm6': [], 'm7': [], 'm8': False, 'm9': 0, 'm10': 0, 'm11': ''}]
    assert LocalProfile.load(path).gold == (1 << 53) + 123


def test_unknown_template_or_overconsumption_preserves_state():
    profile = LocalProfile()
    with pytest.raises(ValueError):
        profile.grant('ABSENT', 3, {'LOCAL_TEST_BAIT'})
    assert profile.items == [] and profile.next_item_uid == 1
    item = profile.grant('LOCAL_TEST_BAIT', 2, {'LOCAL_TEST_BAIT'})
    with pytest.raises(ValueError):
        profile.consume(item.uid, 3)
    assert item.count == 2


def test_duplicate_or_exhausted_uids_cannot_be_saved(tmp_path):
    profile = LocalProfile()
    profile.grant('LOCAL_TEST_BAIT', 2, {'LOCAL_TEST_BAIT'})
    profile.items.append(profile.items[0])
    with pytest.raises(ValueError):
        profile.save(tmp_path / 'bad.json')
    assert not (tmp_path / 'bad.json').exists()
    profile = LocalProfile(next_item_uid=(1 << 63) - 1)
    with pytest.raises(ValueError):
        profile.grant('LOCAL_TEST_BAIT', 1, {'LOCAL_TEST_BAIT'})


def test_currency_type_and_width_validation():
    for kwargs in [{'cash': 1 << 31}, {'gold': 1 << 63}, {'cash': True}, {'gold': -1}]:
        with pytest.raises(ValueError):
            login_payload(LocalProfile(**kwargs))


def test_save_retries_windows_sharing_conflict_without_changing_existing_file(tmp_path, monkeypatch):
    path = tmp_path / 'local-profile.json'
    profile = LocalProfile(gold=2)
    profile.save(path)
    profile.gold = 3
    replace = os.replace
    delays = []

    def replace_with_reader(temporary, target):
        assert LocalProfile.load(target).gold == 2
        assert LocalProfile.load(temporary).gold == 3
        if not delays:
            error = PermissionError('Target is temporarily held by a reader')
            error.winerror = 5
            raise error
        replace(temporary, target)

    monkeypatch.setattr('ace_local.profile.os.replace', replace_with_reader)
    monkeypatch.setattr('ace_local.profile.sleep', delays.append)
    profile.save(path)
    assert LocalProfile.load(path).gold == 3
    assert delays == [0.025]
    assert list(tmp_path.iterdir()) == [path]
