"""Independent aquarium operations matching original 10.3.1 JSON handlers."""
from copy import deepcopy
from datetime import datetime, timedelta
import math

from .profile import integer, LocalAquarium
from .regions import f32


def growth(fish, definitions, now=None):
    """Original unbuffed normal-aquarium growth and sale-value formulas.

    FishData ctor binds m48/49 and m51..57/74/76/88. UpdateGrowthData
    accumulates time at the tank's growth factor; GetFishGoldPerSec applies
    float32 arithmetic and floor. Movement checkpoints time before changing tanks.
    """
    now = now or datetime.now()
    row = definitions['fish'][fish.fish_id]
    upgrade = definitions.get('upgrades', {}).get(fish.aquarium_id, 1)
    tank_id = fish.aquarium_id.rsplit('_', 1)[0] + '_' + str(upgrade).zfill(2)
    tank = definitions['aquariums'][tank_id]
    minutes, cycles = row['m48'], row['m49']
    integer(minutes, 'growth minutes', bits=32, minimum=1)
    integer(cycles, 'growth cycles', bits=32, minimum=1)
    max_seconds = minutes * cycles * 60
    integer(max_seconds, 'maximum growth seconds', bits=32, minimum=1)
    rate_key = ('m51', 'm52', 'm53', 'm54', 'm55', 'm56', 'm57', 'm74', 'm76', 'm88')[fish.grade - 1]
    growth_factor, gold_factor = f32(float(tank['m9'])), f32(float(tank['m10']))
    if not all(math.isfinite(x) and x > 0 for x in (growth_factor, gold_factor)):
        raise ValueError('Invalid original aquarium growth factors')
    start = datetime.strptime(fish.moved or fish.created, '%Y%m%d%H%M%S')
    end = datetime.strptime(fish.created, '%Y%m%d%H%M%S') + timedelta(seconds=max_seconds)
    elapsed = max(0, int((min(now, end) - start).total_seconds()))
    seconds = min(max_seconds, max(0, int(f32(f32(f32(elapsed) * growth_factor) + f32(fish.total_grow_time)))))
    per_cycle = math.floor(f32(f32(float(row[rate_key])) * gold_factor))
    bonus = math.floor(f32(f32(f32(seconds) / f32(minutes * 60)) * f32(per_cycle)))
    return seconds, fish.gold + bonus, seconds >= max_seconds


def success(res):
    return {'result': {'code': 100, 'message': ''}, 'res': res}


def purchase(profile, request, request_key, tables):
    """Original BUY_AQUA / BUY_AQUASLOT actions, free in this local service.

    ProcBuyCashItemAfter creates new aquariums at upgrade 1 and uses the
    requested upgrade for expansions. AquariumData m7 groups the concrete
    upgrade rows, whose m3 holds the actual capacity.
    """
    ident, action = request.get('aqua_id'), request.get('action')
    owned = next((a for a in profile.aquariums if a.aquarium_id == ident), None)
    if request_key and request_key in profile.shop_transactions:
        reply = deepcopy(profile.shop_transactions[request_key])
        reply['res'].update(gold=profile.gold, cash=profile.cash, exp=profile.experience)
        if owned is not None:
            reply['res'].update(aqua_upgrade=owned.upgrade, aqua_size=owned.capacity)
        return reply
    base = tables.get(ident)
    if base is None or base.get('m7') != ident or not ident.startswith('Aq_'):
        raise ValueError('Expected an original ordinary aquarium base ID')
    target = request.get('aqua_upgrade', 0)
    size = request.get('aqua_size', 0)
    integer(target, 'requested aquarium upgrade', bits=32)
    integer(size, 'requested aquarium size', bits=32)
    if action == 'BUY_AQUA':
        if target not in (0, 1): raise ValueError('A new aquarium starts at upgrade one')
        target, capacity = 1, base['m3']
        # AquariumInfo.CheckCanBuyAquarium limits ordinary consumable tanks.
        if owned is None and base.get('m8') and sum(bool(tables[a.aquarium_id].get('m8'))
                                                   for a in profile.aquariums) >= 7:
            raise ValueError('Original ordinary aquarium ownership limit reached')
        if owned is not None and owned.upgrade != 1:
            raise ValueError('Aquarium already owned at a later upgrade')
    elif action == 'BUY_AQUASLOT':
        if owned is None: raise ValueError('Cannot expand an aquarium that is not owned')
        if target not in (owned.upgrade, owned.upgrade + 1):
            raise ValueError('Aquarium expansion must be the next original upgrade')
        row = tables.get(ident.rsplit('_', 1)[0] + '_' + str(target).zfill(2))
        if row is None or row.get('m7') != ident:
            raise ValueError('Original aquarium upgrade limit reached')
        capacity = row['m3']
    else:
        raise ValueError('Unsupported aquarium purchase action')
    if size not in (0, capacity): raise ValueError('Aquarium capacity does not match original content')
    candidate = deepcopy(profile)
    item = next((a for a in candidate.aquariums if a.aquarium_id == ident), None)
    if item is None:
        candidate.aquariums.append(LocalAquarium(ident, target, capacity))
    else:
        item.upgrade, item.capacity = target, capacity
    reply = success({'action': action, 'aqua_id': ident, 'aqua_size': capacity,
                     'aqua_upgrade': target, 'gold': candidate.gold, 'cash': candidate.cash,
                     'exp': candidate.experience, 'cash_price': 0, 'gold_price': 0,
                     'add_cash': 0, 'add_gold': 0, 'add_energy': 0, 'booster_left': 0,
                     'item_uid': 0, 'item_id': '', 'item_count': 0, 'item_attr': '',
                     'item_upgrade': 0, 'item_upgrade_fail': 0, 'item_max_count': 0,
                     'use_item_count': 0})
    if request_key:
        candidate.shop_transactions[request_key] = deepcopy(reply)
        while len(candidate.shop_transactions) > 1000:
            del candidate.shop_transactions[next(iter(candidate.shop_transactions))]
    candidate.validate()
    profile.__dict__.update(candidate.__dict__)
    return reply


