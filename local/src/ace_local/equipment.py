"""Owned local equipment and pearls; original 10.3.1 wire schemas.

PhpManager actual HTTP: Swap 0x13f70cc, Favorite 0x4a51a00,
SetMain 0x1400794. Generated BProtocol m1/m2 fields are not HTTP fields.
Login socket_item_data/equip_socket_list: PhpManager 0x2115ef0.
No account transport or official inventory modification.
"""
from copy import deepcopy
import json
from pathlib import Path
import random

from . import balance
from .balance import affix_pool
from .profile import EQUIPMENT_PREFIXES, LocalPearl, equipment_uid, integer
from .inventory import owned_item
from .size_modifiers import options


GEAR_PARTIAL_RESET_APIS = {'FishingReqOptionPartialReset', 'FishingReqOptionMultiplePartialReset'}
GEAR_EVOLUTION_APIS = {'FishingReqItemEvolution', 'FishingReqItemEvolution2'}
GEAR_EVOLUTION_7 = 'FishingReqItemEvolution7thGrade'
GEAR_EVOLUTION_8 = 'FishingReqItemEvolution8thGrade'
HIGH_GEAR_EVOLUTION_APIS = {GEAR_EVOLUTION_7, GEAR_EVOLUTION_8}
ORDINARY_RESET_ACTIONS = {'RESET_RODOPTION', 'RESET_RODOPTION_COUPON'}
SIX_STAR_RESET_TICKET = 'Ie_9001_02'
PEARL_PROCESSING_TICKETS = {'Ie_9020_03', 'Ie_9020_04'}
PEARL_DISASSEMBLY_CURRENCIES = {
    'Ie_9993_01': 'pearl_flour',
    'Ie_9994_01': 'pearl_point',
    'Ie_9028_01': 'pearl_evo_frag',
}


def reset_gear_option(profile, request, item_definitions, available, *, rng=None):
    """Reset the exact slash-terminated token selected in the equipment UI."""
    candidate = deepcopy(profile)
    item = owned_item(candidate, request.get('target_item_uid'))
    table, definition_row = item_definitions.get(item.template_id, (None, {}))
    grade = definition_row.get('m30')
    if table not in {'ItemRodData', 'ItemReelData'} or type(grade) is not int or not 1 <= grade <= 6:
        raise ValueError('This equipment has no supported partial reset ticket')
    ticket = owned_item(candidate, request.get('ticket_item_uid'))
    if ticket.template_id != ('Ie_9009_02' if grade == 6 else 'Ie_9009_01'):
        raise ValueError('Partial reset ticket does not match the equipment grade')
    if ticket.uid in candidate.equipment.values():
        raise ValueError('An equipped item cannot be consumed as a reset ticket')
    continuous = request['api'] == 'FishingReqOptionMultiplePartialReset'
    tries = integer(request.get('try_count'), 'reset tries', bits=32, minimum=1) if continuous else 1
    if ticket.count < tries:
        raise ValueError('Not enough owned partial reset tickets')

    tokens = item.attributes.split('/')
    if tokens[-1] or len(tokens) > 33:
        raise ValueError('Expected original slash-terminated equipment options')
    selector = request.get('reset_option')
    if not isinstance(selector, str) or len(selector) > 14 or not selector.endswith('/'):
        raise ValueError('Invalid partial reset option selector')
    matches = [index for index, token in enumerate(tokens[:-1]) if token and token + '/' == selector]
    if len(matches) != 1 or len(list(options(selector, terminated=True))) != 1:
        raise ValueError('Partial reset option is stale or ambiguous')
    slot = matches[0]
    remaining = '/'.join(token for index, token in enumerate(tokens) if index != slot)
    pool = affix_pool(available, [key for key, _ in options(remaining, terminated=True)])
    goal = request.get('goal_option') if continuous else None
    if not pool or continuous and (not isinstance(goal, str) or goal not in pool):
        raise ValueError('No compatible option or requested goal')
    history = []
    rng = rng or random.SystemRandom()
    progress_key = f'{slot}:{goal}'
    misses = item.option_reset_misses.get(progress_key, 0)
    for _ in range(tries):
        if continuous and misses + 1 >= balance.GEAR_RESET_PITY:
            key, rank = goal, balance.GEAR_RESET_PITY_RANK
        else:
            key = rng.choices(list(pool), weights=list(pool.values()), k=1)[0]
            rank = rng.choices(range(len(balance.AFFIX_RANK_WEIGHTS)), weights=balance.AFFIX_RANK_WEIGHTS, k=1)[0]
        tokens[slot] = f'{key}{rank}'
        history.append(tokens[slot] + '/')
        if not continuous or key == goal:
            item.option_reset_misses = {k: v for k, v in item.option_reset_misses.items()
                                        if not k.startswith(f'{slot}:')}
            break
        misses += 1
        item.option_reset_misses[progress_key] = misses
    ticket.count -= len(history)
    item.attributes = '/'.join(tokens)
    candidate.validate()
    profile.__dict__.update(candidate.__dict__)
    result = {
        'gold': profile.gold, 'cash': profile.cash, 'coral': profile.auxiliary_resources.get('coral', 0),
        'add_gold': 0, 'add_cash': 0, 'add_coral': 0,
        'item_uid': item.uid, 'item_attr': item.attributes, 'item_upgrade': item.upgrade,
        'reward_item_list': [{'id': obj.template_id, 'uid': obj.uid, 'count': obj.count,
                              'attr': obj.attributes, 'upgrade': obj.upgrade,
                              'extra_attr': obj.extra_attributes} for obj in (item, ticket)],
    }
    if continuous:
        result.update(real_count=len(history), used_ticket_count=len(history), result_list=history)
    return {'result': {'code': 100, 'message': ''}, 'res': result}


