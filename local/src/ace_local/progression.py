"""Durable original-content records and story quest rewards for local play.

The original client evaluates story quest conditions. This service validates
content IDs, awards source table rewards once, and persists the next quest.
"""
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path

from .profile import integer
from .regions import grade_for_length, f32
from . import balance, equipment


# IDs observed in the original quick-menu native completion flags. Imported
# reward tables do not define rewards for these UI acknowledgments. The local
# choice is to persist completion with zero grants, independently of story IDs.
QUICK_MENU_EVENTS = frozenset({'EV_TUT_QM_FIRST', 'EV_TUT_QM_LV10',
    'EV_TUT_QM_LV13', 'EV_TUT_QM_LV17', 'EV_TUT_QM_LV30'})
# All nine IDs are literal client metadata (source hash and list recorded in
# native-description-ack-ids-20261128.json). Shop DESC01 and catch-help DESC07
# were observed live. No reward table is imported: persist with zero grants.
DESCRIPTION_EVENTS=frozenset(f'EV_TUT_DESC{i:02}' for i in range(1,10))
# Exact single-player introduction flags from the client's literal table.
# See native-tutorial-literal-ids-20261128.json (97 entries, length-delimited).
# Reward rows still take precedence; absent rows acknowledge with zero grants.
# Dynamic prefixes and deferred multiplayer-mode introductions are excluded.
MENU_HELP_EVENTS=frozenset({
    'EV_TUT_7_EVO_ABLE','EV_TUT_ACC_1','EV_TUT_BADGE_MULTI','EV_TUT_ENG_10',
    'EV_TUT_EVO','EV_TUT_EVO6','EV_TUT_INF_UP','EV_TUT_LOCK',
    'EV_TUT_MAIN_PEARL','EV_TUT_MAIN_PEARL_C','EV_TUT_MYBAG_BADGE','EV_TUT_MYSET_ENTER',
    'EV_TUT_NAMED_1','EV_TUT_NAMED_2','EV_TUT_NAMED_3','EV_TUT_PEARL',
    'EV_TUT_PEARL_D_C_700','EV_TUT_PEARL_F','EV_TUT_PEARL_GC',
    'EV_TUT_PEARL_MIX','EV_TUT_PEARL_MIX_1','EV_TUT_PEARL_MIX_3','EV_TUT_PEARL_UP',
    'EV_TUT_PXP_END','EV_TUT_PXP_END_C','EV_TUT_P_GROWTH_A','EV_TUT_P_GROWTH_P',
    'EV_TUT_SEASONBOOK','EV_TUT_SKILL_GRANT','EV_TUT_SPIRIT_STONE','EV_TUT_SP_RESEARCH',
    'EV_TUT_STAT_0','EV_TUT_STAT_1','EV_TUT_STAT_2','EV_TUT_STAT_3','EV_TUT_STAT_4',
    'EV_TUT_SUP_EQ','EV_TUT_TENTH_ENTER','EV_TUT_TENTH_REROLL','EV_TUT_TENTH_REWARD'})
ONBOARDING_ACK_EVENTS=QUICK_MENU_EVENTS | DESCRIPTION_EVENTS | MENU_HELP_EVENTS


def balances(profile):
    return {'gold': profile.gold, 'cash': profile.cash, 'exp': profile.experience,
            'energy': balance.CAST_ENERGY_CAPACITY, 'max_energy': balance.CAST_ENERGY_CAPACITY,
            'add_energy': 0, 'energy_left_time': 0,
            'gacha_ticket': profile.gacha_ticket, 'gacha_gold_ticket': profile.gacha_gold_ticket,
            'gacha_cash_ticket': profile.gacha_cash_ticket, 'pearl_flour': profile.pearl_flour}


