import json

import pytest

from ace_local.backend import LocalBackend, login_wire_fields
from ace_local.profile import LocalProfile


def test_requested_level_333_and_large_experience_survive_reload(tmp_path):
    profile = LocalProfile(level=333, experience=2961933612)
    path = tmp_path / 'profile.json'
    profile.save(path)
    game = LocalBackend(path, {}, '123', '456')
    fields = game.full_login_wire()
    assert fields['level'] == 333
    assert fields['exp'] == 2961933612
    assert LocalProfile.load(path).level == 333


def test_unset_level_preserves_imported_schema_and_out_of_table_level_is_rejected():
    assert 'level' not in login_wire_fields(LocalProfile())
    for level in (0, True, 349):
        with pytest.raises(ValueError):
            LocalProfile(level=level).validate()


def test_catch_level_up_and_derived_login_survive_restart(tmp_path):
    path = tmp_path / 'profile.json'
    LocalProfile(experience=70).save(path)
    source = tmp_path / 'levels.json'
    source.write_text(json.dumps({'LevelData': [
        {'m1': 1, 'm5': '0', 'm2': '73'}, {'m1': 2, 'm5': '73', 'm2': '183'},
    ]}), encoding='utf-8')
    (tmp_path / 'FishingReqLogin.json').write_text(json.dumps({'res': {'level': 99}}), encoding='utf-8')
    (tmp_path / 'FishingReqFish2.json').write_text(json.dumps({'res': {
        'fish_id': 'Fi_0002_01', 'fish_len': .08, 'fish_grade': 4, 'fish_gold': 40, 'fish_exp': 8,
    }}), encoding='utf-8')
    config = {'progression_table_paths': [str(source)], 'reference_folder': str(tmp_path)}
    game = LocalBackend(path, {}, '123', '456', config)
    assert game.dispatch({'api': 'FishingReqLogin'})['res']['level'] == 1
    game.dispatch({'api': 'FishingReqFish2', 'map_id': 'M_0001_01'})
    fish = {'map_id': 'M_0001_01', 'fish_id': 'Fi_0002_01', 'fish_len': .08, 'fish_grade': 4}
    game.dispatch({'api': 'FishingReqFishLandingSuccess', **fish})
    sell = {'api': 'FishingReqFishReward2', 'reward_action': 2, **fish}
    reward = game.dispatch(sell)
    assert reward['res']['exp'] == 78 and reward['res']['change_level'] is True
    assert {key: reward['res'][key] for key in ('energy','max_energy','add_energy','energy_left_time')} == {
        'energy': 15, 'max_energy': 15, 'add_energy': 0, 'energy_left_time': 0}
    reopened = LocalBackend(path, {}, '123', '456', config)
    assert reopened.dispatch({'api': 'FishingReqLogin'})['res']['level'] == 2
    assert reopened.dispatch(sell) == reward
    assert LocalProfile.load(path).experience == 78
