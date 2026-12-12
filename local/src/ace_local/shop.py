"""Free local shop, repairs and upgrades using supplied content definitions.

These actions have no upstream transport, payment or receipt mechanism.
The original 10.3.1 BuyCashItem handler consumes the returned item fields.
"""
from copy import deepcopy
import json
import math
from pathlib import Path
import random

from . import fishing, progression
from .profile import integer
from .inventory import owned_item
from .balance import REGIONAL_HIDDEN_BAITS, roll_gear_affixes


class UnsupportedShopAction(ValueError):
    pass


def load_gacha(paths):
    """Original base pools; current server events/probabilities are not known."""
    pools, boxes, scene_rows = {}, {}, []
    for path in paths:
        tables = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        grouped = {}
        for row in tables.get('GachaItemData', []):
            grouped.setdefault(row['m1'], []).append(row)
        pools.update(grouped)
        boxes.update({r['m1']: r for r in tables.get('GachaBoxData', [])})
        scene_rows.extend(tables.get('GachaSceneRandomListData', []))
    for ident, box in boxes.items():
        if not ident.startswith('gaca_'): continue
        rows = [r for r in scene_rows if r['m1'] == box['m11']]
        if rows:
            # Current GachaBoxData points to the modern list, including the
            # latest regions absent from legacy GachaItemData. Keep groups.
            pools[ident] = [{'m1': ident, 'm2': r['m4'], 'm3': r['m6'], 'm4': r['m7'],
                            'm5': r['m8'], 'group': r['m2'], 'source_list': r['m1']}
                           for r in rows]
    return pools


def load_extra_cards(paths):
    result = set()
    for path in paths:
        tables = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        result.update(r['m1'] for r in tables.get('ExtraFishCardData', []))
    return result


def gacha_balances(profile, auxiliary):
    result = {name: profile.auxiliary_resources.get(name,
                  auxiliary.get(name, auxiliary.get(name + '_ticket', 0))) for name in
              ('coral', 'gacha_pearl_normal', 'gacha_pearl_premium', 'gacha_badge', 'gacha_support')}
    for name, value in result.items(): integer(value, name, bits=32)
    result.update(gold=profile.gold, cash=profile.cash, gacha=profile.gacha_ticket,
                  gacha_gold=profile.gacha_gold_ticket, gacha_cash=profile.gacha_cash_ticket)
    return result


