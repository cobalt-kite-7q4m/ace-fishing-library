import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from ace_local.backend import LocalBackend
from ace_local.profile import LocalAccessory, LocalCatch, LocalProfile
from ace_local.accessory import AccessoryValues
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from ac_max_local_accessory import maximum_from_tables


def test_maximum_uses_breakthrough_limit_not_the_longer_stat_table(tmp_path):
    accessory, tier = maximum_from_tables([{'m1': 2400}, {'m1': 10000}],
        [{'m1': 'As_0115_01', 'm6': 2380, 'm19': 115, 'm21': 1140},
         {'m1': 'As_0116_01', 'm6': 2400, 'm19': 116, 'm21': 1150}])
    assert accessory.status_level == 116
    assert accessory.stamina == accessory.hit_rate == accessory.critical_damage == accessory.critical_chance == 2400
    profile = LocalProfile(accessory=accessory, gold=123, cash=456)
    profile.save(tmp_path / 'profile.json')
    game = LocalBackend(tmp_path / 'profile.json', {}, '123', '456')
    wire = game.dispatch({'api': 'FishingReqLogin'})['res']
    assert wire['user_status_grade'] == accessory.wire(profile.user_uid)
    assert (wire['gold'], wire['cash']) == (123, 456)
    reopened = LocalProfile.load(game.path)
    assert reopened.accessory == accessory
    assert tier['m1'] == 'As_0116_01'


def test_invalid_accessory_rejected_and_old_profiles_preserved(tmp_path):
    path = tmp_path / 'profile.json'
    game = LocalBackend(path, {}, '123', '456')
    raw = json.loads(path.read_text(encoding='utf8'))
    raw.pop('accessory')
    path.write_text(json.dumps(raw), encoding='utf8')
    assert LocalProfile.load(path).accessory is None
    assert 'user_status_grade' not in game.dispatch({'api': 'FishingReqLogin'})['res']
    for value in (LocalAccessory(status_level=117), LocalAccessory(hit_rate=2401), LocalAccessory(stamina=True)):
        with pytest.raises(ValueError):
            value.validate()


def test_native_combat_units_include_breakthrough_bonus_and_preserve_stamina_units(tmp_path):
    table = tmp_path / 'accessory.json'
    table.write_text(json.dumps({'ItemAccData': [{'m19': 116, 'm6': 2400, 'm21': 1150}],
        'AccessoryData': [{'m1': 3550, 'm2': 319510, 'm3': 71580, 'm4': 329410, 'm5': 178150}]}), encoding='utf8')
    rules = AccessoryValues([table])
    accessory = LocalAccessory(116, 2400, 2400, 2400, 2400)
    expected = {'critical_damage': 31.951, 'critical_chance': 7.158,
                'hit_rate': 32.941, 'stamina': 178150.0}
    assert rules.combat(accessory) == expected
    assert rules.combat(None) is None
    references = tmp_path / 'references'
    references.mkdir()
    (references / 'FishingReqFish2.json').write_text(json.dumps({'result': {'code': 100}, 'res': {
        'fish_id': 'Fi_0002_01', 'fish_len': .08, 'fish_grade': 4, 'fish_gold': 40, 'fish_exp': 8,
        'user_status_value': {'stamina': 100}}}), encoding='utf8')
    profile = LocalProfile(accessory=accessory)
    profile.save(tmp_path / 'profile.json')
    game = LocalBackend(tmp_path / 'profile.json', {}, '123', '456',
        {'item_table_paths': [str(table)], 'reference_folder': str(references)})
    request = {'api': 'FishingReqFish2', 'map_id': 'M_0001_01'}
    assert game.dispatch(request)['res']['user_status_value'] == expected
    assert game.dispatch(request)['res']['user_status_value'] == expected