def reset_ordinary_options(profile, request, item_definitions, modifiers, *, cached=None, rng=None):
    """Normal and advanced whole resets submitted by the original gear menus."""
    batch = request['api'] == 'FishingReqOptionMultipleReset'
    item = owned_item(profile, request.get('reset_item_uid' if batch else 'item_uid'))
    ticket = owned_item(profile, request.get('ticket_item_uid' if batch else 'use_item_uid'))
    if cached is not None:
        replay = deepcopy(cached)
        current = replay['res']
        current.update(gold=profile.gold, cash=profile.cash, add_gold=0, add_cash=0)
        if batch:
            current['coral'] = profile.auxiliary_resources.get('coral', 0)
            current['reward_item_list'] = equipment_reset_response(profile, item, ticket)['res']['reward_item_list']
        else:
            current.update(item_id=item.template_id, item_attr=item.attributes, item_upgrade=item.upgrade,
                           item_count=item.count,
                           item_upgrade_fail=item.failure_count, use_item_count=ticket.count, exp=profile.experience)
        return replay

    table, definition = item_definitions.get(item.template_id, (None, {}))
    if (table not in {'ItemRodData', 'ItemReelData'} or definition.get('m43') is not True
            or not 1 <= definition.get('m30', 0) <= 5):
        raise ValueError('Expected an ordinary resettable rod or reel')
    if batch:
        reset_type = integer(request.get('reset_type'), 'reset type', bits=32)
        tries = integer(request.get('reset_count'), 'reset attempts', bits=32, minimum=1)
        selected = request.get('selected_option_list')
    else:
        if request.get('item_id') != item.template_id or request.get('item_attr') != item.attributes:
            raise ValueError('The reset must name the current equipment and options')
        reset_type = 2
        if request['action'] == 'RESET_RODOPTION_COUPON':
            reset_type = 1 if integer(request.get('cash_price', 0), 'cash price', bits=32) else 0
        tries, selected = 1, []
    if reset_type not in {0, 1, 2} or tries > 1000:
        raise ValueError('Unsupported ordinary reset type or batch size')

    coupons = reset_type != 2
    expected_ticket = 'Ie_9002_01' if coupons else 'Ie_9001_01'
    if ticket.template_id != expected_ticket or ticket.uid in profile.equipment.values():
        raise ValueError('Expected a matching unequipped reset ticket')
    used_per_try = integer(definition['m44'], 'table coupon count', bits=32, minimum=1) if coupons else 1
    gold_per_try = integer(definition['m45'], 'table gold cost', bits=32) if reset_type == 0 else 0
    cash_per_try = integer(definition['m46'], 'table cash cost', bits=32) if reset_type == 1 else 0
    max_tickets = integer(used_per_try * tries, 'maximum ticket deduction', bits=32)
    max_gold = integer(gold_per_try * tries, 'maximum gold deduction', bits=32)
    max_cash = integer(cash_per_try * tries, 'maximum cash deduction', bits=32)
    if ticket.count < max_tickets or profile.gold < max_gold or profile.cash < max_cash:
        raise ValueError('Insufficient local resources for the selected number of resets')

    weights = modifiers.reset_option_weights(item.template_id, definition)
    if not weights:
        raise ValueError('Missing imported reset option weights')
    count = len(list(options(item.attributes, terminated=True))) or None
    if not isinstance(selected, list) or len(selected) > min(count or 3, len(weights)):
        raise ValueError('Invalid reset target list')
    if (any(not isinstance(key, str) or key not in weights for key in selected)
            or len(set(selected)) != len(selected) or batch and not selected):
        raise ValueError('Invalid reset target options')
    targets = set(selected)
    history = []
    rng = rng or random.SystemRandom()
    for _ in range(tries):
        rolled = balance.roll_gear_affixes(rng, modifiers.rods, count=count, type_weights=weights)
        if not rolled or count is not None and rolled.count('/') != count:
            raise ValueError('The imported reset pool cannot fill the item slots')
        history.append(rolled)
        if targets.issubset(key for key, _ in options(rolled, terminated=True)):
            break

    consumed = used_per_try * len(history)
    gold_spent, cash_spent = gold_per_try * len(history), cash_per_try * len(history)
    ticket.count -= consumed
    profile.gold -= gold_spent
    profile.cash -= cash_spent
    item.attributes = history[-1]
    item.upgrade = 0
    item.option_reset_misses.clear()
    reply = equipment_reset_response(profile, item, ticket)
    res = reply['res']
    res.update(add_gold=-gold_spent, add_cash=-cash_spent)
    if batch:
        res.update(real_count=len(history), used_ticket_count=consumed, result_list=history)
    else:
        del res['reward_item_list']
        res.update(action=request['action'], item_uid=item.uid, item_id=item.template_id,
                   item_attr=item.attributes, item_count=item.count, item_upgrade=item.upgrade,
                   item_upgrade_fail=item.failure_count, item_max_count=definition.get('m36', item.count),
                   use_item_count=ticket.count, booster_left=0, exp=profile.experience)
    return reply


