"""Independent fishing transactions for the original client's measured APIs.

Fish selection can use original region tables or a fixed diagnostic fixture.
Bait is unlimited in this local free-resource mode. Rewards come from the
local fish descriptor, never client-supplied amounts or an upstream API.
"""
from copy import deepcopy
import hashlib
import json
import math
import re
from datetime import datetime, timezone
from time import time

from .profile import EQUIPMENT_PREFIXES, LocalCatch, LocalAquariumFish, equipment_uid, integer
from .regions import f32
from . import balance, progression
from .size_modifiers import soda_option


def success(res):
    return {'result': {'code': 100, 'message': ''}, 'res': res}


def matches(catch, request, *, formatted_length=False):
    for key, value in (('fish_id', catch.fish_id), ('map_id', catch.map_id), ('fish_grade', catch.grade)):
        if key in request and request[key] != value:
            raise ValueError('Request does not match the active local fish')
    if 'fish_len' in request:
        length = request['fish_len']
        tolerance=0.00001
        if formatted_length and isinstance(length,str) and re.fullmatch(r'[0-9]{1,4}(?:\.[0-9]{1,6})?',length):
            length=float(length)
            # The original simple fighting_fail request formats lengths to
            # four decimal places instead of sending its full float value.
            tolerance=0.0001
        if type(length) not in (int, float) or not math.isfinite(length) or abs(length - catch.length) > tolerance:
            raise ValueError('Request does not match the active local fish length')


def reset_for_login(profile):
    catch = profile.current_cast
    if catch is not None and catch.status == 'landed':
        profile.pending_landings.append(catch)
        profile.current_cast = None
        return True
    if catch is not None and catch.status == 'fighting':
        catch.status = 'failed'
        return True
    return False


def _ordinary_cast_response(profile, catch):
    """Build ordinary Fish2 fields for a profile with imported region tables."""
    return success({
        'date': datetime.fromtimestamp(catch.created_at, timezone.utc).strftime('%Y-%m-%d %H:%M:%S'),
        'fish_cash': 0, 'fish_point': 0, 'fish_pxp': 0, 'booster_before_pxp': 0,
        'fish_proficiency_lv': 0, 'fish_item_id': '', 'drop_item_id': '', 'drop_item_count': 0,
        'is_division': False, 'division_state': 0, 'is_live_bait': False,
        'stamp_big': 0, 'stamp_boss': 0, 'stamp_special': 0, 'stamp_wild': 0,
        'left_rental': 0, 'rental_friend_pearl': False, 'rental_gift_info': False,
        'cmd_list': [], 'drop_items': [], 'fish_reward_list': [], 'log_update_list': [],
        'user_skill_tree_result': [], 'skill_result_v2': [],
        'top_fish': {'len': catch.previous_best_length, 'date': catch.previous_record_date},
        'paid_currency': {'cash': 0, 'gold': 0, 'coral': 0},
        'fever_v2_info': {},
    })