def transaction(profile, request, request_key, definitions=None):
    api = request['api']
    now = datetime.now()
    identity = request_key
    cached = profile.shop_transactions.get(identity) if identity else None
    if (cached is not None and api == 'FishingReqMoveAquaFish2'
            and len(cached['res'].get('aquafish_time_list', [])) != 1):
        cached = None  # Replace replies cached before the single-fish wire fix.
    if cached is not None:
        reply = deepcopy(cached)
        if api == 'FishingReqMoveAquaFish2':
            fish = next((f for f in profile.aquarium_fish if f.uid == request.get('aquafish_uid')), None)
            if fish is None or fish.aquarium_id != request.get('aqua_id'):
                raise ValueError('The fish no longer occupies the previous move destination')
            # The client reconstructs the timestamps from the elapsed values.
            reply['res']['aquafish_time_list'] = [fish.sync_wire(now)]
        elif api == 'FishingReqSellAquaFish2':
            reply['res'].update(gold=profile.gold, cash=profile.cash)
        return reply
    candidate = deepcopy(profile)
    uid = request.get('aquafish_uid', 0)
    integer(uid, 'aquarium fish UID')
    by_id = {a.aquarium_id: a for a in candidate.aquariums}
    aqua_id = request.get('aqua_id', request.get('main_aqua_id', ''))
    if api == 'FishingReqSetMainAqua':
        if aqua_id not in by_id: raise ValueError('Aquarium is not owned')
        candidate.main_aquarium_id = aqua_id
        reply = success({})
    elif api == 'FishingReqMoveAquaFish2':
        if aqua_id not in by_id: raise ValueError('Destination aquarium is not owned')
        fish = next((f for f in candidate.aquarium_fish if f.uid == uid), None)
        if fish is None: raise ValueError('Aquarium fish is not owned')
        old_id = fish.aquarium_id
        if 'old_aqua_id' in request and request['old_aqua_id'] != old_id and old_id != aqua_id:
            raise ValueError('Source aquarium mismatch')
        if old_id != aqua_id:
            if sum(f.aquarium_id == aqua_id for f in candidate.aquarium_fish) >= by_id[aqua_id].capacity:
                raise ValueError('Destination aquarium is full')
            if definitions:
                seconds, value, _ = growth(fish, definitions, now)
                fish.total_grow_time = seconds
                fish.total_grow_gold = value - fish.gold
            fish.aquarium_id = aqua_id
            fish.moved = now.strftime('%Y%m%d%H%M%S')
        # SendAfter d__164 applies EACH time entry to the one moved object,
        # including its UID. Returning unrelated fish corrupts that identity.
        reply = success({'old_aqua_id': old_id, 'aquafish_time_list': [fish.sync_wire(now)]})
    elif api == 'FishingReqSellAquaFish2':
        all_aqua, maximum_only = request.get('is_sell_all_aqua', False), request.get('max_fish_only', False)
        if type(all_aqua) is not bool or type(maximum_only) is not bool:
            raise ValueError('Invalid aquarium sale flags')
        if uid:
            selected = [f for f in candidate.aquarium_fish if f.uid == uid]
            if (not selected and uid not in candidate.removed_aquarium_fish_uids
                    or selected and aqua_id and selected[0].aquarium_id != aqua_id):
                raise ValueError('Aquarium fish is not owned at this destination')
        else:
            if not all_aqua and aqua_id not in by_id: raise ValueError('Aquarium is not owned')
            selected = [f for f in candidate.aquarium_fish if all_aqua or f.aquarium_id == aqua_id]
        if maximum_only and not definitions:
            raise ValueError('Maximum-growth-only aquarium sales require growth support')
        if definitions:
            values = {}
            for fish in selected:
                _, value, mature = growth(fish, definitions, now)
                if mature or not maximum_only:
                    values[fish.uid] = value
            sold, add_gold = set(values), sum(values.values())
        else:
            sold = {f.uid for f in selected}
            add_gold = sum(f.gold + f.total_grow_gold for f in selected)
        if add_gold >= 2**31: raise ValueError('Aquarium sale exceeds native reward range')
        candidate.gold += add_gold
        candidate.aquarium_fish = [f for f in candidate.aquarium_fish if f.uid not in sold]
        candidate.removed_aquarium_fish_uids.extend(sorted(sold))
        # Original parser reads each sellfish_list element with safeLong.
        reply = success({'sellfish_list': sorted(sold), 'gold': candidate.gold,
                         'cash': candidate.cash, 'add_gold': add_gold, 'add_cash': 0})
    else:
        raise ValueError('Unknown aquarium operation')
    if identity: candidate.shop_transactions[identity] = deepcopy(reply)
    while len(candidate.shop_transactions) > 1000:
        del candidate.shop_transactions[next(iter(candidate.shop_transactions))]
    candidate.validate()
    profile.__dict__.update(candidate.__dict__)
    return reply