def reset_six_star_options(profile, request, item_definitions, available, *, rng=None):
    """MyBagEquipBotInfo_Init_Extra sends the full reset for six-star tackle."""
    item = owned_item(profile, request.get('target_item_uid'))
    table, definition = item_definitions.get(item.template_id, (None, {}))
    if table not in {'ItemRodData', 'ItemReelData'} or definition.get('m30') != 6:
        raise ValueError('The six-star reset requires a six-star rod or reel')
    ticket = owned_item(profile, request.get('ticket_item_uid'))
    if ticket.template_id != SIX_STAR_RESET_TICKET or not ticket.count or ticket.uid in profile.equipment.values():
        raise ValueError('Expected an owned six-star equipment reset ticket')
    # Keep the existing number of slots. The local draw weights also provide
    # an initial slot count for old gear without generated options.
    slot_count = len(list(options(item.attributes, terminated=True)))
    rolled = balance.roll_gear_affixes(rng or random.SystemRandom(), available, count=slot_count or None)
    if not rolled or slot_count and rolled.count('/') != slot_count:
        raise ValueError('The local option pool cannot fill all equipment slots')
    item.attributes = rolled
    item.option_reset_misses.clear()
    ticket.count -= 1
    return equipment_reset_response(profile, item, ticket)


def equipment_reset_response(profile, *updated_items):
    # ProcResponseAfter applies these inventory updates before the result popup.
    return {'result': {'code': 100, 'message': ''}, 'res': {
        'gold': profile.gold, 'cash': profile.cash, 'coral': profile.auxiliary_resources.get('coral', 0),
        'reward_item_list': [{'id': row.template_id, 'uid': row.uid, 'count': row.count,
                              'attr': row.attributes, 'upgrade': row.upgrade,
                              'evo_grade': row.evolution_grade, 'extra_attr': row.extra_attributes}
                             for row in updated_items],
    }}


def load_gear_evolution(paths):
    recipes = {}
    for path in paths:
        tables = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        recipes.update({row['m1']: row for row in tables.get('EvolutionInfo2', []) if row['m5'] > 0})
    return recipes


def load_high_gear_evolution(paths):
    seventh, eighth = {}, {}
    for path in paths:
        tables = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        seventh.update({row['m1']: row for row in tables.get('EvolutionInfo', []) if row['m9'] and row['m11']})
        eighth.update({(row['m1'], row['m2']): row for row in tables.get('EvolutionInfo3', [])})
    return seventh, eighth


def _update_evolved_gear(item, target_id, target):
    item.template_id = target_id
    item.count = min(item.count, target['m36'] or 1)
    item.failure_count = 0
    item.option_reset_misses.clear()


def evolve_high_gear(profile, request, definitions, seventh, eighth, *, cached=None):
    uid = integer(request.get('target_item_uid'), 'evolving equipment UID', minimum=1)
    if cached is not None:
        owned = {item.uid: item for item in profile.items}
        owned_item(profile, uid)
        items = [owned[record['uid']] for record in cached['res']['reward_item_list'] if record['uid'] in owned]
        reply = equipment_reset_response(profile, *items)
        reply['res'].update(success=True, add_cash=0, add_coral=0)
        return reply

    candidate = deepcopy(profile)
    item = owned_item(candidate, uid)
    is_seventh = request['api'] == GEAR_EVOLUTION_7
    if is_seventh:
        recipe = seventh.get(item.template_id)
        target_id = recipe['m2'] if recipe is not None else ''
        star = 7
    else:
        target_id = request.get('next_item_id')
        if not isinstance(target_id, str):
            raise ValueError('Missing eight-star target equipment ID')
        recipe = eighth.get((item.template_id, target_id))
        star = 8
    kind, source = definitions.get(item.template_id, (None, {}))
    target_kind, target = definitions.get(target_id, (None, {}))
    if (recipe is None or item.count < 1 or kind not in {'ItemRodData', 'ItemReelData'}
            or target_kind != kind or source.get('m30') != star - 1 or target.get('m30') != star):
        raise ValueError('No matching high-star evolution recipe')

    cash = integer(request.get('cash_price', 0), 'evolution cash price', bits=32)
    coral = integer(request.get('coral_price', 0), 'evolution coral price', bits=32)
    if bool(cash) == bool(coral):
        raise ValueError('Choose a single local evolution currency')
    if is_seventh:
        price_options = (recipe['m12' if cash else 'm13'],)
        required = [(recipe['m8'], recipe['m9']), (recipe['m10'], recipe['m11'])]
    else:
        price_options = (recipe['m20'], recipe['m22']) if cash else (recipe['m21'], recipe['m23'])
        discounted = (cash or coral) != price_options[0]
        required = [(recipe[f'm{column}'], recipe[f'm{column + 1 + discounted}'])
                    for column in (8, 11, 14, 17)]
    if (cash or coral) not in price_options:
        raise ValueError('Evolution currency cost does not match the recipe')
    balance = candidate.auxiliary_resources.get('coral', 0)
    if cash > candidate.cash or coral > balance:
        raise ValueError('Insufficient local evolution balance')

    updated = []
    for index, (ident, cost) in enumerate(required, 1):
        if is_seventh:
            stack = owned_item(candidate, request.get(f'material_{index}_uid'))
            count_field = f'material_{index}_price'
            if stack.template_id != ident:
                raise ValueError('Seven-star evolution material does not match the recipe')
            stacks = [stack]
        else:
            if request.get(f'need_item_{index}_id') != ident:
                raise ValueError('Eight-star evolution material does not match the recipe')
            count_field = f'need_item_{index}_price'
            stacks = [row for row in candidate.items if row.template_id == ident and row.count > 0]
        if integer(request.get(count_field), count_field, bits=32) != cost or sum(row.count for row in stacks) < cost:
            raise ValueError('Insufficient high-star materials or mismatched recipe quantity')
        remaining = cost
        for stack in stacks:
            used = min(remaining, stack.count)
            if not used:
                break
            stack.count -= used
            remaining -= used
            updated.append(stack)

    candidate.cash -= cash
    candidate.auxiliary_resources['coral'] = balance - coral
    _update_evolved_gear(item, target_id, target)
    reply = equipment_reset_response(candidate, item, *updated)
    reply['res'].update(success=True, add_cash=-cash, add_coral=-coral)
    candidate.validate()
    profile.__dict__.update(candidate.__dict__)
    return reply