def begin(profile, request, fixture, selector=None, item_definitions=None, accessory_values=None, size_modifiers=None):
    if (fixture is None and selector is None
            or fixture is not None and not isinstance(fixture.get('res'), dict)):
        raise ValueError('Local fish descriptor is missing')
    map_id = request.get('map_id')
    if not isinstance(map_id, str) or not map_id.startswith('M_'):
        raise ValueError('Expected a local map content ID')
    if 'night' in request and type(request['night']) is not bool:
        raise ValueError('Expected a boolean cast day/night flag')
    item_definitions = item_definitions or {}
    # PhpManager Fish2 0x1effa08 reads list_equip_item as uid/count pairs.
    # Native sends its current equipment counts before Fish2; return the owned
    # independent save's counts for this explicitly unlimited-resource mode.
    equipment_counts = []
    seen = set()
    slots = {key: key for key in EQUIPMENT_PREFIXES}
    slots.update({f'equip_booster_uid_{i}': f'equip_booster{i}_uid' for i in range(1, 7)})
    loadout = {}
    soda_points = {'B_': 0, 'R_': 0, 'G_': 0, 'X_': 0}
    owned = {item.uid: item for item in profile.items}
    for key, stored_key in slots.items():
        saved_uid = profile.equipment.get(stored_key, 0)
        uid = equipment_uid(stored_key, request.get(key, request.get(stored_key, saved_uid)))
        loadout[key] = uid
        if not uid:
            continue
        item = owned.get(uid)
        if item is None or item.count < 1:
            raise ValueError('Equipped local item is missing or empty')
        if key in EQUIPMENT_PREFIXES and not item.template_id.startswith(EQUIPMENT_PREFIXES[key]):
            raise ValueError('Equipment category does not match the cast slot')
        if uid not in seen:
            equipment_counts.append({'uid': uid, 'count': item.count})
            seen.add(uid)
        if key not in EQUIPMENT_PREFIXES:
            option = soda_option(item.template_id, item_definitions.get(item.template_id))
            if option is not None:
                effect, points = option
                soda_points[effect] = max(soda_points[effect], points)
    request = {**request, **loadout}
    bait_item = owned.get(request['equip_lure_uid'])
    bait_id = bait_item.template_id if bait_item else 'Ba_0001_01'
    bait = item_definitions.get(bait_id, (None, None))[1]
    active = profile.current_cast
    if (active is not None and active.status == 'failed' and active.wild_current_hp > 0
            and active.map_id == map_id and bait is not None
            and balance.REGIONAL_WILD_BAITS.get(bait.get('m2')) == map_id.rsplit('_', 1)[0]):
        active.status = 'fighting'
        active.created_at = max(int(time()), active.created_at + 1)
    elif active is None or active.status in {'failed', 'sold', 'stored'}:
        gold_bonus, exp_bonus = 0.0, 0.0
        if selector is not None:
            bonus=size_modifiers.equipment_bonus(profile,request,map_id) if size_modifiers is not None else 0.0
            rarity = size_modifiers.rod_reel_rarity(profile, request) if size_modifiers else 0.0
            rarity += balance.input_bonus(request.get('booster_rare', soda_points['R_']), points=True)
            rarity += balance.input_bonus(request.get('socket_rare'), points=True)
            rules = getattr(selector, 'rules', None)
            curve = rules.size_curve if rules is not None else balance.SIZE_CURVE
            big = balance.input_bonus(request.get('booster_big', soda_points['B_'] / 10000),
                                      cap=curve[-1][0])
            fish=selector.descriptor(map_id,bait,size_bonus=bonus,big_bonus=big,rarity_bonus=rarity)
            if size_modifiers is not None:
                gold_bonus, exp_bonus = size_modifiers.reward_bonuses(profile, request)
            gold_bonus = max(0, min(gold_bonus, balance.GOLD_AFFIX_CAP)) + soda_points['G_'] / 10000
            exp_bonus = max(0, min(exp_bonus, balance.EXPERIENCE_AFFIX_CAP)) + soda_points['X_'] / 10000
        else:
            fish = fixture['res']
        base_gold, base_exp = fish['fish_gold'], fish['fish_exp']
        gold = base_gold + int(base_gold * gold_bonus)
        experience = base_exp + int(base_exp * exp_bonus)
        latest = max((catch.created_at for catch in (*profile.pending_landings, *profile.catches)), default=0)
        latest = max(latest, active.created_at) if active is not None else latest
        active = LocalCatch(profile.next_cast_id, map_id, fish['fish_id'], fish['fish_len'],
                            fish['fish_grade'], gold, experience,
                            hp_length=fish.get('fish_len_for_hp', fish['fish_len']),
                            base_gold=base_gold if gold != base_gold else None,
                            base_experience=base_exp if experience != base_exp else None,
                            night=request.get('night', fish.get('night') is True),
                            wild_max_hp=fish.get('wild_max_hp', 0), wild_current_hp=fish.get('wild_max_hp', 0),
                            created_at=max(int(time()), latest + 1))
        rules = getattr(selector, 'rules', None)
        if rules is not None:
            active.rules_revision = rules.revision
            active.rules_sha256 = rules.info()['sha256']
        if (selector is not None and active.fish_id.startswith('Hf_')
                and map_id.rsplit('_', 1)[0] in balance.REGIONAL_HIDDEN_BAITS.values()):
            grades = [item_definitions.get(owned[loadout[key]].template_id, (None, {}))[1].get('m30', 0)
                      for key in ('equip_rod_uid', 'equip_reel_uid') if loadout[key]]
            highest = max(grades, default=0)
            if highest >= 6:
                active.gear_supply_grade = min(highest, 7)
        previous = profile.fish_records.get(active.fish_id)
        if previous is not None:
            active.previous_best_length = previous['fish_len']
            active.previous_record_date = previous['date']
        active.validate()
        profile.next_cast_id += 1
        profile.current_cast = active
    elif active.map_id != map_id:
        raise ValueError('Finish the active local cast before changing maps')
    if not active.created_at:
        active.created_at = int(time())
    active.creation_time_sent = True
    reply = deepcopy(fixture) if fixture is not None else _ordinary_cast_response(profile, active)
    reply['res'].update(fish_id=active.fish_id, fish_len=active.length,
                        fish_len_for_hp=active.hp_length if active.hp_length is not None else active.length,
                        fish_create_time=active.created_at,
                        night=active.night,
                        fish_grade=active.grade,
                        fish_gold=active.gold, fish_exp=active.experience,
                        booster_before_gold=active.gold if active.base_gold is None else active.base_gold,
                        booster_before_exp=active.experience if active.base_experience is None else active.base_experience)
    previous_age = (progression.record_wire({'fish_id': active.fish_id,
                     'fish_len': active.previous_best_length, 'date': active.previous_record_date})['left']
                    if active.previous_record_date else 0)
    reply['res'].update(list_equip_item=equipment_counts,
                        energy=balance.CAST_ENERGY_CAPACITY, energy_left_time=0,
                        myold_fish_len=active.previous_best_length,
                        myold_fish_left_time=previous_age,
                        stamp_new=active.previous_best_length == 0,
                        stamp_record=active.previous_best_length > 0
                                     and f32(active.length) > f32(active.previous_best_length),
                        stamp_hidden=active.fish_id.lower().startswith('hf'))
    if selector is not None:
        # The ordinary client computes HP from the two lengths. A reference
        # reply can describe a different fish or a different battle mode.
        reply['res'].update(
            fish_max_hp=active.wild_max_hp, fish_cur_hp=active.wild_current_hp,
            fish_flee_dist=selector.flee_distance(active.map_id, active.fish_id, active.night),
            fish_fighting_play=0, play_count=0, stamp_wild=bool(active.wild_max_hp),
            stamp_boss=int(selector.bosses.get(active.map_id) == active.fish_id),
            fish_status_value={'is_ssr_stat': 1, 'attack': 0, 'critical_dodge': 0, 'defense': 0, 'dodge': 0},
            # The original common parser reads named float fields, including
            # all nine keys when user_booster_value is present.
            user_booster_value=dict.fromkeys(('dmg', 'stun', 'stun_dmg', 'named', 'fixed_dmg',
                                             'critical_chance', 'critical_damage', 'hit_rate', 'stamina'), 0.0),
            # Used for reduced local fixtures without the original accessory table.
            user_status_value={'critical_chance': 0.05, 'critical_damage': 1.5,
                               'hit_rate': 1.0, 'stamina': 100.0})
        if active.wild_max_hp:
            reply['res']['fish_reward_list'] = [{'id': 'Ie_9998_01', 'count': active.gold,
                                                 'attr': '', 'upgrade': 0}]
    if accessory_values is not None:
        stats = accessory_values.combat(profile.accessory)
        if stats is not None:
            reply['res']['user_status_value'] = stats
    return reply


