"""Compare measured Android default damage, excluding critical/skill records.

Only reads local experiment artifacts; never connects to the game or upstream.
"""
import argparse
import json
import math
from pathlib import Path
import struct


def decoded(bits):
    if type(bits) is not int or not 0 <= bits < 2**64:
        raise ValueError('Invalid recorded double')
    value = struct.unpack('<d', struct.pack('<Q', bits))[0]
    if not math.isfinite(value):
        raise ValueError('Non-finite recorded damage')
    return value


def measurement(path, expected):
    record = json.loads(path.read_text(encoding='utf8'))
    sample = record['sample']
    report = sample['damage_report']
    if sample.get('local_only') is not True or sample.get('read_only') is not True or report.get('active') is not True:
        raise ValueError('Expected isolated read-only Android damage measurement')
    values = report['ordinary_comparison']
    actual, base, other = (decoded(values[key]) for key in ('actual_damage_bits', 'default_damage_bits', 'other_components_bits'))
    if values['records'] < 10 or base <= 0 or actual <= 0:
        raise ValueError('Insufficient nonzero ordinary combat evidence')
    ratio = (actual - other) / base
    return {'game_pid': record['game_pid'], 'ordinary_records': values['records'],
            'excluded_critical_jerk_power_records': values['excluded_critical_jerk_power_records'],
            'actual_ordinary_damage': actual, 'original_default_damage': base,
            'unchanged_other_components': other, 'measured_default_multiplier': ratio,
            'expected_default_multiplier': expected,
            'matches': math.isclose(ratio, expected, rel_tol=1e-6, abs_tol=1e-6)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    folder = args.folder.resolve()
    baseline = measurement(folder / 'baseline-measured.private.json', 1)
    modified = measurement(folder / 'modified-measured.private.json', 2)
    before = json.loads((folder / 'before-modified.private.json').read_text(encoding='utf8'))
    lease = [json.loads(line) for line in (folder / 'damage-lease.private.jsonl').read_text().splitlines() if line.startswith('{')]
    result = {
        'scope': 'Isolated original Android client; no official modified battle claim',
        'baseline': baseline, 'modified': modified,
        'fresh_process_before_first_combat': baseline['game_pid'] != modified['game_pid'] == before['game_pid'] and before['combat_requests_before_patch'] == 0,
        'source_and_local_bootstrap_matched': any(row.get('source_and_local_bootstrap_matched') is True for row in lease),
        'four_byte_patch_readback_verified': any(row.get('double_damage_bytes_verified') is True for row in lease),
        'original_bytes_restored_by_lease': any(row.get('original_bytes_restored') is True for row in lease),
        'critical_skills_or_other_modes_scaled': False,
        'official_server_modified_battle_verified': False,
        'official_account_ban_immunity_verified': False,
    }
    result['android_default_damage_2x_verified'] = all((baseline['matches'], modified['matches'],
        result['fresh_process_before_first_combat'], result['source_and_local_bootstrap_matched'],
        result['four_byte_patch_readback_verified'], result['original_bytes_restored_by_lease']))
    cleanup_path = folder / 'trial-cleanup-after-restart.json'
    cleanup = json.loads(cleanup_path.read_text()) if cleanup_path.exists() else {}
    result['post_trial_fresh_process_original_code_verified'] = (
        cleanup.get('trial_game_pid') == modified['game_pid']
        and cleanup.get('fresh_game_pid') not in (None, modified['game_pid'])
        and cleanup.get('fresh_process_native_code_status', {}).get('source_and_local_bootstrap_matched') is True
        and cleanup.get('fresh_process_native_code_status', {}).get('currently_doubled') is False)
    result['temporary_local_diagnostic_reply_restored'] = cleanup.get('local_login_fixture_restored_exactly') is True
    (folder / 'measured-result.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf8')
    print(json.dumps({'baseline_multiplier': baseline['measured_default_multiplier'],
                      'modified_multiplier': modified['measured_default_multiplier'],
                      'android_default_damage_2x_verified': result['android_default_damage_2x_verified']}))
    if not result['android_default_damage_2x_verified']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
