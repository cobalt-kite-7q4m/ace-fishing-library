"""Recovered deterministic rod/reel and socket attribute values.

This covers GameData.GetBigfishBonus, not the whole server size generator.
The regional selector makes its own decisions about random size promotions.
"""
import json
from pathlib import Path
import re

from .regions import f32


def options(value, *, terminated=False):
    parts = value.split('/')
    if terminated:
        parts = parts[:-1]  # ParsingRodOption consumes '/'-terminated tokens.
    for part in parts:
        match = re.fullmatch(r'(.{2})([0-9]+)', part)
        if match and int(match[2]) < 2**31:
            yield match[1], int(match[2])


def soda_option(template_id, definition):
    """Read the supported soda effects as source basis points."""
    if not template_id.startswith('bs_') or definition is None or definition[0] != 'ItemEtcData':
        return None
    row = definition[1]
    key, points = row.get('m59'), row.get('m60')
    if key in ('B_', 'R_', 'G_', 'X_') and type(points) is int and points > 0:
        return key, points
    return None


def map_size_key(map_id):
    match = re.fullmatch(r'M_([0-9]{4})_[0-9]{2}', map_id)
    region = int(match[1]) if match else 0
    if 1 <= region <= 9:
        return 'M' + str(region)
    if 10 <= region <= 14:
        return 'A' + str(region - 10)
    return None


class SizeModifiers:
    def __init__(self, paths):
        self.rods, self.pearl_types, self.pearl_ranks, self.pearl_extra = {}, {}, {}, {}
        self.special_option_weights, self.skill_casters = {}, set()
        for path in paths:
            data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
            self.rods.update({r['m1']: r for r in data.get('RodOptionData', [])})
            self.special_option_weights.update({r['m2']: r['m3'] for r in data.get('SuperEquipRandomOption', [])})
            self.skill_casters.update(r['m1'] for r in data.get('SkillCasterData', []) if r['m2'].startswith('Sk_'))
            self.pearl_types.update({r['m1']: r['m3'] for r in data.get('RandomJewelleryData', []) if 'm3' in r})
            self.pearl_ranks.update({r['m1']: r for r in data.get('JewelleryProbability01Data', [])})
            self.pearl_extra.update({r['m1']: r for r in data.get('JewelleryUpgProbabilityData', [])})

    def reset_option_weights(self, item_id, item_definition):
        # The continuous reset picker uses the special table for skill
        # casters and gear with a separate special-damage value.
        if item_id in self.skill_casters or item_definition.get('m56', 0) > 0:
            source = self.special_option_weights
        else:
            source = {key: row.get('m4', 0) for key, row in self.rods.items()}
        return {key: weight for key, weight in source.items() if weight > 0 and key in self.rods}

    def rod_value(self, prefix, rank, upgrade=0):
        row = self.rods.get(prefix)
        if row is None:
            return 0.0
        # RodOptionValue.get_val 0x4bdb520: separate float32 multiply/adds.
        # GetBigValue_MyRod 0x37df304 supplies FishingItem.upgrade - 10.
        value = f32(f32(row['m2']) + f32(f32(row['m3']) * f32(rank)))
        infinite = max(upgrade - 10, 0)
        if infinite:
            value = f32(value + f32(f32(row['m6']) * f32(infinite)))
        return value

    def pearl_value(self, prefix, rank, extra_rank=0):
        row = self.pearl_ranks.get(rank)
        # GetJewelleryOptionValue 0x37f7054: type 2 -> m_fPercent.
        if self.pearl_types.get(prefix) != 2:
            return 0.0
        value = f32(row.get('m3', 0.0)) if row is not None else 0.0
        # RodOptionValue.Pearl_val_extra 0x4bdb884 calls 0x37f61c8.
        # It selects optionRate[extraUpgrade-1], not a sum over upgrades.
        extra = self.pearl_extra.get(prefix)
        if extra is not None and extra_rank >= 1:
            if extra_rank > 10:
                raise ValueError('Pearl extra upgrade exceeds the original ten-entry table')
            value = f32(value + f32(extra['m' + str(extra_rank + 1)]))
        return value

    def pearl_options(self, attributes, extra_attributes):
        # ParsingPearlOption 0x37da0f4 removes empty slash tokens, keeps their
        # positions, then accepts extra rank only at the same index/key.
        base = [token for token in attributes.split('/') if token]
        extra = [token for token in extra_attributes.split('/') if token]
        for index, token in enumerate(base):
            parsed = list(options(token))
            if not parsed or parsed[0][1] < 1:
                continue
            key, rank = parsed[0]
            extra_rank = 0
            if index < len(extra):
                candidate = list(options(extra[index]))
                if candidate and candidate[0][0] == key:
                    extra_rank = candidate[0][1]
            yield key, rank, extra_rank

    def equipment_bonus(self, profile, request, map_id):
        return self._equipped_total(profile, request, {'B_', map_size_key(map_id)})

    def reward_bonuses(self, profile, request):
        return (self._equipped_total(profile, request, {'G_'}),
                self._equipped_total(profile, request, {'X_'}))

    def _equipped_total(self, profile, request, keys):
        items = {i.uid: i for i in profile.items}
        pearls = {p.uid: p for p in profile.pearls}
        total = 0.0
        seen_pearls = set()
        seen_items = set()
        for slot in ('equip_rod_uid', 'equip_reel_uid'):
            item = items.get(request.get(slot))
            if item is None or item.uid in seen_items:
                continue
            seen_items.add(item.uid)
            item_total = 0.0
            for key, rank in options(item.attributes, terminated=True):
                if key in keys:
                    item_total = f32(item_total + self.rod_value(key, rank, item.upgrade))
            for uid in item.socket_uids:
                if uid in seen_pearls:
                    continue
                pearl = pearls.get(uid)
                if pearl is None:
                    continue
                seen_pearls.add(uid)
                for key, rank, extra_rank in self.pearl_options(pearl.attributes, pearl.extra_attributes):
                    if key in keys:
                        item_total = f32(item_total + self.pearl_value(key, rank, extra_rank))
            total = f32(total + item_total)
        return total

    def rod_reel_rarity(self, profile, request):
        items = {i.uid: i for i in profile.items}
        equipped = {request.get(slot) for slot in ('equip_rod_uid', 'equip_reel_uid')}
        return sum(self.rod_value(key, rank, items[uid].upgrade)
                   for uid in equipped if uid in items
                   for key, rank in options(items[uid].attributes, terminated=True)
                   if key == 'R_')
