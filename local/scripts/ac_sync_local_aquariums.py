"""Reconcile existing aquarium contents from this task's owned local VM.

Reads only the current clone's native save, exports only aquarium records, and
lets the live backend merge under its existing transaction lock. The phone,
source imports and official account are not accessed or modified.
"""
from dataclasses import asdict
import json
import os
from pathlib import Path
import struct
import sys

from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
import ac_capture_lab_runtime as capture
from ac_inspect_saved_state import decode_save, source_key
import ac_reload_local_backend

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ace_local.profile import LocalProfile, LocalAquarium, LocalAquariumFish


def snapshot_from_save(save, table):
    # AquariumInfo..cctor pins ADD_SLOT_NUM=2; GameData.GetAquaMaxSize
    # returns base table m3 + (upgrade-1)*ADD_SLOT_NUM.
    image = ROOT / 'artifacts/acefishing-source-review/latest-10.3.1/emulated-game-library/libil2cpp.virtual-memory.bin'
    with image.open('rb') as source:
        source.seek(0x300288c)
        instruction = source.read(4)
    assert [(i.mnemonic, i.op_str) for i in Cs(CS_ARCH_ARM64, CS_MODE_ARM).disasm(instruction, 0x300288c)] == [('mov', 'w2, #2')]
    definitions = {r['m2']: r for r in table['AquariumData']}
    headers, fish = [], []
    for row in save.get('m22', []):
        ident, upgrade = row['m1'], row['m4']
        if ident not in definitions:
            raise ValueError('Native aquarium is absent from the supplied original table')
        capacity = definitions[ident]['m3'] + (upgrade - 1) * 2
        aquarium = LocalAquarium(ident, upgrade, capacity, row['m5'])
        aquarium.validate()
        headers.append(asdict(aquarium))
        for f in row['m2']:
            if f['m8'] != ident:
                raise ValueError('Native aquarium fish destination mismatch')
            value = LocalAquariumFish(f['m9'], ident, f['m1'], f['m12'], f['m2'], f['m20'], f['m19'], f['m3'],
                                     total_grow_time=f['m22'], total_grow_gold=f['m23'], moved=f['m21'],
                                     stamp_boss=f['m13'], stamp_bigfish=f['m14'], stamp_special=f['m15'],
                                     stamp_newfish=f['m16'], stamp_newrecord=f['m17'], booster_gold=f['m18'])
            value.validate()
            fish.append(asdict(value))
    return {'source': 'owned_android_local_native_save', 'client_version': '10.3.1',
            'aquariums': sorted(headers, key=lambda x: x['aquarium_id']),
            'fish': sorted(fish, key=lambda x: x['uid'])}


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
    table = json.loads(Path(r'D:\GameRip\acefishing\src\phone\data3_plain.txt').read_text(encoding='utf-8-sig'))
    snapshot = snapshot_from_save(save, table)
    preview = LocalProfile.load(ROOT / 'artifacts/local-game/local-profile.json')
    preview.merge_aquarium_snapshot(snapshot)
    path = ROOT / 'artifacts/local-game/reference.private/.native-aquarium-cache.json'
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    os.replace(temporary, path)
    ac_reload_local_backend.main()
    result = {'local_only': True, 'native_save_integrity_verified': True, 'native_save_modified': False,
              'aquariums_reconciled': len(snapshot['aquariums']), 'fish_reconciled': len(snapshot['fish']),
              'game_pid': trial['game_pid'], 'source_imports_modified': False}
    (folder / 'aquarium-reconciliation-proof.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf8')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
