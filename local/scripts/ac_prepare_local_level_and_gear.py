"""Apply the requested level and source-table equipment to the local save.

Requires the isolated local client/service to be stopped. Original imports
are read-only; the previous independent local profile is backed up first.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ace_local.catalog import existing_catalog
from ace_local.profile import LocalProfile
import ac_capture_lab_runtime as capture


def main():
    capture.select_memu_compat('local')
    if capture.pids():
        raise RuntimeError('Close the owned local client before editing its profile')
    source = Path(r'D:\GameRip\acefishing\src\phone')
    paths = [source / 'data2_plain.txt', source / 'data3_plain.txt']
    tables = {}
    for path in paths:
        tables.update(json.loads(path.read_text(encoding='utf-8-sig')))
    level = next(row for row in tables['LevelData'] if row['m1'] == 333)
    experience = int(level['m5'])
    if not experience < int(level['m2']):
        raise ValueError('Level table threshold is inconsistent')
    catalog, sources = existing_catalog(paths)
    profile_path = ROOT / 'artifacts/local-game/local-profile.json'
    profile = LocalProfile.load(profile_path)
    destination = ROOT / 'artifacts/local-game' / datetime.now(timezone.utc).strftime('level-333-loadout-%Y%m%dT%H%M%SZ')
    destination.mkdir()
    (destination / 'before.private.json').write_bytes(profile_path.read_bytes())
    profile.level, profile.experience = 333, experience
    grants = []
    asset_root = source / 'files_all/files/patch_asset_2021357_1'
    for kind, table, ids in (
        ('rod', 'ItemRodData', ['Ro_1000_01', 'Ro_1000_02', 'Ro_1000_03']),
        ('reel', 'ItemReelData', ['Re_1000_01', 'Re_1000_02', 'Re_1000_03']),
        ('line', 'ItemLineData', ['Li_1000_01', 'Li_1000_02', 'Li_1000_03']),
    ):
        for ident in ids:
            row = next(row for row in tables[table] if row['m2'] == ident)
            if kind != 'line':
                model = row['m14' if kind == 'rod' else 'm33']
                bundle = model.rsplit('_', 1)[0] + '.unity3d'
                if not (asset_root / bundle).exists():
                    raise ValueError('Required imported equipment model is missing')
            count = int(row['m36']) if kind != 'line' else 9999
            item = next((x for x in profile.items if x.template_id == ident), None)
            if item is None:
                item = profile.grant(ident, count, catalog)
            else:
                item.count = max(item.count, count)
            grants.append({'kind': kind, 'template_id': ident, 'uid': item.uid,
                           'durability_or_count': item.count, 'grade': row['m30'],
                           'base_damage': row.get('m31') if kind != 'line' else None})
    profile.save(profile_path)
    proof = {'local_only': True, 'original_imports_modified': False,
             'level': profile.level, 'experience': profile.experience,
             'experience_for_next_level': int(level['m2']), 'grants': grants,
             'sources': sources, 'profile_sha256': hashlib.sha256(profile_path.read_bytes()).hexdigest(),
             'original_ui_verified': False, 'equipped_in_original_ui': False}
    (destination / 'plan-and-readback.json').write_text(json.dumps(proof, ensure_ascii=False, indent=2), encoding='utf8')
    (ROOT / 'artifacts/local-game/latest-loadout.json').write_text(json.dumps({'folder': str(destination)}), encoding='utf8')
    print(json.dumps({'level': 333, 'experience': experience, 'equipment_entries': len(grants),
                      'original_ui_verified': False}))


if __name__ == '__main__':
    main()
