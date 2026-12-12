"""Read-only comparison of source equipment bonuses with official Fish2 sizes."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ace_local.profile import LocalItem, LocalProfile
from ace_local.regions import display_length, f32
from ace_local.size_modifiers import SizeModifiers


def main():
    source = Path('D:/GameRip/acefishing/src/phone')
    paths = [source / n for n in ('data_plain.txt', 'data1_plain.txt', 'data2_plain.txt', 'data3_plain.txt')]
    values = SizeModifiers(paths)
    live = ROOT / 'artifacts/local-game/local-profile.json'
    before = live.read_bytes()
    area = ROOT / 'artifacts/acefishing-source-review/latest-10.3.1/lab-runtime-capture-20261029/hybrid-reference'
    samples = []
    for fish_path in sorted(area.glob('run-*/game-reference.private/FishingReqFish2.json')):
        run = fish_path.parent.parent
        login_path = fish_path.with_name('FishingReqLogin.json')
        if not login_path.exists():
            continue
        fish = json.loads(fish_path.read_text(encoding='utf8'))['res']
        login = json.loads(login_path.read_text(encoding='utf8'))['res']
        request = next(x['gameplay'] for x in map(json.loads, (run / 'events.jsonl').read_text(encoding='utf8').splitlines())
                       if x.get('api') == 'FishingReqFish2')
        uids = {request.get(k) for k in ('equip_rod_uid', 'equip_reel_uid')}
        items = [r for r in login['item_list'] if r['item_uid'] in uids]
        # These retained trials had no socketed pearls. Do not silently omit
        # pearl values if a future capture has a different equipment context.
        if any(r.get('equip_socket_list') for r in items):
            raise ValueError('Retained capture has additional socket context to recover')
        profile = LocalProfile(items=[LocalItem(r['item_id'], r['item_uid'],
            attributes=r.get('item_attr', ''), upgrade=int(r.get('item_upgrade', 0))) for r in items])
        bonus = values.equipment_bonus(profile, request, request['map_id'])
        predicted = display_length(fish['fish_len_for_hp'], bonus)
        samples.append({
            'capture': run.name, 'map_id': request['map_id'], 'fish_id': fish['fish_id'],
            'source_equipment_bonus': bonus, 'hp_length': fish['fish_len_for_hp'],
            'official_display_length': fish['fish_len'], 'predicted_display_length': predicted,
            'matches': predicted == f32(fish['fish_len']),
            'capture_sha256': hashlib.sha256(fish_path.read_bytes()).hexdigest(),
            'equipment': [{'id': r['item_id'], 'attributes': r.get('item_attr', ''),
                           'upgrade': int(r.get('item_upgrade', 0))} for r in items],
        })
    current = LocalProfile.load(live)
    result = {
        'read_only': True, 'new_official_requests': False,
        'live_profile_unchanged': live.read_bytes() == before,
        'official_samples': len(samples), 'source_equipment_size_matches': sum(x['matches'] for x in samples),
        'unexplained_captures': [x['capture'] for x in samples if not x['matches']],
        'source_bonus_fields': {'rod_base': 'RodOptionData.m2', 'rod_rank_increment': 'm3',
                               'rod_upgrade_above_10_increment': 'm6', 'pearl_percent': 'JewelleryProbability01Data.m3'},
        'current_equipment_base_size_bonus': {map_id: values.equipment_bonus(current, current.equipment, map_id)
                                             for map_id in ('M_0001_01', 'M_0002_01', 'M_0011_01')},
        'full_server_size_policy_recovered': False,
        'pearl_extra_size_attributes_implemented': True,
        'original_ui_observation_performed_by_this_audit': False,
        'limitations': ['The unexplained additional size effect is not replaced with a guessed multiplier.',
                       'Bait/skills/random effects are still unrecovered; extra pearl ranks now use source positional matching and rate lookup.',
                       'Original species probabilities and experience formulas remain unrecovered.'],
        'source_tables': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
        'samples': samples,
    }
    out = ROOT / 'artifacts/local-game/equipment-size-audit-20261103.json'
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(json.dumps({k: result[k] for k in ('official_samples', 'source_equipment_size_matches',
        'current_equipment_base_size_bonus', 'live_profile_unchanged')}))
    if not samples or not result['live_profile_unchanged']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
