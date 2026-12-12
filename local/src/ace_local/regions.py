"""Original region/species data with an explicit local spawning policy.

Map membership, content IDs, size thresholds, bait targets and model names
come from the supplied 10.3.1 tables. Species rates, within-range HP-length
sampling, size promotions and experience rewards are local choices. Recovered
deterministic equipment attributes modify the displayed length. Regional gold
interpolation agrees with eight retained official Fish2 replies; this is not
proof of every region, event or reward modifier.

Target attraction parameters use an explicit local 10,000-point convention.
This prevents raw 2,500/10,000 values from always selecting the first target;
the official server's interpretation of those parameters remains unverified.
"""
import json
import math
from pathlib import Path
import random
import re
import struct

from . import balance
from .rules import Ruleset


GRADE_KEYS=('m62','m63','m64','m65','m66','m67','m68','m73','m75','m87')
LOCAL_BAIT_TARGET_POINTS=10000.0
# Confirmed prefab in the original 10.3.1 shared Unity bundle.
SHARED_FISH_MODELS = {'fi_0006_01': 'tex_0006_0018'}


def f32(value):
    return struct.unpack('<f',struct.pack('<f',value))[0]


def display_length(hp_length, size_bonus=0.0):
    if type(size_bonus) not in (int, float) or not math.isfinite(size_bonus) or size_bonus < 0:
        raise ValueError('Invalid source-derived fish size bonus')
    return f32(math.floor(hp_length * (1 + size_bonus) * 10000 + .5) / 10000)


def grade_for_length(row,length):
    # GameData.GetFishGrade, 0x37d4ea0: strictly greater than each nonzero
    # float32 threshold; equality remains in the preceding grade.
    grade=1
    length=f32(length)
    for index,key in enumerate(GRADE_KEYS):
        boundary=f32(float(row.get(key,0)))
        if boundary!=0 and boundary<length:grade=index+2
    return min(grade,10)


def _first_tick_above(threshold):
    """First four-decimal metre value strictly above the native float32 bound."""
    tick = math.floor(threshold * 10000) + 1
    return tick if f32(tick / 10000) > f32(threshold) else tick + 1


def promoted_length(row, baseline, grade, quality):
    if grade < grade_for_length(row, baseline):
        return baseline
    bounds = [float(row.get(key, 0)) for key in GRADE_KEYS[:9]]
    # Both final thresholds lead to X in the original grade function.
    final = [x for x in (bounds[-1], float(row.get(GRADE_KEYS[-1], 0))) if x > 0]
    bounds[-1] = min(final, default=0)
    # A species may lack the requested grade. Fall back to the nearest
    # supported band; no fake grade or length outside the native bands.
    for target in range(grade, 3, -1):
        threshold = bounds[target - 2]
        if not math.isfinite(threshold) or threshold <= 0:
            continue
        later = min((x for x in bounds[target - 1:] if x > 0), default=0)
        low = _first_tick_above(threshold)
        if later:
            high = _first_tick_above(later) - 1
        else:
            # Terminal bands get a short tail: at most a quarter of the
            # preceding band's width.
            preceding = max((x for x in bounds[:target - 2] if 0 < x < threshold), default=threshold)
            high = low + int((threshold - preceding) * 2500)
        if high >= low:
            tick = min(high, low + int((high - low + 1) * quality))
            length = f32(tick / 10000)
            if grade_for_length(row, length) == target:
                return max(baseline, length)
    return baseline


def regional_gold(regional, length, fallback, *, rules=None):
    """Source regional price range, checked against eight official captures.

    MapFishData labels m23/m24 Min/MaxGuildGold. Their linear interpolation
    floored at the displayed length matches every retained pre-booster gold
    sample. Other regions and modifiers remain unverified.
    """
    if 'm23' not in regional or 'm24' not in regional:
        return max(0, int(round(float(fallback))))
    lo, hi = float(regional['m5']), float(regional['m6'])
    minimum, maximum = regional['m23'], regional['m24']
    if (not all(math.isfinite(x) for x in (lo, hi, length)) or not 0 < lo < hi
            or type(minimum) is not int or type(maximum) is not int
            or not 0 <= minimum <= maximum < 2**31):
        raise ValueError('Invalid source regional price range')
    # Fish2 display lengths are decimal metres at four places. Recover that
    # value from a native float32 before applying decimal source bounds.
    displayed = round(float(length), 4)
    if displayed > hi:
        excess = (displayed - hi) / hi
        cap = rules.oversize_price_cap if rules is not None else balance.OVERSIZE_PRICE_CAP
        half_gain = rules.oversize_price_half_gain if rules is not None else balance.OVERSIZE_PRICE_HALF_GAIN
        bonus_fraction = (cap - 1) * excess / (excess + half_gain)
        return maximum + math.floor(maximum * bonus_fraction)
    return max(0, math.floor(minimum + (displayed - lo) / (hi - lo) * (maximum - minimum)))


