"""Independent local profile; never reads or writes an official account save."""
from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import tempfile
import math
import hashlib
import re
from copy import deepcopy
from datetime import datetime
from time import sleep


AUXILIARY_RESOURCE_FIELDS = frozenset({'coral', 'gacha_pearl_normal', 'gacha_pearl_premium',
    'gacha_diamond', 'gacha_coral', 'gacha_badge', 'gacha_support', 'gacha_essence'})
EQUIPMENT_PREFIXES = {'equip_rod_uid': 'Ro_', 'equip_reel_uid': 'Re_',
                      'equip_line_uid': 'Li_', 'equip_lure_uid': 'Ba_'}
DEFAULT_TACKLE_UIDS = {'equip_rod_uid': -1, 'equip_line_uid': -2,
                       'equip_lure_uid': -3, 'equip_reel_uid': -4}
MY_SET_SLOT_MAX = 25
MY_SET_AREAS = tuple(f'M_{area:04d}' for area in range(1, 15))


def equipment_uid(slot, value):
    """Store the native virtual starter tackle as slots without inventory UIDs."""
    if type(value) is int and value == DEFAULT_TACKLE_UIDS.get(slot):
        return 0
    return integer(value, slot)


def integer(value, name, bits=64, minimum=0):
    if type(value) is not int or not minimum <= value <= (1 << (bits - 1)) - 1:
        raise ValueError(f'{name} must be an integer in {minimum}..{(1 << (bits - 1)) - 1}')
    return value


@dataclass
class LocalItem:
    template_id: str
    uid: int
    count: int = 1
    attributes: str = ''
    upgrade: int = 0
    locked: bool = False
    evolution_grade: int = 0
    failure_count: int = 0
    extra_attributes: str = ''
    socket_uids: list[int] = field(default_factory=list)
    option_reset_misses: dict[str, int] = field(default_factory=dict)

    def validate(self):
        if not isinstance(self.template_id, str) or not 1 <= len(self.template_id) <= 256:
            raise ValueError('Expected an item template ID')
        integer(self.uid, 'item UID', minimum=1)
        integer(self.count, 'item count')
        for name in ('upgrade', 'evolution_grade', 'failure_count'):
            integer(getattr(self, name), name, bits=32)
        if type(self.locked) is not bool:
            raise ValueError('locked must be boolean')
        for name in ('attributes', 'extra_attributes'):
            if not isinstance(getattr(self, name), str):
                raise ValueError(f'{name} must be a string')
        if not isinstance(self.socket_uids, list) or len(self.socket_uids) > 10:
            raise ValueError('Invalid pearl socket list')
        for uid in self.socket_uids:
            integer(uid, 'socket UID')
        if not isinstance(self.option_reset_misses, dict) or len(self.option_reset_misses) > 256:
            raise ValueError('Invalid equipment option reset progress')
        for key, misses in self.option_reset_misses.items():
            if (not isinstance(key, str) or not re.fullmatch(r'[0-9]{1,2}:[A-Za-z0-9_]{2}', key)
                    or type(misses) is not int or not 1 <= misses <= 6):
                raise ValueError('Invalid equipment option reset entry')


@dataclass
class LocalPreset:
    no: int
    rid: int
    name: str
    rod_uid: int
    reel_uid: int
    line_id: str
    lure_id: str
    badge_uid: int
    booster_ids: list[str]
    rod_pearls: list[int]
    reel_pearls: list[int]
    skills: list[int]

    def validate(self):
        integer(self.no, 'preset slot', bits=32)
        integer(self.rid, 'preset record ID', bits=32, minimum=1)
        if self.no >= MY_SET_SLOT_MAX or not isinstance(self.name, str) or len(self.name) > 64:
            raise ValueError('Invalid preset slot or name')
        if any(ord(char) < 32 for char in self.name):
            raise ValueError('Invalid control character in preset name')
        for slot, uid in (('equip_rod_uid', self.rod_uid), ('equip_reel_uid', self.reel_uid),
                          ('equip_badge_uid', self.badge_uid)):
            if type(uid) is not int or uid != -1000:
                equipment_uid(slot, uid)
        if not isinstance(self.booster_ids, list) or len(self.booster_ids) != 6:
            raise ValueError('Expected six preset booster slots')
        consumables = [(self.line_id, ('Li_',)), (self.lure_id, ('Ba_',))]
        consumables.extend((ident, ('bs_', 'vs_')) for ident in self.booster_ids)
        for value, prefixes in consumables:
            if (not isinstance(value, str) or value and
                    (not value.startswith(prefixes) or not re.fullmatch(r'[A-Za-z0-9_]{1,64}', value))):
                raise ValueError('Invalid preset inventory template')
        for values, count in ((self.rod_pearls, 3), (self.reel_pearls, 3), (self.skills, 2)):
            if not isinstance(values, list) or len(values) != count:
                raise ValueError('Invalid preset pearl or skill slots')
            for uid in values:
                if type(uid) is not int or uid != -1000:
                    integer(uid, 'preset slot value')