def evolve_gear(profile, request, definitions, recipes, *, cached=None):
    uid = integer(request.get('item_uid'), 'evolving equipment UID', minimum=1)
    if cached is not None:
        current = owned_item(profile, uid)
        reply = equipment_reset_response(profile, current)
        reply['res'].update(item_uid=uid, success=True, gold_price=0,
                            update_item_list=deepcopy(cached['res']['update_item_list']))
        return reply

    candidate = deepcopy(profile)
    item = owned_item(candidate, uid)
    recipe = recipes.get(item.template_id)
    kind, _ = definitions.get(item.template_id, (None, {}))
    if item.count < 1 or recipe is None or kind not in {'ItemRodData', 'ItemReelData'}:
        raise ValueError('No ordinary evolution recipe for the owned equipment')
    target_id = recipe['m2']
    target_kind, target = definitions.get(target_id, (None, {}))
    if target_kind != kind or not 2 <= target.get('m30', 0) <= 6:
        raise ValueError('Invalid ordinary evolution result')

    materials = request.get('use_item_list')
    if not isinstance(materials, list) or len(materials) != recipe['m5']:
        raise ValueError('Wrong number of evolution materials')
    for material_uid in materials:
        integer(material_uid, 'evolution material UID', minimum=1)
    if uid in materials or len(materials) != len(set(materials)):
        raise ValueError('Repeated or self-consuming evolution material')
    worn = set(candidate.equipment.values())
    removals = []
    for material_uid in materials:
        material = owned_item(candidate, material_uid)
        material_kind, row = definitions.get(material.template_id, (None, {}))
        if (material_kind not in {'ItemRodData', 'ItemReelData'} or row.get('m30') != recipe['m7']
                or row.get('m52') != recipe['m6'] or not row.get('m51') or material.count < 1
                or material.locked or material.socket_uids or material_uid in worn):
            raise ValueError('Evolution material does not match the recipe or is protected')
        removals.append({'action': 'delete', 'id': material.template_id, 'uid': material.uid,
                         'count': 0, 'attr': '', 'upgrade': 0})

    gold_price = recipe['m3']
    if candidate.gold < gold_price:
        raise ValueError('Not enough local gold for evolution')
    candidate.gold -= gold_price
    candidate.items = [row for row in candidate.items if row.uid not in materials]
    _update_evolved_gear(item, target_id, target)
    reply = equipment_reset_response(candidate, item)
    reply['res'].update(item_uid=uid, success=True, gold_price=gold_price, update_item_list=removals)
    candidate.validate()
    profile.__dict__.update(candidate.__dict__)
    return reply


def load_pearls(paths):
    result = {}
    for path in paths:
        tables = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        for row in tables.get('JewelleryData', []):
            result.setdefault(row['m2'], []).append(row)
    return result


def load_growth(paths):
    result = {'prefixes': set(), 'ranks': set(), 'rank_bands': {},
              'material_exp': {}, 'material_points': {}, 'extra_steps': {}, 'disassembly': {}}
    for path in paths:
        tables = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        result['prefixes'].update(r['m1'] for r in tables.get('RandomJewelleryData', []))
        result['ranks'].update(int(r['m1']) for r in tables.get('JewelleryProbability01Data', []))
        result['rank_bands'].update({r['m2']: (r['m3'], r['m4'])
                                     for r in tables.get('PearlFixOptionProbability', [])
                                     if r['m1'] == 'default'})
        result['material_exp'].update({r['m1']: r for r in tables.get('JewelleryUpgradeExpData', [])})
        result['material_points'].update({r['m1']: r for r in tables.get('JewelleryUpgradeOptionData', [])})
        result['extra_steps'].update({r['m1']: r for r in tables.get('JewelleryUpgProbabilityData', [])})
        result['disassembly'].update({(r['m2'], r['m3'], r['m4']): (r['m5'], r['m6'])
                                      for r in tables.get('JewelleryDisassembleData', [])})
    return result


def definition(pearl, definitions, grade=None):
    grade = pearl.grade if grade is None else grade
    row = next((r for r in definitions.get(pearl.template_id, []) if r.get('m5') == grade), None)
    if row is None: raise ValueError('Pearl grade is absent from supplied source')
    return row


def max_experience(pearl, definitions):
    # JewelleryData constructor 0x3456f80 maps m28 to +0xc8, m_iPearlExp.
    # GetJewelleryUpgradeExp 0x37f5728 returns that value for this grade.
    return integer(definition(pearl, definitions)['m28'], 'source pearl experience', bits=32)


def _pearl_rank_distribution(template_id, growth):
    if not growth['ranks']:
        raise ValueError('Pearl option ranks have not been supplied')
    low, high = growth['rank_bands'].get(template_id, (min(growth['ranks']), max(growth['ranks'])))
    ranks = sorted(rank for rank in growth['ranks'] if low <= rank <= high)
    if not ranks:
        raise ValueError('Pearl type has no rank in its source band')
    return ranks, [1 + min(rank - low, high - rank) for rank in ranks]


def evolution_options(row, attributes, growth, *, rng=None):
    """Grow only the new slots, using client option codes and rank bands."""
    count = integer(row['m7'], 'source pearl option count', bits=32)
    slots = [slot for slot in attributes.split('/') if slot]
    if len(slots) >= count:
        return attributes
    if count > 5:
        raise ValueError('Pearl option source has not been supplied')
    ranks, weights = _pearl_rank_distribution(row['m2'], growth)
    existing = [key for key, _ in options(attributes)]
    rng = rng or random.SystemRandom()
    while len(slots) < count:
        pool = affix_pool(growth['prefixes'], existing, pearl=True)
        if not pool:
            raise ValueError('Not enough compatible pearl options for this grade')
        key = rng.choices(list(pool), weights=list(pool.values()), k=1)[0]
        rank = rng.choices(ranks, weights=weights, k=1)[0]
        slots.append(f'{key}{rank}')
        existing.append(key)
    return '/'.join(slots)


