import json
import random
from copy import deepcopy

import pytest

from ace_local.backend import LocalBackend
from ace_local import equipment
from ace_local.profile import LocalItem, LocalPearl, LocalProfile


def backend(tmp_path):
    source = tmp_path / 'source.json'
    source.write_text(json.dumps({'ItemRodData': [{'m2': 'Ro_1000_01', 'm36': 90}],
                                  'JewelleryData': [{'m2': 'Je_1001_01'}]}))
    game = LocalBackend(tmp_path / 'profile.json', {'Ro_1000_01'}, '123', '456',
                        {'item_table_paths': [str(source)]})
    return game


def swap(rod, pearl, **values):
    return {'api': 'FishingReqPearlSwap', 'main_item_uid': rod.uid, 'main_item_id': rod.template_id,
            'other_item_uid': 0, 'other_item_id': '', 'clear_socket_item_uid': 0, 'equip_socket_item_uid': pearl.uid, **values}


def test_original_wire_equipment_and_pearl_state_survive_service_restart(tmp_path):
    game = backend(tmp_path)
    rod = game.grant('Ro_1000_01', 90)
    pearl = game.grant('Je_1001_01', 1)
    assert game.dispatch({'api': 'equip_change', 'equip_rod_uid': rod.uid})['code'] == 100
    assert game.dispatch(swap(rod, pearl))['res']['socket_equip_info']['equip_item_list'] == [pearl.uid]
    # Retried request does not duplicate or clear an already placed pearl.
    game.dispatch(swap(rod, pearl))
    game.dispatch({'api': 'FishingReqPearlFavorite', 'socket_item_uid': pearl.uid, 'state': 1})
    game.dispatch({'api': 'FishingReqSetMainPearl', 'main_socket_item_uid': pearl.uid})
    restarted = backend(tmp_path)
    login = restarted.dispatch({'api': 'FishingReqLogin'})['res']
    assert login['item_list'][0]['equip_socket_list'] == [pearl.uid]
    p = login['socket_item_data'][0]
    assert (p['target_item_uid'], p['socket_item_uid'], p['favorite']) == (rod.uid, pearl.uid, True)
    assert login['main_pearl'] == {'socket_item_uid': pearl.uid}
    assert restarted.profile.equipment['equip_rod_uid'] == rod.uid
    request = {'api': 'FishingReqBuyCashItem', 'action': 'SOCKET_CLEAR',
               'item_id': rod.template_id, 'item_uid': rod.uid, 'use_item_uid': pearl.uid}
    cleared = restarted.dispatch(request)['res']
    assert cleared['updated_socket']['target_item_uid'] == 0
    assert cleared['socket_equip_info']['equip_item_list'] == []
    assert restarted.dispatch(request)['res'] == cleared


def test_pearl_move_returns_replaced_pearl_to_inventory_and_preserves_other_sockets(tmp_path):
    game = backend(tmp_path)
    a, b = (game.grant('Ro_1000_01', 90) for _ in range(2))
    x, y, untouched = (game.grant('Je_1001_01', 1) for _ in range(3))
    game.dispatch(swap(a, x))
    game.dispatch(swap(a, untouched))
    game.dispatch(swap(b, y))
    request = swap(b, x, other_item_uid=a.uid, other_item_id=a.template_id, clear_socket_item_uid=y.uid)
    reply = game.dispatch(request)
    assert reply['res']['socket_equip_info']['equip_item_list'] == [x.uid]
    game = backend(tmp_path)
    assert game.dispatch(request) == reply
    login = game.dispatch({'api': 'FishingReqLogin'})['res']
    assert [i['equip_socket_list'] for i in login['item_list']] == [[untouched.uid], [x.uid]]
    assert {p['socket_item_uid']: p['target_item_uid'] for p in login['socket_item_data']} == {
        x.uid: b.uid, y.uid: 0, untouched.uid: a.uid,
    }
    before = game.path.read_bytes()
    with pytest.raises(ValueError): game.dispatch(swap(a, x, clear_socket_item_uid=y.uid))
    with pytest.raises(ValueError): game.dispatch(swap(a, x, main_item_uid=99999))
    with pytest.raises(ValueError): game.dispatch(swap(a, x, equip_socket_item_uid=99999))
    with pytest.raises(ValueError): game.dispatch({'api': 'equip_change', 'equip_lure_uid': a.uid})
    assert game.path.read_bytes() == before