def draw_gacha(profile, request, pools, catalog, definitions, request_key=None,
               auxiliary_balances=None, rng=None, extra_card_ids=None, gear_affixes=()):
    """10.3.1 Gacha5 HTTP d__172 0x1ef57e8, with free independent draws.

    pick_item_list drives the animation (award quantity); reward_item_list
    drives inventory (final owned count). Rod count means durability only in
    the inventory list. Base source m5 weights define this local lottery, not
    the current official server/event probability. Never trim an unknown pool.
    """
    balances = gacha_balances(profile, auxiliary_balances or {})
    extra_card_ids = extra_card_ids or set()
    if request_key and request_key in profile.shop_transactions:
        cached = deepcopy(profile.shop_transactions[request_key])
        cached['res'].update(balances)
        for key in list(cached['res']):
            if key.startswith('add_'): cached['res'][key] = 0
        current = {i.uid: i for i in profile.items}
        # Extra-card rewards are additive in the native parser. A retry must
        # not add their original delta again; animation picks remain intact.
        cached['res']['reward_item_list'] = [r for r in cached['res']['reward_item_list'] if r['uid'] in current]
        for row in cached['res']['reward_item_list']:
            item = current[row['uid']]
            row.update(id=item.template_id, count=item.count, attr=item.attributes, upgrade=item.upgrade)
        return cached
    count = integer(request.get('gacha_try_count'), 'draw count', bits=32, minimum=1)
    if count not in {1, 10}: raise ValueError('Expected the original one or ten-draw action')
    # OnOpenBox10Gacha 0x398cc60 stores 10, then SendPacketWrapper passes it
    # unchanged to Gacha5. The server supplies eleven awards for that action.
    award_count = 11 if count == 10 else 1
    rows = pools.get(request.get('gacha_id'))
    if not rows: raise UnsupportedShopAction('Original draw pool has not been supplied')
    # Regional gold/cash/ticket pools have the complete ordinary item schema.
    # Badge, essence, coral and modern event pools require separate protocols.
    if not request['gacha_id'].startswith(('gaca_', 'gago_', 'gati_')):
        raise UnsupportedShopAction('This draw family requires a separate reward handler')
    weights = []
    for row in rows:
        if 'group' in row and row['group'] not in {100, 101}:
            raise UnsupportedShopAction('Source draw group requires its own selection rule')
        item_id = row['m2']
        table = definitions.get(item_id, (None, None))[0]
        if item_id not in extra_card_ids and (item_id not in catalog or table not in {
                'ItemRodData', 'ItemReelData', 'ItemLineData', 'ItemBaitData', 'ItemEtcData'}):
            raise UnsupportedShopAction('Draw pool contains an unsupported source item')
        low = integer(row['m3'], 'source minimum quantity', bits=32, minimum=1)
        high = integer(row['m4'], 'source maximum quantity', bits=32, minimum=low)
        if high > 10**9 or table in {'ItemRodData', 'ItemReelData'} and high != 1:
            raise ValueError('Invalid source draw quantity')
        weight = row['m5']
        if type(weight) not in (int, float) or not math.isfinite(weight) or weight < 0:
            raise ValueError('Invalid source draw weight')
        weights.append(weight)
    if not math.isfinite(sum(weights)) or sum(weights) <= 0: raise ValueError('Empty weighted draw pool')
    rng = rng or random.SystemRandom()
    if any('group' in row for row in rows):
        normal = [r for r in rows if r.get('group') == 100]
        guaranteed = [r for r in rows if r.get('group') == 101]
        if not normal or award_count == 11 and not guaranteed:
            raise ValueError('Source draw groups are incomplete')
        # Explicit local 10+1 rule: the eleventh award uses the source's
        # dedicated guarantee group, matching the original UI's promise.
        chosen = iter(rng.choices(normal, weights=[r['m5'] for r in normal], k=min(award_count, 10)))
        bonus = iter(rng.choices(guaranteed, weights=[r['m5'] for r in guaranteed], k=1)) if award_count == 11 else iter(())
        selected = [next(bonus) if i == 10 else next(chosen) for i in range(award_count)]
    else:
        selected = rng.choices(rows, weights=weights, k=award_count)
    candidate = deepcopy(profile)
    picked, inventory, cards = [], {}, []
    add_gold = add_cash = 0
    for row in selected:
        template = row['m2']
        quantity = rng.randint(row['m3'], row['m4'])
        attributes = ''
        table, definition = definitions.get(template, (None, {}))
        if template in extra_card_ids:
            candidate.extra_fish_cards[template] = candidate.extra_fish_cards.get(template, 0) + quantity
            cards.append({'id': template, 'uid': -10, 'count': quantity, 'attr': '', 'upgrade': 0})
        elif template == 'Ie_9998_01':
            candidate.gold += quantity
            add_gold += quantity
        elif template == 'Ie_9999_01':
            candidate.cash += quantity
            add_cash += quantity
        else:
            is_equipment = table in {'ItemRodData', 'ItemReelData'}
            item = (None if is_equipment else next(
                (i for i in candidate.items if i.template_id == template), None))
            owned_count = integer(definition['m36'], 'source durability', bits=32, minimum=1) if is_equipment else quantity
            if item is None:
                item = candidate.grant(template, owned_count, catalog)
                if is_equipment:
                    attributes = item.attributes = roll_gear_affixes(rng, gear_affixes)
            else: item.count += owned_count
            inventory[item.uid] = item
        picked.append({'id': template, 'count': quantity, 'attr': attributes, 'upgrade': 0})
    res = {**gacha_balances(candidate, auxiliary_balances or {}),
           'cash_price': 0, 'gold_price': 0, 'add_gold': add_gold, 'add_cash': add_cash,
           'add_coral': 0, 'reward_mail': False, 'pick_badge_list': [], 'pick_item_list': picked,
           'reward_item_list': [{'id': i.template_id, 'uid': i.uid, 'count': i.count,
                                'attr': i.attributes, 'upgrade': i.upgrade, 'extra_attr': i.extra_attributes}
                               for i in inventory.values()] + cards}
    reply = {'result': {'code': 100, 'message': ''}, 'res': res}
    if request_key:
        candidate.shop_transactions[request_key] = deepcopy(reply)
        while len(candidate.shop_transactions) > 1000:
            del candidate.shop_transactions[next(iter(candidate.shop_transactions))]
    candidate.validate()
    profile.__dict__.update(candidate.__dict__)
    return reply


def load_items(paths):
    items = {}
    for path in paths:
        tables = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        for table, rows in tables.items():
            if not table.startswith('Item') or not table.endswith('Data') or not isinstance(rows, list):
                continue
            for row in rows:
                if isinstance(row, dict) and isinstance(row.get('m2'), str):
                    items[row['m2']] = (table, row)
    return items


