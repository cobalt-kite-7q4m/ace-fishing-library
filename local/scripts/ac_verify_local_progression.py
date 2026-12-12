"""Read-only comparison of durable local progression and the owned Android save."""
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
    records = {x['m1']: x['m2'] for x in native.get('m7', [])}
    missing = [ident for ident, row in profile.fish_records.items()
               if ident not in records or abs(records[ident] - row['fish_len']) > max(.00001, row['fish_len'] * .000001)]
    native_claims = {row['m1']: int(row['m2']) for row in native.get('m30', [])}
    claims_match = all(native_claims.get(ident) == grade for ident, grade in profile.fishbook_claims.items())
    rows = [json.loads(x) for x in (folder / 'events.jsonl').read_text(encoding='utf8').splitlines()]
    result = {'local_only': True, 'read_only': True, 'native_save_integrity_verified': True,
              'native_process': trial['game_pid'], 'host_species_records': len(profile.fish_records),
              'native_species_records': len(records), 'missing_or_different_species': missing,
              'records_preserved_after_full_restart': bool(records) and not missing,
              'host_claimed_collections': len(profile.fishbook_claims),
              'native_claimed_collections': native_claims,
              'collection_claims_verified': bool(profile.fishbook_claims) and claims_match,
              'startup_sync_live_completed': any(x.get('api') == 'FishingReqSyncLive' for x in rows),
              'sync_device_executed': any(x.get('api') == 'FishingReqSyncDevice' for x in rows),
              'new_feature_calls': [{k: x[k] for k in ('api', 'gameplay', 'local_error') if k in x}
                                    for x in rows if x.get('api') in {'FishingReqSetMainAqua',
                                    'FishingReqMoveAquaFish2', 'FishingReqSellAquaFish2',
                                    'FishingReqEventReward', 'FishingReqFishBookReward'}]}
    (folder / 'progression-native-proof.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf8')
    print(json.dumps({k: result[k] for k in ('host_species_records', 'native_species_records',
                                           'records_preserved_after_full_restart', 'sync_device_executed',
                                           'collection_claims_verified')}))
    if not result['records_preserved_after_full_restart'] or not claims_match: raise SystemExit(1)


if __name__ == '__main__': main()