def _remember_fight_event(profile, request_key):
    if request_key:
        profile.fight_event_requests.append(request_key)
        del profile.fight_event_requests[:-1000]


def landed(profile, request, fixture, *, request_key=None):
    if not request_key or request_key not in profile.fight_event_requests:
        active = profile.current_cast
        if active is None or active.status not in {'fighting', 'landed', 'sold', 'stored'}:
            raise ValueError('No active local fish to land')
        matches(active, request)
        created_at = integer(request.get('fish_create_time', 0), 'fish creation time')
        if not _matches_creation_time(active, created_at):
            raise ValueError('Landing belongs to a different local cast')
        if active.status == 'fighting':
            active.status = 'landed'
        _remember_fight_event(profile, request_key)
    return deepcopy(fixture) if fixture else success({
        'rank_change_friend': False, 'rank_change_world': False,
        'rank_change_guildbattle': False, 'list_worldbest': [],
        'list_friendbest': [], 'list_guildbattlebest': [], 'fbrm_list': [],
        'fbrm_friend_list': [], 'fbrm_friend_list_top3': [], 'left_time_for_reset': 0})


def reward_response(catch, profile, *, added_coral=0):
    # The client assigns these wallet totals even for a replayed receipt.
    awarded_uids = {catch.bonus_item_uid, *catch.gear_supply_uids}
    rewards = [{'id': item.template_id, 'uid': item.uid, 'count': item.count,
                'attr': item.attributes, 'upgrade': item.upgrade}
               for item in profile.items if item.uid in awarded_uids]
    return success({'gold': profile.gold, 'cash': profile.cash,
                    # ProcCommonReward assigns energy from the settlement,
                    # when these fields are present. Restore the local full
                    # pool explicitly, also after the client's level-up reset.
                    'energy': balance.CAST_ENERGY_CAPACITY,
                    'max_energy': balance.CAST_ENERGY_CAPACITY,
                    'add_energy': 0, 'energy_left_time': 0,
                    'coral': profile.auxiliary_resources.get('coral', 0), 'add_coral': added_coral,
                    'exp': profile.experience, 'add_gold': catch.gold if catch.reward_action == 2 else 0,
                    'add_exp': catch.experience, 'add_cash': 0, 'change_level': catch.level_changed,
                    'total_grow_time': 0, 'contest_timeover': False,
                    'sunday_contest_timeover': False, 'new_mail': False,
                    'list_live_bait_reward': [], 'reward_item_list': rewards,
                    'contest_rank_list': [], 'item_list': [], 'reward_action': catch.reward_action,
                    'aquafish_uid': catch.aqua_fish_uid})


