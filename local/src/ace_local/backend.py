"""Independent local gameplay, inventory, and client startup responses."""
import gzip
import io
import json
from pathlib import Path
import secrets
import threading
import base64
import math
import re
import hashlib
from copy import deepcopy
from datetime import datetime,timezone

from .packet_v5 import decode_request_frame, parse_request_header, response_frame
from .dh import Sessions
from .profile import LocalAccessory, LocalProfile, AUXILIARY_RESOURCE_FIELDS, EQUIPMENT_PREFIXES
from .protocol import login_payload, session_payload
from . import balance, fishing, shop, aquarium, progression, equipment, tutorial, inventory
from . import presets
from .regions import RegionalFish
from .size_modifiers import SizeModifiers, soda_option
from .accessory import AccessoryValues, ADVANCED_BOX_START_TIER, ADVANCED_MATERIAL_BOX
from .rules import Ruleset
from .services import UNHANDLED, default_services
from .errors import UnsupportedAPI


def login_wire_fields(profile,inventory_slots=inventory.DEFAULT_SLOTS):
    """Fields selected by the original <SendAfter>d__142 login handler.

    This is the inventory/currency subset, not a complete startup response.
    Other startup fields are supplied by the sanitized reference response.
    """
    profile.validate()
    items, materials = [], []
    for item in profile.items:
        row = {'item_id': item.template_id, 'item_uid': item.uid,
               'item_count': item.count, 'item_attr': item.attributes,
               'item_upgrade': item.upgrade}
        if item.template_id.startswith('Ma_'):
            materials.append(row)
        else:
            row.update(extra_attr=item.extra_attributes, equip_socket_list=list(item.socket_uids))
            items.append(row)
    fields = {
        'user_uid': profile.user_uid, 'cash': profile.cash, 'gold': profile.gold,
        'energy': balance.CAST_ENERGY_CAPACITY, 'max_energy': balance.CAST_ENERGY_CAPACITY,
        'energy_left_time': 0,
        'exp': profile.experience, 'gacha_ticket': profile.gacha_ticket,
        'gacha_gold_ticket': profile.gacha_gold_ticket,
        'gacha_cash_ticket': profile.gacha_cash_ticket,
        'pearl_flour': profile.pearl_flour,
        'pearl_point': profile.pearl_point,
        'pearl_evo_frag': profile.pearl_evo_frag,
        'pearl_crystal': profile.pearl_crystal,
        'main_aqua_id': profile.main_aquarium_id, 'need_syncdevice': False,
        'need_syncfriend': False, 'age_verifing': False,
        'item_list': items, 'material_item_list': materials, 'material_slot_size_max': 50,
        'socket_item_data': [equipment.pearl_wire(profile, pearl) for pearl in profile.pearls],
        'main_pearl': {'socket_item_uid': profile.main_pearl_uid},
    }
    if profile.level is not None:
        fields['level'] = profile.level
    fields.update(inventory.wire_sizes(profile,inventory_slots))
    fields.update({name if name == 'coral' else name + '_ticket': value
                   for name, value in profile.auxiliary_resources.items()})
    if profile.accessory is not None:
        fields['user_status_grade'] = profile.accessory.wire(profile.user_uid)
    return fields


def _entry_fields(world_map):
    """Original title and map response shapes for an independent session."""
    fields = {key: [] for key in (
        'event_banner_list', 'cash_package_list', 'energyshop_list_v2', 'coral_shop_price_list',
        'event_inapp_daily_list', 'event_inapp_daily_item_list', 'event_discount_unlock_id_list',
        'event_discount_step_up_symbol_ids', 'event_discount_step_up_symbol_ids_2',
        'event_symbol_gacha_up_symbol_ids', 'event_symbol_gacha_up2_symbol_ids',
        'all_doing_quest_count_info',
    )}
    fields.update(dict.fromkeys((
        'gacha_badge_box_event', 'gacha_essence_box_event', 'event_discount_step_up',
        'event_discount_step_up_2', 'event_discount_fish_card', 'event_discount_unlock',
        'event_discount_learn_cash', 'event_discount_learn_coral', 'is_exist_groupbuying_package_reward',
        'event_discount_symbol_init', 'event_symbol_gacha_up', 'event_symbol_gacha_up2',
        'is_gift_card_shop_active', 'is_gift_card_shop_red_dot_exist', 'mirage_strait_ticket_exist',
        'mirage_strait_pass_is_active', 'mirage_strait_pass_reward_is_exist',
        'season_fish_book_red_dot_new_season', 'season_fish_book_red_dot_sample_update',
        'coral_pass_red_dot', 'coral_pass_yellow_dot', 'coral_pass_paid', 'coral_pass_content_enable',
        'is_pearl_mix_rate_up_event', 'event_badge_make_prob_up',
    ), False))
    fields.update(dict.fromkeys((
        'pearl_compose_probup_event', 'gacha_essence_box_event_remain_time', 'event_gacha_cash_ratio',
        'event_gacha_pearl_ratio', 'event_gacha_badge_ratio', 'event_gacha_essence_sale',
        'event_pity_gacha_badge', 'auction_timeline_last_time_uid', 'gift_card_shop_event_idx',
    ), 0))
    auction = dict.fromkeys(('state', 'auction_time_uid', 'left_auction_list_begin', 'left_auction_begin',
                             'left_auction_end', 'left_auction_reward_begin', 'left_auction_list_end'), 0)
    fields.update(
        event_gacha_badge_list_id='',
        division_result={'is_reward': False, 'is_show': False, 'is_sleep': False},
        event_inapp_cash_bonus={'bonus_rate': 0}, event_inapp_coral_bonus={'bonus_rate': 0},
        user_gacha_essence={'remain_cnt': 0, 'date_reset': 0, 'max_cnt': 0, 'currency_id': '',
                            'price': 0, 'price_event': 0},
        auction_time={'cur': dict(auction), 'next': dict(auction)},
        pass_info_list={
            'pass_time_info': {'pass_time_uid': 0, 'season_left_time': 0, 'reward_left_time': 0},
            'pass_user_info': {'current_pass_pts': 0, 'total_pass_pts': 0, 'pass_level': 0,
                               'is_buy_vip_pass': False, 'design_pts_per_level': 100},
            'daily_pts_info': {'user_daily_pts': 0, 'design_max_daily_pts': 0},
            'is_exist_reward': False, 'is_need_update': False,
        },
        mirage_strait_time_info={'event': 0, 'strait_cur': {'to_play_end': 0, 'to_result_end': 0},
                                 'strait_next': {'to_play_end': 0, 'to_result_end': 0}},
        paid_currency={'cash': 0, 'gold': 0, 'coral': 0},
    )
    if world_map:
        fields.update(competitive_is_open=False, comp_reward_exist=False, guild_mission_reward_exist=False,
                      auto_fish_dungeon_on=False, reward_map_ticket_list=[], user_played_contest_list=[],
                      my_season_best_map_fish_list=[], ranker_season_best_map_fish_list=[],
                      user_popup_info_list=[],
                      guild_gift_info={'is_active': False, 'is_reward_exist': False, 'item_id': ''},
                      secret_fishing_spot_info={'open': False})
    return fields