@dataclass
class LocalPearl:
    template_id: str
    uid: int
    count: int = 1
    grade: int = 0
    experience: int = 0
    attributes: str = ''
    extra_attributes: str = ''
    favorite: bool = False

    def validate(self):
        if not isinstance(self.template_id, str) or not self.template_id.startswith('Je_'):
            raise ValueError('Invalid pearl template')
        integer(self.uid, 'pearl UID', minimum=1)
        integer(self.count, 'pearl count', bits=32, minimum=1)
        integer(self.grade, 'pearl grade', bits=32)
        integer(self.experience, 'pearl experience', bits=32)
        if self.grade > 5 or type(self.favorite) is not bool:
            raise ValueError('Invalid pearl state')
        if not all(isinstance(v, str) for v in (self.attributes, self.extra_attributes)):
            raise ValueError('Invalid pearl attributes')


@dataclass
class LocalCatch:
    cast_id: int
    map_id: str
    fish_id: str
    length: float
    grade: int
    gold: int
    experience: int
    status: str = 'fighting'
    reward_key: str = ''
    total_gold: int = 0
    total_experience: int = 0
    total_cash: int = 0
    reward_action: int = 2
    aquarium_id: str = ''
    aqua_fish_uid: int = 0
    previous_best_length: float = 0
    previous_record_date: str = ''
    hp_length: float | None = None
    base_gold: int | None = None
    base_experience: int | None = None
    level_changed: bool = False
    created_at: int = 0
    reward_request_key: str = ''
    creation_time_sent: bool = False
    night: bool = False
    retry_count: int = 0
    bonus_item_uid: int = 0
    gear_supply_grade: int = 0
    gear_supply_uids: list[int] = field(default_factory=list)
    wild_max_hp: int = 0
    wild_current_hp: int = 0
    rules_revision: str = ''
    rules_sha256: str = ''

    def validate(self):
        integer(self.cast_id, 'cast ID', minimum=1)
        if (not isinstance(self.rules_revision, str) or self.rules_revision and
                not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}', self.rules_revision)):
            raise ValueError('Invalid catch rules revision')
        if (not isinstance(self.rules_sha256, str) or self.rules_sha256 and
                not re.fullmatch(r'[0-9a-f]{64}', self.rules_sha256)):
            raise ValueError('Invalid catch rules fingerprint')
        if bool(self.rules_revision) != bool(self.rules_sha256):
            raise ValueError('Catch rules revision and fingerprint must be supplied together')
        for name in ('map_id', 'fish_id'):
            value = getattr(self, name)
            if not isinstance(value, str) or not 1 <= len(value) <= 64 or not value.isascii():
                raise ValueError('Invalid local catch content ID')
        if type(self.length) not in (int, float) or not math.isfinite(self.length) or not 0 < self.length < 1000:
            raise ValueError('Invalid local catch length')
        if self.hp_length is not None and (type(self.hp_length) not in (int, float)
                or not math.isfinite(self.hp_length) or not 0 < self.hp_length < 1000):
            raise ValueError('Invalid local HP calculation length')
        if (type(self.previous_best_length) not in (int, float)
                or not math.isfinite(self.previous_best_length) or not 0 <= self.previous_best_length < 1000):
            raise ValueError('Invalid previous local record length')
        if not isinstance(self.previous_record_date, str) or len(self.previous_record_date) > 32:
            raise ValueError('Invalid previous local record date')
        integer(self.grade, 'fish grade', bits=32, minimum=1)
        for name in ('gold', 'experience', 'total_gold', 'total_experience', 'total_cash'):
            integer(getattr(self, name), name)
        for base, final in ((self.base_gold, self.gold), (self.base_experience, self.experience)):
            if base is not None and integer(base, 'base catch reward') > final:
                raise ValueError('Base catch reward exceeds its final value')
        if type(self.level_changed) is not bool:
            raise ValueError('Invalid catch level change flag')
        integer(self.created_at, 'cast creation time')
        if type(self.creation_time_sent) is not bool or self.creation_time_sent and not self.created_at:
            raise ValueError('Invalid cast creation timestamp flag')
        if type(self.night) is not bool:
            raise ValueError('Invalid catch day/night flag')
        integer(self.retry_count, 'fight retry count', bits=32)
        integer(self.bonus_item_uid, 'catch reward item UID')
        if type(self.gear_supply_grade) is not int or self.gear_supply_grade not in {0, 6, 7}:
            raise ValueError('Invalid catch evolution supply grade')
        if type(self.gear_supply_uids) is not list or len(self.gear_supply_uids) > 4:
            raise ValueError('Invalid catch evolution supply inventory')
        for uid in self.gear_supply_uids:
            integer(uid, 'catch evolution supply UID', minimum=1)
        integer(self.wild_max_hp, 'wild fish maximum HP', bits=32)
        integer(self.wild_current_hp, 'wild fish current HP', bits=32)
        if self.wild_current_hp > self.wild_max_hp or self.wild_max_hp and not self.fish_id.startswith('Nf_'):
            raise ValueError('Invalid wild fish health')
        if self.status not in {'fighting', 'landed', 'sold', 'stored', 'failed'}:
            raise ValueError('Invalid local catch status')
        if type(self.reward_action) is not int or self.reward_action not in {1, 2}:
            raise ValueError('Invalid local catch reward action')
        if not isinstance(self.aquarium_id, str) or len(self.aquarium_id) > 64:
            raise ValueError('Invalid catch aquarium')
        integer(self.aqua_fish_uid, 'aquarium fish UID')
        if self.status == 'stored' and (self.reward_action != 1 or not self.aquarium_id or self.aqua_fish_uid == 0):
            raise ValueError('Stored catch requires its aquarium fish identity')
        for key in (self.reward_key, self.reward_request_key):
            if not isinstance(key, str) or key and (len(key) != 64 or any(c not in '0123456789abcdef' for c in key)):
                raise ValueError('Invalid local settlement key')