def apply_reward(profile, item_id, count, catalog, pearl_definitions=None):
    """One source reward, returning its native item and currency deltas.

    Currency IDs are matched by GameData.IsGold/IsCash and the original
    FishBookReward ticket branches. Counts in inventory replies are totals.
    """
    integer(count, 'source reward count', bits=32, minimum=1)
    fields = {'Ie_9998_01': 'gold', 'Ie_9999_01': 'cash',
              'Ie_0001_01': 'gacha_ticket', 'Ie_0002_01': 'gacha_gold_ticket',
              'Ie_0003_01': 'gacha_cash_ticket', 'Ie_9993_02': 'pearl_crystal'}
    if item_id in fields:
        field = fields[item_id]
        setattr(profile, field, getattr(profile, field) + count)
        return None, False, {'add_' + field: count}
    if item_id in (pearl_definitions or {}):
        # EventReward new_item -> UserInfo.AddItem (0x26e693c) recognizes
        # Je_ IDs, converts upgrade into pearl grade, and calls AddSocketItem.
        # Keep the instance in the separate persistent pearl inventory too.
        if count != 1: raise ValueError('Pearl reward requires a separate instance UID')
        pearl = equipment.grant(profile, item_id, pearl_definitions)
        return {'id': pearl.template_id, 'uid': pearl.uid, 'count': pearl.count,
                'attr': pearl.attributes, 'upgrade': pearl.grade}, True, {}
    existing = next((x for x in profile.items if x.template_id == item_id), None)
    # Rods and reels are separate instances; consumables use their existing UID.
    if existing is not None and not item_id.startswith(('Ro_', 'Re_')):
        existing.count += count
        item, created = existing, False
    else:
        item, created = profile.grant(item_id, count, catalog), True
    return {'id': item.template_id, 'uid': item.uid, 'count': item.count,
            'attr': item.attributes, 'upgrade': item.upgrade}, created, {}


def load_tables(paths):
    result = {'quests': {}, 'growth_quests': {}, 'books': {}, 'aquariums': {},
              'level_steps': {}, 'level_starts': {}}
    for value in paths:
        tables = json.loads(Path(value).read_text(encoding='utf-8-sig'))
        result['quests'].update({r['m1']: r for r in tables.get('QuestData', [])})
        result['growth_quests'].update({r['m1']: r for r in tables.get('GrowthQuest_List', [])})
        result['books'].update({r['m1']: r for r in tables.get('FishBookData', [])})
        result['aquariums'].update({r['m2']: r for r in tables.get('AquariumData', [])})
        for row in tables.get('LevelData', []):
            level, start = int(row['m1']), int(row['m5'])
            step = int(row['m2']) - start
            if 1 <= level <= 348 and start >= 0:
                result['level_starts'][level] = start
            if step > 0:
                result['level_steps'][level] = step
    result['growth_fish_targets'] = frozenset(
        f'{row["m9"][2:]}:{row["m2"]}' for row in result['growth_quests'].values()
        if _has_material_rewards(row) and row['m9'].startswith('1,M_') and row['m2'].startswith('Fi_'))
    return result


def level_at(level_starts, experience):
    return max((level for level, start in level_starts.items() if start <= experience), default=None)


def level_increased(profile, level_starts, experience_before):
    if profile.level is not None or not level_starts:
        return False
    before = level_at(level_starts, experience_before)
    after = level_at(level_starts, profile.experience)
    return after is not None and (before is None or after > before)


def _has_material_rewards(row):
    return row['m4'] == 1 and row['m5'].startswith('Ma_') and row['m6'].startswith('Ma_')


def _growth_material_ready(row, level, map_levels, breakthroughs, catches):
    if not _has_material_rewards(row):
        return False
    target = row['m2']
    kind, _, map_id = row['m9'].partition(',')
    if kind == '28' and target.isdecimal():
        return breakthroughs >= int(target)
    if kind == '1' and map_id:
        if target == map_id and map_id in map_levels:
            return level >= map_levels[map_id]
        if target.startswith('Fi_'):
            return f'{map_id}:{target}' in catches
    return False


def observe_growth_quest_catches(profile, targets, catches):
    if not targets:
        return False
    discovered = {f'{catch.map_id}:{catch.fish_id}' for catch in catches}
    new = targets.intersection(discovered).difference(profile.growth_quest_catches)
    profile.growth_quest_catches.extend(sorted(new))
    return bool(new)


def growth_quest_chapters(profile, tables, map_levels):
    """Project the original quest list and local material quest progress."""
    level = profile.level or level_at(tables['level_starts'], profile.experience) or 1
    breakthroughs = profile.accessory.status_level - 1 if profile.accessory else 0
    claimed = set(profile.claimed_growth_quests)
    catches = set(profile.growth_quest_catches)
    chapters = {}
    for ident, row in tables['growth_quests'].items():
        chapter = row['m10']
        state = chapters.setdefault(chapter, {'chapter': chapter, 'reward': 1, 'quest_list': []})
        ready = _growth_material_ready(row, level, map_levels, breakthroughs, catches)
        reward = 3 if ident in claimed else 2 if ready else 1
        state['quest_list'].append({'quest_id': ident, 'count': row['m4'] if reward >= 2 else 0,
                                    'reward': reward})
    return chapters


