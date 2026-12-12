"""Add missing source-defined pearl families to the independent local save."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ace_local import equipment
from ace_local.profile import LocalProfile


def main():
    import ac_capture_lab_runtime as capture
    capture.select_memu_compat('local')
    source = Path('D:/GameRip/acefishing/src/phone/data3_plain.txt')
    definitions = equipment.load_pearls([source])
    path = ROOT / 'artifacts/local-game/local-profile.json'
    profile = LocalProfile.load(path)
    from ac_inspect_saved_state import decode_save, source_key
    guest = '/storage/emulated/0/Android/data/' + capture.PACKAGE + '/files/1031/save2.txt'
    native = decode_save(capture.command('exec-out', 'cat', guest), source_key())
    if native.get('user_uid') != profile.user_uid:
        raise ValueError('Local native save identity mismatch')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup = path.with_name('before-pearls-' + stamp + '.json')
    shutil.copy2(path, backup)
    profile.pearl_point = max(profile.pearl_point, 1000000)
    profile.pearl_evo_frag = max(profile.pearl_evo_frag, 1000000)
    slots = native['m6']
    equipment.select(profile, {'equip_rod_uid': slots['m5'], 'equip_reel_uid': slots['m12'],
                              'equip_line_uid': slots['m7'], 'equip_lure_uid': slots['m6']})
    added = []
    for template in definitions:
        if any(p.template_id == template for p in profile.pearls): continue
        pearl = equipment.grant(profile, template, definitions)
        added.append({'template': template, 'uid': pearl.uid})
    profile.save(path)
    report = {'scope': 'independent_local_profile', 'added': added,
              'pearl_point': profile.pearl_point, 'total_pearl_instances': len(profile.pearls),
              'pearl_evo_frag': profile.pearl_evo_frag,
              'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
              'backup': str(backup), 'original_account_modified': False,
              'native_ui_verified': False, 'restart_verified': False}
    (path.parent / 'pearl-preparation-20261101.json').write_text(
        json.dumps(report, indent=2) + '\n', encoding='utf8')
    print(json.dumps({'added': len(added), 'total': len(profile.pearls), 'pearl_point': profile.pearl_point,
                      'pearl_evo_frag': profile.pearl_evo_frag,
                      'original_account_modified': False}))


if __name__ == '__main__': main()