@dataclass
class LocalAquariumFish:
    uid: int
    aquarium_id: str
    fish_id: str
    map_id: str
    length: float
    grade: int
    gold: int
    created: str
    total_grow_time: int = 0
    total_grow_gold: int = 0
    moved: str = ''
    stamp_boss: bool = False
    stamp_bigfish: bool = False
    stamp_special: bool = False
    stamp_newfish: bool = False
    stamp_newrecord: bool = False
    booster_gold: bool = False

    def validate(self):
        integer(self.uid, 'aquarium fish UID', minimum=1)
        if (not isinstance(self.aquarium_id, str) or not self.aquarium_id.startswith('Aq_')
                or len(self.aquarium_id) > 64 or not self.aquarium_id.isascii()):
            raise ValueError('Invalid local aquarium ID')
        LocalCatch(1, self.map_id, self.fish_id, self.length, self.grade, self.gold, 0).validate()
        if not isinstance(self.created, str) or len(self.created) != 14 or not self.created.isascii() or not self.created.isdigit():
            raise ValueError('Invalid aquarium fish creation date')
        datetime.strptime(self.created, '%Y%m%d%H%M%S')
        integer(self.total_grow_time, 'aquarium fish growth time', bits=32)
        integer(self.total_grow_gold, 'aquarium fish growth gold', bits=32)
        if self.moved and (len(self.moved) != 14 or not self.moved.isascii() or not self.moved.isdigit()):
            raise ValueError('Invalid aquarium fish move date')
        if self.moved:
            datetime.strptime(self.moved, '%Y%m%d%H%M%S')
        for name in ('stamp_boss', 'stamp_bigfish', 'stamp_special', 'stamp_newfish', 'stamp_newrecord', 'booster_gold'):
            if type(getattr(self, name)) is not bool:
                raise ValueError('Aquarium fish stamps must be boolean')

    def wire(self):
        self.validate()
        return {'m1': self.fish_id, 'm2': self.length, 'm3': self.created,
                'm8': self.aquarium_id, 'm9': self.uid, 'm12': self.map_id,
                'm13': self.stamp_boss, 'm14': self.stamp_bigfish, 'm15': self.stamp_special,
                'm16': self.stamp_newfish, 'm17': self.stamp_newrecord, 'm18': self.booster_gold,
                'm19': self.gold, 'm20': self.grade, 'm21': self.moved or self.created,
                'm22': self.total_grow_time, 'm23': self.total_grow_gold}

    def sync_wire(self, now=None):
        """SyncLive uses elapsed seconds; its native reader reconstructs dates."""
        self.validate()
        now = now or datetime.now()
        def age(value):
            return max(0, min((1 << 31) - 1, int((now - datetime.strptime(value, '%Y%m%d%H%M%S')).total_seconds())))
        return {'aquafish_uid': self.uid, 'aqua_id': self.aquarium_id,
                'fish_id': self.fish_id, 'fish_len': self.length, 'map_id': self.map_id,
                'fish_gold': self.gold, 'fish_grade': self.grade,
                'fish_aqua_time': age(self.created), 'fish_move_time': age(self.moved or self.created),
                'total_grow_time': self.total_grow_time, 'total_grow_gold': self.total_grow_gold,
                **{name: getattr(self, name) for name in ('stamp_boss', 'stamp_special', 'stamp_bigfish',
                                                        'stamp_newrecord', 'stamp_newfish', 'booster_gold')}}