def test_native_preset_save_equip_and_restart(tmp_path):
    game = backend(tmp_path)
    a, b = (game.grant('Ro_1000_01', 90) for _ in range(2))
    pearl = game.grant('Je_1001_01', 1)
    game.profile.items.extend([LocalItem('Ba_3001_01', 9001), LocalItem('bs_0002_01', 9002),
                               LocalItem('Re_1000_01', 9003), LocalItem('Li_1000_01', 9004)])
    game.profile.next_item_uid = 9005
    game.profile.save(game.path)

    sync = {'api': 'FishingReqSyncLive'}
    assert game.dispatch(sync)['res']['user_my_set'] == {'list': [], 'last_index': 0, 'slot_max': 25}
    save_a = {'api': 'FishingReqUserMySetSave', 'no': 0, 'name': '怀基基',
              'rod_uid': a.uid, 'rod_pearl_uid_1': pearl.uid}
    save_b = {**save_a, 'no': 24, 'name': '马里亚纳', 'rod_uid': b.uid, 'reel_uid': 9003,
              'line_id': 'Li_1000_01', 'lure_id': 'Ba_3001_01', 'booster_id_1': 'bs_0002_01',
              'user_skill_id_1': 21}
    assert game.dispatch(save_a)['res']['user_set'] == {'no': 0, 'rid': 1}
    assert game.dispatch(save_b)['res']['user_set'] == {'no': 24, 'rid': 2}
    assert game.dispatch({**save_b, 'name': '深海'})['res']['user_set']['rid'] == 2
    assert game.dispatch(sync)['res']['user_my_set']['list'][1]['name'] == '深海'

    before = game.path.read_bytes()
    with pytest.raises(ValueError):
        game.dispatch({**save_b, 'line_id': 'Ba_3001_01'})
    with pytest.raises(ValueError):
        game.dispatch({**save_b, 'reel_pearl_uid_1': pearl.uid})
    assert game.path.read_bytes() == before

    equip_a = {'api': 'FishingReqUserMySetEquip', 'no': 0}
    equip_b = {**equip_a, 'no': 24, 'lure_uid': 9002}
    earlier = 'a' * 64
    assert game.dispatch(equip_a, request_key=earlier)['res']['updated_socket_list'][0]['target_item_uid'] == a.uid
    assert game.dispatch(equip_b)['res']['updated_socket_list'][0]['target_item_uid'] == b.uid

    game = backend(tmp_path)
    assert game.dispatch(equip_a, request_key=earlier)['res']['updated_socket_list'][0]['target_item_uid'] == b.uid
    saved = game.dispatch(sync)['res']['user_my_set']
    assert saved['slot_max'] == 25 and saved['last_index'] == 24
    loadout = saved['list'][1]
    assert loadout['rod_pearl_uid_list'] == {'1': pearl.uid, '2': 0, '3': 0}
    assert loadout['user_skill_id_list'] == {'1': 21, '2': 0}
    playdata = game.dispatch({'api': 'FishingReqSyncDevice'})['res']['playdata']
    assert [playdata[f'equip_{slot}_uid'] for slot in ('rod', 'reel', 'line', 'lure', 'booster1')] == [
        b.uid, 9003, 9004, 9001, 9002]
    inventory = game.dispatch({'api': 'FishingReqLogin'})['res']['item_list']
    assert {row['item_uid']: row['equip_socket_list'] for row in inventory if row['item_uid'] in {a.uid, b.uid}} == {
        a.uid: [], b.uid: [pearl.uid],
    }


def test_native_preset_area_ownership_survives_restart_and_old_requests(tmp_path):
    game = backend(tmp_path)
    save = {'api': 'FishingReqUserMySetSave', 'name': 'test'}
    sync = {'api': 'FishingReqSyncLive'}
    areas = game.dispatch(sync)['res']['my_set_map']
    assert areas == {f'M_{area:04d}': 0 for area in range(1, 15)}
    game.dispatch({**save, 'no': 0})
    game.dispatch({**save, 'no': 24})
    assign_a = {'api': 'FishingReqUserMySetSelectMap', 'my_set_rid': 1, 'my_set_no': 0,
                'map_id_list': [{'M_0001': 1}, {'M_0003': 1}]}
    assign_b = {**assign_a, 'my_set_rid': 2, 'my_set_no': 24,
                'map_id_list': [{'M_0001': 0}, {'M_0003': 1}, {'M_0014': 1}]}
    earlier = 'c' * 64
    assert game.dispatch(assign_a, request_key=earlier)['res']['my_set_map'] == {
        **areas, 'M_0001': 1, 'M_0003': 1,
    }
    assigned = {**areas, 'M_0001': 1, 'M_0003': 2, 'M_0014': 2}
    assert game.dispatch(assign_b)['res']['my_set_map'] == assigned

    game = backend(tmp_path)
    assert game.dispatch(sync)['res']['my_set_map'] == assigned
    assert game.dispatch(assign_a, request_key=earlier)['res']['my_set_map'] == assigned
    before = game.path.read_bytes()
    with pytest.raises(ValueError):
        game.dispatch({**assign_b, 'my_set_no': 0})
    with pytest.raises(ValueError):
        game.dispatch({**assign_b, 'map_id_list': [{'M_0014': 1}, {'M_0014': 0}]})
    assert game.path.read_bytes() == before
    cleared = game.dispatch({**assign_b, 'map_id_list': [{'M_0003': 0}, {'M_0014': 0}]})['res']['my_set_map']
    assert cleared == {**areas, 'M_0001': 1}
    assert backend(tmp_path).dispatch(sync)['res']['my_set_map'] == cleared


def test_profile_rejects_reused_or_missing_socket_identities():
    p = LocalProfile(items=[LocalItem('Ro_1000_01', 1, socket_uids=[2])],
                     pearls=[LocalPearl('Je_1001_01', 2)], next_item_uid=3)
    p.validate()
    broken = deepcopy(p)
    broken.items.append(LocalItem('Re_1000_01', 3, socket_uids=[2]))
    broken.next_item_uid = 4
    with pytest.raises(ValueError): broken.validate()
    p.pearls.clear()
    with pytest.raises(ValueError): p.validate()
    with pytest.raises(ValueError): LocalPearl('Je_1001_01', 2, grade=6).validate()