def load_material_boxes(paths, definitions):
    """Selectable accessory boxes link their inventory item to a reward pool."""
    accessory_boxes, boxes, pools = set(), {}, {}
    for path in paths:
        tables = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        for row in tables.get('AceCommonData', []):
            if row['m2'] == 'AccBoxPopupList':
                accessory_boxes.update(row['m3'].split(','))
        boxes.update({row['m1']: row['m5'] for row in tables.get('ItemRandomBoxData', [])
                      if row['m1'].startswith('PB_') and row['m7'] is True})
        for row in tables.get('ItemRandomListData', []):
            if row['m6'] == row['m7'] and row['m6'] > 0:
                pools.setdefault(row['m1'], {})[row['m4']] = row['m6']
    result = {}
    for ident in accessory_boxes:
        if ident not in definitions:
            continue
        pool_id = boxes.get(definitions[ident][1].get('m56'))
        if pool_id in pools:
            result[ident] = pools[pool_id]
    return result


ORDINARY_SHOP_ORDER = {
    'ItemRodData': 'm12', 'ItemReelData': 'm12', 'ItemLineData': 'm12', 'ItemBaitData': 'm18',
}
ORDINARY_DISPLAY_GOLD = 1


def _ordinary_order_field(ident, definition):
    if definition[0] == 'ItemEtcData' and ident.startswith('bs_'):
        return 'm13'
    return ORDINARY_SHOP_ORDER.get(definition[0])


def ordinary_price_list(catalog, definitions, reference=None):
    """Use the native shop price list to make regional hidden bait available locally."""
    prices = {row['id']: row for row in reference or []}
    for ident, definition in definitions.items():
        if ident not in catalog:
            continue
        table, row = definition
        hidden_region = REGIONAL_HIDDEN_BAITS.get(ident)
        if table == 'ItemBaitData' and hidden_region is not None and row.get('m46') == hidden_region:
            # The original shop's live price entry takes priority over the
            # hidden raw shop order. Use the existing regional display order.
            order = row.get('m19')
        elif reference is None:
            order = row.get(_ordinary_order_field(ident, definition))
        else:
            continue
        if type(order) is int and order > 0:
            prices[ident] = {'id': ident, 'gold': ORDINARY_DISPLAY_GOLD, 'cash': 0,
                             'event': '', 'order': order, 'count': 0}
    return list(prices.values())


def buy_item(profile, request, catalog, definitions, request_key=None, auxiliary_balances=None):
    """Ordinary shop SendAfter d__314; separate from legacy BuyCashItem.

    The client submits buy_count as the displayed quantity, then replaces
    inventory counts from reward_item_list. Local purchases cost zero.
    """
    auxiliary = {name: (auxiliary_balances or {}).get(name, 0) for name in
                 ('energy', 'coral', 'gacha_badge', 'gacha_pearl_normal', 'gacha_pearl_premium', 'pearl_point')}
    balances = gacha_balances(profile, auxiliary_balances or {})
    auxiliary.update({name: balances[name] for name in auxiliary.keys() & balances.keys()})
    for name, value in auxiliary.items(): integer(value, name, bits=32)
    wallet = {name: balances[name] for name in ('gold', 'cash', 'gacha', 'gacha_gold', 'gacha_cash')}
    if request_key and request_key in profile.shop_transactions:
        cached = deepcopy(profile.shop_transactions[request_key])
        cached['res'].update(wallet, **auxiliary)
        owned = {item.uid: item for item in profile.items}
        cached['res']['reward_item_list'] = [r for r in cached['res']['reward_item_list'] if r['uid'] in owned]
        for reward in cached['res']['reward_item_list']:
            item = owned[reward['uid']]
            reward.update(id=item.template_id, count=item.count, attr=item.attributes, upgrade=item.upgrade)
        return cached
    template, count = request.get('item_id'), request.get('buy_count')
    integer(count, 'ordinary purchase quantity', bits=32, minimum=1)
    if count > 9999 or template not in catalog or template not in definitions:
        raise ValueError('Invalid ordinary item purchase')
    table, row = definitions[template]
    if _ordinary_order_field(template, definitions[template]) is None:
        raise UnsupportedShopAction('Ordinary purchase category has not been implemented')
    candidate = deepcopy(profile)
    equipment = table in {'ItemRodData', 'ItemReelData'}
    if equipment:
        if count != 1: raise ValueError('Equipment purchase requires one instance')
        count = int(row['m36']) or 1  # Zero-durability starter gear still has one owned unit.
    item = next((x for x in candidate.items if x.template_id == template), None) if not equipment else None
    if item is None: item = candidate.grant(template, count, catalog)
    else: item.count += count
    res = {'reward_item_list': [{'id': item.template_id, 'uid': item.uid, 'count': item.count,
                               'attr': item.attributes, 'upgrade': item.upgrade}],
           **wallet}
    for name in ('gold', 'cash', 'coral', 'energy', 'gacha', 'gacha_gold', 'gacha_cash',
                 'gacha_pearl_normal', 'gacha_pearl_premium'):
        res['add_' + name] = 0
    res.update(auxiliary)
    reply = {'result': {'code': 100, 'message': ''}, 'res': res}
    if request_key:
        candidate.shop_transactions[request_key] = deepcopy(reply)
        while len(candidate.shop_transactions) > 1000:
            del candidate.shop_transactions[next(iter(candidate.shop_transactions))]
    candidate.validate()
    profile.__dict__.update(candidate.__dict__)
    return reply


