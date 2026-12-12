from copy import deepcopy
from dataclasses import asdict
from datetime import datetime
import json

import pytest

from ace_local.backend import LocalBackend
from ace_local.profile import LocalProfile, LocalItem, LocalAquarium, LocalAquariumFish
from ace_local import aquarium, progression


def quest_tables():
    return {'quests': {'Q1': {'m5': 4, 'm6': 127, 'm8': 'Ba_0002_01', 'm9': '5',
                             'm18': 'M_0001_01', 'm25': 'Q2'},
                       'Q2': {'m5': 8, 'm6': 250, 'm8': 'Ie_0003_01', 'm9': '1'}},
            'books': {'Co_0101_01': {'m5': 'Fi_0001_01', 'm6': 'Fi_0002_01', 'm7': '0',
                                   'm11': 'Ba_0002_01', 'm12': 2,
                                   'm13': 'Ie_9998_01', 'm14': 210}}}


@pytest.mark.parametrize('event_id',['EV_TUT_QM_FIRST',*(f'EV_TUT_DESC{i:02}' for i in range(1,10)),
                                    'EV_TUT_MYBAG_BADGE','EV_TUT_ENG_10',
                                    'EV_TUT_MYSET_ENTER','EV_TUT_PEARL'])
def test_quick_menu_acknowledgments_persist_without_rewards_or_story_changes(tmp_path,event_id):
    path = tmp_path / 'profile.json'
    game = LocalBackend(path, {}, '123', '456')
    game.profile.gold = 123
    game.profile.quest_map_progress = {'M_0001_01': 'Q1'}
    game.profile.save(path)
    request = {'api': 'FishingReqEventReward', 'event_id': event_id}
    reply = game.dispatch(request)['res']
    assert reply['insert_event'] and not reply['change_quest']
    assert reply['add_gold'] == reply['add_exp'] == 0
    assert not game.profile.items and game.profile.gold == 123
    restarted = LocalBackend(path, {}, '123', '456')
    assert restarted.profile.quest_map_progress == {'M_0001_01': 'Q1'}
    assert not restarted.dispatch(request)['res']['insert_event']
    assert progression.event_reward(restarted.profile, {'event_id': 'EV_TUT_QM_UNKNOWN'},
                                    {'quests': {}}, {}) is None
    assert progression.event_reward(restarted.profile, {'event_id': 'EV_TUT_DESC10'},
                                    {'quests': {}}, {}) is None
    for unknown in ('EV_TUT_ENG_','EV_TUT_ENG_9999','EV_TUT_AUCTION','EV_TUT_COMPETITIVE'):
        assert progression.event_reward(restarted.profile, {'event_id': unknown}, {'quests': {}}, {}) is None


def test_story_item_reply_matches_native_object_shape_and_does_not_award_twice(tmp_path):
    profile = LocalProfile(gold=1000, experience=100)
    catalog = {'Ba_0002_01': {'ItemBaitData'}}
    profile.items.append(LocalItem('Ba_0002_01', profile.next_item_uid, 9))
    profile.next_item_uid += 1
    tables = {**quest_tables(), 'level_starts': {1: 0, 2: 103}}
    reply = progression.event_reward(profile, {'event_id': 'Q1'}, tables, catalog)['res']
    assert reply['new_item'] == 0
    assert reply['change_user'] is True  # Native parser gates all balance writes on this flag.
    assert reply['change_level'] is True
    assert (reply['energy'],reply['max_energy'],reply['energy_left_time']) == (15,15,0)
    assert reply['update_item']['count'] == 14
    assert reply['reward_item_list'] == []  # no second grant through a different parser
    assert (profile.gold, profile.experience, profile.items[0].count) == (1127, 104, 14)
    assert profile.quest_map_progress == {'M_0001_01': 'Q2'}
    profile.save(tmp_path / 'profile.json')
    profile = LocalProfile.load(tmp_path / 'profile.json')
    profile.gold += 30  # A later catch must survive a retried quest response.
    repeated = progression.event_reward(profile, {'event_id': 'Q1'}, tables, catalog)['res']
    assert not repeated['insert_event'] and not repeated['change_quest']
    assert not repeated['change_level']
    assert repeated['gold'] == 1157 and repeated['add_gold'] == repeated['add_exp'] == 0
    assert repeated['new_item'] == repeated['update_item'] == 0
    assert profile.items[0].count == 14
    assert repeated['pearl_flour'] == profile.pearl_flour
    ticket = progression.event_reward(profile, {'event_id': 'Q2'}, quest_tables(), catalog)['res']
    assert ticket['add_gacha_cash_ticket'] == 1 and profile.gacha_cash_ticket == 1
    assert len(profile.items) == 1


