from copy import deepcopy
from dataclasses import asdict
import json

import pytest

from ace_local import shop
from ace_local.backend import LocalBackend
from ace_local.profile import LocalProfile, LocalItem


def content():
    rows = [{'m1': 'gaca_test', 'm2': template, 'm3': count, 'm4': count, 'm5': weight}
            for template, count, weight in [('Ro_1000_01', 1, 1), ('Ba_0001_01', 3, 2),
                                            ('Ie_9998_01', 35, 4)]]
    definitions = {'Ro_1000_01': ('ItemRodData', {'m36': 90}),
                   'Ba_0001_01': ('ItemBaitData', {}), 'Ie_9998_01': ('ItemEtcData', {})}
    return {'gaca_test': rows}, definitions


class Awards:
    def choices(self, rows, *, weights, k):
        assert weights == [1, 2, 4]
        return [rows[i] for i in [0, 0, 1, 1, *([2] * 7)]][:k]

    def randint(self, low, high):
        assert low == high
        return low


def test_multi_draw_separates_award_quantity_from_durability_and_stack_totals():
    pools, definitions = content()
    p = LocalProfile(gold=500, cash=80, gacha_cash_ticket=7, items=[LocalItem('Ba_0001_01', 1, 9)], next_item_uid=2)
    req = {'gacha_id': 'gaca_test', 'gacha_try_count': 10}
    res = shop.draw_gacha(p, req, pools, set(definitions), definitions, rng=Awards())['res']
    assert [x['count'] for x in res['pick_item_list']] == [1, 1, 3, 3, *([35] * 7)]
    assert [x['count'] for x in res['reward_item_list']] == [90, 90, 15]
    assert len({x['uid'] for x in res['reward_item_list']}) == 3
    assert (p.gold, p.cash, p.gacha_cash_ticket) == (745, 80, 7)
    assert res['add_gold'] == 245 and res['cash_price'] == res['gold_price'] == 0
    assert not any(i.template_id == 'Ie_9998_01' for i in p.items)


def test_draw_retry_after_restart_keeps_same_awards_without_restoring_stale_balances(tmp_path):
    pools, definitions = content()
    source = tmp_path / 'source.json'
    source.write_text(json.dumps({'GachaItemData': [pools['gaca_test'][1]],
        'ItemBaitData': [{'m2': 'Ba_0001_01'}]}))
    path = tmp_path / 'profile.json'
    config = {'item_table_paths': [str(source)]}
    game = LocalBackend(path, {'Ba_0001_01'}, '123', '456', config)
    game.set_resources({'gold': 800, 'cash': 500})
    req = {'api': 'FishingReqGacha5', 'gacha_id': 'gaca_test', 'gacha_try_count': 10}
    original = game.dispatch(req, request_key='1' * 64)['res']
    assert len(original['pick_item_list']) == 11 and len(game.profile.items) == 1
    assert game.profile.items[0].count == 33
    # Later gameplay is authoritative when an old HTTP request gets retried.
    game.profile.items[0].count = 28
    game.profile.gold += 100
    game.profile.save(path)
    restarted = LocalBackend(path, {'Ba_0001_01'}, '123', '456', config)
    retry = restarted.dispatch(req, request_key='1' * 64)['res']
    assert retry['pick_item_list'] == original['pick_item_list']
    assert retry['reward_item_list'][0]['count'] == 28 and retry['gold'] == 900
    assert len(restarted.profile.items) == 1 and restarted.profile.items[0].count == 28
    assert retry['add_gold'] == retry['add_cash'] == 0
    assert len(restarted.dispatch(req, request_key='2' * 64)['res']['pick_item_list']) == 11
    assert restarted.profile.items[0].count == 61


def test_unknown_pools_invalid_weights_and_overflow_cannot_partially_grant():
    pools, definitions = content()
    p = LocalProfile(items=[LocalItem('Ba_0001_01', 1, 2**63 - 2)], next_item_uid=2)
    before = asdict(p)
    req = {'gacha_id': 'missing', 'gacha_try_count': 1}
    with pytest.raises(shop.UnsupportedShopAction): shop.draw_gacha(p, req, pools, set(definitions), definitions)
    for bad in [True, 0, 5, 101, '1']:
        with pytest.raises(ValueError): shop.draw_gacha(p, dict(req, gacha_try_count=bad), pools, set(definitions), definitions)
    bad_pools = deepcopy(pools)
    bad_pools['gaca_test'][0]['m5'] = float('nan')
    with pytest.raises(ValueError): shop.draw_gacha(p, dict(req, gacha_id='gaca_test'), bad_pools, set(definitions), definitions)
    with pytest.raises(ValueError):
        shop.draw_gacha(p, dict(req, gacha_id='gaca_test', gacha_try_count=10), pools, set(definitions), definitions, rng=Awards())
    assert asdict(p) == before


def test_local_live_check_survives_simple_transport_unwrap_and_box_enter_clears_event_boost(tmp_path):
    game = LocalBackend(tmp_path / 'profile.json', {}, '123', '456')
    before = game.path.read_bytes()
    live = game.dispatch({'api': 'check_live'})
    assert live['code'] == 100
    assert live['data']['need_check'] is False and live['data']['is_live'] is True
    assert 'error_msg' not in live['data']
    entry = game.dispatch({'api': 'FishingReqGachaBoxEnter'})['res']
    assert entry['event_gacha_cash_ratio'] == entry['event_gacha_pearl_ratio'] == 0
    assert game.path.read_bytes() == before
    # Other tests reload backend classes; match the public ValueError contract.
    with pytest.raises(ValueError, match='Original draw pool'):
        game.dispatch({'api': 'FishingReqGacha5', 'gacha_id': 'unsupplied', 'gacha_try_count': 1})