def settle_tutorial(profile, request):
    """Acknowledge the original scripted clownfish, outside normal cast state.

    Observed native tutorial sends FishReward2 without Fish2/LandingSuccess,
    using this exact non-fish template and zero creation time. No source reward
    definition is available: local design grants zero and records completion.
    It must never bypass normal landed-fish validation or count as a drawn fish.
    """
    if request.get('fish_id') != 'ie_1005_05':
        return None
    if (request.get('map_id') != 'M_0003_02'
            or type(request.get('fish_grade')) is not int or request['fish_grade'] != 5
            or type(request.get('reward_action')) is not int or request['reward_action'] != 2
            or type(request.get('fish_create_time')) is not int or request['fish_create_time'] != 0):
        raise ValueError('Unknown scripted tutorial settlement')
    length=request.get('fish_len')
    if type(length) not in (int,float) or not math.isfinite(length) or not .05 <= length <= .30:
        raise ValueError('Invalid scripted tutorial fish length')
    marker='tutorial:first-fish-settled'
    if marker not in profile.notification_markers:
        if profile.current_cast is not None or profile.caught_count or profile.catches:
            raise ValueError('Tutorial completion cannot replace a normal local cast')
        profile.notification_markers.append(marker)
    # This transient descriptor only reuses the native response shape. It is
    # never inserted into catches, fish records, aquariums or the cast counter.
    receipt=LocalCatch(0, 'M_0003_02', 'ie_1005_05', length, 5, 0, 0, status='sold')
    return reward_response(receipt,profile)


def _matches_creation_time(catch, created_at):
    return not created_at or not catch.creation_time_sent or catch.created_at == created_at


