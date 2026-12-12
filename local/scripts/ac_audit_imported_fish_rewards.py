"""Compare previously imported official aquarium fish with the local model.

Read-only; retain fish measurements, never account identity or authentication.
Stored initial gold is kept separate from aquarium growth gold (m23).
Historical modifiers cannot be inferred from the player's current equipment.
"""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

from ac_inspect_saved_state import decode_save, source_key

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ace_local.regions import regional_gold


def main():
    source = Path('D:/GameRip/acefishing/src/phone')
    table = source / 'data1_plain.txt'
    maps = {(r['m2'], r['m3']): r for r in json.loads(
        table.read_text(encoding='utf-8-sig'))['MapFishData']}
    profile = ROOT / 'artifacts/local-game/local-profile.json'
    before = profile.read_bytes()
    samples, sources = [], []
    for path in sorted((source / 'files_all/files').glob('*/save2.txt')):
        raw = path.read_bytes()
        saved = decode_save(raw, source_key())
        sources.append({'basename': path.name, 'sha256': hashlib.sha256(raw).hexdigest()})
        for tank in saved.get('m22', []):
            for fish in tank.get('m2', []):
                row = maps.get((fish.get('m12'), fish.get('m1')))
                if row is None:
                    continue
                predicted = regional_gold(row, fish['m2'], 0)
                samples.append({
                    'fish_id': fish['m1'], 'map_id': fish['m12'],
                    'display_length_metres': fish['m2'], 'grade': fish['m20'],
                    'stored_initial_gold': fish['m19'],
                    'stored_growth_gold_separate': fish['m23'],
                    'local_base_gold_prediction': predicted,
                    'stored_to_local_base_ratio': fish['m19'] / predicted if predicted > 0 else None,
                    'display_size_outside_source_base_interval': not row['m5'] <= fish['m2'] <= row['m6'],
                })
    groups = {}
    for map_id in sorted({x['map_id'] for x in samples}):
        rows = [x for x in samples if x['map_id'] == map_id]
        ratios = [x['stored_to_local_base_ratio'] for x in rows if x['stored_to_local_base_ratio'] is not None]
        groups[map_id] = {'samples': len(rows), 'ratio_min': min(ratios) if ratios else None,
                         'ratio_max': max(ratios) if ratios else None}
    official = json.loads((ROOT / 'artifacts/local-game/fishing-fidelity-audit-20261103.json').read_text(encoding='utf8'))
    result = {
        'scope': 'Previously imported original Android saves; no new device import or official request',
        'read_only': True, 'live_profile_unchanged': profile.read_bytes() == before,
        'source_saves': sources, 'source_table_sha256': hashlib.sha256(table.read_bytes()).hexdigest(),
        'aquarium_samples': len(samples), 'maps': groups,
        'base_price_equals_stored_initial_gold_count': sum(x['local_base_gold_prediction'] == x['stored_initial_gold'] for x in samples),
        'display_size_outside_source_base_interval_count': sum(x['display_size_outside_source_base_interval'] for x in samples),
        'grade_counts': dict(Counter(x['grade'] for x in samples)),
        'retained_fish2_rewards': [{k: x[k] for k in (
            'fish_id', 'booster_before_gold', 'fish_gold', 'booster_before_exp', 'fish_exp')}
            for x in official['samples']],
        'all_retained_fish2_post_booster_gold_is_twice_pre_booster': bool(official['samples']) and all(
            x['fish_gold'] == 2 * x['booster_before_gold'] for x in official['samples']),
        'limitations': [
            'Aquarium initial gold is not an ordinary sale receipt or a current event quote.',
            'Historical event, equipment and booster conditions are not recovered by these rows.',
            'No Minoan official reward sample is present in this imported save.',
            'No experience values are stored on these aquarium fish.',
            'No arbitrary price, experience or size multiplier is applied to the playable profile.',
        ],
        'samples': samples,
    }
    target = ROOT / 'artifacts/local-game/imported-fish-reward-audit-20261103.json'
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(json.dumps({k: result[k] for k in ('aquarium_samples', 'base_price_equals_stored_initial_gold_count',
        'display_size_outside_source_base_interval_count', 'grade_counts', 'live_profile_unchanged')}))
    if not samples or not result['live_profile_unchanged']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