def _startup_reply(api):
    """Read-only defaults for startup requests on an independent save."""
    paid = {'cash': 0, 'gold': 0, 'coral': 0}
    if api in {'FishingReqMainTitleEnter', 'FishingReqWorldMapEnter'}:
        fields = _entry_fields(world_map=api == 'FishingReqWorldMapEnter')
    elif api == 'FishingReqEventShopItemList':
        fields = {'event_uid': 0, 'icon_id': '', 'point': 0, 'left_time_shop_event': 0,
                  'left_time_shop_sale': 0, 'shop_list': [], 'exchange_list': [],
                  'user_joker_card_list': [], 'paid_currency': paid}
    elif api == 'FishingReqCompLobbyInfo':
        fields = {'comp_on': False, 'exist_reward': False, 'is_maintenance': False,
                  'competitive_uid': 0, 'prev_tier': 0, 'penalty_left_time': 0,
                  'received_box_count': 0, 'max_box_count': 0, 'comp_box': {'cur': 0, 'max': 0}}
    elif api == 'FishingReqDailyQuestListAccepted':
        fields = {'accepted_quests': []}
    elif api == 'FishingReqDivisionUpdate':
        fields = {'division_base': {}}
    elif api == 'FishingReqFeverV2Sync':
        fields = {}
    elif api == 'FishingReqWorldBossRefresh':
        fields = {
            'world_boss_info': {'is_appearance': 0, 'appearance_fish_id': '', 'appearance_ver_ok': False,
                                'impute_count': 0, 'impute_fish_id': '', 'impute_left_time': 0,
                                'impute_ver_ok': False, 'bite_prcnt': 0},
            'world_boss_event_info': {'is_event': False}, 'paid_currency': paid,
        }
    elif api == 'FishingReqGetFriendMainPearl':
        fields = {'friend_main_pearl': []}
    elif api == 'FishingReqNews':
        fields = {
            'division_result': [], 'division_apply': {'division_uid': 0, 'auto_state': 0, 'manual_state': 0},
            'user_commute_ticket': {}, 'guild_commute_ticket': {},
            'weekly_mission_info': {'reward_exist': False, 'cur_count': 0, 'max_count': 0},
            'pearl_point_info': {'recv_pearl_point_list': [], 'total_recv_pearl_point': 0},
            'paid_currency': paid,
        }
    elif api == 'FishingReqAttendanceInfo':
        fields = {
            'daily_attendance': {'left_time': 0, 'continuous_attend': {}, 'daily_attend': [],
                                 'send_reward': False, 'is_hidden_activated': False, 'hidden': []},
            'new_user_attendance': {'left_time': 0, 'first_payment_bonus': {}, 'attend_list': [],
                                    'send_reward': False, 'is_hidden_activated': False, 'hidden': []},
            'energy_left_time': 0, 'paid_currency': paid, 'reward_item_list': [],
        }
    elif api == 'FishingReqSyncDevice':
        fields = {'record_list': [], 'fishbook_list': [], 'event_list': [], 'achievement_list': []}
    elif api == 'FishingReqSyncLive':
        fields = {
            'aquarium_list': [], 'aquarium_guild_list': [], 'aquafish_list': [], 'aquafish_guild_list': [],
            'wb_aquarium_list': [], 'questcomplete': {'daily_1': 0, 'daily_2': 0, 'daily_3': 0},
            'tutorial_list': {'current_tutorial_id': '', 'list': []}, 'completed_tu_quest_list': [],
            'design_table': [], 'npc_list': [], 'cmd_list': [], 'event_banner_list': [],
            'on_goldshop': 1, 'shop_item_price_list': [], 'shop_package_price_list': [],
            'user_my_set': {'list': [], 'last_index': 0, 'slot_max': 0}, 'paid_currency': paid,
        }
    else:
        return None
    return {'result': {'code': 100, 'message': ''}, 'res': fields}


def fighting_log_diagnostics(value):
    """Summarize the original nested log without retaining scripts or identity.

    SetLastFightingLogAfter (0x4743b8c) emits a JSONObject. Accept numeric
    f_time values or bounded numeric strings without changing their wire type.
    These diagnostics never replace, remove or rewrite the client request.
    """
    if not isinstance(value, dict):
        return {}
    result = {}
    for key in ('type', 'fish_len_int', 'fish_max_hp', 'f_time', 'retry_cnt', 'pc', 'jc', 'rc', 'tc'):
        item = value.get(key)
        if type(item) is int and abs(item) < 2**63:
            result[key] = item
        elif type(item) is float and math.isfinite(item) and abs(item) < 10**18:
            result[key] = item
        elif key == 'f_time' and isinstance(item, str) and re.fullmatch(r'-?[0-9]{1,12}(?:\.[0-9]{1,6})?', item):
            result[key] = item
    for key in ('landing', 'manual_quit', 'is_magic'):
        if type(value.get(key)) is bool:
            result[key] = value[key]
    for key in ('map_id', 'fish_id'):
        item = value.get(key)
        if isinstance(item, str) and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{1,63}', item):
            result[key] = item
    for key in ('play_event', 'play_script'):
        if key in value:
            result[key + '_present'] = True
            if isinstance(value[key], str):
                result[key + '_char_count'] = len(value[key])
    return result