class RegionalFish:
    def __init__(self,fish_path,map_fish_path,asset_root,*,level_steps=None,level_starts=None,bait_text_path=None,rules=None):
        self.rules = rules if rules is not None else Ruleset()
        data=json.loads(Path(fish_path).read_text(encoding='utf-8-sig'))
        maps=json.loads(Path(map_fish_path).read_text(encoding='utf-8-sig'))
        self.fish={row['m2']:row for row in data['FishData']}
        self.bosses={row['m2']:row.get('m16') for row in data.get('MapData', [])}
        self.map_levels={row['m2']:row['m9'] for row in data.get('MapData', [])
                         if type(row.get('m9')) is int and row['m9'] > 0}
        self.level_steps=level_steps or {}
        starts = level_starts or {}
        next_levels = {}
        for row in data.get('MapData', []):
            previous, next_level = row.get('m21'), row.get('m9')
            current = self.map_levels.get(previous)
            if current in starts and type(next_level) is int and next_level in starts and current < next_level:
                next_levels[previous] = min(next_level, next_levels.get(previous, next_level))
        self.map_experience_steps = {}
        for map_id, following in next_levels.items():
            opening = self.map_levels[map_id]
            if starts[following] > starts[opening]:
                self.map_experience_steps[map_id] = (starts[following] - starts[opening]) / (following - opening)
        self.localized_maps, self.named_baits = {}, {}
        if bait_text_path is not None:
            texts = json.loads(Path(bait_text_path).read_text(encoding='utf-8-sig'))
            localization = {row['k']: row['v'] for row in texts}
            self.localized_maps = {map_id: localization.get(map_id + '_Name') for map_id in self.map_levels}
            bait_description = re.compile(r'在([^（]+)（[^）]+）钓场使用时.*?咬钩概率增加([0-9]+)%')
            for key, text in localization.items():
                if re.fullmatch(r'Ba_2[0-9]{3}_[0-9]{2}_DESC', key):
                    decoded = re.sub(r'\[#[0-9a-fA-F]{6}\]', '', text)
                    match = bait_description.search(decoded)
                    if match:
                        self.named_baits[key.removesuffix('_DESC')] = (match[1].strip(), int(match[2]) / 100)
        self.regions, self.wild_fish = {}, {}
        self.missing_models=set()
        asset_root=Path(asset_root)
        for row in maps['MapFishData']:
            ident=row['m3']
            if ident not in self.fish or not ident.lower().startswith(('fi_','hf_')):continue
            if not all(type(row.get(k)) in (int,float) and math.isfinite(row[k]) and row[k]>0 for k in ('m5','m6')):continue
            model=self.fish[ident].get('m18',ident).removeprefix('feb_')
            names = [ident, model]
            shared = SHARED_FISH_MODELS.get(model.lower())
            if shared is not None and self.fish[ident].get('m59') == shared:
                names.append(shared)
            if not any((asset_root/(name+'.unity3d')).is_file() for name in names):
                self.missing_models.add(ident)
                continue
            self.regions.setdefault(row['m2'],{})[ident]=row
        for ident, row in self.fish.items():
            habitat = row.get('m61', '')
            if not ident.startswith('Nf_') or not re.fullmatch(r'M_[0-9]{4}_Name', habitat):
                continue
            model = row.get('m18', ident).removeprefix('feb_')
            if not any((asset_root / (name + '.unity3d')).is_file() for name in (ident, model)):
                self.missing_models.add(ident)
                continue
            self.wild_fish.setdefault(habitat.removesuffix('_Name'), []).append(ident)

    def flee_distance(self, map_id, fish_id, night):
        key = 'm17' if night else 'm11'
        entries = self.regions.get(map_id, {})
        if fish_id.startswith('Nf_'):
            # Named fish have a region in FishData and no MapFishData row.
            return float(max((row.get(key, row.get('m11', 0)) for row in entries.values()), default=0))
        row = entries.get(fish_id, {})
        return float(row.get(key, row.get('m11', 0)))

    def wild_reward_bounds(self, fish_id):
        if not isinstance(fish_id, str) or not fish_id.startswith('Nf_') or fish_id not in self.fish:
            raise ValueError('Unknown wild fish')
        region = self.fish[fish_id].get('m61', '').removesuffix('_Name')
        if fish_id not in self.wild_fish.get(region, ()):
            raise ValueError('Wild fish model is unavailable')
        rewards = [self._wild_gold(map_id) for map_id, rows in self.regions.items()
                   if map_id.rsplit('_', 1)[0] == region and any(key.startswith('Fi_') for key in rows)]
        if not rewards:
            raise ValueError('No local fishery for this wild fish')
        return min(rewards), max(rewards)

    def _wild_gold(self, map_id):
        return 2 * max((row.get('m24', 0) for row in self.regions[map_id].values()), default=0)

    def _wild_descriptor(self, map_id, ident, rng):
        fish = self.fish[ident]
        lo, hi = .92 * fish['m62'], fish['m64']
        hp_length = f32(rng.uniform(lo, hi))
        length = display_length(hp_length)
        # Same float32 arithmetic as the original ordinary HP calculation.
        width = f32(f32(hp_length * .5) * f32(4.188790321350098))
        width = f32(width * f32(fish['m6']))
        height = f32(length * f32(fish['m7']))
        maximum_hp = max(1, round(f32(f32(width * height) * 5_000_000)))
        gold = self._wild_gold(map_id)
        level = self.map_levels.get(map_id, 0)
        step = self.map_experience_steps.get(map_id, self.level_steps.get(level))
        experience = balance.catch_experience(map_id, gold, level, step,
                                              fish.get('m8'), length, lo, hi, hidden=True, rules=self.rules)
        return {'fish_id': ident, 'fish_len': length, 'fish_grade': grade_for_length(fish, length),
                'fish_len_for_hp': hp_length, 'fish_gold': gold, 'fish_exp': experience,
                'wild_max_hp': maximum_hp}

    def _ordinary(self, ordinary, boss, rng, rarity_bonus, *, bait_target=None, bait_bonus=0.0):
        if boss in ordinary and (len(ordinary) == 1 or rng.random() < self.rules.boss_chance):
            return boss
        pools = {}
        for ident in ordinary:
            if ident == boss:
                continue
            star = self.fish[ident].get('m8')
            star = star if type(star) is int and 1 <= star <= 5 else 1
            pools.setdefault(star, []).append(ident)
        weights = balance.star_weights(pools, rarity_bonus, rules=self.rules)
        if bait_target in ordinary and bait_target != boss and bait_bonus:
            summed = sum(weights.values())
            odds = {ident: weights[star] / (summed * len(pool))
                    for star, pool in pools.items() for ident in pool}
            original = odds[bait_target]
            increased = min(1.0, original * (1 + bait_bonus))
            if increased == 1:
                return bait_target
            scale = (1 - increased) / (1 - original)
            return rng.choices(list(odds), weights=[increased if ident == bait_target else weight * scale
                                                   for ident, weight in odds.items()], k=1)[0]
        star = rng.choices(list(weights), weights=list(weights.values()), k=1)[0]
        return rng.choice(pools[star])

    def descriptor(self,map_id,bait=None,rng=None,*,size_bonus=0.0,big_bonus=0.0,rarity_bonus=0.0):
        rng=rng or random.SystemRandom()
        entries=self.regions.get(map_id,{})
        ordinary=[key for key in entries if key.lower().startswith('fi_')]
        if not ordinary:raise ValueError('No cached original fish models are available for this local region')
        boss=self.bosses.get(map_id)
        ident=None
        named_rule = self.named_baits.get(bait.get('m2')) if bait else None
        region = map_id.rsplit('_', 1)[0]
        bait_home = bait.get('m46') if bait else None
        matches_named_spot = (named_rule is not None and bait_home == region
                              and self.localized_maps.get(map_id) == named_rule[0])
        bait_target, bait_bonus = None, 0.0
        if matches_named_spot:
            bait_target, bait_bonus = bait.get('m12'), named_rule[1]
        if bait and bait_home in ('0', region) and (named_rule is None or matches_named_spot):
            # The original bait panel displays these columns as percentages.
            # Use them in the local size promotion and rare-fish curves.
            big_bonus += balance.input_bonus(bait.get('m43'), cap=100) / 100
            rarity_bonus += balance.input_bonus(bait.get('m44'), cap=100) / 100
        wild_pool = self.wild_fish.get(region)
        if (bait and wild_pool and bait_home == region == balance.REGIONAL_WILD_BAITS.get(bait.get('m2'))
                and bait.get('m12') == region):
            raw = balance.input_bonus(bait.get('m13'), points=True)
            if rng.random() < raw:
                return self._wild_descriptor(map_id, rng.choice(wild_pool), rng)
        hidden_region = balance.REGIONAL_HIDDEN_BAITS.get(bait.get('m2')) if bait else None
        matching_region = hidden_region is not None and region == hidden_region == bait_home
        if bait and named_rule is None and (hidden_region is None or matching_region):
            targets=[]
            for key,weight in (('m12','m13'),('m14','m15'),('m16','m17'),('m47','m48'),('m49','m50')):
                target=bait.get(key)
                chance=bait.get(weight,0)
                if target in entries and type(chance) in (int,float) and math.isfinite(chance) and chance>0:
                    targets.append((target,float(chance)))
            # Regional baits name five hidden targets in their source rows.
            # The other original hidden fish in this spot get a local chance.
            if matching_region:
                listed = {target for target, _ in targets}
                targets.extend((target, balance.REGIONAL_UNLISTED_HIDDEN_POINTS)
                               for target in entries if target.lower().startswith('hf_') and target not in listed)
            total=sum(weight for _,weight in targets)
            if targets and math.isfinite(total):
                # One lottery across every eligible target and remaining
                # ordinary mass. Multiple targets cannot shadow one another.
                selected=rng.choices([None]+[target for target,_ in targets],
                    weights=[max(LOCAL_BAIT_TARGET_POINTS-total,0.0)]+[weight for _,weight in targets],k=1)[0]
                if selected is not None:ident=selected
        if ident is None:
            ident=self._ordinary(ordinary,boss,rng,rarity_bonus,bait_target=bait_target,bait_bonus=bait_bonus)
        regional=entries[ident]
        fish=self.fish[ident]
        weights=[float((bait or {}).get(k,.25)) for k in ('m33','m34','m35','m36')]
        if any(not math.isfinite(x) or x<0 for x in weights) or sum(weights)<=0:weights=[1,1,1,1]
        quarter=rng.choices(range(4),weights=weights,k=1)[0]
        quality=(quarter+rng.random())/4
        lo,hi=float(regional['m5']),float(regional['m6'])
        # The ordinary HP length remains in the same base range. The native
        # HP formula also reads displayed length, so a larger fish is tougher.
        hp_length=f32(lo+(hi-lo)*quality)
        allow_promotion=ident!=boss and ident.lower().startswith('fi_')
        length=display_length(hp_length,size_bonus)
        if allow_promotion and size_bonus>self.rules.passive_display_cap:
            length=display_length(hp_length,self.rules.passive_display_cap)
        if allow_promotion and size_bonus+big_bonus>0:
            grade=balance.promotion_grade(size_bonus+big_bonus,rng.random(),rules=self.rules)
            length=promoted_length(fish,length,grade,quality)
        gold=regional_gold(regional,length,fish.get('m16',0),rules=self.rules)
        level=self.map_levels.get(map_id,0)
        step = self.map_experience_steps.get(map_id, self.level_steps.get(level))
        experience=balance.catch_experience(map_id,gold,level,step,fish.get('m8'),
                                            length,lo,hi,hidden=ident.lower().startswith('hf_'),boss=ident==boss,rules=self.rules)
        return {'fish_id':ident,'fish_len':length,'fish_grade':grade_for_length(fish,length),
                'fish_len_for_hp':hp_length,'fish_gold':gold,'fish_exp':experience}

    def summary(self):
        return {'regions':len(self.regions),'regional_entries':sum(len(v) for v in self.regions.values()),
                'species':len({k for v in self.regions.values() for k in v}),
                'wild_species':sum(len(rows) for rows in self.wild_fish.values()),
                'missing_original_model_count':len(self.missing_models),
                'spawn_rates_are_local_policy':True,'original_ui_verified':False,
                'bait_target_local_point_scale':LOCAL_BAIT_TARGET_POINTS,
                'named_bait_descriptions_loaded': len(self.named_baits),
                'mariana_unlisted_hidden_bait_points':balance.REGIONAL_UNLISTED_HIDDEN_POINTS,
                'regional_unlisted_hidden_bait_points':balance.REGIONAL_UNLISTED_HIDDEN_POINTS,
                'balance_version':self.rules.revision,
                'rules':self.rules.info(),
                'size_policy':'weighted HP sampling, source equipment display bonus and local grade promotion',
                'deterministic_equipment_size_attributes_implemented':True,
                'pearl_extra_size_attributes_implemented':True,
                'equipment_big_fish_size_modifiers_recovered':False,
                'price_policy':f'source regional interpolation; diminishing oversize bonus toward {self.rules.oversize_price_cap * 100:g}% of max price',
                'official_price_verified_for_all_regions':False,
                'experience_version':balance.EXPERIENCE_VERSION,
                'experience_policy':'early samples approximate scale, then map level budget, rarity and size',
                'official_bait_target_probability_units_verified':False}