def test_rod_evolution_consumes_real_materials_once_and_keeps_the_loadout(tmp_path):
    source = tmp_path / 'evolution.json'
    first, middle, final = 'Ro_0002_01', 'Ro_0003_01', 'Ro_0004_01'
    source.write_text(json.dumps({
        'ItemRodData': [{'m2': ident, 'm30': grade, 'm36': 20, 'm51': True, 'm52': 1}
                        for grade, ident in enumerate((first, middle, final), 1)],
        'ItemReelData': [{'m2': 'Re_0002_01', 'm30': 1, 'm36': 22, 'm51': True, 'm52': 2}],
        'JewelleryData': [{'m2': 'Je_1001_01'}],
        'GachaItemData': [{'m1': 'gago_evolution', 'm2': middle, 'm3': 1, 'm4': 1, 'm5': 1}],
        'EvolutionInfo2': [
            {'m1': first, 'm2': middle, 'm3': 7000, 'm5': 1, 'm6': 1, 'm7': 1},
            {'m1': middle, 'm2': final, 'm3': 9000, 'm5': 1, 'm6': 1, 'm7': 2},
        ],
    }), encoding='utf-8')
    config = {'item_table_paths': [str(source)]}
    catalog = {first, middle, final, 'Re_0002_01', 'Je_1001_01'}
    save = tmp_path / 'profile.json'
    game = LocalBackend(save, catalog, '123', '456', config)
    buy = {'api': 'FishingReqBuyItem', 'item_id': first, 'buy_count': 1}
    bought = [game.dispatch(buy, request_key=key)['res']['reward_item_list'][0]['uid']
              for key in ('1' * 64, '2' * 64)]
    rod, material = [next(item for item in game.profile.items if item.uid == uid) for uid in bought]
    draw = {'api': 'FishingReqGacha5', 'gacha_id': 'gago_evolution', 'gacha_try_count': 1}
    next_material_uid = game.dispatch(draw, request_key='3' * 64)['res']['reward_item_list'][0]['uid']
    wrong_area = game.grant('Re_0002_01', 22)
    pearl = game.grant('Je_1001_01', 1)
    game.dispatch({'api': 'equip_change', 'equip_rod_uid': rod.uid})
    game.dispatch(swap(rod, pearl))
    game.dispatch({'api': 'FishingReqUpgradeEquipment', 'item_id': first, 'item_uid': rod.uid,
                   'upgrade_count': 3})
    request = {'api': 'FishingReqItemEvolution2', 'item_uid': rod.uid, 'use_item_list': [material.uid],
               'gold_price': 0, 'premium_evo_drug_price': 2}
    before = save.read_bytes()
    with pytest.raises(ValueError, match='gold'):
        game.dispatch(request)
    assert save.read_bytes() == before

    game.set_resources({'gold': 20000})
    before = save.read_bytes()
    for unusable in (rod.uid, wrong_area.uid):
        with pytest.raises(ValueError):
            game.dispatch({**request, 'use_item_list': [unusable]})
    assert save.read_bytes() == before

    old = 'd' * 64
    result = game.dispatch(request, request_key=old)['res']
    assert (result['success'], result['gold_price'], result['gold']) == (True, 7000, 13000)
    assert result['update_item_list'][0]['action'] == 'delete'
    assert result['update_item_list'][0]['uid'] == material.uid
    assert result['reward_item_list'][0]['id'] == middle
    game.dispatch({**request, 'api': 'FishingReqItemEvolution', 'use_item_list': [next_material_uid]})

    game = LocalBackend(save, catalog, '123', '456', config)
    replay = game.dispatch(request, request_key=old)['res']
    assert (replay['gold_price'], replay['gold'], replay['reward_item_list'][0]['id']) == (0, 4000, final)
    assert game.dispatch(buy, request_key='1' * 64)['res']['reward_item_list'][0]['id'] == final
    assert game.dispatch(buy, request_key='2' * 64)['res']['reward_item_list'] == []
    assert game.dispatch(draw, request_key='3' * 64)['res']['reward_item_list'] == []
    assert {item.uid for item in game.profile.items} == {rod.uid, wrong_area.uid}
    live = game.dispatch({'api': 'FishingReqSyncDevice'})['res']['playdata']
    assert live['equip_rod_uid'] == rod.uid
    item = next(row for row in game.dispatch({'api': 'FishingReqLogin'})['res']['item_list']
                if row['item_uid'] == rod.uid)
    assert (item['item_id'], item['item_upgrade'], item['equip_socket_list']) == (final, 3, [pearl.uid])


def test_high_star_evolution_keeps_materials_and_currency_consistent_on_retry(tmp_path):
    source = tmp_path / 'high-evolution.json'
    sixth, seventh, eighth = 'Ro_0031_01', 'Ro_0036_01', 'Ro_1000_02'
    mats = ('Ie_8002_05', 'Ie_8003_05', 'Ie_7002_01', 'Ie_7002_02')
    source.write_text(json.dumps({
        'ItemRodData': [{'m2': ident, 'm30': grade, 'm36': 90}
                        for grade, ident in enumerate((sixth, seventh, eighth), 6)],
        'ItemEtcData': [{'m2': ident} for ident in mats],
        'EvolutionInfo': [{'m1': sixth, 'm2': seventh, 'm8': mats[0], 'm9': 100,
                           'm10': mats[1], 'm11': 120, 'm12': 2000, 'm13': 400}],
        'EvolutionInfo3': [{'m1': seventh, 'm2': eighth, 'm8': mats[0], 'm9': 250, 'm10': 225,
                            'm11': mats[1], 'm12': 300, 'm13': 270, 'm14': mats[2], 'm15': 10000, 'm16': 9000,
                            'm17': mats[3], 'm18': 130, 'm19': 117, 'm20': 10000, 'm21': 400,
                            'm22': 9000, 'm23': 360}],
    }), encoding='utf-8')
    config = {'item_table_paths': [str(source)]}
    catalog = {sixth, seventh, eighth, *mats}
    path = tmp_path / 'high-profile.json'
    game = LocalBackend(path, catalog, '123', '456', config)
    game.set_resources({'coral': 760})
    rod = game.grant(sixth, 90)
    materials = [game.grant(ident, count) for ident, count in zip(mats, (325, 390, 9000, 117))]
    game.dispatch({'api': 'equip_change', 'equip_rod_uid': rod.uid})
    evolve7 = {'api': 'FishingReqItemEvolution7thGrade', 'target_item_uid': rod.uid, 'coral_price': 400,
               'material_1_uid': materials[0].uid, 'material_1_price': 100,
               'material_2_uid': materials[1].uid, 'material_2_price': 120}
    first_receipt = game.dispatch(evolve7, request_key='4' * 64)['res']
    assert (first_receipt['coral'], first_receipt['add_coral']) == (360, -400)

    evolve8 = {'api': 'FishingReqItemEvolution8thGrade', 'target_item_uid': rod.uid,
               'next_item_id': eighth, 'coral_price': 360}
    for slot, (ident, count) in enumerate(zip(mats, (225, 270, 9000, 117)), 1):
        evolve8.update({f'need_item_{slot}_id': ident, f'need_item_{slot}_price': count})
    before = path.read_bytes()
    with pytest.raises(ValueError):
        game.dispatch({**evolve8, 'need_item_4_price': 118})
    assert path.read_bytes() == before
    result = game.dispatch(evolve8)['res']
    assert result['coral'] == 0 and result['add_coral'] == -360
    assert result['reward_item_list'][0]['id'] == eighth

    game = LocalBackend(path, catalog, '123', '456', config)
    replay = game.dispatch(evolve7, request_key='4' * 64)['res']
    assert replay['add_coral'] == 0 and replay['reward_item_list'][0]['id'] == eighth
    assert game.profile.equipment == {'equip_rod_uid': rod.uid}
    assert [item.count for item in game.profile.items if item.template_id in mats] == [0] * 4