def gameplay_diagnostics(request):
    """Local-only measured game fields, excluding identity and authentication.

    A small explicit whitelist makes failures diagnosable without retaining
    the request body or accidentally copying SDK/account credentials.
    """
    fields = {
        'FishingReqFish2': ('map_id', 'equip_rod_uid', 'equip_reel_uid', 'equip_line_uid',
                           'equip_lure_uid', 'casting_count', 'casting_mission_perfect'),
        'fighting_fail': ('map_id', 'fish_id', 'fish_len', 'fighting_time', 'retry_count', 'reason'),
        'FishingReqFishReward2': ('map_id', 'fish_id', 'fish_len', 'fish_grade', 'reward_action', 'fish_time',
                                 'fish_create_time', 'aqua_id', 'aqua_maxsize'),
        'equip_change': ('equip_rod_uid', 'equip_reel_uid', 'equip_line_uid', 'equip_lure_uid'),
        'FishingReqBuyCashItem': ('action', 'item_id', 'item_uid', 'item_count', 'item_upgrade',
                                  'cash_price', 'gold_price', 'count', 'aqua_id', 'aqua_size', 'aqua_upgrade',
                                  'use_item_uid', 'slot_index'),
        'FishingReqUpgradeEquipment': ('item_id', 'item_uid', 'upgrade_count',
                                       'cash_price', 'gold_price', 'ticket_price', 'ticket_item_uid'),
        'FishingReqUpgradeUserStatus': ('stat_type', 'next_grade'),
        'FishingReqUpgradeUserStatusMulti': ('stat_type', 'cur_grade', 'upgrade_count'),
        'FishingReqUpgradeAccLevel': ('level_status',),
        'FishingReqSetMainAqua': ('main_aqua_id',),
        'FishingReqMoveAquaFish2': ('aqua_id', 'old_aqua_id', 'aquafish_uid'),
        'FishingReqSellAquaFish2': ('aqua_id', 'aquafish_uid', 'is_sell_all_aqua', 'max_fish_only'),
        'FishingReqEventReward': ('event_id',),
        'FishingReqTutorialReward': ('tutorial_id',),
        'FishingReqBuyItem': ('item_id', 'buy_count', 'price', 'currency_id'),
        'FishingReqGacha5': ('gacha_id', 'gacha_try_count', 'event_id',
                            'is_key_gacha', 'additional_key_price'),
        'FishingReqFishBookReward': ('fishbook_id', 'grade'),
        'FishingReqPearlSwap': ('main_item_uid', 'main_item_id', 'other_item_uid',
                                'other_item_id', 'clear_socket_item_uid', 'equip_socket_item_uid'),
        'FishingReqPearlFavorite': ('socket_item_uid', 'state'),
        'FishingReqSetMainPearl': ('main_socket_item_uid',),
        'FishingReqSpecificQuestProcess': ('quest_id',),
        'FishingReqPearlExpUpMulti': ('currency_id', 'currency_count'),
        'FishingReqUsePearlPoint': ('socket_item_uid', 'add_exp'),
        'FishingReqPearlDisassembleMulti': ('currency_id',),
        'FishingReqPearlEvolution': ('main_pearl_uid', 'rainbow_pearl_uid', 'currency_id', 'currency_count'),
        'FishingReqPearlCompose': ('main_pearl_uid', 'compose_type', 'currency_id',
                                   'ticket_item_uid', 'rainbow_pearl_uid'),
        'FishingReqPearlOptStepReroll': ('pearl_uid', 'ticket_item_uid', 'option_index', 'is_event'),
        'FishingReqOptionPartialReset': ('target_item_uid', 'ticket_item_uid', 'reset_option'),
        'FishingReqOptionAllReset': ('target_item_uid', 'ticket_item_uid'),
        'FishingReqOptionMultipleReset': ('reset_item_uid', 'ticket_item_uid', 'reset_type', 'reset_count'),
        'FishingReqOptionMultiplePartialReset': ('target_item_uid', 'ticket_item_uid', 'reset_option',
                                                'goal_option', 'try_count'),
        'FishingReqPearlEvolutionMulti': (),
        'FishingReqPearlEvolutionMultiZeroStar': ('currency_id', 'currency_count'),
    }.get(request.get('api'), ())
    result = {}
    for key in fields:
        value = request.get(key)
        if type(value) is bool or type(value) is int and abs(value) < 2**63:
            result[key] = value
        elif type(value) is float and math.isfinite(value) and abs(value) < 10**12:
            result[key] = value
        elif isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_ .:\-]{1,64}', value):
            result[key] = value
    if 'last_fighting_log' in request:
        result['last_fighting_log_present'] = True
        result['last_fighting_log'] = fighting_log_diagnostics(request['last_fighting_log'])
    for key in ('pearl_uid_list', 'material_pearl_uid_list'):
        if key in request and isinstance(request[key], list) and len(request[key]) <= 500:
            if all(type(x) is int and 0 < x < 2**63 for x in request[key]):
                result[key] = request[key]
    return result