def grow(profile, request, definitions):
    """Original PhpManager ExpUpMulti 0x210b778; points are free locally."""
    uids = request.get('pearl_uid_list')
    if not isinstance(uids, list) or not 1 <= len(uids) <= 500:
        raise ValueError('Expected selected owned pearl UIDs')
    for uid in uids: integer(uid, 'growth pearl UID', minimum=1)
    if len(set(uids)) != len(uids): raise ValueError('Duplicate growth pearl UID')
    budget = integer(request.get('currency_count'), 'growth experience', bits=32, minimum=1)
    candidate = deepcopy(profile)
    pearls = [target(candidate, uid) for uid in uids]
    # A selected point pool is assigned in request order, bounded by the
    # original grade's experience requirement. The local pool is not charged.
    for pearl in pearls:
        limit = max_experience(pearl, definitions)
        amount = min(max(0, limit - pearl.experience), budget)
        pearl.experience += amount
        budget -= amount
    candidate.validate()
    profile.__dict__.update(candidate.__dict__)
    return {'result': {'code': 100, 'message': ''}, 'res': {
        'pearl_point': candidate.pearl_point,
        'update_pearl_list': [pearl_wire(candidate, p) for p in pearls]}}


def use_pearl_point(profile, request, definitions, *, replay=False):
    uid = integer(request.get('socket_item_uid'), 'pearl UID', minimum=1)
    added = 0
    if replay:
        pearl = next((p for p in profile.pearls if p.uid == uid), None)
    else:
        pearl = target(profile, uid)
        requested = integer(request.get('add_exp'), 'pearl growth points', bits=32, minimum=1)
        added = min(requested, max_experience(pearl, definitions) - pearl.experience)
        if added <= 0 or added > profile.pearl_point:
            raise ValueError('The pearl is full or the local point balance is insufficient')
        pearl.experience += added
        profile.pearl_point -= added
    res = {'pearl_point': profile.pearl_point, 'add_pearl_point': -added}
    if pearl is not None:
        res['update_socket_item'] = pearl_wire(profile, pearl)
    return {'result': {'code': 100, 'message': ''}, 'res': res}


def disassemble_pearls(profile, request, growth, *, replay=False, rng=None):
    balances = {value: getattr(profile, value) for value in PEARL_DISASSEMBLY_CURRENCIES.values()}
    res = {**balances, **dict.fromkeys(('add_' + key for key in balances), 0)}
    if replay:
        return {'result': {'code': 100, 'message': ''}, 'res': res}
    currency_id = request.get('currency_id')
    currency = PEARL_DISASSEMBLY_CURRENCIES.get(currency_id)
    uids = request.get('pearl_uid_list')
    if currency is None or not isinstance(uids, list) or not 1 <= len(uids) <= 500:
        raise ValueError('Expected a pearl disassembly reward and selected owned pearls')
    for uid in uids:
        integer(uid, 'disassembly pearl UID', minimum=1)
    selected = set(uids)
    if len(selected) != len(uids):
        raise ValueError('Duplicate disassembly pearl UID')
    equipped = {uid for item in profile.items for uid in item.socket_uids}
    ranges = []
    for uid in uids:
        pearl = target(profile, uid)
        if pearl.favorite or uid == profile.main_pearl_uid or uid in equipped:
            raise ValueError('Protected or equipped pearl cannot be disassembled')
        low, high = growth['disassembly'].get((pearl.template_id, pearl.grade, currency_id), (None, None))
        integer(low, 'source minimum disassembly reward', bits=32)
        integer(high, 'source maximum disassembly reward', bits=32, minimum=low)
        ranges.append((low, high))
    rng = rng or random.SystemRandom()
    gained = sum(rng.randint(low, high) for low, high in ranges)
    new_balance = integer(balances[currency] + gained, 'disassembly wallet', bits=32)
    profile.pearls = [pearl for pearl in profile.pearls if pearl.uid not in selected]
    setattr(profile, currency, new_balance)
    res[currency] = new_balance
    res['add_' + currency] = gained
    return {'result': {'code': 100, 'message': ''}, 'res': res}


def _normal_growth_materials(profile, main_uid, uids, growth):
    if not isinstance(uids, list) or len(uids) > 20:
        raise ValueError('Invalid pearl growth materials')
    for uid in uids:
        integer(uid, 'growth material UID', minimum=1)
    if main_uid in uids or len(set(uids)) != len(uids):
        raise ValueError('Duplicate or self-consuming growth material')
    equipped = {uid for item in profile.items for uid in item.socket_uids}
    experience = points = 0
    for uid in uids:
        material = target(profile, uid)
        if material.favorite or profile.main_pearl_uid == uid or uid in equipped:
            raise ValueError('Protected or equipped pearl cannot be consumed')
        field = f'm{material.grade + 2}'
        xp_row = growth['material_exp'].get(material.template_id, {})
        point_row = growth['material_points'].get(material.template_id, {})
        experience += integer(xp_row.get(field), 'source growth material experience', bits=32)
        points += integer(point_row.get(field), 'source growth material points', bits=32)
    return experience, points


def _growth_consumable(profile, uid, expected_id):
    item = owned_item(profile, uid)
    if item.template_id != expected_id or item.count < 1 or uid in profile.equipment.values():
        raise ValueError('Invalid or empty pearl growth consumable')
    return item


