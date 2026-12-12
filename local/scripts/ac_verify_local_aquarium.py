"""Compare kept fish with the owned Android client's intact native save.

Read-only: never creates a catch, changes a save or touches an online account.
An empty aquarium is explicitly unverified, not a vacuous successful match.
"""
import json
from pathlib import Path
import sys

import ac_capture_lab_runtime as capture
from ac_inspect_saved_state import decode_save, source_key

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ace_local.profile import LocalProfile


def main():
    capture.select_memu_compat('local')
    root = (capture.DEST / 'local-environment').resolve()
    folder = Path(json.loads((root / 'latest-run.json').read_text(encoding='utf8'))['folder']).resolve()
    trial = json.loads((folder / 'trial.json').read_text(encoding='utf8'))
    if (not folder.is_relative_to(root) or trial.get('instance_index') != 2
            or trial.get('created_by_this_task') is not True or trial.get('game_pid') not in capture.pids()):
        raise ValueError('Current isolated local client was not verified')
    raw = capture.command('exec-out', 'su', '-c', 'cat /storage/emulated/0/Android/data/'
                          + capture.PACKAGE + '/files/1031/save2.txt')
    save = decode_save(raw, source_key())
    # FishingUserInfo native save m22 contains FishingAquarium records;
    # FishingAquarium.Write uses m1=id and m2=FishingAquaFish list.
    native = {}
    for aquarium in save.get('m22', []):
        for fish in aquarium.get('m2', []):
            native[fish.get('m9')] = (aquarium.get('m1'), fish)
    profile = LocalProfile.load(ROOT / 'artifacts/local-game/local-profile.json')
    tables = json.loads(Path('D:/GameRip/acefishing/src/phone/data3_plain.txt').read_text(encoding='utf-8-sig'))
    capacities = {row['m2']: row['m3'] for row in tables['AquariumData']}
    native_tanks = {row['m1']: row for row in save.get('m22', [])}
    tank_checks = []
    for tank in profile.aquariums:
        row = native_tanks.get(tank.aquarium_id, {})
        ident = tank.aquarium_id.rsplit('_', 1)[0] + '_' + str(row.get('m4', 0)).zfill(2)
        tank_checks.append({'aquarium_id': tank.aquarium_id, 'host_upgrade': tank.upgrade,
                            'native_upgrade': row.get('m4'), 'host_capacity': tank.capacity,
                            'native_content_capacity': capacities.get(ident),
                            'verified': row.get('m4') == tank.upgrade and capacities.get(ident) == tank.capacity})
    checks = []
    for fish in profile.aquarium_fish:
        destination, row = native.get(fish.uid, (None, {}))
        matched = (destination == fish.aquarium_id and row.get('m8') == fish.aquarium_id
                   and row.get('m1') == fish.fish_id and row.get('m20') == fish.grade
                   and type(row.get('m2')) in (int, float) and abs(row['m2'] - fish.length) <= .00001)
        checks.append({'uid': fish.uid, 'fish_id': fish.fish_id, 'aquarium_id': fish.aquarium_id,
                       'original_native_save_matches': matched})
    result = {'local_only': True, 'read_only': True, 'native_save_integrity_verified': True,
              'game_pid': trial['game_pid'], 'host_stored_fish': len(checks),
              'native_matches': sum(x['original_native_save_matches'] for x in checks),
              'verified': bool(checks) and all(x['original_native_save_matches'] for x in checks)
                          and bool(tank_checks) and all(x['verified'] for x in tank_checks),
              'aquarium_checks': tank_checks,
              'checks': checks, 'aquarium_visual_rendering_verified': False,
              'android_restart_persistence_verified': False}
    (folder / 'aquarium-native-save-proof.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf8')
    print(json.dumps({k: result[k] for k in ('host_stored_fish', 'native_matches', 'verified')}))
    if not result['verified']: raise SystemExit(1)


if __name__ == '__main__':
    main()