def _find_landing(profile, request, created_at):
    candidates = list(profile.pending_landings)
    if profile.current_cast is not None and profile.current_cast.status == 'landed':
        candidates.append(profile.current_cast)
    matched = []
    for catch in candidates:
        if not _matches_creation_time(catch, created_at):
            continue
        try:
            matches(catch, request)
        except ValueError:
            continue
        matched.append(catch)
    exact = [catch for catch in matched if created_at and catch.creation_time_sent]
    matched = exact or matched
    if len(matched) > 1:
        raise ValueError('The request does not identify a unique landed fish')
    return matched[0] if matched else None


def settle(profile, request, level_starts=None, *, request_key=None, catch_bonus=None, catalog=()):
    # Original 10.3.1 UI: 1 keeps the fish in an aquarium; 2 sells it.
    action = request.get('reward_action')
    if type(action) is not int or action not in {1, 2}:
        raise ValueError('This local fish reward action is not implemented')
    if not all(k in request for k in ('fish_id', 'fish_len', 'fish_grade', 'map_id')):
        raise ValueError('Incomplete local catch settlement')
    created_at = integer(request.get('fish_create_time', 0), 'fish creation time')
    selected = {k: request.get(k) for k in ('map_id', 'fish_id', 'fish_len', 'fish_grade', 'fish_time', 'reward_action')}
    aquarium_id = ''
    if action == 1:
        aquarium_id = request.get('aqua_id')
        if (not isinstance(aquarium_id, str) or not re.fullmatch(r'Aq_[0-9]{4}_[0-9]{2}', aquarium_id)):
            raise ValueError('Expected a normal local aquarium destination')
        capacity = request.get('aqua_maxsize')
        if type(capacity) is not int or not 1 <= capacity <= 1000:
            raise ValueError('Invalid aquarium capacity')
        selected['aqua_id'] = aquarium_id
    key = hashlib.sha256(json.dumps(selected, sort_keys=True, allow_nan=False, separators=(',', ':')).encode()).hexdigest()
    receipts = [catch for catch in reversed(profile.catches) if catch.reward_key == key]
    for catch in receipts:
        if request_key and catch.reward_request_key == request_key:
            return reward_response(catch, profile)
    active = _find_landing(profile, request, created_at)
    if active is None or active is not profile.current_cast:
        for catch in receipts:
            if active is not None and created_at and active.creation_time_sent and not catch.creation_time_sent:
                continue
            if _matches_creation_time(catch, created_at):
                return reward_response(catch, profile)
    if active is None:
        raise ValueError('Land the active local fish before collecting its reward')
    if action == 1:
        if profile.aquariums:
            aquarium = next((a for a in profile.aquariums if a.aquarium_id == aquarium_id), None)
            if aquarium is None:
                raise ValueError('The destination aquarium is not owned')
            capacity = aquarium.capacity
        if sum(f.aquarium_id == aquarium_id for f in profile.aquarium_fish) >= capacity:
            raise ValueError('The selected local aquarium is full')
        if profile.next_aqua_fish_uid >= (1 << 63) - 1:
            raise ValueError('Aquarium fish UID space exhausted')
        fish = LocalAquariumFish(profile.next_aqua_fish_uid, aquarium_id, active.fish_id,
                                 active.map_id, active.length, active.grade, active.gold,
                                 datetime.now().strftime('%Y%m%d%H%M%S'))
        for name in ('stamp_boss', 'stamp_bigfish', 'stamp_special', 'stamp_newfish', 'stamp_newrecord', 'booster_gold'):
            if name in request:
                if type(request[name]) is not bool:
                    raise ValueError('Invalid aquarium fish stamp')
                setattr(fish, name, request[name])
        fish.validate()
        profile.aquarium_fish.append(fish)
        profile.next_aqua_fish_uid += 1
        active.aquarium_id, active.aqua_fish_uid = aquarium_id, fish.uid
    else:
        profile.gold += active.gold
    experience_before = profile.experience
    profile.experience += active.experience
    active.level_changed = progression.level_increased(profile, level_starts, experience_before)
    active.status, active.reward_key = ('stored' if action == 1 else 'sold'), key
    active.reward_request_key = request_key or ''
    active.reward_action = action
    active.total_gold, active.total_experience, active.total_cash = profile.gold, profile.experience, profile.cash
    if active is not profile.current_cast:
        profile.pending_landings.remove(active)
    if catch_bonus is not None:
        box_id, box_catalog = catch_bonus
        reward, _, _ = progression.apply_reward(profile, box_id, 1, box_catalog)
        active.bonus_item_uid = reward['uid']
    added_coral = 0
    supplies, coral = balance.HIGH_STAR_SUPPLIES.get(active.gear_supply_grade, ({}, 0))
    if supplies and all(ident in catalog for ident in supplies):
        for ident, count in supplies.items():
            reward, _, _ = progression.apply_reward(profile, ident, count, catalog)
            active.gear_supply_uids.append(reward['uid'])
        profile.auxiliary_resources['coral'] = profile.auxiliary_resources.get('coral', 0) + coral
        added_coral = coral
    profile.caught_count += 1
    profile.catches.append(deepcopy(active))
    profile.catches = profile.catches[-1000:]
    return reward_response(active, profile, added_coral=added_coral)


