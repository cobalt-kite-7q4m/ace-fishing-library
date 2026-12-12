"""Check archived ordinary Fish2 draws against the 10.3.1 client tables."""
import argparse
from collections import Counter
from functools import reduce
import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / 'artifacts/acefishing-source-review/latest-10.3.1'
SOURCE = Path('D:/GameRip/acefishing/src/phone')
CAPTURES = REFERENCE / 'lab-runtime-capture-20261029/hybrid-reference'
LENGTH_TICKS = 4_000_000
SIZE_FIELDS = ('m33', 'm34', 'm35', 'm36')
TARGET_FIELDS = (('m12', 'm13'), ('m14', 'm15'), ('m16', 'm17'),
                 ('m47', 'm48'), ('m49', 'm50'))


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def capture_samples(captures, map_fish):
    samples, skipped = [], []
    for path in sorted(captures.glob('run-*/game-reference.private/FishingReqFish2.json')):
        run = path.parent.parent
        events = [json.loads(line) for line in
                  (run / 'events.jsonl').read_text(encoding='utf-8-sig').splitlines()]
        draws = [event for event in events if event.get('api') == 'FishingReqFish2']
        if len(draws) != 1:
            # The old recorder kept only the last reply per API. A snapshot
            # cannot be paired with the first request if there were more casts.
            skipped.append({'capture': run.name, 'fish2_event_count': len(draws)})
            continue

        saved = read_json(path)
        if saved.get('result', {}).get('code') != 100:
            continue
        request, reply = draws[0]['gameplay'], saved['res']
        map_id, fish_id = request['map_id'], reply['fish_id']
        regional = map_fish.get((map_id, fish_id))
        login = read_json(path.with_name('FishingReqLogin.json'))['res']
        items = {item['item_uid']: item['item_id'] for item in login['item_list']}
        hp = reply.get('fish_len_for_hp')
        sample = {
            'capture': run.name,
            'map_id': map_id,
            'fish_id': fish_id,
            'bait': items.get(request.get('equip_lure_uid')),
            'rod': items.get(request.get('equip_rod_uid')),
            'reel': items.get(request.get('equip_reel_uid')),
            'login_level': login.get('level'),
            'night': reply.get('night'),
            'casting_count': request.get('casting_count'),
            'casting_mission_perfect': request.get('casting_mission_perfect'),
            'play_count': reply.get('play_count'),
            'fish_fighting_play': reply.get('fish_fighting_play'),
            'fish_grade': reply.get('fish_grade'),
            'hp_length_m': hp,
            'display_length_m': reply.get('fish_len'),
            'in_source_map': regional is not None,
        }
        if regional and hp is not None:
            lo, hi = regional['m5'], regional['m6']
            sample['source_range_m'] = [lo, hi]
            if hi > lo and lo <= hp <= hi:
                position = (hp - lo) / (hi - lo)
                tick_position = position * LENGTH_TICKS
                tick = round(tick_position)
                on_grid = math.isclose(tick_position, tick, rel_tol=0, abs_tol=1e-6)
                sample['length_position'] = round(position, 12)
                sample['length_band'] = min(3, int(position * 4)) + 1
                sample['length_grid_tick'] = tick if on_grid else None
        samples.append(sample)
    return samples, skipped


def audit(source, captures):
    definitions = read_json(source / 'data_plain.txt')
    stars = {row['m2']: row['m8'] for row in definitions['FishData']}
    bosses = {row['m2']: row.get('m16') for row in definitions['MapData']}
    map_fish = {(row['m2'], row['m3']): row for row in
                read_json(source / 'data1_plain.txt')['MapFishData']}
    bait = {row['m2']: row for row in read_json(source / 'data2_plain.txt')['ItemBaitData']}
    samples, skipped = capture_samples(captures, map_fish)
    ticks = [row['length_grid_tick'] for row in samples if row.get('length_grid_tick') is not None]
    bands = Counter(row.get('length_band') for row in samples)
    observed_fish = Counter((row['map_id'], row['fish_id']) for row in samples)
    sampled_maps = sorted({row['map_id'] for row in samples})
    sampled_baits = sorted({row['bait'] for row in samples if row['bait'] in bait})
    pool_sizes = Counter((map_id, fish_id.split('_', 1)[0].lower())
                         for map_id, fish_id in map_fish)
    return {
        'source_map_rows': len(map_fish),
        'source_maps': len({map_id for map_id, _ in map_fish}),
        'source_rows_by_prefix': dict(Counter(fish_id.split('_', 1)[0].lower()
                                               for _, fish_id in map_fish)),
        'sample_count': len(samples),
        'unique_observed_fish': len({row['fish_id'] for row in samples}),
        'source_map_matches': sum(row['in_source_map'] for row in samples),
        'map_candidates': {
            map_id: [{'fish_id': fish_id, 'stars': stars.get(fish_id),
                      'listed_boss': bosses.get(map_id) == fish_id,
                      'observed_casts': observed_fish[map_id, fish_id]}
                     for map_key, fish_id in sorted(map_fish)
                     if map_key == map_id and fish_id.startswith('Fi_')]
            for map_id in sampled_maps
        },
        'map_item_entries': {map_id: pool_sizes[map_id, 'ie'] for map_id in sampled_maps},
        'observed_baits': {
            key: {
                'size_fields': [bait[key][field] for field in SIZE_FIELDS],
                'targets': [{'fish_id': bait[key][target], 'parameter': bait[key][parameter]}
                            for target, parameter in TARGET_FIELDS if bait[key][parameter] > 0],
            }
            for key in sampled_baits
        },
        'length_grid': {
            'interval_divisions': LENGTH_TICKS,
            'matches': len(ticks),
            'tick_gcd': reduce(math.gcd, ticks, 0),
            'observed_band_counts': [bands[i] for i in range(1, 5)],
        },
        'skipped_unpaired_snapshots': skipped,
        'samples': samples,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-dir', type=Path, default=SOURCE)
    parser.add_argument('--captures-dir', type=Path, default=CAPTURES)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    payload = json.dumps(audit(args.source_dir, args.captures_dir), indent=2) + '\n'
    if args.output:
        args.output.write_text(payload, encoding='utf-8')
    else:
        print(payload, end='')


if __name__ == '__main__':
    main()