def upgrade_equipment(profile, request, definitions, request_key=None):
    """Native ordinary-upgrade protocol (SendAfter d__565, 10.3.1).

    This menu uses its own API rather than BuyCashItem. Each requested step
    succeeds for free in the independent local profile. The original result
    log drives the client's upgrade animation and inventory update.
    """
    if request_key and request_key in profile.shop_transactions:
        cached = deepcopy(profile.shop_transactions[request_key])
        item = owned_item(profile, cached['res']['item_uid'])
        cached['res'].update(item_id=item.template_id, item_attr=item.attributes, item_upgrade=item.upgrade,
                             gold=profile.gold, cash=profile.cash)
        return cached
    item = owned_item(profile, request.get('item_uid'))
    table, _ = definitions.get(item.template_id, (None, None))
    if table not in {'ItemRodData', 'ItemReelData'} or request.get('item_id') != item.template_id:
        raise ValueError('The upgrade does not match an owned rod or reel')
    count = request.get('upgrade_count', 1)
    integer(count, 'upgrade steps', bits=32, minimum=1)
    if count > 20 or item.upgrade >= 20:
        raise ValueError('Upgrade is beyond the imported UpgradeData range')
    before = item.upgrade
    after = min(before + count, 20)
    res = {'cash': profile.cash, 'gold': profile.gold, 'cash_price': 0, 'gold_price': 0,
           'use_item_uid': 0, 'use_item_count': 0, 'item_id': item.template_id,
           'item_uid': item.uid, 'item_attr': item.attributes, 'item_upgrade': after,
           'item_upgrade_result_log': [{'success': True, 'before_upgrade': level,
                                        'after_upgrade': level + 1}
                                       for level in range(before, after)]}
    item.upgrade = after
    reply = {'result': {'code': 100, 'message': ''}, 'res': res}
    if request_key:
        profile.shop_transactions[request_key] = deepcopy(reply)
        while len(profile.shop_transactions) > 1000:
            del profile.shop_transactions[next(iter(profile.shop_transactions))]
    return reply


def _cash_reply(profile, res, request_key):
    reply = {'result': {'code': 100, 'message': ''}, 'res': res}
    if request_key:
        profile.shop_transactions[request_key] = deepcopy(reply)
        while len(profile.shop_transactions) > 1000:
            del profile.shop_transactions[next(iter(profile.shop_transactions))]
    return reply


