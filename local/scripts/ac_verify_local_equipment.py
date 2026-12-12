"""Read-only original Android cache proof for owned local equipment/pearls."""
import hashlib
import json
from pathlib import Path
import sys
import urllib.request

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
            or trial.get('created_by_this_task') is not True or trial['game_pid'] not in capture.pids()):
        raise ValueError('Current owned local client was not verified')
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f'http://127.0.0.1:{trial["relay_port"]}/health', timeout=3) as response:
        if json.load(response)['upstream'] is not None: raise ValueError('Unexpected upstream')
    raw = capture.command('exec-out', 'cat', '/storage/emulated/0/Android/data/'
                          + capture.PACKAGE + '/files/1031/save2.txt')
    native = decode_save(raw, source_key())
    profile = LocalProfile.load(ROOT / 'artifacts/local-game/local-profile.json')
    if native.get('user_uid') != profile.user_uid: raise ValueError('Native profile identity mismatch')
    native_items = {i['m4']: i for i in native['m5']}
    pearls = {p.uid: p for p in profile.pearls}
    verified = []
    for item in profile.items:
        if not item.socket_uids: continue
        saved = native_items[item.uid]
        attached = {p['m1']: p for p in saved['m6']}
        if set(attached) != set(item.socket_uids): raise ValueError('Attached pearl UID mismatch')
        for uid in item.socket_uids:
            pearl = pearls[uid]
            expected = {'m1': uid, 'm2': item.uid, 'm3': pearl.template_id,
                'm4': pearl.attributes, 'm5': pearl.count, 'm6': pearl.grade,
                'm7': pearl.experience, 'm10': uid == profile.main_pearl_uid,
                'm11': pearl.favorite, 'm12': pearl.extra_attributes}
            if any(attached[uid].get(k) != v for k, v in expected.items()):
                raise ValueError('Native pearl grade/options/favorite state differs')
            verified.append({'equipment_uid': item.uid, 'pearl_uid': uid,
                             'grade': pearl.grade, 'favorite': pearl.favorite,
                             'attributes': pearl.attributes, 'main': uid == profile.main_pearl_uid})
    mapping = {'equip_rod_uid': 'm5', 'equip_reel_uid': 'm12',
               'equip_line_uid': 'm7', 'equip_lure_uid': 'm6'}
    for key, field in mapping.items():
        if key in profile.equipment and native['m6'].get(field) != profile.equipment[key]:
            raise ValueError('Native equipment selection differs from saved selection')
    # FishingUserInfo.Write(JSONObject) 0x3e70ee8:
    # +0x150 m_iPearlPoint -> m45; +0x220 m_i64PearlFragments -> m71.
    if native.get('m45') != profile.pearl_point or native.get('m71') != profile.pearl_evo_frag:
        raise ValueError('Native pearl resource balances differ from local profile')
    report = {'scope': 'owned_local_client_equipped_pearls', 'read_only': True,
              'native_save_integrity_verified': True, 'native_save_sha256': hashlib.sha256(raw).hexdigest(),
              'native_process': trial['game_pid'], 'equipment_selection_matches': True,
              'equipped_pearls': verified, 'unequipped_pearl_inventory_not_checked_by_this_script': True,
              'pearl_point': native['m45'], 'pearl_evo_frag': native['m71'], 'pearl_resources_match': True,
              'upstream': None}
    (folder / 'equipment-native-proof.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf8')
    print(json.dumps({'equipment_selection_matches': True, 'equipped_pearls_verified': len(verified),
                      'grades': [p['grade'] for p in verified], 'pearl_resources_match': True}))


if __name__ == '__main__': main()
