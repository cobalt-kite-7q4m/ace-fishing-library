"""Record source-checked original/compact trials and bounded startup capture."""
from datetime import datetime, timezone
import json
from pathlib import Path
from ac_inspect_proxy_dex import OUT


def main():
    root = OUT / 'lab-runtime-capture-20261029/client-error-state'
    names = ['20261029T131558Z', '20261029T131753Z', '20261029T132542Z', '20261029T133301Z']
    trials = []
    for name in names:
        folder = root / name
        r = json.loads((folder / 'result.json').read_text(encoding='utf-8'))
        assert r['observer_matched_original_arm64_layout'] and not r.get('error')
        states = r['state_transitions']
        errors = sorted({x['state']['last_error_text'] for x in states if x['state'].get('last_error_text')})
        show = any(x['state'].get('appguard_show_error') for x in states)
        trial = {'report': str((folder / 'result.json').relative_to(OUT)), 'mode': r['mode'],
                 'observed_seconds_since_launch_request': r['observations'][-1]['seconds_after_launch_request'],
                 'state_sample_count': r['state_sample_count'], 'recorded_error_texts': errors,
                 'guard_error_queued': show, 'natural_exit_observed': r.get('natural_process_exit_observed', False),
                 'alive_before_deliberate_cleanup': r['game_alive_before_cleanup'],
                 'observer_writes_game_memory': False, 'ui_input_used': False}
        perf = folder / 'perf-exit-decoded.json'
        if perf.exists():
            data = json.loads(perf.read_text(encoding='utf-8'))
            events = [dict(x, event=p['event']) for p in data['processes'] for x in p['records'] if 'timestamp_ns' in x]
            trial['native_events'] = [{k: x[k] for k in ('event', 'tid', 'timestamp_ns', 'signal_register', 'exit_code_register') if k in x}
                                      for x in events]
        logs = (folder / 'logcat.private.txt').read_text(errors='replace')
        pid = r['initial_pid']
        trial['self_signal_9_logged'] = f'Sending signal. PID: {pid} SIG: 9' in logs
        trial['destroyed_mutex_abort_logged'] = 'pthread_mutex_lock called on a destroyed mutex' in logs
        trials.append(trial)
    code = (OUT / 'emulated-game-library/libil2cpp.virtual-memory.bin').read_bytes()
    # Source-verified jump table: switch input is code-1, target base 0x4b6dec4.
    branches = {0x4b6dec4: 0, 0x4b6decc: 1, 0x4b6ded4: 4, 0x4b6dedc: 2,
                0x4b6dee4: 5, 0x4b6deec: 6, 0x4b6def4: 3}
    sources = [n for n in range(1, 40) if branches[0x4b6dec4 + 4 * code[0x4e37c50 + n - 1]] == 3]
    assert sources == [32]
    network_folder = root / names[-1]
    network = json.loads((network_folder / 'network-summary.json').read_text(encoding='utf-8'))
    assert network['counts']['packets'] == 1246
    capture_log = (network_folder / 'startup-capture.private.pcap.log').read_text()
    report = {
        'updated_utc': datetime.now(timezone.utc).isoformat(), 'original_version': '10.3.1',
        'original_apk_unchanged': True, 'baseline': 'Owned MEmu ARM64, DirectX, 2048 MB, isolated ADB 5039.',
        'read_only_error_sampling_verified': True, 'trials': trials,
        'static_error_mapping': {'method': 'PluginManager.AppGuard_onDetected', 'rva': '0x4b6de14',
            'table_rva': '0x4e37c50', 'error_key': '#ErrorMsg_AppGuard_3', 'matching_event_codes_in_switch': sources,
            'default_for_codes_outside_switch': 6, 'event32_means': 'DETECT_EMULATOR'},
        'findings': {
            'unmodified_baseline_queued_emulator_error_then_logged_self_sigkill': True,
            'compact_trials_did_not_queue_that_error_during_observed_windows': True,
            'longer_compact_trial_still_aborted_on_destroyed_mutex_and_exited': True,
            'initial_mutex_owner_and_first_destroyer_identified': False,
            'absence_of_managed_guard_error_does_not_exclude_native_protection': True,
            'guest_login_verified': False, 'stable_playable_client_verified': False,
            'resource_grants_or_persistence_verified': False},
        'startup_network_capture': {
            'report': str((network_folder / 'network-summary.json').relative_to(OUT)),
            'packets': network['counts']['packets'], 'bytes': network['bytes'],
            'kernel_dropped_packets': 0 if '0 packets dropped by kernel' in capture_log else None,
            'visible_tls_hostnames': sorted(network['visible_tls_server_names']),
            'dedicated_guest_only': True, 'game_uid_only': False,
            'traffic_decrypted': False, 'resource_or_save_operations_captured': False,
            'host_proxy_and_certificates_modified': False},
        'network_code_evidence': 'current-version-metadata-index/annotated-network-envelope-coroutines.json',
        'webview_observation': {'provider': 'com.android.chrome', 'version': '104.0.5112.69', 'android_sdk': 28,
            'hive_webview_pacprocessor_warning_seen': True, 'causal_connection_to_failure_proven': False,
            'webview_or_global_proxy_modified': False},
        'infrastructure_only_failed_trials': ['20261029T132119Z: launcher preflight exceeded the former short process wait; corrected.',
            '20261029T133206Z: capture launch did not return a numeric process identity; quoting corrected before successful capture.'],
        'phone_or_new_import_needed_now': False, 'google_play_games_used': False,
        'next_steps': [
            'Identify the initial destroyed-mutex caller and lifecycle before the native abort; do not treat a later exit as its initiating cause.',
            'Correlate Hive login progress and the captured service connections with the original client code. Do not assume traffic endpoints reveal decrypted protocol contents.',
            'Validate a source-backed repair by guest login, entry to a fishing area, one complete fishing interaction and a successful restart.',
            'Capture normal resource acquisition/use/save replies once those actions are reachable; connect the verified inventory paths to a local acquisition/use/save/reload cycle.'
        ]}
    path = OUT / 'exit-route-audit-20261029/runtime-comparison.json'
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps({'report': str(path), 'read_only_sampling_verified': True, 'packets': network['counts']['packets'],
                      'stable_playable_client_verified': False}))


if __name__ == '__main__':
    main()
