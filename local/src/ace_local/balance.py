"""Versioned tuning for decisions that the standalone game owns."""

import math


VERSION = 'local-balance-v1'
AFFIX_VERSION = 'local-affix-v2'
EXPERIENCE_VERSION = 'local-experience-v2'
CAST_ENERGY_CAPACITY = 15
STAR_WEIGHTS = (42, 30, 18, 8, 2)
RARE_CHANCE_CAP = .40
BOSS_CHANCE = .005
PASSIVE_DISPLAY_CAP = .40
MARIANA_HIDDEN_BAIT = 'Ba_3001_01'
REGIONAL_HIDDEN_BAITS = {f'Ba_30{index:02d}_01': f'M_{index + 2:04d}' for index in range(1, 13)}
REGIONAL_WILD_BAITS = {f'Ba_50{index:02d}_01': f'M_{index + 2:04d}' for index in range(1, 13)}
REGIONAL_UNLISTED_HIDDEN_POINTS = 500.0
HIGH_STAR_SUPPLIES = {
    6: ({'Ie_8002_05': 10, 'Ie_8003_05': 12}, 40),
    7: ({'Ie_8002_05': 13, 'Ie_8003_05': 15, 'Ie_7002_01': 500, 'Ie_7002_02': 7}, 20),
}

# Cumulative chance to promote to at least IV, V, VI, VII, VIII, IX, X.
# Interpolating these columns with one roll keeps promotions monotone.
SIZE_CURVE = (
    (0.,   (0.,   0.,   0.,   0.,   0.,   0.,  0.)),
    (.10,  (.20,  .016, 0.,   0.,   0.,   0.,  0.)),
    (.20,  (.56,  .02,  .002, 0.,   0.,   0.,  0.)),
    (.40,  (.95,  .05,  .004, 0.,   0.,   0.,  0.)),
    (.80,  (.985, .52,  .18,  .045, .004, 0.,  0.)),
    (1.20, (.995, .88,  .52,  .20,  .064, 0.,  0.)),
    (1.60, (.998, .97,  .80,  .52,  .22,  .045, 0.)),
    (2.00, (.999, .99,  .91,  .72,  .40,  .12, 0.)),
    (2.40, (1.,   .995, .96,  .84,  .55,  .20, .012)),
)
OVERSIZE_PRICE_CAP = 1.5
OVERSIZE_PRICE_HALF_GAIN = .50
GEAR_AFFIX_WEIGHTS = {'D_': 16, 'MS': 8, 'MR': 8, 'Ds': 5, 'Dl': 5, 'DJ': 5,
                      'Du': 4, 'FD': 3, 'B_': 15, 'R_': 7, 'G_': 6, 'X_': 6}
PEARL_AFFIX_WEIGHTS = {'D_': 16, 'MS': 9, 'MR': 9, 'Ds': 6, 'Dl': 6, 'DJ': 5,
                       'Du': 4, 'FD': 5, 'B_': 17, 'G_': 6, 'X_': 6}
REGION_AFFIX_KEYS = tuple(f'M{i}' for i in range(1, 10)) + tuple(f'A{i}' for i in range(5))
GEAR_REGION_WEIGHT, PEARL_REGION_WEIGHT = 12, 11
PEARL_BIG_FISH_REPEAT_WEIGHTS = (1.0, .65, .35)
AFFIX_COUNT_WEIGHTS = (65, 30, 5)
AFFIX_RANK_WEIGHTS = (30, 27, 19, 13, 7, 4)
GEAR_RESET_PITY = 7
GEAR_RESET_PITY_RANK = 3
GOLD_AFFIX_CAP, EXPERIENCE_AFFIX_CAP = .50, .75
EARLY_EXPERIENCE_PERCENT = {'M_0001_01': 110, 'M_0001_02': 235}
EXPERIENCE_STAR_FACTORS = (.78, .94, 1.14, 1.40, 1.70)
EXPERIENCE_HIDDEN_FACTOR = 2.0
EXPERIENCE_BOSS_FACTOR = 1.6
PEARL_GROWTH_MIN_CHANCE = .35
PEARL_GROWTH_POINTS_MAX = 100000
PEARL_GROWTH_TICKET_BONUS = .10


def input_bonus(value, *, points=False, cap=1.0):
    scale = 10000 if points else 1
    if type(value) not in (int, float) or value <= 0:
        return 0.0
    if type(value) is float and not math.isfinite(value):
        return 0.0
    return min(value, cap * scale) / scale