def test_new_story_item_and_rejected_source_reward_are_atomic():
    profile = LocalProfile()
    catalog = {'Ba_0002_01': {'ItemBaitData'}}
    reply = progression.event_reward(profile, {'event_id': 'Q1'}, quest_tables(), catalog)['res']
    assert reply['new_item']['id'] == 'Ba_0002_01' and reply['new_item']['count'] == 5
    assert reply['update_item'] == 0
    tables = quest_tables()
    tables['quests']['BAD'] = {'m5': 4, 'm6': 20, 'm8': 'Missing', 'm9': '1'}
    before = asdict(profile)
    with pytest.raises(ValueError):
        progression.event_reward(profile, {'event_id': 'BAD'}, tables, catalog)
    assert asdict(profile) == before


@pytest.mark.parametrize('next_map', ['M_0001_01', 'M_0001_02', None])
def test_restart_sync_reports_last_completed_quest_instead_of_advancing_one_more(tmp_path, next_map):
    profile = LocalProfile()
    tables = quest_tables()
    if next_map is None:
        del tables['quests']['Q2']
    else:
        tables['quests']['Q2'].update(m24='Q1', m18=next_map)
    progression.event_reward(profile, {'event_id': 'Q1'}, tables, {'Ba_0002_01': {}})
    path = tmp_path / 'profile.json'
    profile.save(path)
    profile = LocalProfile.load(path)
    assert profile.quest_map_progress['M_0001_01'] == 'Q2'
    assert progression.completed_quests_wire(profile, tables) == {'M_0001_01': 'Q1'}


def test_records_keep_largest_fish_validate_import_atomically_and_encode_elapsed_time():
    profile = LocalProfile()
    native = [{'fish_id': 'Fi_0001_01', 'fish_len': .08, 'date': '20261031'}]
    assert progression.reconcile_records(profile, native)
    before = asdict(profile)
    bad = [dict(native[0], fish_len=.1), dict(native[0], fish_id='Fi_0002_01', fish_len=float('nan'))]
    with pytest.raises(ValueError): progression.reconcile_records(profile, bad)
    assert asdict(profile) == before
    assert not progression.reconcile_records(profile, [dict(native[0], fish_len=.07)])
    # JSON's decimal spelling and the native float32 value are the same catch.
    assert not progression.observe_record(profile, 'Fi_0001_01', .08000000001, '20261101')
    assert profile.fish_records['Fi_0001_01']['date'] == '20261031'
    wire = progression.record_wire(native[0], datetime(2026, 10, 31, 0, 1, 0))
    assert wire == {'fish_id': 'Fi_0001_01', 'fish_len': .08, 'left': 60}