def reset_backend(tmp_path):
    source = tmp_path / 'reset-source.json'
    source.write_text(json.dumps({
        'ItemRodData': [{'m2': 'Ro_1000_01', 'm30': 3, 'm43': True, 'm44': 2, 'm45': 100, 'm46': 3}],
        'ItemReelData': [{'m2': 'Re_1000_01', 'm30': 6}],
        'RodOptionData': [{'m1': key, 'm2': .02, 'm3': .008, 'm4': index, 'm6': .002}
                          for index, key in enumerate(('D_', 'B_', 'G_', 'R_'), 1)],
    }), encoding='utf-8')
    return LocalBackend(tmp_path / 'reset-profile.json', {}, '123', '456',
                        {'item_table_paths': [str(source)]})


def test_continuous_gear_reset_keeps_pity_after_reload_and_stops_at_goal(tmp_path, monkeypatch):
    game = reset_backend(tmp_path)
    profile = LocalProfile(next_item_uid=4, items=[
        LocalItem('Ro_1000_01', 1, 80, attributes='D_2/G_4/', upgrade=12, socket_uids=[3]),
        LocalItem('Ie_9009_01', 2, 20),
    ], pearls=[LocalPearl('Je_1001_01', 3)])
    profile.save(game.path)

    class MissUntilPity:
        def choices(self, choices, *, weights, k):
            return ['D_' if isinstance(choices, list) else 1]

    monkeypatch.setattr('ace_local.equipment.random.SystemRandom', MissUntilPity)
    request = {'api': 'FishingReqOptionMultiplePartialReset', 'target_item_uid': 1,
               'ticket_item_uid': 2, 'reset_option': 'D_2/', 'goal_option': 'R_', 'try_count': 4}
    first = game.dispatch(request, request_key='a' * 64)['res']
    assert first['result_list'] == ['D_1/'] * 4 and first['used_ticket_count'] == 4
    game = reset_backend(tmp_path)
    assert game.profile.items[0].option_reset_misses == {'0:R_': 4}
    retry = dict(request, reset_option='D_1/', try_count=9)
    result = game.dispatch(retry, request_key='b' * 64)['res']
    assert result['result_list'] == ['D_1/', 'D_1/', 'R_3/']
    assert result['real_count'] == result['used_ticket_count'] == 3
    game = reset_backend(tmp_path)
    assert game.dispatch(retry, request_key='b' * 64)['res'] == result
    gear, ticket = game.profile.items
    assert (gear.attributes, gear.upgrade, gear.socket_uids, ticket.count) == ('R_3/G_4/', 12, [3], 13)
    assert gear.option_reset_misses == {}
    assert game.dispatch({'api': 'FishingReqLogin'})['res']['item_list'][0]['item_attr'] == 'R_3/G_4/'


def test_single_gear_reset_validates_grade_and_exact_option_atomically(tmp_path):
    game = reset_backend(tmp_path)
    LocalProfile(next_item_uid=4, items=[
        LocalItem('Re_1000_01', 1, attributes='D_3/B_4/', upgrade=8),
        LocalItem('Ie_9009_01', 2, 6),
        LocalItem('Ie_9009_02', 3, 2),
    ]).save(game.path)
    request = {'api': 'FishingReqOptionPartialReset', 'target_item_uid': 1,
               'ticket_item_uid': 3, 'reset_option': 'B_4/'}
    before = game.path.read_bytes()
    for bad in (dict(request, ticket_item_uid=2), dict(request, reset_option='B_2/'),
                dict(request, reset_option='B_4'), dict(request, target_item_uid=2)):
        with pytest.raises(ValueError):
            game.dispatch(bad)
        assert game.path.read_bytes() == before
    result = game.dispatch(request, request_key='c' * 64)['res']
    assert result['item_attr'].startswith('D_3/') and result['item_upgrade'] == 8
    assert [i.count for i in LocalProfile.load(game.path).items] == [1, 6, 1]


def test_full_six_star_reset_replays_latest_inventory_and_preserves_growth(tmp_path, monkeypatch):
    game = reset_backend(tmp_path)
    LocalProfile(next_item_uid=6, items=[
        LocalItem('Re_1000_01', 1, 77, 'D_3/B_4/', 14, evolution_grade=5,
                  extra_attributes='D_1/', socket_uids=[5], option_reset_misses={'0:G_': 2}),
        LocalItem('Ie_9001_02', 2, 2),
        LocalItem('Ie_9009_02', 3, 9),
        LocalItem('Ro_1000_01', 4, attributes='D_1/'),
    ], pearls=[LocalPearl('Je_1001_01', 5)]).save(game.path)
    request = {'api': 'FishingReqOptionAllReset', 'target_item_uid': 1, 'ticket_item_uid': 2}
    before = game.path.read_bytes()
    for bad in (dict(request, ticket_item_uid=3), dict(request, target_item_uid=4)):
        with pytest.raises(ValueError):
            game.dispatch(bad)
        assert game.path.read_bytes() == before

    class PredictableDraw:
        def choices(self, choices, *, weights, k):
            return [choices[0]]

    monkeypatch.setattr('ace_local.equipment.random.SystemRandom', PredictableDraw)
    first = game.dispatch(request, request_key='1' * 64)['res']['reward_item_list']
    assert first[0]['attr'] != 'D_3/B_4/' and first[0]['attr'].count('/') == 2
    assert first[0]['upgrade'] == 14 and first[0]['evo_grade'] == 5 and first[0]['extra_attr'] == 'D_1/'
    assert first[1]['count'] == 1

    game = reset_backend(tmp_path)
    second = game.dispatch(request, request_key='2' * 64)['res']['reward_item_list']
    assert second[1]['count'] == 0
    saved = game.path.read_bytes()
    game = reset_backend(tmp_path)
    assert game.dispatch(request, request_key='1' * 64)['res']['reward_item_list'] == second
    assert game.path.read_bytes() == saved
    gear = game.profile.items[0]
    assert (gear.count, gear.socket_uids, gear.option_reset_misses) == (77, [5], {})
    with pytest.raises(ValueError):
        game.dispatch(request, request_key='3' * 64)
    assert game.path.read_bytes() == saved


