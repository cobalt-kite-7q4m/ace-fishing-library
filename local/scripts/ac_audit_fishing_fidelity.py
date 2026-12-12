"""Compare retained official replies with source tables; never contacts a server.

Only bounded fish measurements are retained. No raw account/session responses,
live-save writes, original-source edits, or claims of recovered server code.
"""
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ace_local.regions import regional_gold


def main():
    source = Path('D:/GameRip/acefishing/src/phone')
    fish_path, map_path = source / 'data_plain.txt', source / 'data1_plain.txt'
    fish = {r['m2']: r for r in json.loads(fish_path.read_text(encoding='utf-8-sig'))['FishData']}
    maps = json.loads(map_path.read_text(encoding='utf-8-sig'))['MapFishData']
    profile = ROOT / 'artifacts/local-game/local-profile.json'
    before = profile.read_bytes()
    captures = ROOT / 'artifacts/acefishing-source-review/latest-10.3.1/lab-runtime-capture-20261029/hybrid-reference'
    samples = []
    for path in sorted(captures.glob('run-*/game-reference.private/FishingReqFish2.json')):
        original = json.loads(path.read_text(encoding='utf8'))
        if original.get('result', {}).get('code') != 100: continue
        reply = original.get('res', {})
        ident = reply.get('fish_id')
        if ident not in fish: continue
        matching = [r for r in maps if r['m3'] == ident]
        events = [json.loads(line) for line in (path.parent.parent/'events.jsonl').read_text(encoding='utf8').splitlines()]
        request = next(row['gameplay'] for row in events if row.get('api') == 'FishingReqFish2')
        regional = next(row for row in matching if row['m2'] == request['map_id'])
        fraction = (round(reply['fish_len'], 4)-regional['m5'])/(regional['m6']-regional['m5'])
        guild_exp = math.floor(regional['m21'] + fraction*(regional['m22']-regional['m21']))
        predictions = sorted({regional_gold(r, reply['fish_len'], fish[ident].get('m16', 0)) for r in matching})
        samples.append({'capture': path.parent.parent.name,
            'actual_requested_map_id': request['map_id'],
            'capture_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
            **{k: reply.get(k) for k in ('fish_id', 'fish_len', 'fish_len_for_hp', 'fish_grade',
                'booster_before_gold', 'fish_gold', 'booster_before_exp', 'fish_exp')},
            'original_base_fish_gold': fish[ident].get('m16'),
            'matching_source_maps': [r['m2'] for r in matching],
            'regional_gold_predictions': predictions,
            'current_local_experience_at_official_gold': max(1, reply.get('booster_before_gold', 0) // 5),
            'current_experience_matches_official': max(1, reply.get('booster_before_gold', 0) // 5)
                                                  == reply.get('booster_before_exp'),
            'source_guild_experience_range': [regional['m21'], regional['m22']],
            'guild_experience_interpolation': guild_exp,
            'guild_experience_matches_ordinary_pre_booster_exp': guild_exp == reply.get('booster_before_exp'),
            'observed_gold_booster_ratio': reply['fish_gold']/reply['booster_before_gold'],
            'observed_experience_booster_ratio': reply['fish_exp']/reply['booster_before_exp'],
            'all_matching_maps_agree_with_pre_booster_gold': predictions == [reply.get('booster_before_gold')],
            'hp_length_within_source_range': all(r['m5'] <= reply['fish_len_for_hp'] <= r['m6'] for r in matching),
            'hp_length_differs_from_display_length': reply['fish_len_for_hp'] != reply['fish_len']})
    # Keep the disputed real catch separate from the early-region calibration.
    # A source interval or successful sale cannot establish official rewards.
    local = json.loads(before)
    disputed = next((row for row in reversed(local.get('catches', []))
                     if row.get('fish_id') == 'Fi_0578_01'
                     and row.get('map_id') == 'M_0011_01'), None)
    disputed_audit = None
    if disputed is not None:
        row = next(r for r in maps if r['m2'] == disputed['map_id']
                   and r['m3'] == disputed['fish_id'])
        disputed_audit = {
            'cast_id': disputed['cast_id'], 'fish_id': disputed['fish_id'],
            'map_id': disputed['map_id'], 'status': disputed['status'],
            'display_length_metres': disputed['length'],
            'local_gold': disputed['gold'], 'local_experience': disputed['experience'],
            'source_base_size_range_metres': [row['m5'], row['m6']],
            'source_guild_gold_range': [row['m23'], row['m24']],
            'local_gold_reproduced': regional_gold(row, disputed['length'], 0),
            'local_experience_reproduced': max(1, disputed['gold'] // 5),
            'official_same_region_reward_sample_available': any(
                disputed['map_id'] in x['matching_source_maps'] for x in samples),
            'equipment_size_modifiers_applied': False,
            'gold_and_experience_are_verified_official_values': False,
        }
    result = {'local_only_audit': True, 'no_new_official_requests': True,
        'live_profile_unchanged': profile.read_bytes() == before,
        'static_provider': 'existing imported metadata/Capstone evidence; REA MCP tools unavailable in this session',
        'official_reply_samples': len(samples),
        'regional_linear_gold_matches': sum(x['all_matching_maps_agree_with_pre_booster_gold'] for x in samples),
        'local_experience_matches_official': sum(x['current_experience_matches_official'] for x in samples),
        'source_guild_experience_matches_ordinary_samples': sum(x['guild_experience_matches_ordinary_pre_booster_exp'] for x in samples),
        'guild_experience_fields_are_not_ordinary_reward_replacements': True,
        'observed_booster_ratios_not_assumed_for_uncaptured_local_catches': True,
        'reward_fidelity_complete': False,
        'advanced_region_gold_fidelity_verified': False,
        'regional_price_field_native_labels': ['MapFishData.m_iMinGuildGold', 'MapFishData.m_iMaxGuildGold'],
        'distinct_hp_lengths': sum(x['hp_length_differs_from_display_length'] for x in samples),
        'source_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (fish_path, map_path)},
        'samples': samples,
        'disputed_minoan_catch': disputed_audit,
        'changes': ['unmodified HP-length input constrained to original map interval, removing unconditional 1..2 size multiplier',
                    'recovered deterministic equipment attributes now modify displayed length; full size policy remains incomplete',
                    'HP length retained independently from four-place display length and survives cast retries',
                    'regional gold follows source interval interpolation with floor'],
        'still_unrecovered': ['ordinary species weights and condition-dependent spawn rates',
            'equipment/lure/big-fish size modifiers and exact size distribution',
            'original experience calculation', 'full fish status values and special-mode HP modifiers',
            'gold modifiers, events and verification outside these retained samples']}
    target = ROOT / 'artifacts/local-game/fishing-fidelity-audit-20261103.json'
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(json.dumps({k: result[k] for k in ('official_reply_samples', 'regional_linear_gold_matches',
                                            'local_experience_matches_official', 'reward_fidelity_complete',
                                            'distinct_hp_lengths', 'live_profile_unchanged')}))
    if not samples or not result['live_profile_unchanged'] or not all(x['all_matching_maps_agree_with_pre_booster_gold'] for x in samples):
        raise SystemExit(1)


if __name__ == '__main__': main()