def test_collection_requires_every_species_and_minimum_grade_and_persists_claims(tmp_path):
    profile = LocalProfile()
    definitions = {x: {'m62': .1} for x in ('Fi_0001_01', 'Fi_0002_01')}
    req = {'fishbook_id': 'Co_0101_01', 'grade': 1}
    catalog = {'Ba_0002_01': {'ItemBaitData'}}
    progression.observe_record(profile, 'Fi_0001_01', .2)
    before = asdict(profile)
    with pytest.raises(ValueError):
        progression.fishbook_reward(profile, req, quest_tables(), catalog, definitions)
    assert asdict(profile) == before
    progression.observe_record(profile, 'Fi_0002_01', .1)  # equality stays in grade 1
    reply = progression.fishbook_reward(profile, req, quest_tables(), catalog, definitions)['res']
    assert reply['item_count'] == reply['reward_item_count'] == 2
    assert profile.fishbook_claims == {'Co_0101_01': 1}
    req['grade'] = 2
    with pytest.raises(ValueError):
        progression.fishbook_reward(profile, req, quest_tables(), catalog, definitions)
    progression.observe_record(profile, 'Fi_0002_01', .11)
    gold = profile.gold
    reply = progression.fishbook_reward(profile, req, quest_tables(), catalog, definitions)['res']
    assert reply['add_gold'] == 210 and profile.gold == gold + 210
    path = tmp_path / 'profile.json'
    profile.save(path)
    profile = LocalProfile.load(path)
    repeated = progression.fishbook_reward(profile, req, quest_tables(), catalog, definitions)['res']
    assert repeated['add_gold'] == repeated['reward_item_count'] == 0
    assert profile.gold == gold + 210


def test_restart_sync_uses_persistent_records_claims_and_next_quest(tmp_path):
    reference = tmp_path / 'reference'
    reference.mkdir()
    for api, value in [('FishingReqSyncDevice', {'record_list': [], 'fishbook_list': [], 'event_list': [],
                                                'playdata': {'equip_rod_uid': 123456}}),
                       ('FishingReqSyncLive', {'questcomplete': {'M_0001_01': 'STALE'}})]:
        (reference / (api + '.json')).write_text(json.dumps({'result': {'code': 100}, 'res': value}))
    snapshot = {'source': 'owned_android_local_native_save', 'client_version': '10.3.1',
                'records': [{'fish_id': 'Fi_0001_01', 'fish_len': .2, 'date': '20261031'}]}
    (reference / '.native-progression-cache.json').write_text(json.dumps(snapshot))
    path = tmp_path / 'profile.json'
    game = LocalBackend(path, {}, '123', '456', {'reference_folder': str(reference)})
    game.profile.fishbook_claims['Co_0101_01'] = 2
    game.profile.claimed_events['Q1'] = {}
    game.profile.quest_map_progress['M_0001_01'] = 'Q2'
    game.profile.save(path)
    game = LocalBackend(path, {}, '123', '456', {'reference_folder': str(reference)})
    wire = game.dispatch({'api': 'FishingReqSyncDevice'})['res']
    assert wire['playdata']['equip_rod_uid'] == 0
    assert wire['record_list'][0]['fish_id'] == 'Fi_0001_01' and 'left' in wire['record_list'][0]
    assert wire['fishbook_list'] == [{'id': 'Co_0101_01', 'grade': 2}]
    assert wire['event_list'] == [{'id': 'Q1', 'left': 0}]
    assert game.dispatch({'api': 'FishingReqSyncLive'})['res']['questcomplete']['M_0001_01'] == 'Q2'