def test_ordinary_full_reset_charges_actual_tries_and_replays_current_stock(tmp_path, monkeypatch):
    game = reset_backend(tmp_path)
    LocalProfile(next_item_uid=4, gold=1_000, cash=9,
                 auxiliary_resources=dict(game.profile.auxiliary_resources), items=[
        LocalItem('Ro_1000_01', 1, 70, 'D_3/G_4/', 10, evolution_grade=2),
        LocalItem('Ie_9002_01', 2, 10),
        LocalItem('Ie_9001_01', 3, 1),
    ]).save(game.path)
    ordinary = {'api': 'FishingReqBuyCashItem', 'action': 'RESET_RODOPTION_COUPON',
                'item_uid': 1, 'item_id': 'Ro_1000_01', 'item_attr': 'D_3/G_4/',
                'use_item_uid': 2, 'gold_price': 1}
    advanced = dict(ordinary, action='RESET_RODOPTION', use_item_uid=3)
    batch = {'api': 'FishingReqOptionMultipleReset', 'reset_item_uid': 1, 'ticket_item_uid': 2,
             'reset_type': 1, 'reset_count': 3, 'selected_option_list': ['B_', 'R_']}
    before = game.path.read_bytes()
    for bad in (dict(ordinary, use_item_uid=3), dict(ordinary, item_attr='D_2/'),
                dict(batch, selected_option_list=['R_', 'R_']), dict(batch, reset_count=4)):
        with pytest.raises(ValueError):
            game.dispatch(bad)
        assert game.path.read_bytes() == before

    class ResetDraw:
        picked = iter(('D_', 'G_', 'D_', 'G_', 'D_', 'R_', 'B_', 'R_'))

        def choices(self, population, *, weights, k):
            if isinstance(population, list):
                key = next(self.picked)
                assert weights[population.index(key)] == game.size_modifiers.rods[key]['m4']
                return [key]
            return [0]

    monkeypatch.setattr('ace_local.equipment.random.SystemRandom', ResetDraw)
    result = game.dispatch(ordinary, request_key='1' * 64)['res']
    assert (result['gold'], result['add_gold'], result['use_item_count']) == (900, -100, 8)
    assert result['item_upgrade'] == 0 and result['item_attr'] == 'D_0/G_0/'
    result = game.dispatch(dict(advanced, item_attr=result['item_attr']), request_key='2' * 64)['res']
    assert result['gold'] == 900 and result['use_item_count'] == 0

    result = game.dispatch(batch, request_key='3' * 64)['res']
    assert result['result_list'] == ['D_0/R_0/', 'B_0/R_0/']
    assert (result['cash'], result['add_cash'], result['used_ticket_count']) == (3, -6, 4)
    assert result['reward_item_list'][0]['evo_grade'] == 2
    saved = game.path.read_bytes()
    game = reset_backend(tmp_path)
    assert game.dispatch(batch, request_key='3' * 64)['res']['add_cash'] == 0
    older = game.dispatch(ordinary, request_key='1' * 64)['res']
    assert older['item_attr'] == 'B_0/R_0/' and older['use_item_count'] == 4
    assert game.path.read_bytes() == saved


def growth_backend(tmp_path):
    source = tmp_path / 'growth.json'
    source.write_text(json.dumps({
        'JewelleryData': [{'m2': 'Je_1001_01', 'm5': grade, 'm7': grade,
                           'm28': (grade + 1) * 100 if grade < 5 else 0}
                          for grade in range(6)],
        'RandomJewelleryData': [{'m1': x} for x in ('D_', 'M2', 'B_', 'G_', 'X_')],
        'JewelleryProbability01Data': [{'m1': x} for x in range(1, 16)],
        'PearlFixOptionProbability': [{'m1': 'default', 'm2': 'Je_1001_01', 'm3': 1, 'm4': 10}],
        'JewelleryUpgradeExpData': [{'m1': 'Je_1001_01', 'm2': 55}],
        'JewelleryUpgradeOptionData': [{'m1': 'Je_1001_01', 'm2': 100}],
        'JewelleryUpgProbabilityData': [{'m1': 'B_', **{f'm{i+1}': i / 1000 for i in range(1, 11)}}],
        'JewelleryDisassembleData': [
            {'m2': 'Je_1001_01', 'm3': 0, 'm4': 'Ie_9994_01', 'm5': 7, 'm6': 7},
            {'m2': 'Je_1001_01', 'm3': 0, 'm4': 'Ie_9993_01', 'm5': 1, 'm6': 1},
        ],
        'QuestData': [{'m1': 'Q01010_03'}, {'m1': 'Q01010_04'}]}))
    return LocalBackend(tmp_path / 'profile.json', set(), '123', '456',
                        {'item_table_paths': [str(source)]})


