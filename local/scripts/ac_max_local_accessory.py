"""Grant the requested original-table accessory maximum to the local profile.

The owned Android client must be stopped. Source imports are read-only;
the independent profile is backed up before its atomic replacement.
"""
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ace_local.profile import LocalProfile, LocalAccessory
import ac_capture_lab_runtime as capture


def maximum_from_tables(accessories, tiers):
    # ItemAccData native ctor 0x344f5c4: m19=tier, m6=level limit,
    # m21=cumulative bonus. AccessoryData alone has 10,000 rows, but the
    # actual limit is max ItemAccData.m6 (GetMaxLevelInData 0x339c53c).
    tier = max(tiers, key=lambda row: int(row['m6']))
    limit = int(tier['m6'])
    if limit not in {int(row['m1']) for row in accessories}:
        raise ValueError('Accessory maximum is missing from the supplied stat table')
    result = LocalAccessory(int(tier['m19']), limit, limit, limit, limit)
    result.validate()
    return result, tier


def main():
    capture.select_memu_compat('local')
    if capture.pids():
        raise RuntimeError('Close the owned local game before applying accessory levels')
    source = Path(r'D:\GameRip\acefishing\src\phone')
    paths = [source / 'data2_plain.txt', source / 'data3_plain.txt']
    tables = {}
    for path in paths:
        tables.update(json.loads(path.read_text(encoding='utf-8-sig')))
    accessory, tier = maximum_from_tables(tables['AccessoryData'], tables['ItemAccData'])
    profile_path = ROOT / 'artifacts/local-game/local-profile.json'
    before = profile_path.read_bytes()
    profile = LocalProfile.load(profile_path)
    folder = ROOT / 'artifacts/local-game' / datetime.now(timezone.utc).strftime('accessory-max-%Y%m%dT%H%M%SZ')
    folder.mkdir()
    (folder / 'before.private.json').write_bytes(before)
    profile.accessory = accessory
    profile.save(profile_path)
    readback = LocalProfile.load(profile_path)
    proof = {'local_only': True, 'original_imports_modified': False,
             'accessory': asdict(readback.accessory), 'source_item': tier['m1'],
             'cumulative_bonus_levels': tier['m21'], 'sources': [str(x) for x in paths],
             'original_ui_verified': False, 'android_restart_verified': False}
    (folder / 'validation.json').write_text(json.dumps(proof, ensure_ascii=False, indent=2), encoding='utf8')
    (ROOT / 'artifacts/local-game/latest-accessory.json').write_text(json.dumps({'folder': str(folder)}), encoding='utf8')
    print(json.dumps({'local_only': True, 'accessory': asdict(readback.accessory)}))


if __name__ == '__main__':
    main()