def test_starter_and_startup_sync_without_reference_replies(tmp_path):
    source = tmp_path/'items.json'
    source.write_text(json.dumps({
        'ItemRodData': [{'m2': 'Ro_0001_01', 'm36': 60, 'm12': -999}],
        'ItemReelData': [{'m2': 'Re_0001_01', 'm36': 0}],
        'ItemBaitData': [{'m2': 'Ba_0001_01', 'm18': -999}, {'m2': 'Ba_0002_01', 'm18': 2}],
        'ItemLineData': [{'m2': 'Li_0002_01', 'm12': 1}, {'m2': 'Li_0003_01', 'm12': 3}],
        'ItemEtcData': [{'m2': 'Ie_1234_01', 'm12': 3}],
        'AquariumData': [{'m2': 'Aq_0001_01', 'm3': 10, 'm7': 'Aq_0001_01'}],
    }), encoding='utf-8')
    config = {'item_table_paths': [str(source)]}
    catalog = {'Ro_0001_01', 'Ba_0002_01', 'Li_0002_01', 'Ie_1234_01'}
    path = tmp_path/'profile.json'
    game = LocalBackend(path, catalog, '123', '456', config)

    empty = path.read_bytes()
    with pytest.raises(ValueError):
        game.initialize_starter()
    assert path.read_bytes() == empty
    catalog.add('Ba_0001_01')
    game.initialize_starter()
    assert [(item.template_id,item.count) for item in game.profile.items] == [('Ba_0001_01',9999)]
    assert game.profile.gold == 1
    assert game.profile.equipment == {'equip_rod_uid': 0, 'equip_reel_uid': 0, 'equip_lure_uid': 1}
    assert [(a.aquarium_id, a.upgrade, a.capacity) for a in game.profile.aquariums] == [('Aq_0001_01', 1, 10)]
    game.set_resources({'gold': 1234, 'cash': 55, 'pearl_point': 150, 'pearl_evo_frag': 11, 'gacha_badge': 7})
    profile = game.profile
    uid = profile.next_aqua_fish_uid
    profile.aquarium_fish.append(LocalAquariumFish(uid, 'Aq_0001_01', 'Fi_0001_01', 'M_0001_01',
                                                  .2, 1, 100, '20261031121500'))
    profile.next_aqua_fish_uid += 1
    progression.observe_record(profile, 'Fi_0001_01', .2)
    profile.fishbook_claims['Co_0101_01'] = 2
    profile.quest_map_progress['M_0001_01'] = 'Q2'
    profile.save(path)

    game = LocalBackend(path, catalog, '123', '456', config)
    initial = path.read_bytes()
    game.initialize_starter()
    login = game.dispatch({'api': 'FishingReqLogin'})['res']
    assert login['main_aqua_id'] == 'Aq_0001_01'
    assert login['need_syncdevice'] is True
    assert (login['energy'], login['max_energy'], login['energy_left_time']) == (15, 15, 0)
    live = game.dispatch({'api': 'FishingReqSyncLive'})['res']
    assert live['aquarium_list'] == [{'aqua_id': 'Aq_0001_01', 'aqua_upgrade': 1}]
    assert live['aquafish_list'][0]['aquafish_uid'] == uid
    assert live['questcomplete']['M_0001_01'] == 'Q2'
    assert {row['id']: row for row in live['shop_item_price_list']} == {
        'Li_0002_01': {'id': 'Li_0002_01', 'order': 1, 'gold': 1, 'cash': 0, 'event': '', 'count': 0},
        'Ba_0002_01': {'id': 'Ba_0002_01', 'order': 2, 'gold': 1, 'cash': 0, 'event': '', 'count': 0},
    }
    device = game.dispatch({'api': 'FishingReqSyncDevice'})['res']
    assert device['playdata'] == {
        'equip_rod_uid': 0, 'equip_reel_uid': 0, 'equip_line_uid': 0, 'equip_lure_uid': 1,
        **{f'equip_booster{i}_uid': 0 for i in range(1, 7)}, 'casting_count': 0, 'catch_count': 0,
    }
    assert device['record_list'][0]['fish_id'] == 'Fi_0001_01'
    assert device['fishbook_list'] == [{'id': 'Co_0101_01', 'grade': 2}]
    news = game.dispatch({'api': 'FishingReqNews'})['res']
    assert news['pearl_point_info']['pearl_point'] == 150
    title = game.dispatch({'api': 'FishingReqMainTitleEnter'})['res']
    world = game.dispatch({'api': 'FishingReqWorldMapEnter'})['res']
    assert title['pass_info_list']['pass_user_info']['design_pts_per_level'] == 100
    assert title['cash_package_list'] == world['event_banner_list'] == []
    assert world['competitive_is_open'] is False
    assert world['secret_fishing_spot_info'] == {'open': False}
    assert world['paid_currency'] == {'cash': 0, 'gold': 0, 'coral': 0}
    assert all(world[key] == value for key, value in title.items())
    entry = {api: game.dispatch({'api': api, 'map_id': 'M_0001_01'})['res']
             for api in ('FishingReqEventShopItemList', 'FishingReqCompLobbyInfo',
                         'FishingReqDailyQuestListAccepted', 'FishingReqDivisionUpdate',
                         'FishingReqFeverV2Sync', 'FishingReqWorldBossRefresh', 'FishingReqGetFriendMainPearl')}
    assert entry['FishingReqEventShopItemList']['shop_list'] == []
    assert entry['FishingReqCompLobbyInfo']['comp_on'] is False
    assert entry['FishingReqDailyQuestListAccepted'] == {'accepted_quests': []}
    assert entry['FishingReqDivisionUpdate'] == {'division_base': {}}
    assert entry['FishingReqFeverV2Sync'] == {}
    assert entry['FishingReqWorldBossRefresh']['world_boss_event_info'] == {'is_event': False}
    assert entry['FishingReqGetFriendMainPearl'] == {'friend_main_pearl': []}
    attendance = game.dispatch({'api': 'FishingReqAttendanceInfo'})['res']
    for name, value in {'gold': 1234, 'cash': 55, 'energy': 15, 'pearl_point': 150,
                        'pearl_evo_frag': 11, 'gacha_badge': 7}.items():
        assert attendance[name] == value and attendance['add_'+name] == 0
    assert path.read_bytes() == initial