def test_growth_evolution_retries_and_consumption_survive_restart(tmp_path):
    game = growth_backend(tmp_path)
    game.set_resources({'gold': 200, 'cash': 50, 'pearl_point': 1000})
    a, b = (game.grant('Je_1001_01', 1) for _ in range(2))
    grow = {'api': 'FishingReqPearlExpUpMulti', 'currency_id': 'Ie_9994_01',
            'currency_count': 100, 'pearl_uid_list': [a.uid]}
    reply = game.dispatch(grow, request_key='a' * 64)
    assert reply['res']['update_pearl_list'][0]['exp'] == 100
    evolve = {'api': 'FishingReqPearlEvolution', 'main_pearl_uid': a.uid,
              'material_pearl_uid_list': [], 'rainbow_pearl_uid': 0,
              'currency_id': 'Ie_9998_01', 'currency_count': 3000}
    first = game.dispatch(evolve, request_key='b' * 64)
    first_option = first['res']['updated_socket_list'][0]['attribute']
    assert first_option[:2] in {'D_', 'M2', 'B_', 'G_', 'X_'}
    assert 1 <= int(first_option[2:]) <= 10
    assert game.dispatch(evolve, request_key='b' * 64) == first
    extra = first_option[:2] + '2'
    next(p for p in game.profile.pearls if p.uid == a.uid).extra_attributes = extra
    game.profile.save(game.path)
    game.dispatch(dict(grow, currency_count=200), request_key='c' * 64)
    game.dispatch(dict(evolve, material_pearl_uid_list=[b.uid]), request_key='d' * 64)
    reopened = growth_backend(tmp_path).profile
    assert [(p.uid, p.grade, p.experience) for p in reopened.pearls] == [(a.uid, 2, 0)]
    first_slot, second_slot = reopened.pearls[0].attributes.split('/')
    assert first_slot == first_option
    assert 1 <= int(second_slot[2:]) <= 10
    assert reopened.pearls[0].extra_attributes == extra
    assert (reopened.gold, reopened.cash, reopened.pearl_point) == (200, 50, 1000)


def test_gold_pearl_growth_caps_exp_and_consumes_material_once(tmp_path):
    game = growth_backend(tmp_path)
    target, material = (game.grant('Je_1001_01', 1) for _ in range(2))
    profile = LocalProfile.load(game.path)
    profile.pearls[0].experience = 70
    profile.gold = 200
    profile.save(game.path)
    request = {'api': 'FishingReqPearlCompose', 'main_pearl_uid': target.uid,
               'compose_type': 1, 'currency_id': 'Ie_9998_01', 'material_pearl_uid_list': [material.uid]}
    first = game.dispatch(request, request_key='e' * 64)
    assert first['res']['picked_attr_order'] == -1
    assert first['res']['updated_socket_list'][0]['exp'] == 100
    reopened = growth_backend(tmp_path)
    assert reopened.dispatch(request, request_key='e' * 64) == first
    assert [(p.uid, p.experience, p.extra_attributes) for p in reopened.profile.pearls] == [(target.uid, 100, '')]
    assert reopened.profile.gold == 200


def test_pearl_processing_changes_only_one_base_rank_and_charges_once(tmp_path, monkeypatch):
    game = growth_backend(tmp_path)
    base = 'B_1/M26/B_10/D_3/X_8/'
    extra = 'B_4/M20/B_10/D_2/X_1'
    LocalProfile(next_item_uid=7, equipment={'equip_rod_uid': 1},
                 items=[LocalItem('Ro_1000_01', 1, socket_uids=[2]), LocalItem('Ie_9020_01', 6)],
                 pearls=[LocalPearl('Je_1001_01', 2, grade=5, favorite=True, attributes=base,
                                   extra_attributes=extra),
                         LocalPearl('Je_1001_01', 5, grade=4, attributes='B_7')]).save(game.path)
    random_ticket = game.grant('Ie_9020_03', 1).uid
    selection_ticket = game.grant('Ie_9020_04', 1).uid
    rng = random.Random(12)
    monkeypatch.setattr(equipment.random, 'SystemRandom', lambda: rng)
    request = {'api': 'FishingReqPearlOptStepReroll', 'pearl_uid': 2, 'ticket_item_uid': selection_ticket,
               'option_index': 2}
    saved = game.path.read_bytes()
    for invalid in (dict(request, pearl_uid=5), dict(request, ticket_item_uid=6),
                    dict(request, option_index=5), dict(request, option_index=True),
                    dict(request, is_event=True), dict(request, ticket_item_uid=random_ticket)):
        with pytest.raises(ValueError):
            game.dispatch(invalid)
        assert game.path.read_bytes() == saved

    reply = game.dispatch(request, request_key='1' * 64)
    result = reply['res']
    assert result['picked_attr'] == 'B_10' and result['picked_attr_order'] == 2
    changed = result['updated_socket_list'][0]
    assert changed['attribute'].split('/') == ['B_1', 'M26', result['rerolled_attr'], 'D_3', 'X_8', '']
    assert result['rerolled_attr'].startswith('B_') and 1 <= int(result['rerolled_attr'][2:]) < 10
    assert changed['extra_attr'] == extra and changed['favorite'] and changed['target_item_uid'] == 1
    assert result['reward_item_list'][0]['count'] == 0

    reopened = growth_backend(tmp_path)
    assert reopened.dispatch(request, request_key='1' * 64) == reply
    assert reopened.dispatch({'api': 'FishingReqLogin'})['res']['socket_item_data'][0] == changed
    with pytest.raises(ValueError):
        reopened.dispatch(request, request_key='2' * 64)
    rolled = reopened.dispatch({'api': request['api'], 'pearl_uid': 2, 'ticket_item_uid': random_ticket})['res']
    order = rolled['picked_attr_order']
    expected = changed['attribute'].split('/')
    assert rolled['picked_attr'] == expected[order]
    expected[order] = rolled['rerolled_attr']
    assert rolled['updated_socket_list'][0]['attribute'] == '/'.join(expected)
    assert rolled['updated_socket_list'][0]['extra_attr'] == extra