def promotion_odds(bonus, *, rules=None):
    curve = rules.size_curve if rules is not None else SIZE_CURVE
    for (left, low), (right, high) in zip(curve, curve[1:]):
        if bonus <= right:
            fraction = max(0., (bonus - left) / (right - left))
            return tuple(a + (b - a) * fraction for a, b in zip(low, high))
    return curve[-1][1]


def promotion_grade(bonus, roll, *, rules=None):
    return max((grade for grade, chance in enumerate(promotion_odds(bonus, rules=rules), 4)
                if roll < chance), default=1)


def catch_experience(map_id, gold, level, level_step, star, length, lo, hi, *, hidden=False, boss=False, rules=None):
    """Observed starter scale followed by a map-level progression budget."""
    if map_id in EARLY_EXPERIENCE_PERCENT:
        return max(1, (gold * EARLY_EXPERIENCE_PERCENT[map_id] + 50) // 100)
    if not level_step or hi <= lo:
        return max(1, gold // 5)
    target_catches = 22 + min(26, max(0, (level - 10) // 4))
    star_index = star - 1 if type(star) is int and 1 <= star <= 5 else 0
    quality = max(0., min(1., (length - lo) / (hi - lo)))
    excess = max(0., (length - hi) / hi)
    size_factor = .85 + .30 * quality + .20 * excess / (excess + .50)
    factors = rules.experience_star_factors if rules is not None else EXPERIENCE_STAR_FACTORS
    hidden_factor = rules.experience_hidden_factor if rules is not None else EXPERIENCE_HIDDEN_FACTOR
    boss_factor = rules.experience_boss_factor if rules is not None else EXPERIENCE_BOSS_FACTOR
    category = hidden_factor if hidden else boss_factor if boss else 1.
    reward = level_step / target_catches * factors[star_index] * size_factor * category
    return max(1, int(reward + .5))


def star_weights(stars, rarity_bonus, *, rules=None):
    configured = rules.star_weights if rules is not None else STAR_WEIGHTS
    cap = rules.rare_chance_cap if rules is not None else RARE_CHANCE_CAP
    weights = {star: configured[star - 1] for star in stars}
    ordinary = sum(w for star, w in weights.items() if star < 4)
    rare = sum(w for star, w in weights.items() if star >= 4)
    if not ordinary or not rare:
        return weights
    baseline = rare / (ordinary + rare)
    boosted = max(baseline, min(cap, baseline + rarity_bonus))
    return {star: weight * ((1 - boosted) / ordinary if star < 4 else boosted / rare)
            for star, weight in weights.items()}


def affix_pool(available, existing, *, pearl=False):
    """Give mutually exclusive specializations one slot per item."""
    weights = PEARL_AFFIX_WEIGHTS if pearl else GEAR_AFFIX_WEIGHTS
    incompatible = set(existing)
    if incompatible & {'MS', 'MR'}:
        incompatible.update(('MS', 'MR'))
    if incompatible & {'Ds', 'Dl'}:
        incompatible.update(('Ds', 'Dl'))
    pool = {key: weight for key, weight in weights.items() if key in available and key not in incompatible}
    if pearl and 'B_' in available:
        count = existing.count('B_')
        if count < len(PEARL_BIG_FISH_REPEAT_WEIGHTS):
            pool['B_'] = weights['B_'] * PEARL_BIG_FISH_REPEAT_WEIGHTS[count]
    regions = [key for key in REGION_AFFIX_KEYS if key in available]
    if regions and not incompatible.intersection(REGION_AFFIX_KEYS):
        weight = (PEARL_REGION_WEIGHT if pearl else GEAR_REGION_WEIGHT) / len(regions)
        pool.update(dict.fromkeys(regions, weight))
    return pool


def roll_gear_affixes(rng, available, *, count=None, type_weights=None):
    if count is None:
        count = rng.choices((1, 2, 3), weights=AFFIX_COUNT_WEIGHTS, k=1)[0] if available else 0
    selected = []
    tokens = []
    for _ in range(count):
        pool = (affix_pool(available, selected) if type_weights is None
                else {key: weight for key, weight in type_weights.items() if key not in selected})
        if not pool:
            break
        key = rng.choices(list(pool), weights=list(pool.values()), k=1)[0]
        rank = rng.choices(range(len(AFFIX_RANK_WEIGHTS)), weights=AFFIX_RANK_WEIGHTS, k=1)[0]
        tokens.append(f'{key}{rank}/')
        selected.append(key)
    return ''.join(tokens)