def test_accessory_upgrade_breakthrough_limits_and_retries(tmp_path):
    table = tmp_path / 'accessory.json'
    table.write_text(json.dumps({
        'ItemAccData': [{'m19': 1, 'm6': 3, 'm21': 0}, {'m19': 2, 'm6': 5, 'm21': 2}],
        'AccessoryData': [{'m1': i, 'm2': i * 100, 'm3': i * 200, 'm4': i * 300, 'm5': i * 400}
                          for i in range(1, 8)],
    }), encoding='utf8')
    path = tmp_path / 'profile.json'
    config = {'item_table_paths': [str(table)]}
    game = LocalBackend(path, {}, '123', '456', config)
    game.set_resources({'gold': 10, 'pearl_flour': 20})
    single = {'api': 'FishingReqUpgradeUserStatus', 'stat_type': 1, 'next_grade': 2}
    multi = {'api': 'FishingReqUpgradeUserStatusMulti', 'stat_type': 4, 'cur_grade': 1, 'upgrade_count': 2}
    assert game.dispatch(single)['res']['user_status_grade']['critical_damage'] == 2
    assert game.dispatch(multi)['res']['user_status_grade']['stamina'] == 3
    assert game.dispatch(multi)['res']['left_count'] == 0

    before = path.read_bytes()
    with pytest.raises(ValueError):
        game.dispatch(dict(multi, cur_grade=3, upgrade_count=1))
    assert path.read_bytes() == before

    breakthrough = {'api': 'FishingReqUpgradeAccLevel', 'level_status': 1}
    assert game.dispatch(breakthrough)['res']['level_status'] == 2
    game = LocalBackend(path, {}, '123', '456', config)
    assert game.dispatch(breakthrough)['res']['level_status'] == 2
    after = game.dispatch(dict(multi, cur_grade=3, upgrade_count=2))['res']
    assert after['user_status_grade']['stamina'] == 5
    assert (after['gold'], after['pearl_flour']) == (10, 20)
    assert game.accessory_values.combat(game.profile.accessory)['stamina'] == 2800
    with pytest.raises(ValueError):
        game.dispatch(dict(breakthrough, level_status=2))
    assert LocalProfile.load(path).accessory == game.profile.accessory


def test_growth_quest_claim_populates_native_material_inventory_once(tmp_path):
    table = tmp_path / 'growth.json'
    row = {'m1': 'GQ_01_01_3', 'm2': 'M_0001_02', 'm4': 1,
           'm5': 'Ma_0001_01', 'm6': 'Ma_0002_01', 'm7': 10, 'm8': 3,
           'm9': '1,M_0001_02', 'm10': 1}
    table.write_text(json.dumps({'GrowthQuest_List': [row], 'LevelData': [
        {'m1': 1, 'm5': 0, 'm2': 1142}, {'m1': 6, 'm5': 1142, 'm2': 1673}]}), encoding='utf8')
    path = tmp_path / 'profile.json'
    catalog = {'Ma_0001_01': {'ItemMaterialData'}, 'Ma_0002_01': {'ItemMaterialData'}}
    config = {'progression_table_paths': [str(table)]}
    game = LocalBackend(path, catalog, '123', '456', config)
    game.regional_fish = SimpleNamespace(map_levels={'M_0001_02': 6})
    claim = {'api': 'FishingReqGrowthQuestReward', 'chapter': 1, 'quest_id': row['m1']}
    info = {'api': 'FishingReqRenewalQuestInfo'}
    login = {'api': 'FishingReqLogin'}
    assert game.dispatch(info)['res']['growth_quest_list'][0]['quest_list'][0]['reward'] == 1
    with pytest.raises(ValueError, match='unavailable'):
        game.dispatch(claim)
    profile = LocalProfile.load(path)
    profile.experience = 1142
    profile.save(path)
    assert game.dispatch(info)['res']['growth_quest_list'][0]['quest_list'][0]['reward'] == 2
    with pytest.raises(ValueError, match='Unknown growth quest'):
        game.dispatch(dict(claim, chapter=2))
    before = path.read_bytes()
    missing_material = game.catalog.pop('Ma_0002_01')
    with pytest.raises(ValueError):
        game.dispatch(claim)
    assert path.read_bytes() == before
    game.catalog['Ma_0002_01'] = missing_material
    claimed = game.dispatch(claim)['res']
    assert {item['id']: item['count'] for item in claimed['reward_item_list']} == {
        'Ma_0001_01': 10, 'Ma_0002_01': 3}
    assert claimed['quest_list'] == [{'quest_id': row['m1'], 'count': 1, 'reward': 3}]

    game = LocalBackend(path, catalog, '123', '456', config)
    assert game.dispatch(claim)['res']['reward_item_list'] == []
    wire = game.dispatch(login)['res']
    assert wire['material_slot_size_max'] == 50
    assert wire['item_list'] == []
    assert [(item['item_uid'], item['item_count']) for item in wire['material_item_list']] == [
        (item['uid'], item['count']) for item in claimed['reward_item_list']]


