"""Validated, immutable tuning snapshots owned by one local backend."""
from dataclasses import asdict, dataclass, fields
import hashlib
import json
import math
from pathlib import Path
import re

from . import balance
from .inventory import DEFAULT_SLOTS,validate_slots


def _number(value, name, *, minimum=0., maximum=None, positive=False):
    if type(value) not in (int, float):
        raise ValueError(f'{name}: expected a finite number')
    try:
        value = float(value)
    except OverflowError as error:
        raise ValueError(f'{name}: number exceeds the supported range') from error
    if not math.isfinite(value):
        raise ValueError(f'{name}: expected a finite number')
    if value < minimum or positive and value <= 0 or maximum is not None and value > maximum:
        raise ValueError(f'{name}: out of range')
    return float(value)


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f'Duplicate rules key: {key}')
        result[key] = value
    return result


@dataclass(frozen=True)
class Ruleset:
    revision: str = balance.VERSION
    inventory_slots: int = DEFAULT_SLOTS
    star_weights: tuple = balance.STAR_WEIGHTS
    rare_chance_cap: float = balance.RARE_CHANCE_CAP
    boss_chance: float = balance.BOSS_CHANCE
    passive_display_cap: float = balance.PASSIVE_DISPLAY_CAP
    size_curve: tuple = balance.SIZE_CURVE
    oversize_price_cap: float = balance.OVERSIZE_PRICE_CAP
    oversize_price_half_gain: float = balance.OVERSIZE_PRICE_HALF_GAIN
    experience_star_factors: tuple = balance.EXPERIENCE_STAR_FACTORS
    experience_hidden_factor: float = balance.EXPERIENCE_HIDDEN_FACTOR
    experience_boss_factor: float = balance.EXPERIENCE_BOSS_FACTOR

    def __post_init__(self):
        validate_slots(self.inventory_slots)
        if not isinstance(self.revision, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}', self.revision):
            raise ValueError('Expected a short rules revision')
        for key in ('rare_chance_cap', 'boss_chance'):
            object.__setattr__(self, key, _number(getattr(self, key), key, maximum=1.))
        for key in ('passive_display_cap', 'oversize_price_cap', 'oversize_price_half_gain',
                    'experience_hidden_factor', 'experience_boss_factor'):
            number = _number(getattr(self, key), key, positive=key != 'passive_display_cap')
            if key == 'oversize_price_cap' and number < 1:
                raise ValueError('oversize_price_cap must be at least 1')
            object.__setattr__(self, key, number)
        for key in ('star_weights', 'experience_star_factors'):
            values = getattr(self, key)
            if not isinstance(values, (list, tuple)) or len(values) != 5:
                raise ValueError(f'{key}: expected five values')
            values = tuple(_number(value, key, positive=True) for value in values)
            if not math.isfinite(sum(values)):
                raise ValueError(f'{key}: sum exceeds the supported range')
            object.__setattr__(self, key, values)
        if not isinstance(self.size_curve, (list, tuple)) or not 2 <= len(self.size_curve) <= 64:
            raise ValueError('size_curve: expected 2..64 knots')
        curve = []
        for knot in self.size_curve:
            if not isinstance(knot, (list, tuple)) or len(knot) != 2:
                raise ValueError('size_curve: expected [bonus, probabilities]')
            bonus = _number(knot[0], 'size_curve bonus')
            if not isinstance(knot[1], (list, tuple)) or len(knot[1]) != 7:
                raise ValueError('size_curve: expected seven cumulative probabilities')
            odds = tuple(_number(x, 'size_curve probability', maximum=1.) for x in knot[1])
            if any(left < right for left, right in zip(odds, odds[1:])):
                raise ValueError('size_curve: higher grades cannot have greater cumulative odds')
            if curve and (bonus <= curve[-1][0] or any(x < y for x, y in zip(odds, curve[-1][1]))):
                raise ValueError('size_curve: bonuses and promotion odds must increase monotonically')
            curve.append((bonus, odds))
        if curve[0] != (0., (0.,) * 7):
            raise ValueError('size_curve must start with zero bonus and zero promotion odds')
        if self.passive_display_cap > curve[-1][0]:
            raise ValueError('passive_display_cap exceeds the final curve bonus')
        object.__setattr__(self, 'size_curve', tuple(curve))

    @classmethod
    def from_mapping(cls, data):
        if not isinstance(data, dict) or set(data) - {'schema_version', 'revision', 'values'}:
            raise ValueError('Unknown rules document keys')
        if type(data.get('schema_version')) is not int or data['schema_version'] != 1:
            raise ValueError('Unsupported rules schema_version')
        values = data.get('values', {})
        allowed = {field.name for field in fields(cls)} - {'revision'}
        if not isinstance(values, dict) or set(values) - allowed:
            raise ValueError('Unknown rules values')
        return cls(revision=data.get('revision', balance.VERSION), **values)

    @classmethod
    def load(cls, path=None):
        if path is None:
            return cls()
        with Path(path).open(encoding='utf-8-sig') as source:
            text = source.read(128 * 1024 + 1)
        if len(text) > 128 * 1024:
            raise ValueError('Rules document exceeds 128 KiB')
        return cls.from_mapping(json.loads(text, object_pairs_hook=_pairs))

    def to_mapping(self):
        values = asdict(self)
        revision = values.pop('revision')
        return {'schema_version': 1, 'revision': revision, 'values': values}

    def info(self):
        canonical = json.dumps(self.to_mapping(), sort_keys=True, separators=(',', ':'), allow_nan=False)
        return {'schema_version': 1, 'revision': self.revision,
                'sha256': hashlib.sha256(canonical.encode()).hexdigest()}