def _upgrade_pearl_slot(pearl, growth, probability, rng):
    base = [token for token in pearl.attributes.split('/') if token]
    parsed = list(options(pearl.attributes))
    if len(base) != len(parsed) or len(base) > 5:
        raise ValueError('Invalid base pearl options')
    extra = [token for token in pearl.extra_attributes.split('/') if token]
    eligible = []
    for index, (key, _) in enumerate(parsed):
        previous = list(options(extra[index])) if index < len(extra) else []
        rank = previous[0][1] if previous and previous[0][0] == key else 0
        next_value = growth['extra_steps'].get(key, {}).get(f'm{rank + 2}', 0)
        if rank < 10 and next_value > 0:
            eligible.append((index, key, rank))
    if not eligible:
        raise ValueError('No pearl option has another growth stage')
    index, key, rank = rng.choice(eligible)
    before = f'{key}{rank}'
    if rng.random() >= probability:
        return index, before, before
    while len(extra) < len(base):
        extra.append(parsed[len(extra)][0] + '0')
    after = f'{key}{rank + 1}'
    extra[index] = after
    pearl.extra_attributes = '/'.join(extra)
    return index, before, after


def compose(profile, request, definitions, growth, *, rng=None):
    """Apply a pearl growth action using the native PearlCompose envelope."""
    mode = integer(request.get('compose_type'), 'pearl compose type', bits=32, minimum=1)
    currency = {1: 'Ie_9998_01', 2: 'Ie_9999_01', 3: 'Ie_9010_01'}.get(mode)
    if currency is None or request.get('currency_id') != currency:
        raise ValueError('Pearl growth currency does not match its mode')
    candidate = deepcopy(profile)
    pearl = target(candidate, request.get('main_pearl_uid'))
    materials = request.get('material_pearl_uid_list', [])
    experience, points = _normal_growth_materials(candidate, pearl.uid, materials, growth)
    ticket_uid = integer(request.get('ticket_item_uid', 0), 'growth ticket UID')
    catalyst_uid = integer(request.get('rainbow_pearl_uid', 0), 'growth catalyst UID')
    black_label = pearl.template_id == 'Je_5001_01'
    consumed_items = []
    if ticket_uid:
        if mode == 1:
            raise ValueError('A growth ticket requires premium pearl growth')
        consumed_items.append(_growth_consumable(candidate, ticket_uid,
                                                  'Ie_9020_02' if black_label else 'Ie_9020_01'))
    if catalyst_uid:
        consumed_items.append(_growth_consumable(candidate, catalyst_uid,
                                                  'Ie_9021_02' if black_label else 'Ie_9021_01'))
    if not materials and not consumed_items:
        raise ValueError('Pearl growth requires materials or a growth consumable')
    remaining_exp = max(0, max_experience(pearl, definitions) - pearl.experience)
    if mode == 1 and remaining_exp == 0:
        raise ValueError('Pearl growth experience is already full')
    pearl.experience += remaining_exp if catalyst_uid else min(remaining_exp, experience)
    order, before, after = -1, '', ''
    if mode != 1:
        cap = balance.PEARL_GROWTH_POINTS_MAX
        progress = 1. if catalyst_uid else min(cap, points) / cap
        minimum = balance.PEARL_GROWTH_MIN_CHANCE
        probability = min(1., minimum + (1. - minimum) * progress
                          + balance.PEARL_GROWTH_TICKET_BONUS * bool(ticket_uid))
        order, before, after = _upgrade_pearl_slot(pearl, growth, probability, rng or random.SystemRandom())
    consumed_pearls = set(materials)
    candidate.pearls = [p for p in candidate.pearls if p.uid not in consumed_pearls]
    for item in consumed_items:
        item.count -= 1
    candidate.validate()
    profile.__dict__.update(candidate.__dict__)
    return {'result': {'code': 100, 'message': ''}, 'res': {
        'gold': profile.gold, 'cash': profile.cash, 'coral': profile.auxiliary_resources.get('coral', 0),
        'add_gold': 0, 'add_cash': 0, 'add_coral': 0,
        'picked_attr': before, 'composed_picked_attr': after, 'picked_attr_order': order,
        'updated_socket_list': [pearl_wire(profile, pearl)],
        'reward_item_list': [{'id': item.template_id, 'uid': item.uid, 'count': item.count,
                              'attr': item.attributes, 'upgrade': item.upgrade} for item in consumed_items]}}


def reroll_pearl_step(profile, request, definitions, growth, *, rng=None):
    """Reset a base rank, with a local slot selector and reply schema."""
    if request.get('is_event', False) is not False:
        raise ValueError('Local pearl processing uses the standard rank distribution')
    candidate = deepcopy(profile)
    pearl = target(candidate, request.get('pearl_uid'))
    row = definition(pearl, definitions)
    if row['m5'] < 5:
        raise ValueError('Pearl processing requires a five-star pearl')
    ticket = owned_item(candidate, request.get('ticket_item_uid'))
    if (ticket.template_id not in PEARL_PROCESSING_TICKETS or ticket.count < 1
            or ticket.uid in candidate.equipment.values()):
        raise ValueError('Invalid or empty pearl processing ticket')

    tokens = pearl.attributes.split('/')
    positions = [index for index, token in enumerate(tokens) if token]
    parsed = list(options(pearl.attributes))
    if (not 1 <= len(positions) <= min(5, row['m7']) or len(parsed) != len(positions)
            or any(rank not in growth['ranks'] or key not in growth['prefixes'] for key, rank in parsed)):
        raise ValueError('Invalid base pearl options')
    rng = rng or random.SystemRandom()
    if ticket.template_id == 'Ie_9020_04':
        order = integer(request.get('option_index'), 'pearl option index', bits=32)
        if order >= len(positions):
            raise ValueError('Pearl processing option index is out of bounds')
    else:
        if 'option_index' in request:
            raise ValueError('A random processing ticket cannot select an option')
        order = rng.choice(range(len(positions)))
    ranks, weights = _pearl_rank_distribution(pearl.template_id, growth)
    rank = rng.choices(ranks, weights=weights, k=1)[0]
    position = positions[order]
    before = tokens[position]
    after = f'{parsed[order][0]}{rank}'
    tokens[position] = after
    pearl.attributes = '/'.join(tokens)
    ticket.count -= 1
    candidate.validate()
    profile.__dict__.update(candidate.__dict__)
    return {'result': {'code': 100, 'message': ''}, 'res': {
        'picked_attr': before, 'rerolled_attr': after, 'picked_attr_order': order,
        'updated_socket_list': [pearl_wire(profile, pearl)],
        'reward_item_list': [{'id': ticket.template_id, 'uid': ticket.uid, 'count': ticket.count,
                              'attr': ticket.attributes, 'upgrade': ticket.upgrade}]}}