def test_material_quests_recognize_caught_fish_in_the_source_map_and_completed_breakthrough(tmp_path):
    table = tmp_path / 'growth.json'
    reward = {'m4': 1, 'm5': 'Ma_0001_01', 'm6': 'Ma_0002_01', 'm7': 20, 'm8': 4, 'm10': 2}
    tier_quest, fish_quest = 'GQ_02_01_2', 'GQ_02_01_3'
    table.write_text(json.dumps({'GrowthQuest_List': [
        dict(reward, m1=tier_quest, m2='1', m9='28'),
        dict(reward, m1=fish_quest, m2='Fi_0096_01', m9='1,M_0002_01')],
        'ItemAccData': [{'m19': 1, 'm6': 3, 'm21': 0}, {'m19': 2, 'm6': 5, 'm21': 0}],
        'AccessoryData': [{'m1': 1, 'm2': 1, 'm3': 1, 'm4': 1, 'm5': 1}]}), encoding='utf8')
    path = tmp_path / 'profile.json'
    config = {'item_table_paths': [str(table)]}
    catalog = {'Ma_0001_01': {'ItemMaterialData'}, 'Ma_0002_01': {'ItemMaterialData'}}
    game = LocalBackend(path, catalog, '123', '456', config)

    def states():
        reply = game.dispatch({'api': 'FishingReqRenewalQuestInfo'})['res']
        return {row['quest_id']: row['reward'] for row in reply['growth_quest_list'][0]['quest_list']}

    assert states() == {tier_quest: 1, fish_quest: 1}
    profile = LocalProfile.load(path)
    profile.next_cast_id = 2
    profile.current_cast = LocalCatch(1, 'M_0002_04', 'Fi_0096_01', .6, 1, 1, 1)
    profile.save(path)
    landing = {'api': 'FishingReqFishLandingSuccess', 'fish_id': 'Fi_0096_01'}
    game.dispatch(landing)
    assert states()[fish_quest] == 1

    profile = LocalProfile.load(path)
    profile.next_cast_id = 3
    profile.current_cast = LocalCatch(2, 'M_0002_01', 'Fi_0096_01', .6, 1, 1, 1)
    profile.save(path)
    assert states()[fish_quest] == 1
    game.dispatch(landing)
    game.dispatch(landing)
    game.dispatch({'api': 'FishingReqUpgradeAccLevel', 'level_status': 1})
    assert states() == {tier_quest: 2, fish_quest: 2}

    profile = LocalProfile.load(path)
    assert profile.growth_quest_catches == ['M_0002_01:Fi_0096_01']
    profile.current_cast = None  # Quest progress survives eviction from recent catch history.
    profile.save(path)
    game = LocalBackend(path, catalog, '123', '456', config)
    assert states() == {tier_quest: 2, fish_quest: 2}
    claim = {'api': 'FishingReqGrowthQuestReward', 'chapter': 2, 'quest_id': fish_quest}
    assert game.dispatch(claim)['res']['reward_item_list'][0]['count'] == 20
    assert states()[fish_quest] == 3


