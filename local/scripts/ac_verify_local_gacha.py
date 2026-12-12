"""Read-only proof of received gacha inventory in the restarted owned client."""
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
    run = Path(json.loads((root / 'latest-run.json').read_text(encoding='utf8'))['folder']).resolve()
    trial = json.loads((run / 'trial.json').read_text(encoding='utf8'))
    if (not run.is_relative_to(root) or trial.get('instance_index') != 2
            or trial.get('created_by_this_task') is not True or trial['game_pid'] not in capture.pids()):
        raise ValueError('Current owned local client was not verified')
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f'http://127.0.0.1:{trial["relay_port"]}/health', timeout=3) as response:
        if json.load(response)['upstream'] is not None: raise ValueError('Unexpected upstream')
    baseline_path = ROOT / 'artifacts/local-game/gacha-native-proof-20261101.json'
    baseline = json.loads(baseline_path.read_text(encoding='utf8'))
    if trial['game_pid'] == baseline['game_pid']:
        raise ValueError('A fresh original Android process is required for restart proof')
    events = [json.loads(x) for x in (run / 'events.jsonl').read_text(encoding='utf8').splitlines()]
    if not all(any(x.get('api') == api for x in events)
               for api in ('FishingReqLogin', 'FishingReqMainTitleEnter')):
        raise ValueError('Current original startup has not completed')
    profile = LocalProfile.load(ROOT / 'artifacts/local-game/local-profile.json')
    raw = capture.command('exec-out', 'cat', '/storage/emulated/0/Android/data/'
                          + capture.PACKAGE + '/files/1031/save2.txt')
    native = decode_save(raw, source_key())
    if native.get('user_uid') != profile.user_uid: raise ValueError('Native local identity differs')
    received = {row['uid'] for reply in profile.shop_transactions.values()
                if 'pick_item_list' in reply.get('res', {})
                for row in reply['res']['reward_item_list'] if row['uid'] > 0}
    if not received: raise ValueError('No actual draw inventory is available for verification')
    owned = {i.uid: i for i in profile.items}
    saved = {i['m4']: i for i in native['m5']}
    verified = []
    for uid in sorted(received):
        item, row = owned[uid], saved.get(uid)
        if row is None or (row.get('m1'), row.get('m2'), row.get('m5')) != (
                item.template_id, item.count, item.upgrade):
            raise ValueError('A received native item differs from the persistent profile')
        verified.append({'uid': uid, 'id': item.template_id, 'count': item.count, 'upgrade': item.upgrade})
    values = {'gold': ('m4', profile.gold), 'cash': ('m3', profile.cash),
              'gold_keys': ('m38', profile.gacha_cash_ticket),
              'normal_pearl_keys': ('m43', profile.auxiliary_resources['gacha_pearl_normal']),
              'premium_pearl_keys': ('m44', profile.auxiliary_resources['gacha_pearl_premium']),
              'pearl_point': ('m45', profile.pearl_point), 'pearl_fragments': ('m71', profile.pearl_evo_frag)}
    for field, expected in values.values():
        if native.get(field) != expected: raise ValueError('Native resource balance differs after restart')
    report = {'local_only': True, 'read_only': True, 'upstream': None,
              'full_restart_verified': True, 'new_game_pid': trial['game_pid'],
              'native_save_integrity_verified': True, 'native_save_sha256': hashlib.sha256(raw).hexdigest(),
              'received_inventory': verified, 'resources': {name: expected for name, (_, expected) in values.items()},
              'extra_card_persistent_host_counts': profile.extra_fish_cards,
              'extra_card_native_counter_not_checked_by_this_script': True}
    (run / 'gacha-native-inventory-proof.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf8')
    baseline.update(restart_verified=True, new_game_pid=trial['game_pid'],
                    native_save_single_draw_not_yet_verified=False,
                    restarted_received_inventory=verified, restarted_resources=report['resources'],
                    restart_evidence=str(run / 'gacha-native-inventory-proof.json'))
    baseline_path.write_text(json.dumps(baseline, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(json.dumps({'restart_verified': True, 'received_item_instances_verified': len(verified),
                      'gold': profile.gold, 'cash': profile.cash,
                      'premium_pearl_keys': profile.auxiliary_resources['gacha_pearl_premium']}))


if __name__ == '__main__': main()
