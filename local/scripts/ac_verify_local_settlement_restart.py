"""Verify a real settled catch against a freshly logged-in original client."""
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
    area = (capture.DEST / 'local-environment').resolve()
    run = Path(json.loads((area / 'latest-run.json').read_text(encoding='utf8'))['folder']).resolve()
    trial = json.loads((run / 'trial.json').read_text(encoding='utf8'))
    if (not run.is_relative_to(area) or trial.get('instance_index') != 2
            or trial.get('created_by_this_task') is not True
            or trial.get('upstream') is not None or trial['game_pid'] not in capture.pids()):
        raise ValueError('Current owned local client not verified')
    proofs = sorted(area.glob('run-*/managed-input-*/settlement-proof.json'))
    if not proofs:
        raise ValueError('No measured real settlement proof exists')
    path = proofs[-1]
    settlement = json.loads(path.read_text(encoding='utf8'))
    original_pid = settlement['game_pid']
    if original_pid == trial['game_pid']:
        raise ValueError('A different native client process is required')
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f'http://127.0.0.1:{trial["relay_port"]}/health', timeout=3) as response:
        if json.load(response)['upstream'] is not None:
            raise ValueError('Unexpected upstream')
    events = [json.loads(line) for line in (run / 'events.jsonl').read_text(encoding='utf8').splitlines()]
    apis = {x.get('api') for x in events}
    fresh_login = {'first_data', 'FishingReqLogin', 'FishingReqMainTitleEnter'} <= apis
    raw = capture.command('exec-out', 'cat', '/storage/emulated/0/Android/data/'
                          + capture.PACKAGE + '/files/1031/save2.txt')
    native = decode_save(raw, source_key())
    profile_path = ROOT / 'artifacts/local-game/local-profile.json'
    profile_before = profile_path.read_bytes()
    profile = LocalProfile.load(profile_path)
    if native.get('user_uid') != profile.user_uid:
        raise ValueError('Unexpected native local save identity')
    checks = {}
    for name, key in [('gold', 'm4'), ('cash', 'm3'), ('experience', 'm2')]:
        expected = settlement['after'][name]
        checks[name] = {'expected_after_settlement': expected,
                        'host': getattr(profile, name), 'native': native.get(key),
                        'verified': expected == getattr(profile, name) == native.get(key)}
    fish = settlement['cast']
    record = next((x for x in native.get('m7', []) if x['m1'] == fish['fish_id']), {})
    record_matches = abs(record.get('m2', -1) - fish['length']) < .00001
    result = {
        'read_only': True, 'local_only': True, 'upstream': None,
        'real_catch_pid': original_pid, 'restarted_native_pid': trial['game_pid'],
        'fresh_login_and_main_title_observed': fresh_login,
        'native_save_integrity_verified': True, 'native_local_identity_verified': True,
        'cast_id': fish['cast_id'],
        'currencies': checks, 'species_record_preserved': record_matches,
        'live_profile_unchanged': profile_path.read_bytes() == profile_before,
        'settlement_proof_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'original_server_reward_formula_verified': False,
    }
    result['restart_persistence_verified'] = (fresh_login and record_matches
        and result['live_profile_unchanged'] and all(x['verified'] for x in checks.values()))
    (run / 'settlement-restart-proof.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf8')
    print(json.dumps({k: result[k] for k in ('restarted_native_pid', 'cast_id',
        'restart_persistence_verified', 'species_record_preserved', 'original_server_reward_formula_verified')}))
    if not result['restart_persistence_verified']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