def test_box_choices_and_catch_retries_keep_absolute_inventory_after_restart(tmp_path):
    box_id, material, crystal = 'PB_1001_02', 'Ma_0005_01', 'Ie_9993_02'
    table = tmp_path / 'boxes.json'
    table.write_text(json.dumps({
        'AceCommonData': [{'m2': 'AccBoxPopupList', 'm3': box_id}],
        'ItemEtcData': [{'m2': box_id, 'm56': 'PB_0001_02'}],
        'ItemRandomBoxData': [{'m1': 'PB_0001_02', 'm5': 10006, 'm7': True}],
        'ItemRandomListData': [{'m1': 10006, 'm4': material, 'm6': 30, 'm7': 30},
                               {'m1': 10006, 'm4': crystal, 'm6': 600, 'm7': 600}],
    }), encoding='utf8')
    path = tmp_path / 'profile.json'
    config = {'item_table_paths': [str(table)]}
    catalog = {box_id: {'ItemEtcData'}, material: {'ItemMaterialData'}}
    profile = LocalProfile(accessory=LocalAccessory(status_level=106))
    profile.next_cast_id = 2
    profile.current_cast = LocalCatch(1, 'M_0001_01', 'Fi_0001_01', .08, 1, 1, 1, status='landed')
    profile.save(path)
    game = LocalBackend(path, catalog, '123', '456', config)
    sale = {'api': 'FishingReqFishReward2', 'map_id': 'M_0001_01', 'fish_id': 'Fi_0001_01',
            'fish_len': .08, 'fish_grade': 1, 'reward_action': 2}
    first = game.dispatch(sale, request_key='a' * 64)['res']['reward_item_list'][0]
    assert first['id'] == box_id and first['count'] == 1
    assert game.dispatch(sale, request_key='a' * 64)['res']['reward_item_list'] == [first]
    uid = first['uid']
    purchase = game.dispatch({'api': 'FishingReqBuyCashItem', 'action': 'BUY_ITEM',
                              'item_id': box_id, 'item_uid': uid, 'item_count': 1})['res']
    assert purchase['item_count'] == 2

    pick = {'api': 'FishingReqOpenRandomBox', 'open_item_uid': uid,
            'open_count': 1, 'pick_item_id': material}
    before = path.read_bytes()
    with pytest.raises(ValueError):
        game.dispatch(dict(pick, pick_item_id='Ma_0006_01'))
    with pytest.raises(ValueError):
        game.dispatch(dict(pick, open_count=3))
    assert path.read_bytes() == before

    opened = game.dispatch(pick, request_key='b' * 64)['res']
    assert opened['box_item_data']['count'] == 1
    assert opened['reward_item_list'][0]['count'] == 30
    crystal_pick = dict(pick, pick_item_id=crystal)
    final = game.dispatch(crystal_pick, request_key='c' * 64)['res']
    assert final['box_item_data']['action'] == 'delete'
    assert final['pearl_crystal'] == final['add_pearl_crystal'] == 600

    game = LocalBackend(path, catalog, '123', '456', config)
    replay = game.dispatch(pick, request_key='b' * 64)['res']
    assert replay['box_item_data']['action'] == 'delete'
    assert replay['reward_item_list'][0]['count'] == 30
    assert not game.dispatch(sale, request_key='a' * 64)['res']['reward_item_list']
    assert game.dispatch(crystal_pick, request_key='c' * 64)['res']['add_pearl_crystal'] == 0
    login = game.dispatch({'api': 'FishingReqLogin'})['res']
    assert login['pearl_crystal'] == 600
    assert login['material_item_list'][0]['item_count'] == 30
    assert login['item_list'] == []