def settle_wild(profile, request, level_starts, *, request_key=None, catch_bonus=None, catalog=()):
    caught = request.get('catch')
    if type(caught) is not bool:
        raise ValueError('Invalid wild fish result')
    created_at = integer(request.get('fish_create_time'), 'wild fish creation time', minimum=1)
    fields = {'gold': profile.gold, 'cash': profile.cash, 'exp': profile.experience, 'add_gold': 0,
              'add_exp': 0, 'add_cash': 0, 'change_level': False, 'new_mail': False, 'reward_item_list': []}
    duplicate = request_key and request_key in profile.fight_event_requests
    previous = next((fish for fish in profile.catches if fish.wild_max_hp and fish.created_at == created_at), None)
    if not duplicate and previous is None:
        candidates = [profile.current_cast, *profile.pending_landings]
        active = next((fish for fish in candidates if fish is not None and fish.wild_max_hp
                       and fish.created_at == created_at), None)
        if active is None or active.status not in {'fighting', 'failed', 'landed'}:
            raise ValueError('No matching local wild fish')
        if any(type(request.get(key)) not in (int, float) or not -(1 << 32) <= request[key] <= 1 << 32
               for key in ('max_hp', 'cur_hp', 'dec_hp')):
            raise ValueError('Invalid wild fish health report')
        if abs(request['max_hp'] - active.wild_max_hp) > 1:
            raise ValueError('Wild fish maximum HP does not match the saved encounter')
        if caught:
            active.status, active.wild_current_hp = 'landed', 0
            settled = settle(profile, {'map_id': active.map_id, 'fish_id': active.fish_id,
                'fish_grade': active.grade, 'fish_len': active.length, 'fish_create_time': created_at,
                'reward_action': 2}, level_starts, request_key=request_key, catch_bonus=catch_bonus, catalog=catalog)
            fields.update(settled['res'])
        elif active.status != 'landed':
            active.status = 'failed'
            active.wild_current_hp = min(active.wild_current_hp, max(1, round(request['cur_hp'])))
        _remember_fight_event(profile, request_key)
    fields.update(energy=balance.CAST_ENERGY_CAPACITY, max_energy=balance.CAST_ENERGY_CAPACITY, add_energy=0)
    return success(fields)


def retry(profile, request):
    active = profile.current_cast
    if (active is None or active.status not in {'fighting', 'failed'}
            or active.fish_id != request.get('item_id')):
        raise ValueError('The requested retry does not match the current local fish')
    if active.status == 'failed' or active.retry_count == 0:
        active.retry_count = integer(active.retry_count + 1, 'fight retry count', bits=32)
        active.status = 'fighting'


def failed(profile, request, *, request_key=None):
    if not request_key or request_key not in profile.fight_event_requests:
        active = profile.current_cast
        if active and active.status == 'fighting':
            matches(active, request, formatted_length=True)
            retry_count = integer(request.get('retry_count', active.retry_count), 'fight retry count', bits=32)
            if retry_count >= active.retry_count:
                active.retry_count = retry_count
                active.status = 'failed'
        _remember_fight_event(profile, request_key)
    return {'code': 100, 'data': {}}
