import json

import pytest

from ace_local.backend import LocalBackend
from ace_local.profile import LocalProfile
from ace_local.packet_v5 import request_frame, decode_response_frame


def backend(tmp_path):
    content = tmp_path / 'items.json'
    content.write_text(json.dumps({
        'ItemRodData': [{'m2': 'Ro_9998_01', 'm36': 90}],
        'ItemBaitData': [{'m2': 'Ba_9998_01'}],
    }), encoding='utf8')
    return LocalBackend(tmp_path / 'profile.json', {'Ro_9998_01', 'Ba_9998_01'}, '123', '456',
                        {'item_table_paths': [str(content)]})


def buy(template='Ro_9998_01', **values):
    return {'api': 'FishingReqBuyCashItem', 'action': 'BUY_ITEM', 'item_id': template,
            'item_count': 1, 'cash_price': 500, 'gold_price': 50000, **values}


def test_free_rod_purchase_repair_upgrade_and_network_retry_persist(tmp_path):
    game = backend(tmp_path)
    game.set_resources({'gold': 100, 'cash': 50})
    request = buy()
    # A non-DH test frame uses the explicit backend test secret.
    frame = request_frame(json.dumps(request).encode(), '456', 321, simple=False, first=False,
                          duid='TEST', user_uid='1', user_did='2')
    first = json.loads(decode_response_frame(game.handle_frame(frame), '456').payload)
    item = first['res']
    assert item['item_count'] == 90
    assert (item['gold'], item['cash']) == (100, 50)
    game = backend(tmp_path)
    again = json.loads(decode_response_frame(game.handle_frame(frame), '456').payload)
    assert again == first
    assert len(LocalProfile.load(game.path).items) == 1
    request = {'api': 'FishingReqBuyCashItem', 'action': 'UPGRADE_ITEM', 'item_uid': item['item_uid']}
    assert game.dispatch(request, request_key='a' * 64)['res']['item_upgrade'] == 1
    assert game.dispatch(request, request_key='a' * 64)['res']['item_upgrade'] == 1
    assert game.dispatch(request, request_key='b' * 64)['res']['item_upgrade'] == 2
    game.consume(item['item_uid'], 35)
    repaired = game.dispatch(dict(request, action='REPAIR_ROD'))['res']
    assert repaired['item_count'] == 90
    reopened = LocalProfile.load(game.path)
    assert reopened.items[0].upgrade == 2
    assert (reopened.gold, reopened.cash) == (100, 50)


def test_stack_purchase_is_atomic_and_rejects_wrong_owned_item(tmp_path):
    game = backend(tmp_path)
    item = game.dispatch(buy('Ba_9998_01', item_count=20))['res']
    uid = item['item_uid']
    updated = game.dispatch(buy('Ba_9998_01', item_count=5, item_uid=uid))['res']
    assert updated['item_count'] == 25
    before = game.path.read_bytes()
    with pytest.raises(ValueError):
        game.dispatch(buy(item_uid=uid))
    assert game.path.read_bytes() == before
    with pytest.raises(ValueError):
        game.dispatch(buy('Ba_9998_01', item_count=-1))
    assert game.path.read_bytes() == before


def test_unknown_feature_returns_native_failure_instead_of_transport_error(tmp_path):
    game = backend(tmp_path)
    frame = request_frame(json.dumps({'api': 'FishingReqNotImplementedYet'}).encode(), '456', 123,
                          simple=False, first=False, duid='TEST', user_uid='1', user_did='2')
    reply = json.loads(decode_response_frame(game.handle_frame(frame), '456').payload)
    assert reply['result']['code'] == -1
    assert reply['res'] == {}
    assert game.events[-1]['local_error'] == 'feature_not_implemented'


def test_notification_marker_state_survives_restart_without_duplicate_entries(tmp_path):
    game = backend(tmp_path)
    request = {'api': 'FishingReqDotSave', 'dot_id': 'LocalGearNotice'}
    game.dispatch(request)
    game.dispatch(request)
    game = backend(tmp_path)
    result = game.dispatch({'api': 'FishingReqDotSaveList'})
    assert [r['dot_id'] for r in result['res']['dot_save_list']] == ['LocalGearNotice']


def test_original_combat_sodas_can_be_bought_and_equipped_from_the_ordinary_shop(tmp_path):
    table = tmp_path / 'items.json'
    damage_soda, material = 'bs_0004_01', 'local_material'
    table.write_text(json.dumps({'ItemEtcData': [
        {'m2': damage_soda, 'm13': 4, 'm59': 'D_', 'm60': 1000},
        {'m2': material, 'm13': 7},
    ]}), encoding='utf-8')
    catalog = {damage_soda, material}
    config = {'item_table_paths': [str(table)]}
    game = LocalBackend(tmp_path / 'profile.json', catalog, '123', '456', config)
    game.set_resources({'gold': 2})
    prices = game.dispatch({'api': 'FishingReqSyncLive'})['res']['shop_item_price_list']
    assert prices == [{'id': damage_soda, 'gold': 1, 'cash': 0, 'event': '', 'order': 4, 'count': 0}]
    buy = {'api': 'FishingReqBuyItem', 'item_id': damage_soda, 'buy_count': 2}
    bought = game.dispatch(buy)['res']
    assert (bought['gold'], bought['add_gold']) == (2, 0)
    uid = bought['reward_item_list'][0]['uid']
    game.dispatch({'api': 'equip_change', 'equip_booster1_uid': uid})
    reopened = LocalProfile.load(game.path)
    assert reopened.equipment['equip_booster1_uid'] == uid
    assert [(item.template_id, item.count) for item in reopened.items] == [(damage_soda, 2)]


def test_native_ordinary_upgrade_result_log_and_retry_survive_restart(tmp_path):
    game = backend(tmp_path)
    game.set_resources({'gold': 100, 'cash': 50})
    item = game.dispatch(buy())['res']
    request = {'api': 'FishingReqUpgradeEquipment', 'item_id': item['item_id'],
               'item_uid': item['item_uid'], 'upgrade_count': 3, 'gold_price': 253228}
    frame = request_frame(json.dumps(request).encode(), '456', 326, simple=False, first=False,
                          duid='TEST', user_uid='1', user_did='2')
    reply = json.loads(decode_response_frame(game.handle_frame(frame), '456').payload)
    assert reply['res']['item_upgrade'] == 3
    assert reply['res']['item_upgrade_result_log'] == [
        {'success': True, 'before_upgrade': n, 'after_upgrade': n + 1} for n in range(3)]
    assert (reply['res']['gold'], reply['res']['cash'], reply['res']['gold_price']) == (100, 50, 0)
    game = backend(tmp_path)
    assert json.loads(decode_response_frame(game.handle_frame(frame), '456').payload) == reply
    assert LocalProfile.load(game.path).items[0].upgrade == 3
    before = game.path.read_bytes()
    for changes in ({'upgrade_count': -1}, {'item_id': 'Ba_9998_01'}, {'item_uid': 999}):
        with pytest.raises(ValueError):
            game.dispatch(dict(request, **changes))
        assert game.path.read_bytes() == before
