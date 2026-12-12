from dataclasses import asdict
import pytest

from ace_local.profile import LocalProfile
from ace_local.shop import buy_item, ordinary_price_list


def test_native_ordinary_buy_count_is_quantity_and_reply_is_inventory_total(tmp_path):
    profile = LocalProfile(gold=5000)
    catalog = {'Li_0002_01': {'ItemLineData'}}
    definitions = {'Li_0002_01': ('ItemLineData', {})}
    item = profile.grant('Li_0002_01', 10, catalog)
    request = {'item_id': 'Li_0002_01', 'buy_count': 20, 'price': 2100, 'currency_id': 'Ie_9998_01'}
    reply = buy_item(profile, request, catalog, definitions, 'a' * 64, {'energy': 153, 'coral': 50})
    assert reply['res']['energy'] == 153 and reply['res']['coral'] == 50
    assert reply['res']['reward_item_list'][0]['uid'] == item.uid
    assert reply['res']['reward_item_list'][0]['count'] == 30
    assert profile.gold == 5000 and profile.items[0].count == 30
    path = tmp_path / 'profile.json'
    profile.save(path)
    reopened = LocalProfile.load(path)
    assert buy_item(reopened, request, catalog, definitions, 'a' * 64,
                    {'energy': 153, 'coral': 50}) == reply
    assert reopened.items[0].count == 30

    buy_item(reopened, request, catalog, definitions, 'b' * 64)
    reopened.gold += 70
    reopened.consume(item.uid, 2)
    reopened.save(path)
    reopened = LocalProfile.load(path)
    late_reply = buy_item(reopened, request, catalog, definitions, 'a' * 64)
    assert late_reply['res']['gold'] == 5070 and late_reply['res']['add_gold'] == 0
    assert late_reply['res']['reward_item_list'][0]['count'] == reopened.items[0].count == 48


def test_rejected_ordinary_purchase_does_not_mutate_inventory_or_balance():
    profile = LocalProfile(gold=5000)
    before = asdict(profile)
    for count in (0, -1, True, 10000):
        with pytest.raises(ValueError):
            buy_item(profile, {'item_id': 'Li_0002_01', 'buy_count': count},
                     {'Li_0002_01': {}}, {'Li_0002_01': ('ItemLineData', {})})
        assert asdict(profile) == before


def test_hidden_bait_is_listed_by_its_original_display_order_in_both_local_shop_modes():
    ordinary, mariana, amazon = 'Ba_0008_01', 'Ba_3001_01', 'Ba_3002_01'
    definitions = {
        ordinary: ('ItemBaitData', {'m18': 301, 'm19': 301, 'm46': 'M_0003'}),
        mariana: ('ItemBaitData', {'m18': -999, 'm19': 305, 'm46': 'M_0003'}),
        amazon: ('ItemBaitData', {'m18': -999, 'm19': 405, 'm46': 'M_0004'}),
        'Ba_3001_00': ('ItemBaitData', {'m18': -999, 'm19': 300, 'm46': '0'}),
        'Ba_2002_02': ('ItemBaitData', {'m18': -999, 'm19': 2003, 'm46': 'M_0001'}),
    }
    catalog = {key: {'ItemBaitData'} for key in definitions}
    local = ordinary_price_list(catalog, definitions)
    assert {row['id']: row['order'] for row in local} == {ordinary: 301, mariana: 305, amazon: 405}
    assert local[1] == {'id': mariana, 'gold': 1, 'cash': 0, 'event': '', 'order': 305, 'count': 0}
    captured = [dict(local[0], gold=700), dict(local[1], order=-999, cash=200)]
    merged = ordinary_price_list(catalog, definitions, captured)
    assert merged == [captured[0], *local[1:]]
    assert captured[1]['order'] == -999