@dataclass
class LocalAquarium:
    aquarium_id: str
    upgrade: int
    capacity: int
    buff_end: str = '2012/01/01 00:00:00'

    def validate(self):
        if (not isinstance(self.aquarium_id, str) or not self.aquarium_id.startswith('Aq_')
                or len(self.aquarium_id) > 64 or not self.aquarium_id.isascii()):
            raise ValueError('Invalid local aquarium ID')
        integer(self.upgrade, 'aquarium upgrade', bits=32, minimum=1)
        integer(self.capacity, 'aquarium capacity', bits=32, minimum=1)
        if self.capacity > 1000 or not isinstance(self.buff_end, str) or len(self.buff_end) > 64:
            raise ValueError('Invalid local aquarium capacity or buff date')

    def wire(self, fish):
        self.validate()
        return {'m1': self.aquarium_id, 'm2': [f.wire() for f in fish if f.aquarium_id == self.aquarium_id],
                'm4': self.upgrade, 'm5': self.buff_end}


@dataclass
class LocalAccessory:
    status_level: int = 1
    critical_chance: int = 1
    critical_damage: int = 1
    hit_rate: int = 1
    stamina: int = 1

    def validate(self):
        integer(self.status_level, 'accessory breakthrough tier', bits=32, minimum=1)
        if self.status_level > 116:
            raise ValueError('Accessory tier exceeds the supplied 10.3.1 ItemAccData')
        for name in ('critical_chance', 'critical_damage', 'hit_rate', 'stamina'):
            integer(getattr(self, name), 'accessory ' + name, bits=32, minimum=1)
            if getattr(self, name) > 2400:
                raise ValueError('Accessory level exceeds the supplied breakthrough limit')

    def wire(self, user_uid):
        return {**asdict(self), 'user_uid': user_uid, 'is_prev_version': False}