def evolve(profile, request, definitions, growth):
    """Original PhpManager PearlEvolution 0x193a6e0, free local costs."""
    candidate = deepcopy(profile)
    pearl = target(candidate, request.get('main_pearl_uid'))
    needed = max_experience(pearl, definitions)
    if not needed or pearl.experience < needed:
        raise ValueError('Pearl experience is insufficient or grade is at maximum')
    next_row = definition(pearl, definitions, pearl.grade + 1)
    materials = request.get('material_pearl_uid_list', [])
    if not isinstance(materials, list) or len(materials) > 20:
        raise ValueError('Invalid pearl evolution materials')
    for uid in materials: integer(uid, 'material pearl UID', minimum=1)
    rainbow = integer(request.get('rainbow_pearl_uid', 0), 'rainbow pearl UID')
    consumed = [*materials, *([rainbow] if rainbow else [])]
    if len(set(consumed)) != len(consumed) or pearl.uid in consumed:
        raise ValueError('Duplicate or self-consuming evolution material')
    for uid in consumed:
        material = target(candidate, uid)
        if (material.favorite or candidate.main_pearl_uid == uid
                or any(uid in i.socket_uids for i in candidate.items)):
            raise ValueError('Protected or equipped pearl cannot be consumed')
    pearl.grade += 1
    pearl.experience = 0
    pearl.attributes = evolution_options(next_row, pearl.attributes, growth)
    # The original handler removes each submitted material instance by UID.
    candidate.pearls = [p for p in candidate.pearls if p.uid not in consumed]
    candidate.validate()
    profile.__dict__.update(candidate.__dict__)
    return {'result': {'code': 100, 'message': ''}, 'res': {
        'gold': candidate.gold, 'cash': candidate.cash, 'add_gold': 0, 'add_cash': 0,
        'reward_mail': False, 'updated_socket_list': [pearl_wire(candidate, pearl)]}}


def evolve_multi(profile, request, definitions, growth):
    """Current bulk UI: PhpManager 0x210c3c8 / legacy 0x193b62c."""
    uids = request.get('pearl_uid_list')
    if not isinstance(uids, list) or not 1 <= len(uids) <= 20:
        raise ValueError('Expected 1..20 evolution pearl UIDs')
    for uid in uids: integer(uid, 'evolution pearl UID', minimum=1)
    if len(set(uids)) != len(uids): raise ValueError('Duplicate evolution pearl UID')
    candidate = deepcopy(profile)
    updated = []
    for uid in uids:
        if request['api'] == 'FishingReqPearlEvolutionMultiZeroStar' and target(candidate, uid).grade != 0:
            raise ValueError('Zero-star evolution requires zero-star pearls')
        result = evolve(candidate, {'main_pearl_uid': uid}, definitions, growth)
        updated.extend(result['res']['updated_socket_list'])
    candidate.validate()
    profile.__dict__.update(candidate.__dict__)
    return {'result': {'code': 100, 'message': ''}, 'res': {
        'gold': candidate.gold, 'cash': candidate.cash, 'add_gold': 0, 'add_cash': 0,
        'pearl_evo_frag': candidate.pearl_evo_frag, 'add_pearl_evo_frag': 0,
        'reward_mail': False, 'updated_socket_list': updated}}


def prepare_quest(profile, request, quests, definitions):
    """Quest entry notification 0x4b9b678, separate from EventReward.

    QuestTutItemInfo 0x3dc23c8/0x3dc2740 submits separate TU_2025 keys.
    Each teaching gift is a new instance: the native response handler calls
    AddSocketItem, which appends rather than updating an existing pearl UID.
    Normal story completion rewards still come from EventReward.
    """
    ident = request.get('quest_id')
    tutorial_keys = {'TU_2025_GEM_EQ_ITEM', 'TU_2025_GEM_EVO_ITEM'}
    if ident not in quests and ident not in tutorial_keys:
        raise ValueError('Unknown original quest')
    candidate = deepcopy(profile)
    new = []
    if ident not in candidate.prepared_quests:
        if ident in tutorial_keys or ident == 'Q01010_03' and not candidate.pearls:
            pearl = grant(candidate, 'Je_1001_01', definitions)
            if ident == 'TU_2025_GEM_EVO_ITEM':
                pearl.experience = max_experience(pearl, definitions)
            new.append(pearl_wire(candidate, pearl))
        candidate.prepared_quests.append(ident)
    candidate.validate()
    profile.__dict__.update(candidate.__dict__)
    return {'result': {'code': 100, 'message': ''}, 'res': {
        'gold': candidate.gold, 'cash': candidate.cash, 'exp': candidate.experience,
        'level': candidate.level or 1, 'add_gold': 0, 'add_cash': 0, 'add_exp': 0,
        'new_mail': False, 'reward_mail': [], 'reward_item_list': [],
        'socket_item_data': new}}


