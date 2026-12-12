"""Seeded balance evaluation using only local 10.3.1 tables."""

from collections import Counter
import json
from pathlib import Path
import random
from statistics import mean
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from ace_local import balance
from ace_local.equipment import evolution_options, load_growth, load_pearls
from ace_local.regions import RegionalFish
from ace_local.size_modifiers import SizeModifiers, options


def main():
    source = Path('D:/GameRip/acefishing/src/phone')
    selector = RegionalFish(source / 'data_plain.txt', source / 'data1_plain.txt',
                            source / 'files_all/files/patch_asset_2021357_1')
    modifiers = SizeModifiers([source / 'data3_plain.txt'])
    samples = 10000
    results = {'samples_per_group': samples, 'seed': 16340, 'coverage': selector.summary(),
               'size': [], 'rarity': [], 'affix_version': balance.AFFIX_VERSION, 'affixes': {}}
    for map_id, fish_id in (('M_0001_01', 'Fi_0090_01'), ('M_0011_01', 'Fi_0578_01')):
        for total, passive in ((0, 0), (.40, 0), (.40, .40), (.80, 0), (1.60, 0), (1.60, 1.60), (2.40, 0)):
            rng = random.Random(results['seed'])
            rows = [selector.descriptor(map_id, {'m12': fish_id, 'm13': 10000}, rng,
                     size_bonus=passive, big_bonus=total-passive) for _ in range(samples)]
            grades = Counter(r['fish_grade'] for r in rows)
            results['size'].append({
                'map': map_id, 'fish': fish_id, 'total_bonus': total, 'passive_part': passive,
                'grade_counts': dict(sorted(grades.items())),
                'length_mean_cm': round(100 * mean(r['fish_len'] for r in rows), 2),
                'hp_length_mean_cm': round(100 * mean(r['fish_len_for_hp'] for r in rows), 2),
                'gold_mean': round(mean(r['fish_gold'] for r in rows), 2),
                'gold_max': max(r['fish_gold'] for r in rows),
            })
    for map_id in ('M_0001_01', 'M_0011_01'):
        for bonus in (0, .02, .10, .30, .60):
            rng = random.Random(results['seed'])
            draws = Counter(selector.descriptor(map_id, rng=rng, rarity_bonus=bonus)['fish_id']
                            for _ in range(samples))
            boss = selector.bosses.get(map_id)
            stars = Counter()
            for fish_id, count in draws.items():
                if fish_id != boss:
                    stars[selector.fish[fish_id]['m8']] += count
            results['rarity'].append({'map': map_id, 'bonus': bonus, 'boss_count': draws[boss],
                                      'star_counts': dict(sorted(stars.items()))})
    rng = random.Random(results['seed'])
    generated = [list(options(balance.roll_gear_affixes(rng, modifiers.rods), terminated=True))
                 for _ in range(samples)]
    results['affixes'] = {'count': dict(sorted(Counter(len(row) for row in generated).items())),
                         'type': dict(Counter(k for row in generated for k, _ in row)),
                         'rank': dict(sorted(Counter(r for row in generated for _, r in row).items()))}
    table_path = source / 'data3_plain.txt'
    growth = load_growth([table_path])
    definitions = load_pearls([table_path])
    black_pearl = 'Je_3001_01'
    rows = sorted((r for r in definitions[black_pearl] if r['m5'] > 0), key=lambda r: r['m5'])
    pearl_options = Counter()
    big_lines = Counter()
    rank_counts = Counter()
    for _ in range(samples):
        attributes = ''
        for row in rows:
            previous = attributes
            attributes = evolution_options(row, attributes, growth, rng=rng)
            assert not previous or attributes.startswith(previous + '/')
        tokens = list(options(attributes))
        keys = [key for key, rank in tokens]
        assert len(tokens) == 5 and not {'MS', 'MR'} <= set(keys) and not {'Ds', 'Dl'} <= set(keys)
        assert keys.count('B_') <= 3
        pearl_options.update(keys)
        big_lines[keys.count('B_')] += 1
        rank_counts.update(rank for _, rank in tokens)
    results['pearl_affixes'] = {'template': black_pearl, 'grade': 5,
                                'type': dict(pearl_options), 'rank': dict(sorted(rank_counts.items())),
                                'big_fish_line_count': dict(sorted(big_lines.items()))}
    out = ROOT / 'artifacts/local-game/local-balance-v1-audit.json'
    out.write_text(json.dumps(results, indent=2) + '\n', encoding='utf-8')
    print(out)


if __name__ == '__main__':
    main()