def growth_quest_reward(profile, request, tables, chapters, catalog):
    chapter = integer(request.get('chapter'), 'growth quest chapter', bits=32, minimum=1)
    ident = request.get('quest_id')
    if not isinstance(ident, str) or chapter not in chapters:
        raise ValueError('Unknown growth quest')
    chapter_state = chapters[chapter]
    quest = next((q for q in chapter_state['quest_list'] if q['quest_id'] == ident), None)
    if quest is None or quest['reward'] == 1:
        raise ValueError('Growth quest is unavailable')
    items = []
    if quest['reward'] == 2:
        row = tables['growth_quests'][ident]
        candidate = deepcopy(profile)
        for item_id, count in ((row['m5'], row['m7']), (row['m6'], row['m8'])):
            item, _, _ = apply_reward(candidate, item_id, count, catalog)
            items.append(item)
        candidate.claimed_growth_quests.append(ident)
        candidate.validate()
        profile.__dict__.update(candidate.__dict__)
        quest['reward'] = 3
    return {'result': {'code': 100, 'message': ''}, 'res': {
        **chapter_state, 'gold': profile.gold, 'cash': profile.cash,
        'coral': profile.auxiliary_resources.get('coral', 0),
        'add_gold': 0, 'add_cash': 0, 'add_coral': 0, 'reward_item_list': items}}


def observe_record(profile, fish_id, length, date=None):
    previous = profile.fish_records.get(fish_id)
    if previous is None or f32(length) > f32(previous['fish_len']):
        profile.fish_records[fish_id] = {'fish_id': fish_id, 'fish_len': length,
            'date': date or datetime.now().strftime('%Y%m%d%H%M%S')}
        return True
    return False


def record_wire(record, now=None):
    now = now or datetime.now()
    for fmt in ('%Y%m%d%H%M%S', '%Y%m%d', '%Y-%m-%d %H:%M:%S'):
        try:
            captured = datetime.strptime(record['date'], fmt)
            break
        except ValueError:
            continue
    else:
        raise ValueError('Invalid original fish record date')
    # SyncDevice calls GetLeftTimeDateStr, which computes Now - seconds.
    age = max(0, min(2147483647, int((now - captured).total_seconds())))
    return {'fish_id': record['fish_id'], 'fish_len': record['fish_len'], 'left': age}


def reconcile_records(profile, native=None):
    candidate = deepcopy(profile)
    changed = False
    for record in native or []:
        # Validate even a shorter duplicate instead of silently accepting bad imports.
        probe = deepcopy(candidate)
        probe.fish_records[record['fish_id']] = record
        probe.validate()
        changed |= observe_record(candidate, record['fish_id'], record['fish_len'], record['date'])
    for catch in profile.catches:
        changed |= observe_record(candidate, catch.fish_id, catch.length)
    for fish in profile.aquarium_fish:
        changed |= observe_record(candidate, fish.fish_id, fish.length, fish.created)
    if profile.current_cast and profile.current_cast.status in {'landed', 'sold', 'stored'}:
        catch = profile.current_cast
        changed |= observe_record(candidate, catch.fish_id, catch.length)
    candidate.validate()
    if changed: profile.fish_records = candidate.fish_records
    return changed


def event_reward(profile, request, tables, catalog, pearl_definitions=None):
    ident = request.get('event_id')
    if not isinstance(ident, str): raise ValueError('Missing event content ID')
    if ident in profile.claimed_events:
        saved = profile.claimed_events[ident]
        # The original client treats insert_event=false as already completed.
        result = deepcopy(saved)
        result.update({key: 0 for key in result if key.startswith('add_')})
        result.update(insert_event=False, change_quest=False, change_level=False, new_item=0, update_item=0,
                      reward_item_list=[], **balances(profile))
        return {'result': {'code': 100, 'message': ''}, 'res': result}
    row = tables['quests'].get(ident)
    if row is None and ident in ONBOARDING_ACK_EVENTS:
        row = {}
    if row is None: return None  # Other event families retain their own handler.
    if row.get('m10') or row.get('m11'):
        raise ValueError('Choice rewards require a supported selection operation')
    candidate = deepcopy(profile)
    exp, gold = int(row.get('m5', 0)), int(row.get('m6', 0))
    if min(exp, gold) < 0 or max(exp, gold) >= 2**31: raise ValueError('Invalid source quest reward')
    ids = [x for x in str(row.get('m8', '')).split(',') if x]
    counts = [x for x in str(row.get('m9', '')).split(',') if x]
    if len(ids) != len(counts): raise ValueError('Unsupported source item reward format')
    if len(ids) > 1: raise ValueError('Native story reward accepts one inventory item')
    new_item, update_item, deltas = 0, 0, {}
    for item_id, count_text in zip(ids, counts):
        item, created, deltas = apply_reward(candidate, item_id, int(count_text), catalog, pearl_definitions)
        if item is not None:
            if created: new_item = item
            else: update_item = item
    candidate.gold += gold
    candidate.experience += exp
    map_id, next_id = str(row.get('m18', '')), str(row.get('m25', ''))
    if map_id and next_id: candidate.quest_map_progress[map_id] = next_id
    result = {'new_mail': False, 'change_user': True,
        'change_level': level_increased(candidate, tables.get('level_starts'), profile.experience),
        'insert_event': True, 'insert_achievement': False, 'insert_fishbook': False,
        'change_quest': bool(map_id and next_id), 'change_quest_map_id': map_id,
        'change_quest_next_id': next_id, 'new_item': new_item, 'update_item': update_item,
        'reward_item_list': [], 'add_gold': gold + deltas.get('add_gold', 0),
        'add_exp': exp, 'add_cash': deltas.get('add_cash', 0),
        'add_gacha_ticket': deltas.get('add_gacha_ticket', 0),
        'add_gacha_gold_ticket': deltas.get('add_gacha_gold_ticket', 0),
        'add_gacha_cash_ticket': deltas.get('add_gacha_cash_ticket', 0), **balances(candidate)}
    candidate.claimed_events[ident] = deepcopy(result)
    candidate.validate()
    profile.__dict__.update(candidate.__dict__)
    return {'result': {'code': 100, 'message': ''}, 'res': result}