def test_latest_region_pool_keeps_guarantee_and_extra_cards_through_restart(tmp_path):
    source = tmp_path / 'source.json'
    source.write_text(json.dumps({
        'GachaItemData': [{'m1': 'gaca_0042_01', 'm2': 'OLD_UNAVAILABLE', 'm3': 1, 'm4': 1, 'm5': 1}],
        'GachaBoxData': [{'m1': 'gaca_0042_01', 'm11': 1014}],
        'GachaSceneRandomListData': [
            {'m1': 1014, 'm2': 100, 'm3': 10000, 'm4': 'Fc_0002_14', 'm6': 2, 'm7': 2, 'm8': 10000},
            {'m1': 1014, 'm2': 101, 'm3': 10000, 'm4': 'Ro_1000_01', 'm6': 1, 'm7': 1, 'm8': 10000}],
        'ExtraFishCardData': [{'m1': 'Fc_0002_14'}],
        'RodOptionData': [{'m1': 'B_', 'm2': .02, 'm3': .008, 'm6': .002}],
        'ItemRodData': [{'m2': 'Ro_1000_01', 'm36': 90}]}))
    path = tmp_path / 'profile.json'
    config = {'item_table_paths': [str(source)]}
    game = LocalBackend(path, {'Ro_1000_01'}, '123', '456', config)
    req = {'api': 'FishingReqGacha5', 'gacha_id': 'gaca_0042_01', 'gacha_try_count': 10}
    reply = game.dispatch(req, request_key='a' * 64)['res']
    assert [p['id'] for p in reply['pick_item_list']] == ['Fc_0002_14'] * 10 + ['Ro_1000_01']
    assert game.profile.extra_fish_cards == {'Fc_0002_14': 20}
    assert len(game.profile.items) == 1 and game.profile.items[0].count == 90
    affix = game.profile.items[0].attributes
    assert affix in {f'B_{rank}/' for rank in range(6)}
    assert reply['pick_item_list'][-1]['attr'] == affix
    assert next(r for r in reply['reward_item_list'] if r['uid'] > 0)['attr'] == affix
    assert sum(r['count'] for r in reply['reward_item_list'] if r['uid'] == -10) == 20
    restarted = LocalBackend(path, {'Ro_1000_01'}, '123', '456', config)
    sync = restarted.dispatch({'api': 'FishingReqFishCardProficiencyList'})['res']
    assert sync['user_joker_card_list'] == [{'joker_id': 'Fc_0002_14', 'count': 20}]
    retry = restarted.dispatch(req, request_key='a' * 64)['res']
    assert retry['pick_item_list'] == reply['pick_item_list']
    assert all(r['uid'] > 0 for r in retry['reward_item_list'])
    assert retry['reward_item_list'][0]['attr'] == affix == restarted.profile.items[0].attributes
    assert restarted.profile.extra_fish_cards == {'Fc_0002_14': 20}


def test_auxiliary_keys_migrate_once_and_survive_other_draws_attendance_and_restart(tmp_path):
    source = tmp_path / 'source.json'
    source.write_text(json.dumps({'GachaItemData': [content()[0]['gaca_test'][1]],
                                  'ItemBaitData': [{'m2': 'Ba_0001_01'}]}))
    reference = tmp_path / 'reference'
    reference.mkdir()
    (reference / 'FishingReqLogin.json').write_text(json.dumps({'res': {
        'item_list': [], 'gacha_pearl_premium_ticket': 0}}))
    (reference / 'FishingReqAttendanceInfo.json').write_text(json.dumps({'res': {
        'gacha_pearl_premium': 3, 'add_gacha_pearl_premium': 3,
        'gacha_cash': 0, 'add_gacha_cash': 0}}))
    path = tmp_path / 'profile.json'
    config = {'item_table_paths': [str(source)], 'reference_folder': str(reference)}
    game = LocalBackend(path, {'Ba_0001_01'}, '123', '456', config)
    game.set_resources({'gacha_cash_ticket': 1})
    assert game.profile.auxiliary_resources['gacha_pearl_premium'] == 3
    draw = game.dispatch({'api': 'FishingReqGacha5', 'gacha_id': 'gaca_test', 'gacha_try_count': 1})['res']
    assert draw['gacha_cash'] == 1 and draw['gacha_pearl_premium'] == 3
    assert game.dispatch({'api': 'FishingReqLogin'})['res']['gacha_pearl_premium_ticket'] == 3
    attend = game.dispatch({'api': 'FishingReqAttendanceInfo'})['res']
    assert attend['gacha_pearl_premium'] == 3 and attend['gacha_cash'] == 1
    assert attend['add_gacha_pearl_premium'] == attend['add_gacha_cash'] == 0
    game.set_resources({'gacha_pearl_premium': 0, 'gacha_badge': 9})
    restarted = LocalBackend(path, {'Ba_0001_01'}, '123', '456', config)
    assert restarted.profile.auxiliary_resources['gacha_pearl_premium'] == 0
    assert restarted.profile.auxiliary_resources['gacha_badge'] == 9
    assert restarted.dispatch({'api': 'FishingReqAttendanceInfo'})['res']['gacha_pearl_premium'] == 0