class LocalBackend:
    def __init__(self, path, catalog, initial_secret, game_secret, bootstrap_config=None, *, services=None, rules=None,
                 regional_factory=None):
        self.path = Path(path)
        self.catalog = catalog
        self.initial_secret, self.game_secret = initial_secret, game_secret
        self.lock = threading.RLock()
        self.sessions = Sessions()
        self.events = []
        self.bootstrap_config = bootstrap_config or {}
        self.rules_from_object = rules is not None
        if rules is not None and not callable(getattr(rules, 'to_mapping', None)):
            raise ValueError('Expected an immutable rules snapshot')
        self.rules = (Ruleset.from_mapping(rules.to_mapping()) if rules is not None
                      else Ruleset.load(self.bootstrap_config.get('balance_rules_path')))
        self.custom_services = services is not None
        self.services = services if services is not None else default_services()
        self.custom_regional_factory = regional_factory is not None
        self.regional_factory = regional_factory if regional_factory is not None else RegionalFish
        if not callable(self.regional_factory):
            raise ValueError('Expected a regional fish provider factory')
        self.item_definitions = shop.load_items(self.bootstrap_config.get('item_table_paths', []))
        self.material_boxes = shop.load_material_boxes(self.bootstrap_config.get('item_table_paths', []),
                                                       self.item_definitions)
        self.pearl_definitions = equipment.load_pearls(self.bootstrap_config.get('item_table_paths', []))
        self.pearl_growth = equipment.load_growth(self.bootstrap_config.get('item_table_paths', []))
        self.gear_evolution_recipes = equipment.load_gear_evolution(self.bootstrap_config.get('item_table_paths', []))
        self.seventh_evolution, self.eighth_evolution = equipment.load_high_gear_evolution(
            self.bootstrap_config.get('item_table_paths', []))
        self.accessory_values = AccessoryValues(self.bootstrap_config.get('item_table_paths', []))
        self.size_modifiers = SizeModifiers(self.bootstrap_config.get('item_table_paths', []))
        self.profile = LocalProfile.load(self.path) if self.path.exists() else LocalProfile()
        progression_paths = list(self.bootstrap_config.get('progression_table_paths',
                                                        self.bootstrap_config.get('item_table_paths', [])))
        for source in list(progression_paths):
            quests = Path(source).parent / 'data1_plain.txt'
            if quests.is_file() and str(quests) not in progression_paths:
                progression_paths.append(str(quests))
        self.progression_tables = progression.load_tables(progression_paths)
        region_config=self.bootstrap_config.get('regional_fish')
        self.regional_fish = self.regional_factory(**region_config, level_steps=self.progression_tables['level_steps'],
                                        level_starts=self.progression_tables['level_starts'],rules=self.rules) if region_config else None
        self.gacha_pools = shop.load_gacha(progression_paths)
        self.extra_card_ids = shop.load_extra_cards(progression_paths)
        initial_tier = self.accessory_values.tiers.get(1)
        initialize_accessory = (self.profile.accessory is None and initial_tier is not None
                                and 1 + int(initial_tier['m21']) in self.accessory_values.levels)
        if initialize_accessory:
            self.profile.accessory = LocalAccessory()
        # Older local saves did not retain these balances. Seed their actual
        # captured startup totals once (Attendance runs after Login), then
        # treat the independent profile as authoritative on every later login.
        login_resources = (self.reference_reply('FishingReqLogin') or {}).get('res', {})
        attendance_resources = (self.reference_reply('FishingReqAttendanceInfo') or {}).get('res', {})
        missing_resources = AUXILIARY_RESOURCE_FIELDS - self.profile.auxiliary_resources.keys()
        for name in missing_resources:
            self.profile.auxiliary_resources[name] = attendance_resources.get(name,
                login_resources.get(name if name == 'coral' else name + '_ticket', login_resources.get(name, 0)))
        tutorial_experience_adjusted=tutorial.ensure_worldmap_ready(self.profile)
        if missing_resources or initialize_accessory or tutorial_experience_adjusted or not self.path.exists():
            self.profile.save(self.path)
        reference = self.bootstrap_config.get('reference_folder')
        snapshot_path = Path(reference) / '.native-aquarium-cache.json' if reference else None
        if snapshot_path is not None and snapshot_path.is_file():
            snapshot = json.loads(snapshot_path.read_text(encoding='utf8'))
            if self.profile.merge_aquarium_snapshot(snapshot):
                self.profile.save(self.path)
        progression_snapshot = Path(reference) / '.native-progression-cache.json' if reference else None
        records = []
        if progression_snapshot and progression_snapshot.is_file():
            snapshot = json.loads(progression_snapshot.read_text(encoding='utf8'))
            if (snapshot.get('source') != 'owned_android_local_native_save'
                    or snapshot.get('client_version') != self.profile.client_version):
                raise ValueError('Expected the owned local native progression snapshot')
            records = snapshot['records']
        original_records_changed = progression.reconcile_records(self.profile, records)
        prior_fish = [*self.profile.catches, *self.profile.aquarium_fish, *self.profile.pending_landings]
        latest = self.profile.current_cast
        if latest is not None and latest.status in {'landed', 'sold', 'stored'}:
            prior_fish.append(latest)
        growth_records_changed = progression.observe_growth_quest_catches(
            self.profile, self.progression_tables['growth_fish_targets'], prior_fish)
        if original_records_changed or growth_records_changed:
            self.profile.save(self.path)

    def grant(self, template_id, count):
        with self.lock:
            candidate = LocalProfile.load(self.path)
            if template_id in self.pearl_definitions:
                if count != 1: raise ValueError('Pearls require separate instance UIDs')
                item = equipment.grant(candidate, template_id, self.pearl_definitions)
            elif template_id in equipment.PEARL_PROCESSING_TICKETS:
                # The current client text identifies these tickets; older item tables omit them.
                item = candidate.grant(template_id, count, equipment.PEARL_PROCESSING_TICKETS)
            else:
                item = candidate.grant(template_id, count, self.catalog)
            candidate.save(self.path)
            self.profile = candidate
            return item

    def initialize_starter(self):
        """Prepare the first loadout and aquarium as one local save update."""
        with self.lock:
            candidate = LocalProfile.load(self.path)
            if candidate.items:
                return
            candidate.gold = max(candidate.gold, shop.ORDINARY_DISPLAY_GOLD)
            # The original client always supplies virtual rod -1 and reel -4.
            # Minting real copies of those same zero-star templates duplicates
            # them in the original bag. Zero is their independent-save sentinel.
            loadout = {'equip_rod_uid':0,'equip_reel_uid':0}
            for slot, ident, count in (('equip_lure_uid', 'Ba_0001_01', 9999),):
                reply = shop.buy_item(candidate, {'item_id': ident, 'buy_count': count},
                                      self.catalog, self.item_definitions)
                loadout[slot] = reply['res']['reward_item_list'][0]['uid']
            equipment.select(candidate, loadout)
            starter_tank = 'Aq_0001_01'
            aquariums = self.progression_tables['aquariums']
            if starter_tank in aquariums and not (candidate.aquariums or candidate.aquarium_fish):
                aquarium.purchase(candidate, {'action': 'BUY_AQUA', 'aqua_id': starter_tank}, None, aquariums)
                aquarium.transaction(candidate, {'api': 'FishingReqSetMainAqua', 'aqua_id': starter_tank}, None)
            candidate.save(self.path)
            self.profile = candidate

    def consume(self, uid, count):
        with self.lock:
            candidate = LocalProfile.load(self.path)
            item = candidate.consume(uid, count)
            candidate.save(self.path)
            self.profile = candidate
            return item

    def set_resources(self, values):
        allowed={'gold','cash','gacha_ticket','gacha_gold_ticket','gacha_cash_ticket','pearl_point','pearl_flour','pearl_evo_frag'} | AUXILIARY_RESOURCE_FIELDS
        if not isinstance(values,dict) or not values or not set(values)<=allowed:
            raise ValueError('Expected supported local resource fields')
        with self.lock:
            candidate=LocalProfile.load(self.path)
            for key,value in values.items():
                if key in AUXILIARY_RESOURCE_FIELDS: candidate.auxiliary_resources[key] = value
                else: setattr(candidate,key,value)
            # Validation precedes atomic replacement; rejected updates leave
            # the original file and currently loaded profile intact.
            candidate.save(self.path)
            self.profile=candidate
            return {key:candidate.auxiliary_resources[key] if key in AUXILIARY_RESOURCE_FIELDS
                    else getattr(candidate,key) for key in values}

    def protocol_payload(self, packet_id):
        with self.lock:
            self.profile = LocalProfile.load(self.path)
            if packet_id == 81: return session_payload()
            if packet_id == 45: return login_payload(self.profile)
            raise UnsupportedAPI('Protocol payload not implemented')

    def first_data(self):
        result={key:False for key in ('version_not_support','not_support','is_maintenance','need_app_update',
                'emergency_enable','test_mercury','game_reset_v2','use_fb_share','recv_chat_filter',
                'send_dsc_error','send_module_error','send_module_return','f_best_caching')}
        result.update({key:'' for key in ('store_url','emergency_login_fail_msg','terms_cancel_url',
                      'img_url','aqua_deco_url','dynamic_font_name','seed')})
        # Kept as a managed response string for the clone-only entry adapter;
        # its native HubID setter establishes a separate local save identity.
        result['emergency_login_fail_msg']='ACE_LOCAL_1031'
        result.update({'patch_version':self.bootstrap_config.get('patch_version','v1183_eight_pvp_105471_2'),
                       'patch_url':self.bootstrap_config.get('asset_url',''),
                       'nu_data_v':self.bootstrap_config.get('data_version','d10310_eight_pvp_011'),
                       'nu_font_v':self.bootstrap_config.get('font_version','f6161'),
                       'nu_patch_url':self.bootstrap_config.get('asset_url',''),
                       'date':datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'),
                       'server_ts':int(datetime.now(timezone.utc).timestamp()),
                       'left_maintenance_begin':0,'left_maintenance_end':0,'live_interval':60,
                       'other_user_cache_time':30,'max_hub_recv_friend':20,'patch_limit_size':0,
                       'dynamic_font_name':self.bootstrap_config.get('dynamic_font_name',''),
                       'dynamic_font_scale':self.bootstrap_config.get('dynamic_font_scale',1.0),
                       'dynamic_font_offset_y':0.0,'sp_local_size_ratio':1.0,
                       'replace_list':[],'chatword_list':[],'extra_prohibit_chatward_language':3})
        if 'npc_material_name' in self.bootstrap_config:
            result['npc_material_name']=self.bootstrap_config['npc_material_name']
        baseline=self.reference_reply('first_data')
        if baseline:
            # Reuse the actual public asset names and typography parameters.
            # Empty font names strand DynamicFontLoader's completion callback.
            source=baseline.get('data',{})
            for key in ('dynamic_font_name','dynamic_font_scale','dynamic_font_offset_y','npc_material_name',
                        'game_reset_v2','reduce_consumable_list','max_display_recv_friend'):
                if key in source:result[key]=source[key]
            if 'is_china' in source:result['is_china']=source['is_china']
        # enable_gzen/bit7_table are intentionally absent: their presence alone
        # enables the original client's gzip/Bit7 flags, regardless of value.
        return result

    def reference_reply(self, api):
        folder=self.bootstrap_config.get('reference_folder')
        if not folder:return None
        if not api.isascii() or not api.replace('_','').isalnum():raise ValueError('Invalid reference API')
        path=Path(folder)/(api+'.json')
        return json.loads(path.read_text(encoding='utf8')) if path.exists() else None

    def full_login_wire(self):
        fields=login_wire_fields(self.profile,self.rules.inventory_slots)
        if self.profile.level is None:
            level=progression.level_at(self.progression_tables['level_starts'],self.profile.experience)
            if level is not None:
                fields['level']=level
        baseline=self.reference_reply('FishingReqLogin')
        if baseline is None:
            fields['need_syncdevice'] = True
            return fields
        result=deepcopy(baseline['res'])
        original_items={int(item['item_uid']):item for item in result.get('item_list',[])}
        rebuilt=[]
        for item in fields['item_list']:
            template=deepcopy(original_items.get(item['item_uid'],{'equip_socket_list':[]}))
            template.update(item)
            rebuilt.append(template)
        fields['item_list']=rebuilt
        result.update(fields)
        return result

    def dispatch(self, request, session=None, request_key=None):
        if not isinstance(request, dict) or not isinstance(request.get('api'), str):
            raise ValueError('Expected an API object')
        with self.lock:
            self.profile = LocalProfile.load(self.path)
            if request['api']=='first_data':return {'code':100,'data':self.first_data()}
            if request['api'] == 'FishingReqGachaBoxEnter':
                # PhpManager d__919 0x4082e60; no retained official event boost.
                return {'result': {'code': 100, 'message': ''}, 'res': {
                    'gacha_badge_box_event': False, 'gacha_essence_box_event': False,
                    'event_gacha_cash_ratio': 0, 'event_gacha_pearl_ratio': 0}}
            if request['api'] == 'FishingReqGacha5':
                try:
                    reply = shop.draw_gacha(self.profile, request, self.gacha_pools,
                        self.catalog, self.item_definitions, request_key, self.full_login_wire(),
                        extra_card_ids=self.extra_card_ids, gear_affixes=self.size_modifiers.rods)
                except shop.UnsupportedShopAction as exc:
                    raise UnsupportedAPI(str(exc)) from exc
                self.profile.save(self.path)
                return reply
            if request['api'] == 'FishingReqFishCardProficiencyList':
                # d__961 0x3daa8e4 -> ParseFishingExpert 0x4229e24. Include
                # zero-count source cards so native AddExtraCardCount can find
                # its existing dictionary key on subsequent draws.
                return {'result': {'code': 100, 'message': ''}, 'res': {
                    'is_event': False, 'fish_proficiency_info': {'fish_list': []},
                    'user_joker_card_list': [{'joker_id': ident,
                        'count': self.profile.extra_fish_cards.get(ident, 0)}
                        for ident in sorted(self.extra_card_ids)]}}
            if request['api'] == 'FishingReqFishCardList':
                return {'result': {'code': 100, 'message': ''}, 'res': {
                    'is_event': False, 'symbol_powder': 0, 'user_fish_card_list': []}}
            if request['api'] == 'FishingReqAppGuardValidationFirst':
                return {'result':{'code':100,'message':''},'res':{}}
            if request['api']=='FishingReqAppGuardGetCUID':
                return {'result':{'code':100,'message':''},'res':{'unique_client_id':'LOCAL_CLIENT'}}
            if request['api']=='FishingReqHubSession':
                if session is None or session.secret is None:raise ValueError('Local DH session required')
                timestamp=str(int(datetime.now(timezone.utc).timestamp()))
                session.master_secret=session.secret+timestamp
                fields={'timestamp_for_master_session_key':timestamp,'server_signature':1,'server_seq':0,
                        'user_uid':self.profile.user_uid,'unique_client_id':'LOCAL_CLIENT','appguard_wait':180,
                        'update_url':'','best_update_url':'','low_device':False,'not_support_metal':True,
                        'not_support_shader_cubemap':False,'notice_list':[],'block_list':[],
                        'block_appid_list':[],'block_case':0,'guild_uid':0,'seed64':base64.b64encode(b'LOCAL').decode(),
                        'contact':{},'country':'TW','lang_code':'zh','is_guest':True}
                return {'result':{'code':100,'message':''},'res':fields}
            if request['api'] == 'FishingReqLogin':
                if fishing.reset_for_login(self.profile):
                    self.profile.save(self.path)
                return {'result': {'code': 100, 'message': ''}, 'res': self.full_login_wire()}
            if request['api'] in {'equip_change', 'FishingReqPearlSwap',
                                  'FishingReqPearlFavorite', 'FishingReqSetMainPearl'}:
                reply = equipment.transact(self.profile, request)
                self.profile.save(self.path)
                return reply
            ordinary_reset = request['api'] == 'FishingReqOptionMultipleReset' or (
                request['api'] == 'FishingReqBuyCashItem'
                and request.get('action') in equipment.ORDINARY_RESET_ACTIONS)
            preset_action = request['api'] in {presets.SAVE, presets.EQUIP, presets.SELECT_MAP}
            gear_evolution = request['api'] in equipment.GEAR_EVOLUTION_APIS
            high_gear_evolution = request['api'] in equipment.HIGH_GEAR_EVOLUTION_APIS
            if ordinary_reset or preset_action or gear_evolution or high_gear_evolution or request['api'] in {
                                  'FishingReqPearlExpUpMulti', 'FishingReqPearlEvolution', 'FishingReqPearlCompose',
                                  'FishingReqPearlEvolutionMulti', 'FishingReqPearlEvolutionMultiZeroStar',
                                  'FishingReqUsePearlPoint', 'FishingReqPearlDisassembleMulti',
                                  'FishingReqPearlOptStepReroll', 'FishingReqOptionAllReset',
                                  *equipment.GEAR_PARTIAL_RESET_APIS}:
                cached = self.profile.shop_transactions.get(request_key)
                if preset_action:
                    reply = presets.transact(self.profile, request, cached)
                    if cached is not None:
                        return reply
                elif gear_evolution:
                    reply = equipment.evolve_gear(self.profile, request, self.item_definitions,
                                                  self.gear_evolution_recipes, cached=cached)
                    if cached is not None:
                        return reply
                elif high_gear_evolution:
                    reply = equipment.evolve_high_gear(self.profile, request, self.item_definitions,
                        self.seventh_evolution, self.eighth_evolution, cached=cached)
                    if cached is not None:
                        return reply
                elif ordinary_reset:
                    reply = equipment.reset_ordinary_options(self.profile, request, self.item_definitions,
                                                             self.size_modifiers, cached=cached)
                    if cached is not None:
                        return reply
                elif request['api'] == 'FishingReqUsePearlPoint':
                    reply = equipment.use_pearl_point(self.profile, request, self.pearl_definitions,
                                                       replay=cached is not None)
                    if cached is not None:
                        return reply
                elif request['api'] == 'FishingReqPearlDisassembleMulti':
                    reply = equipment.disassemble_pearls(self.profile, request, self.pearl_growth,
                                                          replay=cached is not None)
                    if cached is not None:
                        return reply
                elif cached is not None:
                    if request['api'] == 'FishingReqOptionAllReset':
                        owned = {item.uid: item for item in self.profile.items}
                        updated = [owned[row['uid']] for row in cached['res']['reward_item_list']
                                   if row['uid'] in owned]
                        return equipment.equipment_reset_response(self.profile, *updated)
                    return deepcopy(cached)
                elif request['api'] == 'FishingReqPearlExpUpMulti':
                    reply = equipment.grow(self.profile, request, self.pearl_definitions)
                elif request['api'] == 'FishingReqPearlCompose':
                    reply = equipment.compose(self.profile, request, self.pearl_definitions, self.pearl_growth)
                elif request['api'] == 'FishingReqPearlOptStepReroll':
                    reply = equipment.reroll_pearl_step(self.profile, request, self.pearl_definitions, self.pearl_growth)
                elif request['api'] == 'FishingReqOptionAllReset':
                    reply = equipment.reset_six_star_options(self.profile, request, self.item_definitions,
                                                              self.size_modifiers.rods)
                elif request['api'] in equipment.GEAR_PARTIAL_RESET_APIS:
                    reply = equipment.reset_gear_option(self.profile, request, self.item_definitions,
                                                        self.size_modifiers.rods)
                elif request['api'] in {'FishingReqPearlEvolutionMulti', 'FishingReqPearlEvolutionMultiZeroStar'}:
                    reply = equipment.evolve_multi(self.profile, request, self.pearl_definitions, self.pearl_growth)
                else:
                    reply = equipment.evolve(self.profile, request, self.pearl_definitions, self.pearl_growth)
                if request_key:
                    self.profile.shop_transactions[request_key] = deepcopy(reply)
                    while len(self.profile.shop_transactions) > 1000:
                        del self.profile.shop_transactions[next(iter(self.profile.shop_transactions))]
                self.profile.save(self.path)
                return reply
            if request['api'] == 'FishingReqSpecificQuestProcess':
                if request_key and request_key in self.profile.shop_transactions:
                    return deepcopy(self.profile.shop_transactions[request_key])
                reply = equipment.prepare_quest(self.profile, request, self.progression_tables['quests'],
                                                self.pearl_definitions)
                if request_key:
                    self.profile.shop_transactions[request_key] = deepcopy(reply)
                    while len(self.profile.shop_transactions) > 1000:
                        del self.profile.shop_transactions[next(iter(self.profile.shop_transactions))]
                self.profile.save(self.path)
                return reply
            if request['api'] == 'FishingReqBuyCashItem':
                if request.get('action') == 'SOCKET_CLEAR':
                    reply = equipment.clear(self.profile, request)
                    self.profile.save(self.path)
                    return reply
                if request.get('action') in {'BUY_AQUA', 'BUY_AQUASLOT'}:
                    reply = aquarium.purchase(self.profile, request, request_key,
                                              self.progression_tables['aquariums'])
                    self.profile.save(self.path)
                    return reply
                try:
                    reply = shop.transact(self.profile, request, self.catalog, self.item_definitions, request_key)
                except shop.UnsupportedShopAction as exc:
                    raise UnsupportedAPI(str(exc)) from exc
                self.profile.save(self.path)
                return reply
            if request['api'] == 'FishingReqBuyItem':
                try:
                    reply = shop.buy_item(self.profile, request, self.catalog, self.item_definitions,
                                          request_key, self.full_login_wire())
                except shop.UnsupportedShopAction as exc:
                    raise UnsupportedAPI(str(exc)) from exc
                self.profile.save(self.path)
                return reply
            if request['api'] == 'FishingReqOpenRandomBox':
                reply = shop.open_material_box(self.profile, request, self.catalog, self.material_boxes,
                                               request_key)
                self.profile.save(self.path)
                return reply
            if request['api'] == 'FishingReqUpgradeEquipment':
                reply = shop.upgrade_equipment(self.profile, request, self.item_definitions, request_key)
                self.profile.save(self.path)
                return reply
            if request['api'] in {'FishingReqUpgradeUserStatus', 'FishingReqUpgradeUserStatusMulti',
                                  'FishingReqUpgradeAccLevel'}:
                reply = self.accessory_values.upgrade(self.profile, request)
                self.profile.save(self.path)
                return reply
            if request['api'] in {'FishingReqSetMainAqua', 'FishingReqMoveAquaFish2', 'FishingReqSellAquaFish2'}:
                definitions = ({'fish': self.regional_fish.fish,
                                'aquariums': self.progression_tables['aquariums'],
                                'upgrades': {a.aquarium_id: a.upgrade for a in self.profile.aquariums}}
                               if self.regional_fish else None)
                reply = aquarium.transaction(self.profile, request, request_key, definitions)
                self.profile.save(self.path)
                return reply
            if request['api'] == 'FishingReqEventReward':
                reply = progression.event_reward(self.profile, request, self.progression_tables,
                                                 self.catalog, self.pearl_definitions)
                if reply is not None:
                    self.profile.save(self.path)
                    return reply
            if request['api']=='FishingReqTutorialReward':
                reply=tutorial.reward(self.profile,request)
                self.profile.save(self.path)
                return reply
            if request['api'] in {'FishingReqRenewalQuestInfo', 'FishingReqGrowthQuestReward'}:
                map_levels = self.regional_fish.map_levels if self.regional_fish else {}
                chapters = progression.growth_quest_chapters(self.profile, self.progression_tables, map_levels)
                if request['api'] == 'FishingReqRenewalQuestInfo':
                    return {'result': {'code': 100, 'message': ''}, 'res': {
                        'growth_quest_list': list(chapters.values()),
                        'paid_currency': {'gold': 0, 'cash': 0, 'coral': 0}}}
                reply = progression.growth_quest_reward(self.profile, request, self.progression_tables,
                                                        chapters, self.catalog)
                self.profile.save(self.path)
                return reply
            if request['api'] == 'FishingReqFishBookSync':
                return {'result': {'code': 100, 'message': ''}, 'res': {
                    'fishbook_list': [{'id': ident, 'grade': grade}
                                      for ident, grade in self.profile.fishbook_claims.items()]}}
            if request['api'] == 'named_fish_reward_list_2':
                if self.regional_fish is None:
                    raise ValueError('Wild fish data is unavailable')
                minimum, maximum = self.regional_fish.wild_reward_bounds(request.get('fish_id'))
                gold_soda_points = 0
                for ident, definition in self.item_definitions.items():
                    option = soda_option(ident, definition)
                    if option is not None and option[0] == 'G_':
                        gold_soda_points = max(gold_soda_points, option[1])
                # The native popup caches the range by fish ID across casts.
                bonus = balance.GOLD_AFFIX_CAP + gold_soda_points / 10000
                return {'code': 100, 'data': {'reward_list': [
                    {'id': 'Ie_9998_01', 'min': minimum, 'max': maximum + int(maximum * bonus)}]}}
            if request['api'] == 'FishingReqFishBookReward':
                definitions = self.regional_fish.fish if self.regional_fish else {}
                reply = progression.fishbook_reward(self.profile, request, self.progression_tables,
                                                    self.catalog, definitions)
                self.profile.save(self.path)
                return reply
            if request['api'] == 'FishingReqDotSave':
                dot_id = request.get('dot_id')
                if not isinstance(dot_id, str) or not 1 <= len(dot_id) <= 128:
                    raise ValueError('Invalid notification marker')
                if dot_id not in self.profile.notification_markers:
                    self.profile.notification_markers.append(dot_id)
                self.profile.save(self.path)
                return {'result': {'code': 100, 'message': ''}, 'res': {
                    'dot_save': True, 'user_uid': self.profile.user_uid, 'dot_id': dot_id}}
            if request['api'] == 'FishingReqDotSaveList':
                return {'result': {'code': 100, 'message': ''}, 'res': {
                    'dot_save_list': [{'user_uid': self.profile.user_uid, 'dot_id': value}
                                      for value in self.profile.notification_markers]}}
            if request['api'] in {'FishingReqFish2', 'FishingReqFishLandingSuccess',
                                  'FishingReqFishReward2', 'FishingReqFishRewardNamed2', 'fighting_fail'}:
                if request['api']=='FishingReqFishReward2':
                    tutorial_receipt=fishing.settle_tutorial(self.profile,request)
                    if tutorial_receipt is not None:
                        self.profile.save(self.path)
                        return tutorial_receipt
                if request['api'] == 'FishingReqFish2':
                    reply = fishing.begin(self.profile, request, self.reference_reply(request['api']),
                                           self.regional_fish,self.item_definitions,self.accessory_values,self.size_modifiers)
                elif request['api'] == 'FishingReqFishLandingSuccess':
                    reply = fishing.landed(self.profile, request, self.reference_reply(request['api']),
                                           request_key=request_key)
                    active = self.profile.current_cast
                    if active is not None and active.status in {'landed', 'sold', 'stored'}:
                        progression.observe_growth_quest_catches(
                            self.profile, self.progression_tables['growth_fish_targets'], [active])
                elif request['api'] in {'FishingReqFishReward2', 'FishingReqFishRewardNamed2'}:
                    accessory = self.profile.accessory
                    catch_bonus = (ADVANCED_MATERIAL_BOX, self.catalog) if (
                        accessory is not None and accessory.status_level >= ADVANCED_BOX_START_TIER
                        and ADVANCED_MATERIAL_BOX in self.material_boxes
                        and ADVANCED_MATERIAL_BOX in self.catalog) else None
                    handler = fishing.settle_wild if request['api'] == 'FishingReqFishRewardNamed2' else fishing.settle
                    reply = handler(self.profile, request, self.progression_tables['level_starts'],
                                    request_key=request_key, catch_bonus=catch_bonus, catalog=self.catalog)
                else:
                    reply = fishing.failed(self.profile, request, request_key=request_key)
                progression.reconcile_records(self.profile)
                # Cast state and balances share one atomic profile replacement.
                self.profile.save(self.path)
                return reply
            optional = self.services.dispatch(request, self)
            if optional is not UNHANDLED:
                return optional
            baseline=self.reference_reply(request['api'])
            independent_startup = baseline is None
            if independent_startup:
                baseline = _startup_reply(request['api'])
            if baseline is not None and request['api'] == 'FishingReqNews':
                # Startup News runs after Login. Replaying its old nested
                # balance otherwise silently resets a freshly granted pool.
                info = baseline['res'].get('pearl_point_info')
                if isinstance(info, dict):
                    info.update(before_pearl_point=self.profile.pearl_point,
                                pearl_point=self.profile.pearl_point)
                    pearl = next((p for p in self.profile.pearls
                                  if p.uid == self.profile.main_pearl_uid), None)
                    info['main_pearl'] = {'user_uid': self.profile.user_uid,
                        'socket_item_uid': self.profile.main_pearl_uid,
                        'socket_item_data': equipment.pearl_wire(self.profile, pearl) if pearl else False}
            if baseline is not None and request['api'] == 'FishingReqAttendanceInfo':
                baseline['res'].update(pearl_point=self.profile.pearl_point, add_pearl_point=0,
                                       energy=balance.CAST_ENERGY_CAPACITY, add_energy=0,
                                       energy_left_time=0)
                ticket_balances = shop.gacha_balances(self.profile, self.full_login_wire())
                ticket_balances.update(self.profile.auxiliary_resources)
                for name in ('pearl_evo_frag', 'pearl_flour', 'pearl_crystal'):
                    ticket_balances[name] = getattr(self.profile, name)
                if independent_startup:
                    ticket_balances.update(dict.fromkeys(('guild_point', 'normal_evo_drug', 'premium_evo_drug',
                        'skill_stone', 'symbol_powder', 'spirit_stone', 'crack_stone', 'essence_colorless'), 0))
                for name, value in ticket_balances.items():
                    if independent_startup or name in baseline['res']: baseline['res'][name] = value
                    if independent_startup or 'add_' + name in baseline['res']: baseline['res']['add_' + name] = 0
            if baseline is not None and request['api'] == 'FishingReqSyncDevice':
                state = baseline['res']
                # The native SyncDevice reader restores those UIDs from playdata.
                playdata = state.get('playdata')
                if not isinstance(playdata, dict):
                    playdata = {}
                available = {item.uid: item for item in self.profile.items if item.count > 0}
                for slot in (*EQUIPMENT_PREFIXES, *(f'equip_booster{i}_uid' for i in range(1, 7))):
                    item = available.get(self.profile.equipment.get(slot))
                    prefix = EQUIPMENT_PREFIXES.get(slot, '')
                    playdata[slot] = item.uid if item and item.template_id.startswith(prefix) else 0
                playdata['casting_count'] = min(self.profile.next_cast_id - 1, (1 << 31) - 1)
                playdata['catch_count'] = min(self.profile.caught_count, (1 << 31) - 1)
                state['playdata'] = playdata
                state['record_list'] = [progression.record_wire(x)
                                        for x in self.profile.fish_records.values()]
                state['fishbook_list'] = [
                    {'id': ident, 'grade': grade} for ident, grade in self.profile.fishbook_claims.items()]
                events = {x['id']: x for x in state.get('event_list', [])}
                # Native event_list reads id and elapsed seconds since completion.
                events.update({ident: {'id': ident, 'left': 0}
                               for ident in self.profile.claimed_events})
                events.update({ident:{'id':ident,'left':0} for ident in tutorial.completed(self.profile)})
                state['event_list'] = list(events.values())
            if baseline is not None and request['api']=='FishingReqSyncLive' and (independent_startup or self.profile.aquariums):
                # The original startup clears/rebuilds aquariums from SyncLive.
                # Replaying the captured list silently restores only old fish,
                # even though both the local profile and pre-restart save were correct.
                baseline['res']['aquarium_list'] = [
                    {'aqua_id': a.aquarium_id, 'aqua_upgrade': a.upgrade} for a in self.profile.aquariums]
                baseline['res']['aquafish_list'] = [f.sync_wire() for f in self.profile.aquarium_fish]
            if baseline is not None and request['api'] == 'FishingReqSyncLive':
                state = baseline['res']
                if independent_startup:
                    state['tutorial_list']=tutorial.wire(self.profile)
                state['user_my_set'] = presets.wire(self.profile)
                state['my_set_map'] = presets.areas_wire(self.profile)
                state.setdefault('questcomplete', {}).update(
                    progression.completed_quests_wire(self.profile, self.progression_tables))
                existing_prices = None if independent_startup else state.get('shop_item_price_list', [])
                state['shop_item_price_list'] = shop.ordinary_price_list(
                    self.catalog, self.item_definitions, existing_prices)
            if baseline is not None and request['api']=='FishingReqEventReward':
                # The temporary quest schema must never replay old balances
                # over a newly granted level or a settled fishing reward.
                baseline['res'].update(gold=self.profile.gold,cash=self.profile.cash,exp=self.profile.experience)
            if baseline is not None:return baseline
            raise UnsupportedAPI('Client API not implemented: ' + request['api'][:100])

    def handle_frame(self, frame, *, event_out=None):
        header = parse_request_header(frame)
        session=None
        with self.lock:
            if header.mode == 'C':
                initial = game = ''
                data = header.body
            else:
                session = self.sessions.get(header.device_id) if header.device_id.startswith('LOCAL_') else None
                initial = session.secret if session is not None else self.initial_secret
                game = session.master_secret if session is not None else self.game_secret
                if initial is None: raise ValueError('DH handshake not complete')
                data = decode_request_frame(frame, initial, game).payload
        if header.gzip_flag:
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
                data = stream.read(1024 * 1024 + 1)
        if len(data) > 1024 * 1024: raise ValueError('Request JSON exceeds limit')
        value = json.loads(data)
        if not isinstance(value, dict) or not isinstance(value.get('api'), str): raise ValueError('Expected API object')
        with self.lock:
            # Never retain raw headers/payloads. The independent local service
            # additionally records a bounded whitelist of gameplay measurements.
            event={'mode':header.mode,'api':value['api'][:100]}
            measured=gameplay_diagnostics(value)
            if measured:event['gameplay']=measured
            self.events.append(event)
            self.events = self.events[-100:]
            if header.mode == 'C':
                if value['api'] == 'dh_server_pub_key':
                    session = self.sessions.begin()
                    result = {'server_public':session.public,'duid':session.device_id}
                elif value['api'] == 'dh_client_pub_key':
                    if value.get('duid') != header.device_id: raise ValueError('DH device mismatch')
                    self.sessions.complete(header.device_id,value['client_public'])
                    result = {}
                else: raise UnsupportedAPI('Unknown local DH operation')
                reply = {'code':100,'data':result}
            else:
                try:
                    reply = self.dispatch(value,session=session,
                                          request_key=hashlib.sha256(header.body).hexdigest())
                except UnsupportedAPI:
                    event['local_error']='feature_not_implemented'
                    message='该功能仍在本地版开发中，可返回继续钓鱼。'
                    reply=({'code':-1,'message':message,'data':{}} if header.simple else
                           {'result':{'code':-1,'message':message},'res':{}})
                except (ValueError,KeyError,TypeError):
                    event['local_error']='game_action_rejected'
                    message='这次操作未完成，请返回后重试。'
                    reply=({'code':-1,'message':message,'data':{}} if header.simple else
                           {'result':{'code':-1,'message':message},'res':{}})
        if event_out is not None:
            event_out.update(event)
        shared = initial if header.simple or header.first else game
        return response_frame(json.dumps(reply, ensure_ascii=False, separators=(',', ':')).encode('utf8'),
                              shared, str(secrets.randbelow(1_000_000_000)), is_dh=header.mode=='C', gzip_flag=header.gzip_flag)