def completed_quests_wire(profile, tables):
    """SyncLive carries the last completed ID, unlike EventReward's next ID."""
    result = dict(profile.quest_map_progress)
    for ident in profile.claimed_events:
        row = tables['quests'].get(ident, {})
        map_id = row.get('m18')
        if map_id in profile.quest_map_progress and row.get('m25') == profile.quest_map_progress[map_id]:
            result[map_id] = ident
    return result


def fishbook_reward(profile, request, tables, catalog, fish_definitions):
    """Leaf collection grades use the minimum grade of all required records.

    CountingGotFishInBook sorts their grades and reads the first. The client
    requests each successive grade, and GetRewardItemInfo selects m11..m30.
    Aggregate books and newer collection families remain separate protocols.
    """
    ident, grade = request.get('fishbook_id'), request.get('grade')
    integer(grade, 'collection reward grade', bits=32, minimum=1)
    if grade > 10 or ident not in tables['books']:
        raise ValueError('Unknown collection or grade')
    row = tables['books'][ident]
    previous = profile.fishbook_claims.get(ident, 0)
    result = {'new_mail': False, 'item_uid': 0, 'item_id': '', 'item_count': 0,
              'item_attr': '', 'item_upgrade': 0, 'reward_item_id': '', 'reward_item_count': 0,
              'add_gold': 0, 'add_cash': 0, 'add_gacha_ticket': 0,
              'add_gacha_gold_ticket': 0, 'add_gacha_cash_ticket': 0, **balances(profile)}
    # FishBookReward uses gacha/add_gacha; EventReward uses gacha_ticket.
    ticket_fields = {'gacha_ticket': 'gacha', 'gacha_gold_ticket': 'gacha_gold',
                     'gacha_cash_ticket': 'gacha_cash'}
    for field, wire in ticket_fields.items():
        result[wire] = getattr(profile, field)
        result['add_' + wire] = 0
    if grade <= previous:
        return {'result': {'code': 100, 'message': ''}, 'res': result}
    if grade != previous + 1: raise ValueError('Collection rewards must be claimed in order')
    required = [row.get('m' + str(k)) for k in (5, 6, 7)]
    required = [x for x in required if x and x != '0']
    if not required: raise ValueError('Aggregate collection requires its own completion handler')
    if any(x not in profile.fish_records or x not in fish_definitions for x in required):
        raise ValueError('Collection fish have not all been caught')
    achieved = min(grade_for_length(fish_definitions[x], profile.fish_records[x]['fish_len']) for x in required)
    if grade > achieved: raise ValueError('Collection record grade is insufficient')
    item_id, count = row.get('m' + str(9 + grade * 2)), row.get('m' + str(10 + grade * 2))
    candidate = deepcopy(profile)
    item, _, deltas = apply_reward(candidate, item_id, count, catalog)
    if item is not None:
        result.update(item_uid=item['uid'], item_id=item['id'], item_count=item['count'],
                      item_attr=item['attr'], item_upgrade=item['upgrade'])
    result.update(reward_item_id=item_id, reward_item_count=count, **deltas, **balances(candidate))
    for field, wire in ticket_fields.items():
        result[wire] = getattr(candidate, field)
        result['add_' + wire] = deltas.get('add_' + field, 0)
    candidate.fishbook_claims[ident] = grade
    candidate.validate()
    profile.__dict__.update(candidate.__dict__)
    return {'result': {'code': 100, 'message': ''}, 'res': result}