def grant(profile, template, definitions):
    if template not in definitions:
        raise ValueError('Pearl is absent from supplied source table')
    pearl = LocalPearl(template_id=template, uid=profile.next_item_uid)
    profile.next_item_uid += 1
    profile.pearls.append(pearl)
    return pearl


def target(profile, uid):
    integer(uid, 'pearl UID', minimum=1)
    pearl = next((p for p in profile.pearls if p.uid == uid), None)
    if pearl is None: raise ValueError('Pearl is not owned')
    return pearl


def pearl_wire(profile, pearl):
    parent = next((i.uid for i in profile.items if pearl.uid in i.socket_uids), 0)
    return {'target_item_uid': parent, 'socket_item_uid': pearl.uid,
            'item_id': pearl.template_id, 'attribute': pearl.attributes,
            'extra_attr': pearl.extra_attributes, 'count': pearl.count,
            'grade': pearl.grade, 'exp': pearl.experience, 'favorite': pearl.favorite}


def select(profile, request):
    updates = {}
    for key in [*EQUIPMENT_PREFIXES, 'equip_badge_uid', *(f'equip_booster{i}_uid' for i in range(1, 7))]:
        if key not in request: continue
        uid = equipment_uid(key, request[key])
        if uid and key in EQUIPMENT_PREFIXES:
            item = owned_item(profile, uid)
            if not item.template_id.startswith(EQUIPMENT_PREFIXES[key]) or item.count < 1:
                raise ValueError('Equipment category/count does not match slot')
        updates[key] = uid
    if not updates: raise ValueError('No equipment selected')
    profile.equipment.update(updates)
    return {'code': 100, 'data': {}}


def swap(profile, request):
    candidate = deepcopy(profile)
    main = owned_item(candidate, request.get('main_item_uid'))
    if request.get('main_item_id') != main.template_id or not main.template_id.startswith(('Ro_', 'Re_')):
        raise ValueError('Pearl target must match an owned rod/reel')
    clear = integer(request.get('clear_socket_item_uid', 0), 'removed pearl UID')
    equip = integer(request.get('equip_socket_item_uid', 0), 'equipped pearl UID')
    other_uid = integer(request.get('other_item_uid', 0), 'other equipment UID')
    if equip: target(candidate, equip)
    def reply():
        return {'result': {'code': 100, 'message': ''}, 'res': {
            'gold': candidate.gold, 'add_gold': 0,
            'socket_equip_info': {'target_item_uid': main.uid,
                                  'equip_item_list': list(main.socket_uids)}}}
    if equip and equip in main.socket_uids: return reply()
    if clear:
        if clear not in main.socket_uids: raise ValueError('Stale socket selection')
        index = main.socket_uids.index(clear)
    else:
        index = len(main.socket_uids)
        if index >= 6: raise ValueError('No supported pearl slot remains')
        main.socket_uids.append(0)
    source = next((i for i in candidate.items if equip and equip in i.socket_uids), None)
    if source is not None:
        if source.uid != other_uid or source.template_id != request.get('other_item_id'):
            raise ValueError('Pearl source does not match request')
        # SendAfter d__260 rebuilds the source list without the moved pearl.
        # The pearl removed from the destination returns to the inventory.
        source.socket_uids.remove(equip)
    elif other_uid:
        raise ValueError('Pearl has no such source equipment')
    main.socket_uids[index] = equip
    for item in candidate.items:
        item.socket_uids = [uid for uid in item.socket_uids if uid]
    candidate.validate()
    profile.__dict__.update(candidate.__dict__)
    return reply()


def clear(profile, request):
    """BuyCashItem SOCKET_CLEAR, native response parser 0x212604c."""
    item = owned_item(profile, request.get('item_uid'))
    if request.get('item_id') != item.template_id:
        raise ValueError('Socket target does not match equipment')
    pearl = target(profile, request.get('use_item_uid'))
    parent = next((i for i in profile.items if pearl.uid in i.socket_uids), None)
    if parent is not None and parent.uid != item.uid:
        raise ValueError('Pearl belongs to another equipment instance')
    if parent is not None: parent.socket_uids.remove(pearl.uid)
    fields = {'action': 'SOCKET_CLEAR', 'cash': profile.cash, 'gold': profile.gold,
              'exp': profile.experience, 'add_cash': 0, 'add_gold': 0,
              'item_id': item.template_id, 'item_uid': item.uid,
              'socket_item_uid': pearl.uid, 'updated_socket': pearl_wire(profile, pearl),
              'socket_equip_info': {'target_item_uid': item.uid,
                                    'equip_item_list': list(item.socket_uids)}}
    return {'result': {'code': 100, 'message': ''}, 'res': fields}


def transact(profile, request):
    api = request['api']
    if api == 'equip_change': return select(profile, request)
    if api == 'FishingReqPearlSwap': return swap(profile, request)
    if api == 'FishingReqPearlFavorite':
        pearl = target(profile, request.get('socket_item_uid'))
        state = request.get('state')
        if type(state) not in (int, bool) or state not in (0, 1):
            raise ValueError('Expected native favorite state 0/1')
        pearl.favorite = bool(state)
        fields = {'state': pearl.favorite}
    elif api == 'FishingReqSetMainPearl':
        uid = request.get('main_socket_item_uid')
        integer(uid, 'main pearl UID')
        if uid: target(profile, uid)
        profile.main_pearl_uid = uid
        fields = {'main_socket_item_uid': uid}
    else:
        raise ValueError('Unsupported pearl operation')
    return {'result': {'code': 100, 'message': ''}, 'res': fields}
