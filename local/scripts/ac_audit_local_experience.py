"""Check local fishing XP against saved samples and map progression pace."""

import json
from pathlib import Path
import random
from statistics import mean
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from ace_local import balance, progression
from ace_local.regions import RegionalFish, regional_gold


def main():
    source = Path('D:/GameRip/acefishing/src/phone')
    tables = progression.load_tables([source / 'data3_plain.txt'])
    levels, starts = tables['level_steps'], tables['level_starts']
    asset_root = source.parents[1] / 'build/current-client-cache/patch_asset_2021357_1'
    fish = RegionalFish(source / 'data_plain.txt', source / 'data1_plain.txt',
                        asset_root, level_steps=levels, level_starts=starts)
    records = json.loads((ROOT / 'artifacts/local-game/fishing-fidelity-audit-20261103.json')
                         .read_text(encoding='utf-8'))['samples']
    historic = []
    for row in records:
        map_id, fish_id = row['actual_requested_map_id'], row['fish_id']
        fish_row = fish.regions[map_id][fish_id]
        level = fish.map_levels[map_id]
        gold = regional_gold(fish_row, row['fish_len'], 0)
        actual = row['booster_before_exp']
        predicted = balance.catch_experience(map_id, gold, level, levels[level], fish.fish[fish_id]['m8'],
                                             row['fish_len'], fish_row['m5'], fish_row['m6'])
        assert gold == row['booster_before_gold'] and abs(predicted - actual) <= 1
        historic.append({'map_id': map_id, 'fish_id': fish_id, 'old_local_xp': gold // 5,
                         'new_local_xp': predicted, 'recorded_base_xp': actual})

    maps = ('M_0001_01', 'M_0001_02', 'M_0001_03', 'M_0003_01', 'M_0005_01',
            'M_0011_01', 'M_0014_03')
    sample_size = 2000
    pace = []
    for map_id in maps:
        rng = random.Random(7549)
        rewards = [fish.descriptor(map_id, rng=rng)['fish_exp'] for _ in range(sample_size)]
        level = fish.map_levels[map_id]
        average = mean(rewards)
        step = fish.map_experience_steps.get(map_id, levels[level])
        catches = step / average
        assert 1 <= catches <= 55
        pace.append({'map_id': map_id, 'entry_level': level, 'xp_per_level': step,
                     'average_xp_per_successful_catch': round(average, 2),
                     'estimated_catches_per_level_without_quests': round(catches, 2)})
    assert all(a['average_xp_per_successful_catch'] < b['average_xp_per_successful_catch']
               for a, b in zip(pace, pace[1:]))
    map_id, fish_id, length = 'M_0011_01', 'Fi_0578_01', .6265
    row = fish.regions[map_id][fish_id]
    gold = regional_gold(row, length, 0)
    level = fish.map_levels[map_id]
    step = fish.map_experience_steps.get(map_id, levels[level])
    diomedes = {'map_id': map_id, 'fish_id': fish_id, 'length_cm': 62.65, 'gold': gold,
                'old_xp': gold // 5, 'new_xp': balance.catch_experience(map_id, gold, level, step,
                    fish.fish[fish_id]['m8'], length, row['m5'], row['m6'])}
    route = [f'M_{region:04d}_{spot:02d}' for region in (1, 2, 3) for spot in (1, 2, 3)]
    legacy = RegionalFish(source / 'data_plain.txt', source / 'data1_plain.txt', asset_root, level_steps=levels)
    routes = {}
    for key, selector in (('entry_level_step', legacy), ('average_until_next_map', fish)):
        rng = random.Random(42)
        experience = 0
        transitions = []
        for previous, following in zip(route, route[1:]):
            minimum = starts[selector.map_levels[following]]
            count = 0
            while experience < minimum:
                experience += selector.descriptor(previous, rng=rng)['fish_exp']
                count += 1
                assert count < 3000
            transitions.append({'from': previous, 'to': following, 'catches': count, 'experience': experience})
        routes[key] = transitions
    report = {'version': balance.EXPERIENCE_VERSION, 'sample_size_per_map': sample_size,
              'early_sample_comparison': historic, 'ordinary_catches': pace, 'diomedes_example': diomedes,
              'route_samples_without_boosters_or_quests': routes, 'route_seed': 42,
              'native_client_observed': False}
    output = ROOT / 'artifacts/local-game/local-experience-v2-audit-20261116.json'
    output.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(output)


if __name__ == '__main__':
    main()