def open_material_box(profile, request, catalog, boxes, request_key=None):
    """Open an owned pickable box and return absolute inventory counts."""
    uid = integer(request.get('open_item_uid'), 'box UID', minimum=1)
    if request_key and request_key in profile.shop_transactions:
        reply = deepcopy(profile.shop_transactions[request_key])
        res = reply['res']
        items = {item.uid: item for item in profile.items}
        stock = items[uid].count if uid in items else 0
        res['box_item_data'].update(count=stock, action='update' if stock else 'delete')
        for row in res['reward_item_list']:
            row['count'] = items[row['uid']].count if row['uid'] in items else 0
        res.update(gacha_balances(profile, {}), pearl_crystal=profile.pearl_crystal, add_pearl_crystal=0)
        return reply

    count = integer(request.get('open_count'), 'boxes to open', bits=32, minimum=1)
    pick = request.get('pick_item_id')
    candidate = deepcopy(profile)
    box = owned_item(candidate, uid)
    choices = boxes.get(box.template_id, {})
    if not isinstance(pick, str) or pick not in choices or count > box.count:
        raise ValueError('Invalid selection or insufficient accessory boxes')
    quantity = choices[pick] * count
    reward, _, deltas = progression.apply_reward(candidate, pick, quantity, catalog)
    box.count -= count
    if not box.count:
        candidate.items.remove(box)
    res = {**gacha_balances(candidate, {}), 'pearl_crystal': candidate.pearl_crystal,
           'add_gold': 0, 'add_cash': 0, 'add_coral': 0, 'add_pearl_crystal': 0, **deltas,
           'gold_price': 0, 'cash_price': 0, 'reward_mail': False, 'pick_badge_list': [],
           'box_item_data': {'action': 'update' if box.count else 'delete', 'id': box.template_id,
                             'uid': box.uid, 'count': box.count, 'attr': box.attributes, 'upgrade': box.upgrade},
           'pick_item_list': [{'id': pick, 'count': quantity, 'attr': '', 'upgrade': 0}],
           'reward_item_list': [reward] if reward is not None else []}
    reply = _cash_reply(candidate, res, request_key)
    candidate.validate()
    profile.__dict__.update(candidate.__dict__)
    return reply


def transact(profile, request, catalog, definitions, request_key=None):
    if request_key and request_key in profile.shop_transactions:
        cached = deepcopy(profile.shop_transactions[request_key])
        res = cached['res']
        item = next((row for row in profile.items if row.uid == res.get('item_uid')), None)
        if item is not None and item.template_id != res.get('item_id'):
            definition = definitions[item.template_id][1]
            res.update(item_id=item.template_id, item_count=item.count, item_upgrade=item.upgrade,
                       item_attr=item.attributes, item_upgrade_fail=item.failure_count,
                       item_max_count=int(definition.get('m36', 0)), gold=profile.gold,
                       cash=profile.cash, exp=profile.experience)
        return cached
    action = request.get('action')
    if action == 'RETRY':
        fishing.retry(profile, request)
        res = {'action': action, 'item_id': request['item_id'], 'cash': profile.cash,
               'gold': profile.gold, 'exp': profile.experience, 'add_cash': 0, 'add_gold': 0}
        return _cash_reply(profile, res, request_key)
    if action not in {'BUY_ITEM', 'REPAIR_ROD', 'UPGRADE_ITEM', 'UPGRADE_ITEM_TICKET'}:
        raise UnsupportedShopAction('Local shop action has not been implemented')
    if action == 'BUY_ITEM':
        template = request.get('item_id')
        if template not in catalog or template not in definitions:
            raise ValueError('Item template is absent from the imported content')
        table, row = definitions[template]
        count = request.get('item_count', 1)
        integer(count, 'purchase quantity', bits=32, minimum=1)
        if count > 9999:
            raise ValueError('Purchase quantity exceeds the local bound')
        if table in {'ItemRodData', 'ItemReelData'}:
            count = int(row['m36'])  # count is durability for these two categories
        uid = request.get('item_uid', 0)
        integer(uid, 'item UID')
        if uid:
            item = owned_item(profile, uid)
            if item.template_id != template or table in {'ItemRodData', 'ItemReelData'}:
                raise ValueError('The existing stack does not match this purchase')
            item.count += count
        else:
            attributes = request.get('item_attr', '')
            if not isinstance(attributes, str) or len(attributes) > 8192:
                raise ValueError('Invalid native item options')
            item = profile.grant(template, count, catalog)
            item.attributes = attributes
    else:
        item = owned_item(profile, request.get('item_uid'))
        table, row = definitions.get(item.template_id, (None, None))
        if table not in {'ItemRodData', 'ItemReelData'}:
            raise ValueError('Only a rod or reel supports this local action')
        if action == 'REPAIR_ROD':
            item.count = int(row['m36'])
        else:
            # The supplied UpgradeData contains levels 1..20. Costs are free
            # in this independent local profile; no ticket is consumed.
            item.upgrade = min(item.upgrade + 1, 20)
    res = {'action': action, 'cash': profile.cash, 'gold': profile.gold,
           'exp': profile.experience, 'item_id': item.template_id, 'item_uid': item.uid,
           'item_count': item.count, 'item_upgrade': item.upgrade, 'item_attr': item.attributes,
           'item_upgrade_fail': 0, 'item_max_count': int(row.get('m36', 0)),
           'add_cash': 0, 'add_gold': 0, 'booster_left': 0, 'use_item_count': 0}
    return _cash_reply(profile, res, request_key)