def test_premium_growth_targets_second_duplicate_slot_and_protects_materials(tmp_path):
    game = growth_backend(tmp_path)
    profile = LocalProfile(
        cash=50, auxiliary_resources={'coral': 15}, next_item_uid=7,
        pearls=[LocalPearl('Je_1001_01', 2, grade=2, attributes='B_6/B_3', extra_attributes='B_10/B_2'),
                LocalPearl('Je_1001_01', 3, favorite=True), LocalPearl('Je_1001_01', 4)],
        items=[LocalItem('Ro_1000_01', 1, socket_uids=[2]), LocalItem('Ie_9020_01', 5, 2),
               LocalItem('Ie_9021_01', 6, 1)])
    profile.save(game.path)
    request = {'api': 'FishingReqPearlCompose', 'main_pearl_uid': 2,
               'compose_type': 3, 'currency_id': 'Ie_9010_01', 'material_pearl_uid_list': [4],
               'ticket_item_uid': 5, 'rainbow_pearl_uid': 6}
    before = game.path.read_bytes()
    for invalid in (dict(request, material_pearl_uid_list=[3]),
                    dict(request, material_pearl_uid_list=[2, 4]),
                    dict(request, material_pearl_uid_list=[4, 4]),
                    dict(request, ticket_item_uid=6),
                    dict(request, currency_id='Ie_9999_01')):
        with pytest.raises(ValueError):
            game.dispatch(invalid)
        assert game.path.read_bytes() == before
    reply = game.dispatch(request, request_key='f' * 64)
    result = reply['res']
    assert (result['picked_attr_order'], result['picked_attr'], result['composed_picked_attr']) == (1, 'B_2', 'B_3')
    assert result['updated_socket_list'][0]['target_item_uid'] == 1
    reopened = growth_backend(tmp_path)
    assert reopened.dispatch(request, request_key='f' * 64) == reply
    assert [(p.uid, p.attributes, p.extra_attributes, p.experience) for p in reopened.profile.pearls] == [
        (2, 'B_6/B_3', 'B_10/B_3', 300), (3, '', '', 0)]
    assert [item.count for item in reopened.profile.items if item.uid in (5, 6)] == [1, 0]
    assert (reopened.profile.cash, reopened.profile.auxiliary_resources['coral']) == (50, 15)


def test_cash_growth_failure_reports_the_unchanged_selected_slot(tmp_path, monkeypatch):
    game = growth_backend(tmp_path)
    profile = LocalProfile(pearls=[LocalPearl('Je_1001_01', 1, grade=1, attributes='B_3'),
                                   LocalPearl('Je_1001_01', 2)], next_item_uid=3)
    profile.save(game.path)

    class FailedDraw:
        def choice(self, values):
            return values[0]

        def random(self):
            return .99

    monkeypatch.setattr('ace_local.equipment.random.SystemRandom', FailedDraw)
    reply = game.dispatch({'api': 'FishingReqPearlCompose', 'main_pearl_uid': 1,
                           'compose_type': 2, 'currency_id': 'Ie_9999_01',
                           'material_pearl_uid_list': [2]})['res']
    assert (reply['picked_attr_order'], reply['picked_attr'], reply['composed_picked_attr']) == (0, 'B_0', 'B_0')
    saved = LocalProfile.load(game.path)
    assert [(p.uid, p.experience, p.extra_attributes) for p in saved.pearls] == [(1, 55, '')]


def test_growth_rejects_invalid_or_protected_materials_atomically(tmp_path):
    game = growth_backend(tmp_path)
    a, b = (game.grant('Je_1001_01', 1) for _ in range(2))
    grow = {'api': 'FishingReqPearlExpUpMulti', 'currency_count': 100, 'pearl_uid_list': [a.uid]}
    before = game.path.read_bytes()
    for uids in ([a.uid, 99999], [a.uid, a.uid], [True], []):
        with pytest.raises(ValueError): game.dispatch(dict(grow, pearl_uid_list=uids))
        assert game.path.read_bytes() == before
    game.dispatch(grow)
    game.dispatch({'api': 'FishingReqPearlFavorite', 'socket_item_uid': b.uid, 'state': 1})
    before = game.path.read_bytes()
    evolve = {'api': 'FishingReqPearlEvolution', 'main_pearl_uid': a.uid,
              'material_pearl_uid_list': [b.uid]}
    with pytest.raises(ValueError): game.dispatch(evolve)
    with pytest.raises(ValueError): game.dispatch(dict(evolve, material_pearl_uid_list=[a.uid]))
    assert game.path.read_bytes() == before


def test_quest_entry_provision_is_once_and_does_not_claim_reward(tmp_path):
    game = growth_backend(tmp_path)
    game.set_resources({'gold': 200})
    request = {'api': 'FishingReqSpecificQuestProcess', 'quest_id': 'Q01010_03'}
    assert len(game.dispatch(request)['res']['socket_item_data']) == 1
    assert game.dispatch(request)['res']['socket_item_data'] == []
    reopened = growth_backend(tmp_path).profile
    assert len(reopened.pearls) == 1
    assert reopened.prepared_quests == ['Q01010_03']
    assert reopened.gold == 200 and not reopened.claimed_events and not reopened.quest_map_progress


def test_native_tutorial_keys_grant_distinct_ready_pearl_once(tmp_path):
    game = growth_backend(tmp_path)
    existing = game.grant('Je_1001_01', 1)
    request = {'api': 'FishingReqSpecificQuestProcess', 'quest_id': 'TU_2025_GEM_EVO_ITEM'}
    result = game.dispatch(request, request_key='e' * 64)
    gift = result['res']['socket_item_data'][0]
    assert gift['socket_item_uid'] != existing.uid and gift['exp'] == 100
    assert game.dispatch(request, request_key='e' * 64) == result
    assert game.dispatch(request, request_key='f' * 64)['res']['socket_item_data'] == []
    reopened = growth_backend(tmp_path).profile
    assert len(reopened.pearls) == 2 and reopened.pearls[0].experience == 0
    assert reopened.prepared_quests == ['TU_2025_GEM_EVO_ITEM']