@dataclass
class LocalProfile:
    schema_version: int = 1
    client_version: str = '10.3.1'
    user_uid: int = 1
    next_item_uid: int = 1
    gold: int = 0
    cash: int = 0
    experience: int = 0
    level: int | None = None
    gacha_ticket: int = 0
    gacha_gold_ticket: int = 0
    gacha_cash_ticket: int = 0
    main_aquarium_id: str = ''
    items: list[LocalItem] = field(default_factory=list)
    next_cast_id: int = 1
    caught_count: int = 0
    current_cast: LocalCatch | None = None
    catches: list[LocalCatch] = field(default_factory=list)
    fight_event_requests: list[str] = field(default_factory=list)
    shop_transactions: dict = field(default_factory=dict)
    notification_markers: list[str] = field(default_factory=list)
    accessory: LocalAccessory | None = None
    next_aqua_fish_uid: int = 9000000000000
    aquarium_fish: list[LocalAquariumFish] = field(default_factory=list)
    aquariums: list[LocalAquarium] = field(default_factory=list)
    aquarium_snapshot_sha256: str = ''
    removed_aquarium_fish_uids: list[int] = field(default_factory=list)
    fish_records: dict = field(default_factory=dict)
    fishbook_claims: dict = field(default_factory=dict)
    claimed_events: dict = field(default_factory=dict)
    claimed_growth_quests: list[str] = field(default_factory=list)
    growth_quest_catches: list[str] = field(default_factory=list)
    quest_map_progress: dict = field(default_factory=dict)
    pearl_flour: int = 0
    pearl_point: int = 0
    pearl_evo_frag: int = 0
    pearl_crystal: int = 0
    prepared_quests: list[str] = field(default_factory=list)
    pearls: list[LocalPearl] = field(default_factory=list)
    main_pearl_uid: int = 0
    equipment: dict = field(default_factory=dict)
    equipment_presets: list[LocalPreset] = field(default_factory=list)
    last_equipment_preset: int = 0
    equipment_preset_areas: dict[str, int] = field(default_factory=dict)
    extra_fish_cards: dict = field(default_factory=dict)
    auxiliary_resources: dict = field(default_factory=dict)
    pending_landings: list[LocalCatch] = field(default_factory=list)

    def validate(self):
        if self.schema_version != 1 or self.client_version != '10.3.1':
            raise ValueError('Unsupported local-profile schema/client version')
        for name in ('user_uid', 'next_item_uid'):
            integer(getattr(self, name), name, minimum=1)
        for name in ('gold', 'experience'):
            integer(getattr(self, name), name)
        if self.level is not None:
            integer(self.level, 'level', bits=32, minimum=1)
            if self.level > 348:
                raise ValueError('Level is beyond the supplied 10.3.1 table')
        for name in ('cash', 'gacha_ticket', 'gacha_gold_ticket', 'gacha_cash_ticket',
                     'pearl_flour', 'pearl_point', 'pearl_evo_frag', 'pearl_crystal'):
            integer(getattr(self, name), name, bits=32)
        if not isinstance(self.auxiliary_resources, dict) or not set(self.auxiliary_resources) <= AUXILIARY_RESOURCE_FIELDS:
            raise ValueError('Invalid auxiliary resource inventory')
        for name, value in self.auxiliary_resources.items(): integer(value, name, bits=32)
        if not isinstance(self.extra_fish_cards, dict) or len(self.extra_fish_cards) > 10000:
            raise ValueError('Invalid extra fish card inventory')
        for ident, count in self.extra_fish_cards.items():
            if not isinstance(ident, str) or not ident.startswith('Fc_') or not ident.isascii() or len(ident) > 64:
                raise ValueError('Invalid extra fish card ID')
            integer(count, 'extra fish card count')
        if (not isinstance(self.prepared_quests, list) or len(self.prepared_quests) > 20000
                or any(not isinstance(x, str) or not x.startswith(('Q', 'TU_')) or not x.isascii() or len(x) > 64
                       for x in self.prepared_quests)
                or len(self.prepared_quests) != len(set(self.prepared_quests))):
            raise ValueError('Invalid prepared quest history')
        if not isinstance(self.main_aquarium_id, str):
            raise ValueError('main_aquarium_id must be a string')
        if self.accessory is not None:
            self.accessory.validate()
        integer(self.last_equipment_preset, 'last preset index', bits=32)
        if (self.last_equipment_preset >= MY_SET_SLOT_MAX
                or not isinstance(self.equipment_presets, list)
                or len(self.equipment_presets) > MY_SET_SLOT_MAX):
            raise ValueError('Invalid preset inventory')
        numbers, record_ids = set(), set()
        for preset in self.equipment_presets:
            preset.validate()
            if preset.no in numbers or preset.rid in record_ids:
                raise ValueError('Duplicate preset number or record ID')
            numbers.add(preset.no)
            record_ids.add(preset.rid)
        if (not isinstance(self.equipment_preset_areas, dict)
                or any(area not in MY_SET_AREAS or type(rid) is not int or rid not in record_ids
                       for area, rid in self.equipment_preset_areas.items())):
            raise ValueError('Invalid local preset area assignments')
        seen = set()
        for item in self.items:
            item.validate()
            if item.uid in seen:
                raise ValueError('Duplicate local item UID')
            seen.add(item.uid)
        if seen and self.next_item_uid <= max(seen):
            raise ValueError('next_item_uid would reuse an existing local UID')
        pearl_uids = set()
        for pearl in self.pearls:
            pearl.validate()
            if pearl.uid in pearl_uids or pearl.uid in seen or pearl.uid >= self.next_item_uid:
                raise ValueError('Duplicate or reused pearl UID')
            pearl_uids.add(pearl.uid)
        integer(self.main_pearl_uid, 'main pearl UID')
        if self.main_pearl_uid and self.main_pearl_uid not in pearl_uids:
            raise ValueError('Main pearl is absent')
        assigned = set()
        for item in self.items:
            for uid in item.socket_uids:
                if uid and (uid not in pearl_uids or uid in assigned):
                    raise ValueError('Pearl must exist and occupy only one socket')
                if uid: assigned.add(uid)
        allowed = {*EQUIPMENT_PREFIXES, 'equip_badge_uid', *(f'equip_booster{i}_uid' for i in range(1, 7))}
        if not isinstance(self.equipment, dict) or not set(self.equipment) <= allowed:
            raise ValueError('Invalid equipment selection')
        for uid in self.equipment.values(): integer(uid, 'equipped UID')
        integer(self.next_cast_id, 'next cast ID', minimum=1)
        integer(self.caught_count, 'settled catch count')
        if (not isinstance(self.fight_event_requests, list) or len(self.fight_event_requests) > 1000
                or any(not isinstance(key, str) or not re.fullmatch(r'[0-9a-f]{64}', key)
                       for key in self.fight_event_requests)
                or len(set(self.fight_event_requests)) != len(self.fight_event_requests)):
            raise ValueError('Invalid completed fight event requests')
        cast_ids = set()
        for catch in self.catches:
            catch.validate()
            if catch.status not in {'sold', 'stored'} or catch.cast_id in cast_ids:
                raise ValueError('Catch history requires unique settled catches')
            cast_ids.add(catch.cast_id)
        if self.current_cast is not None:
            self.current_cast.validate()
            cast_ids.add(self.current_cast.cast_id)
        for catch in self.pending_landings:
            catch.validate()
            if catch.status != 'landed' or catch.cast_id in cast_ids:
                raise ValueError('Pending landings require unique unsettled catches')
            cast_ids.add(catch.cast_id)
        if cast_ids and self.next_cast_id <= max(cast_ids):
            raise ValueError('next_cast_id would reuse an existing cast ID')
        integer(self.next_aqua_fish_uid, 'next aquarium fish UID', minimum=1)
        aqua_uids = set()
        for fish in self.aquarium_fish:
            fish.validate()
            if fish.uid in aqua_uids or fish.uid >= self.next_aqua_fish_uid:
                raise ValueError('Duplicate or reused aquarium fish UID')
            aqua_uids.add(fish.uid)
        aquarium_ids = set()
        for aquarium in self.aquariums:
            aquarium.validate()
            if aquarium.aquarium_id in aquarium_ids:
                raise ValueError('Duplicate aquarium')
            aquarium_ids.add(aquarium.aquarium_id)
        if aquarium_ids and any(f.aquarium_id not in aquarium_ids for f in self.aquarium_fish):
            raise ValueError('Aquarium fish destination is absent')
        if self.aquarium_snapshot_sha256 and (len(self.aquarium_snapshot_sha256) != 64
                or any(c not in '0123456789abcdef' for c in self.aquarium_snapshot_sha256)):
            raise ValueError('Invalid aquarium snapshot identity')
        if not isinstance(self.shop_transactions, dict) or len(self.shop_transactions) > 1000:
            raise ValueError('Invalid local shop transaction history')
        for key, reply in self.shop_transactions.items():
            if not isinstance(key, str) or len(key) != 64 or any(c not in '0123456789abcdef' for c in key):
                raise ValueError('Invalid local shop request identity')
            if not isinstance(reply, dict) or set(reply) != {'result', 'res'}:
                raise ValueError('Invalid local shop reply')
        if not isinstance(self.removed_aquarium_fish_uids, list):
            raise ValueError('Invalid removed aquarium fish history')
        for uid in self.removed_aquarium_fish_uids:
            integer(uid, 'removed aquarium fish UID', minimum=1)
        if len(set(self.removed_aquarium_fish_uids)) != len(self.removed_aquarium_fish_uids):
            raise ValueError('Duplicate removed aquarium fish identity')
        if any(f.uid in self.removed_aquarium_fish_uids for f in self.aquarium_fish):
            raise ValueError('A removed aquarium fish cannot remain stored')
        if not isinstance(self.fish_records, dict) or len(self.fish_records) > 20000:
            raise ValueError('Invalid fish records')
        for ident, record in self.fish_records.items():
            if (not isinstance(ident, str) or not 1 <= len(ident) <= 64 or not ident.isascii()
                    or not isinstance(record, dict) or record.get('fish_id') != ident):
                raise ValueError('Invalid fish record identity')
            length = record.get('fish_len')
            if type(length) not in (int, float) or not math.isfinite(length) or not 0 < length < 1000:
                raise ValueError('Invalid fish record length')
            if not isinstance(record.get('date'), str) or len(record['date']) > 32:
                raise ValueError('Invalid fish record date')
            for fmt in ('%Y%m%d%H%M%S', '%Y%m%d', '%Y-%m-%d %H:%M:%S'):
                try:
                    datetime.strptime(record['date'], fmt)
                    break
                except ValueError:
                    continue
            else:
                raise ValueError('Invalid original fish record date')
        for value in (self.fishbook_claims, self.claimed_events, self.quest_map_progress):
            if not isinstance(value, dict) or len(value) > 20000:
                raise ValueError('Invalid persistent progression')
        for ident, grade in self.fishbook_claims.items():
            if not isinstance(ident, str) or not 1 <= len(ident) <= 100:
                raise ValueError('Invalid collection identity')
            integer(grade, 'claimed collection grade', bits=32, minimum=0)
            if grade > 10: raise ValueError('Invalid collection grade')
        for ident, reward in self.claimed_events.items():
            if not isinstance(ident, str) or not 1 <= len(ident) <= 100 or not isinstance(reward, dict):
                raise ValueError('Invalid claimed event')
        if (not isinstance(self.claimed_growth_quests, list) or len(self.claimed_growth_quests) > 2000
                or any(not isinstance(ident, str) or not 1 <= len(ident) <= 100
                       for ident in self.claimed_growth_quests)
                or len(set(self.claimed_growth_quests)) != len(self.claimed_growth_quests)):
            raise ValueError('Invalid claimed growth quests')
        if (not isinstance(self.growth_quest_catches, list) or len(self.growth_quest_catches) > 2000
                or any(not isinstance(pair, str) or not re.fullmatch(r'M_[0-9]{4}_[0-9]{2}:Fi_[0-9]{4}_[0-9]{2}', pair)
                       for pair in self.growth_quest_catches)
                or len(set(self.growth_quest_catches)) != len(self.growth_quest_catches)):
            raise ValueError('Invalid growth quest catches')
        for map_id, quest_id in self.quest_map_progress.items():
            if not isinstance(map_id, str) or not isinstance(quest_id, str) or len(map_id) > 64 or len(quest_id) > 100:
                raise ValueError('Invalid quest map progress')
        if (not isinstance(self.notification_markers, list) or len(self.notification_markers) > 2000
                or any(not isinstance(x, str) or not 1 <= len(x) <= 128 for x in self.notification_markers)
                or len(set(self.notification_markers)) != len(self.notification_markers)):
            raise ValueError('Invalid local notification markers')

    def merge_aquarium_snapshot(self, snapshot):
        """Merge a validated, local-VM native cache once without losing new fish.

        Validation happens on a separate profile; a rejected snapshot cannot
        partially mutate this object or the persisted profile.
        """
        if (not isinstance(snapshot, dict) or snapshot.get('source') != 'owned_android_local_native_save'
                or snapshot.get('client_version') != self.client_version):
            raise ValueError('Expected the owned local native aquarium snapshot')
        digest = hashlib.sha256(json.dumps(snapshot, sort_keys=True, allow_nan=False,
                                           separators=(',', ':')).encode()).hexdigest()
        if digest == self.aquarium_snapshot_sha256:
            return False
        candidate = deepcopy(self)
        incoming = [LocalAquarium(**x) for x in snapshot.get('aquariums', [])]
        if not 1 <= len(incoming) <= 200:
            raise ValueError('Missing native aquarium headers')
        headers = {a.aquarium_id: a for a in candidate.aquariums}
        for aquarium in incoming:
            aquarium.validate()
            headers[aquarium.aquarium_id] = aquarium
        if candidate.main_aquarium_id and candidate.main_aquarium_id not in headers:
            raise ValueError('Native snapshot omits the main aquarium')
        fish_by_uid = {f.uid: f for f in candidate.aquarium_fish}
        for row in snapshot.get('fish', []):
            fish = LocalAquariumFish(**row)
            fish.validate()
            if fish.uid in candidate.removed_aquarium_fish_uids:
                continue
            previous = fish_by_uid.get(fish.uid)
            if previous is not None:
                if (previous.fish_id != fish.fish_id or previous.aquarium_id != fish.aquarium_id
                        or abs(previous.length - fish.length) > .00001 or previous.grade != fish.grade):
                    raise ValueError('Conflicting native aquarium fish identity')
                previous.total_grow_time = max(previous.total_grow_time, fish.total_grow_time)
                previous.total_grow_gold = max(previous.total_grow_gold, fish.total_grow_gold)
                previous.created, previous.moved = fish.created, fish.moved
                for name in ('stamp_boss', 'stamp_bigfish', 'stamp_special', 'stamp_newfish', 'stamp_newrecord', 'booster_gold'):
                    setattr(previous, name, getattr(fish, name))
                continue
            fish_by_uid[fish.uid] = fish
        candidate.aquariums = list(headers.values())
        candidate.aquarium_fish = list(fish_by_uid.values())
        if fish_by_uid:
            candidate.next_aqua_fish_uid = max(candidate.next_aqua_fish_uid, max(fish_by_uid) + 1)
        candidate.aquarium_snapshot_sha256 = digest
        candidate.validate()
        self.__dict__.update(candidate.__dict__)
        return True

    def grant(self, template_id, count, catalog):
        """Create a new local item instance from an existing content template.

        Gameplay-specific equipment defaults and slot assignment remain to be
        integrated; this method implements verified inventory wire fields only.
        """
        self.validate()
        if template_id not in catalog:
            raise ValueError('Template ID is absent from the existing content catalog')
        integer(count, 'grant count', minimum=1)
        if self.next_item_uid == (1 << 63) - 1:
            raise ValueError('Local UID space exhausted')
        item = LocalItem(template_id=template_id, uid=self.next_item_uid, count=count)
        item.validate()
        self.items.append(item)
        self.next_item_uid += 1
        return item

    def consume(self, uid, count):
        integer(uid, 'item UID', minimum=1)
        integer(count, 'consumption', minimum=1)
        item = next((item for item in self.items if item.uid == uid), None)
        if item is None or item.count < count:
            raise ValueError('Unknown local item or insufficient local count')
        # Keep a zero-count record, matching the verified count-update contract.
        item.count -= count
        return item

    def save(self, path):
        self.validate()
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=path.name + '.', suffix='.tmp', dir=path.parent)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as output:
                json.dump(asdict(self), output, ensure_ascii=False, indent=2)
                output.write('\n')
                output.flush()
                os.fsync(output.fileno())
            # Temporary readers can hold Windows handles without delete sharing.
            # Retry the same flushed file so readers still see a complete save.
            for delay in (0.025, 0.05, 0.1, 0.2, 0):
                try:
                    os.replace(temporary, path)
                    break
                except PermissionError as error:
                    if not delay or getattr(error, 'winerror', None) not in {5, 32, 33}:
                        raise
                    sleep(delay)
        finally:
            Path(temporary).unlink(missing_ok=True)

    @classmethod
    def load(cls, path):
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        items = [LocalItem(**item) for item in data.pop('items')]
        pearls = [LocalPearl(**item) for item in data.pop('pearls', [])]
        equipment_presets = [LocalPreset(**item) for item in data.pop('equipment_presets', [])]
        catches = [LocalCatch(**catch) for catch in data.pop('catches', [])]
        data.setdefault('caught_count', len(catches))
        pending_landings = [LocalCatch(**catch) for catch in data.pop('pending_landings', [])]
        current = data.pop('current_cast', None)
        accessory = data.pop('accessory', None)
        aquarium_fish = [LocalAquariumFish(**fish) for fish in data.pop('aquarium_fish', [])]
        aquariums = [LocalAquarium(**aquarium) for aquarium in data.pop('aquariums', [])]
        result = cls(**data, items=items, pearls=pearls, catches=catches, pending_landings=pending_landings,
                     equipment_presets=equipment_presets,
                     current_cast=LocalCatch(**current) if current else None,
                     accessory=LocalAccessory(**accessory) if accessory else None,
                     aquarium_fish=aquarium_fish, aquariums=aquariums)
        result.validate()
        return result