def test_collection_ticket_fields_match_native_handler_and_retries_have_zero_delta():
    profile = LocalProfile(gacha_cash_ticket=7)
    tables = quest_tables()
    tables['books']['Co_0101_01'].update(m11='Ie_0003_01', m12=1)
    for ident in ('Fi_0001_01', 'Fi_0002_01'):
        progression.observe_record(profile, ident, .2)
    definitions = {x: {} for x in profile.fish_records}
    req = {'fishbook_id': 'Co_0101_01', 'grade': 1}
    reply = progression.fishbook_reward(profile, req, tables, {}, definitions)['res']
    assert reply['add_gacha_cash'] == 1 and reply['gacha_cash'] == 8
    assert reply['item_uid'] == 0 and not profile.items
    repeated = progression.fishbook_reward(profile, req, tables, {}, definitions)['res']
    assert repeated['add_gacha_cash'] == 0 and repeated['gacha_cash'] == 8


def test_story_pearl_reward_uses_native_additem_conversion_and_survives_retries(tmp_path):
    source = tmp_path / 'source.json'
    source.write_text(json.dumps({'JewelleryData': [{'m2': 'Je_1001_01', 'm5': 0}],
        'QuestData': [{'m1': 'Q01010_05', 'm5': 63, 'm6': 1783,
                       'm8': 'Je_1001_01', 'm9': '1', 'm18': 'M_0001_01', 'm25': 'NEXT'}]}))
    path = tmp_path / 'profile.json'
    config = {'item_table_paths': [str(source)]}
    game = LocalBackend(path, {}, '123', '456', config)
    original = game.grant('Je_1001_01', 1)
    req = {'api': 'FishingReqEventReward', 'event_id': 'Q01010_05'}
    reply = game.dispatch(req)['res']
    item = reply['new_item']
    assert item == {'id': 'Je_1001_01', 'uid': original.uid + 1, 'count': 1, 'attr': '', 'upgrade': 0}
    assert reply['reward_item_list'] == [] and reply['update_item'] == 0
    assert len(game.profile.pearls) == 2 and not game.profile.items
    assert (reply['add_gold'], reply['add_exp']) == (1783, 63)
    restarted = LocalBackend(path, {}, '123', '456', config)
    repeated = restarted.dispatch(req)['res']
    assert repeated['new_item'] == 0 and repeated['add_gold'] == repeated['add_exp'] == 0
    assert len(restarted.profile.pearls) == 2
    assert restarted.profile.quest_map_progress['M_0001_01'] == 'NEXT'
    assert item['uid'] in {p['socket_item_uid'] for p in restarted.dispatch({'api': 'FishingReqLogin'})['res']['socket_item_data']}