def test_points_from_pearl_disassembly_feed_single_growth_once(tmp_path):
    game = growth_backend(tmp_path)
    profile = game.profile
    profile.next_item_uid = 7
    profile.pearls = [LocalPearl('Je_1001_01', uid) for uid in range(1, 6)]
    profile.pearls[0].experience = 90
    profile.pearls[3].favorite = True
    profile.main_pearl_uid = 1
    profile.items = [LocalItem('Ro_1000_01', 6, socket_uids=[1])]
    profile.save(game.path)
    split = {'api': 'FishingReqPearlDisassembleMulti', 'pearl_uid_list': [2, 3], 'currency_id': 'Ie_9994_01'}
    spend = {'api': 'FishingReqUsePearlPoint', 'socket_item_uid': 1, 'add_exp': 100}
    before = game.path.read_bytes()
    for bad in (dict(split, pearl_uid_list=[2, 4]), dict(split, pearl_uid_list=[2, 1]),
                dict(split, pearl_uid_list=[2, 2]), dict(split, pearl_uid_list=[2, 99]), spend):
        with pytest.raises(ValueError):
            game.dispatch(bad)
        assert game.path.read_bytes() == before

    award = game.dispatch(split, request_key='a' * 64)['res']
    assert award['add_pearl_point'] == award['pearl_point'] == 14
    grown = game.dispatch(spend, request_key='b' * 64)['res']
    assert (grown['add_pearl_point'], grown['pearl_point']) == (-10, 4)
    assert grown['update_socket_item']['exp'] == 100
    assert grown['update_socket_item']['target_item_uid'] == 6
    assert grown['update_socket_item']['grade'] == 0
    game.dispatch(dict(split, pearl_uid_list=[5], currency_id='Ie_9993_01'), request_key='c' * 64)
    evolved = game.dispatch({'api': 'FishingReqPearlEvolution', 'main_pearl_uid': 1})
    assert evolved['res']['updated_socket_list'][0]['grade'] == 1
    game = growth_backend(tmp_path)
    replay = game.dispatch(spend, request_key='b' * 64)['res']
    assert replay['pearl_point'] == 4 and replay['add_pearl_point'] == 0
    assert replay['update_socket_item']['grade'] == 1 and replay['update_socket_item']['exp'] == 0
    replay = game.dispatch(split, request_key='a' * 64)['res']
    assert replay['pearl_point'] == 4 and replay['pearl_flour'] == 1
    assert replay['add_pearl_point'] == replay['add_pearl_flour'] == 0
    assert [p.uid for p in game.profile.pearls] == [1, 4]


def test_post_login_news_and_attendance_do_not_restore_old_pearl_balances(tmp_path):
    game = growth_backend(tmp_path)
    pearl = game.grant('Je_1001_01', 1)
    game.set_resources({'pearl_point': 1000, 'pearl_evo_frag': 500})
    game.dispatch({'api': 'FishingReqSetMainPearl', 'main_socket_item_uid': pearl.uid})
    folder = tmp_path / 'reference'
    folder.mkdir()
    values = {'FishingReqNews': {'pearl_point_info': {'before_pearl_point': 0, 'pearl_point': 0,
                'main_pearl': {'user_uid': 99999, 'socket_item_uid': 0, 'socket_item_data': False}}},
              'FishingReqAttendanceInfo': {'pearl_point': 0, 'add_pearl_point': 30,
                                           'pearl_evo_frag': 0, 'add_pearl_evo_frag': 99,
                                           'energy': 0, 'add_energy': 5, 'energy_left_time': 180}}
    for api, value in values.items():
        (folder / (api + '.json')).write_text(json.dumps({'result': {'code': 100}, 'res': value}))
    game.bootstrap_config['reference_folder'] = str(folder)
    reply = game.dispatch({'api': 'FishingReqNews'})['res']['pearl_point_info']
    assert reply['before_pearl_point'] == reply['pearl_point'] == 1000
    assert reply['main_pearl']['socket_item_uid'] == pearl.uid
    assert reply['main_pearl']['user_uid'] == game.profile.user_uid
    assert game.dispatch({'api': 'FishingReqAttendanceInfo'})['res'] == {
        'pearl_point': 1000, 'add_pearl_point': 0, 'pearl_evo_frag': 500, 'add_pearl_evo_frag': 0,
        'energy': 15, 'add_energy': 0, 'energy_left_time': 0}
    assert json.loads((folder / 'FishingReqNews.json').read_text())['res'] == values['FishingReqNews']


def test_current_bulk_evolution_is_atomic_and_retry_does_not_add_another_star(tmp_path):
    game = growth_backend(tmp_path)
    a, b = (game.grant('Je_1001_01', 1) for _ in range(2))
    game.set_resources({'pearl_evo_frag': 500})
    game.dispatch({'api': 'FishingReqPearlExpUpMulti', 'currency_count': 100,
                   'pearl_uid_list': [a.uid]})
    request = {'api': 'FishingReqPearlEvolutionMulti', 'pearl_uid_list': [a.uid, b.uid]}
    before = game.path.read_bytes()
    with pytest.raises(ValueError): game.dispatch(request)
    assert game.path.read_bytes() == before
    game.dispatch({'api': 'FishingReqPearlExpUpMulti', 'currency_count': 100,
                   'pearl_uid_list': [b.uid]})
    reply = game.dispatch(request, request_key='1' * 64)
    assert len(reply['res']['updated_socket_list']) == 2
    assert game.dispatch(request, request_key='1' * 64) == reply
    assert [p.grade for p in game.profile.pearls] == [1, 1]
    assert game.profile.pearl_evo_frag == 500
    with pytest.raises(ValueError):
        game.dispatch(dict(request, api='FishingReqPearlEvolutionMultiZeroStar'))
