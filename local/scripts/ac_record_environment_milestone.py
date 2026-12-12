"""Integrate captured-code evidence and honest startup limits into progress."""
from datetime import datetime,timezone
import json
from ac_inspect_proxy_dex import OUT


def integrate(progress):
    root=OUT/'lab-runtime-capture-20261029'
    proof=root/'fast-capture-delay25/appguard-sdk.analysis.validation.json'
    if not proof.exists():return progress
    validation=json.loads(proof.read_text(encoding='utf-8'))
    assert validation['original_sha1_matches'] and validation['original_adler32_matches'] and validation['class_count']==183
    completed=progress['completed']
    completed['hidden_runtime_protection_dex']={k:validation[k] for k in
        ('captured_bytes','class_count','raw_sha256','analysis_sha256','original_sha1_matches','original_adler32_matches','reconstructed_fields')}
    completed['hidden_runtime_protection_dex']['report']=str(proof.relative_to(OUT))
    completed.setdefault('hidden_runtime_code_search',{})['complete_protection_dex_recovered']=True
    completed['environment_event_mapping']={'display_code':'00000032','numeric_base':10,'event_value':32,
        'symbol':'SecurityEventType.Detect.DETECT_EMULATOR','formatted_with':'[Code:%08d]',
        'hidden_event_value':50,'hidden_symbol':'SecurityEventType.Detect.DETECT_HIDDEN',
        'enforcement_method':'AppGuardEngine.conditionCallback(II[B)V','code_offset':'0x326c4'}
    completed['retired_environment_literal_trial']={'status':'superseded_due_to_event_50_regression',
        'initial_environment_dialog_avoided':True,'terms_screen_reached':True,'running_observed_seconds':90,
        'later_exit_observed':True,'later_fortify_log_observed':True,
        'correction':'Replacing the event-50 comparator suppressed its original hidden route. Later code 00000050 was directly observed; the newer patch retains it.',
        'reports':['lab-runtime-capture-20261029/guard-policy-delay8-observe90/result.json',
                   'lab-runtime-capture-20261029/guard-policy-delay8-observe120/result.json']}
    compact=root/'fast-capture-delay25/compact-callback-block.json'
    if compact.exists():
        r=json.loads(compact.read_text())
        completed['precise_environment_callback_trial']={k:r[k] for k in
            ('method','code_units_unchanged','patch_bytes','emulator_event_added','hidden_event_retained','original_sha256','patched_sha256','limitation')}
        completed['precise_environment_callback_trial']['report']=str(compact.relative_to(OUT))
        completed['precise_environment_callback_trial']['instruction_positions_after_block_unchanged']=r['all_instruction_positions_after_block_unchanged']
        completed['precise_environment_callback_trial']['offline_event_cases_verified']=r['interpreted_event_cases_verified']
        completed['retired_relocated_callback_trial']={'status':'superseded_after_code_32_remained_visible',
            'report':str((root/'fast-capture-delay25/precise-callback-relocation.json').relative_to(OUT))}
        trials=[]
        for path in sorted(root.glob('guest-startup-watch/*/result.json')):
            trial=json.loads(path.read_text(encoding='utf-8'))
            observations=trial.get('observations',[])
            trials.append({'report':str(path.relative_to(OUT)),'mode':trial.get('mode'),
                'last_observed_alive_seconds_after_launcher':max((x.get('seconds_after_launcher_return',0) for x in observations if x.get('pids')),default=0),
                'owned_process_exit_observed':any(x.get('owned_process_exited') for x in observations),
                'pids_at_watch_end':trial.get('pids_at_watch_end'),'error':trial.get('error'),
                'excluded_from_game_failure_statistics':trial.get('excluded_from_game_failure_statistics',False)})
        completed['precise_environment_callback_trial']['runtime_trials']=trials
    workers=root/'fast-capture-delay25/exit-worker-return-plan.json'
    if workers.exists():
        worker=json.loads(workers.read_text())
        completed['sdk_java_exit_worker_trial']={'workers':5,'instruction_sites':10,'written_bytes':40,
            'every_instruction_width_preserved':worker['every_instruction_width_preserved'],
            'earlier_20_byte_trial_discarded':True,'sustained_gameplay_verified':False,
            'report':str(workers.relative_to(OUT))}
    for key,relative in [('runtime_sdk_jni','emulated-stub-jni-runtime-classes/result.json'),
                         ('runtime_sdk_preassistant','emulated-preassistant-runtime-classes/result.json')]:
        path=OUT/relative
        if path.exists():
            native=json.loads(path.read_text(encoding='utf-8'))
            completed[key]={'registered_native_methods':len(native['jni_methods']),
                'stop_reason':native['stop_reason'],'return_register_x0':native['return_register_x0'],
                'scope':'Native execution with source-proven class availability; Java SDK bodies and watchdogs not executed in this model.',
                'report':relative}
    completed['native_policy_setter']={'rva':'0x1565fc','jni_signature':'IIIIiIIIiI(JJ)V',
        'first_policy_word_rva':'0x1a9700','runtime_reset_observed':True,
        'watched_all_ones_did_not_establish_stable_play':True}
    completed['emulator_compatibility_comparison']={'owned_instances':['AceFishing-Lab','AceFishing-Compat'],
        'original_apk_unchanged':True,'same_destroyed_mutex_fatal_log_seen_in_both':True,
        'causal_exit_path_not_yet_established':True,'phone_needed':False}
    native_exits=[]
    for decoded in sorted(root.glob('guest-startup-watch/*/perf-exit-decoded.json')):
        item=json.loads(decoded.read_text(encoding='utf-8'))
        observed=[{'event':proc.get('event','exit_group'),**row} for proc in item['processes']
                  for row in proc['records'] if 'timestamp_ns' in row]
        exits=[x for x in observed if x['event']=='exit_group']
        aborts=[x for x in observed if x['event']=='sigabrt_tgkill']
        record={'report':str(decoded.relative_to(OUT)),'exit_group_samples':len(exits),'sigabrt_samples':len(aborts),
            'exit_codes':[x.get('exit_code_register') for x in exits],'debugger_attached':False}
        if aborts and exits:
            record['abort_to_exit_milliseconds']=round((exits[0]['timestamp_ns']-aborts[0]['timestamp_ns'])/1e6,4)
            record['different_abort_and_exit_threads']=exits[0]['tid']!=aborts[0]['tid']
        native_exits.append(record)
    if native_exits:
        completed['observed_native_exit']={'trials':native_exits,
            'libc_symbols_verified':['pthread_mutex_lock','abort','exit','_exit'],
            'observed_exit_via_native_bridge':True,'initial_mutex_owner_or_caller_not_yet_identified':True,
            'perf_observer_self_test_passed':True,'observer_changes_kernel_settings':False,
            'scope':'The observer reads exit/abort tracepoints; existing startup memory experiments are recorded separately.'}
    completed['authorized_terms_ui_actions']={'authorized':True,'terms_agree_button_clicked':True,
        'next_hive_ui_activity_seen':True,'all_terms_completion_verified':False,'guest_login_verified':False,
        'personal_account_credentials_used':False}
    completed['compatibility_test_tooling']={'memu_background_service_pipe_inheritance_fixed':True,
        'instance_list_output_transport':'temporary file; avoids PIPE EOF dependence',
        'instance_list_timeout_seconds':30,'latest_memu_memory_megabytes':2048,
        'unrelated_user_applications_closed':False}
    calibration=root/'hidden-sdk-execution-control.json'
    if calibration.exists():
        result=json.loads(calibration.read_text(encoding='utf-8'))
        completed['hidden_sdk_callback_execution_calibration']={
            'actual_modified_callback_execution_verified':result['actual_modified_callback_execution_verified'],
            'observed_exit_status':result['observed_exit_status'],'abi':result['abi'],
            'scope':result['limitation'],'report':str(calibration.relative_to(OUT))}
    abi_reports=[]
    for abi_report in sorted(root.glob('abi-comparison/*.json')):
        a=json.loads(abi_report.read_text(encoding='utf-8'))
        abi_reports.append({'report':str(abi_report.relative_to(OUT)),'before':a['before'],'after':a['after'],
                            'apk_bytes_modified':a['apk_bytes_modified']})
    completed['original_apk_abi_comparison']={'trials':abi_reports,'arm32_alone_did_not_establish_stable_startup':True,
        'original_arm64_static_analysis_remains_valid':True}
    renderer_trials=[]
    for renderer in sorted(root.glob('renderer-comparison/*/result.json')):
        rr=json.loads(renderer.read_text(encoding='utf-8'))
        renderer_trials.append({'report':str(renderer.relative_to(OUT)),'before':rr.get('before'),'after':rr.get('after'),
            'boot_completed':rr.get('boot_completed') or rr.get('boot_later_verified_with_isolated_adb',False),
            'original_observation_error':rr.get('error')})
    completed['host_renderer_failure_and_comparison']={'fault_code':'0xc0000005','fault_module':'igxelpgicd64.dll',
        'fault_address':'0x7ff92cc3a55a','module_address_range':['0x7ff92cb70000','0x7ff92e0c8fff'],
        'directx_selected_for_owned_compatibility_instance':True,'trials':renderer_trials,
        'directx_alone_did_not_establish_stable_gameplay':True}
    getter=root/'fast-capture-delay25/java-disable-policy-getter-plan.json'
    if getter.exists():
        completed['java_detection_disable_policy_trial']={'getter':'ParserReference.getDisableOpts()J',
            'code_offset':'0x349ac','written_bytes':4,'normal_callback_body_unchanged':True,
            'instruction_widths_unchanged':True,'stable_startup_verified':False,
            'plan':str(getter.relative_to(OUT)),
            'runtime_report':'lab-runtime-capture-20261029/guest-startup-watch/20261029T110236Z/result.json'}
    completed['compatibility_test_tooling']['isolated_adb_server_port']=5039
    completed['compatibility_test_tooling']['instance_identity_validation']='Host VM UUID plus private guest marker, originally linked to the verified owned instance and unchanged original APK.'
    restored=root/'interpreter-control.json'
    if restored.exists():
        r=json.loads(restored.read_text())
        completed['earlier_art_cache_trials']={'execution_effect':'inconclusive','all_original_art_files_restored':r.get('restored') is True,
                                              'restore_report':str(restored.relative_to(OUT))}
    completed['existing_patch_asset_cache_reused']={'source':'D:/GameRip/acefishing/src/phone/files_all/files',
        'copied_only_to_dedicated_lab':True,'phone_reimported':False,'account_saves_copied':False,
        'client_still_requested_asset_download':True,'complete_cache_reuse_not_verified':True,
        'folders':{'patch_asset_2021357_1':{'files':2121,'bytes':478631932},'patch_data':{'files':244,'bytes':25058749},
                   'patch_font':{'files':10,'bytes':8248441}}}
    progress['environment_fix_stable_verified']=False
    progress['playable_modified_game_verified']=False
    progress['resource_or_purchase_modification_verified']=False
    progress['terms_confirmation_and_guest_login_authorized']=True
    progress['updated_utc']=datetime.now(timezone.utc).isoformat()
    limitations=progress.setdefault('limitations',[])
    limitations=[x for x in limitations if not x.startswith('Offline bootstrap modeling still stops at classes absent')]
    limitations=[x for x in limitations if not x.startswith('The hidden 183-class protection DEX is now recovered')]
    note='The hidden 183-class protection DEX is recovered with both original integrity checks matching. Compact event-32 routing preserves event 50 and has reached login, but repeated LDPlayer and MEmu trials still exit. Native policy data and width-preserving Java worker patches have not established sustained operation. Actual guest login and playable resource modification remain unverified.'
    if note not in limitations:limitations.append(note)
    progress['limitations']=limitations
    progress['next_steps']=['Identify the initial destroyed-mutex caller before the observed abort and subsequent exit(1); follow source-backed execution evidence.',
                            'Finish the authorized terms confirmation and guest startup once sustained operation is established.',
                            'Connect the verified native inventory path to a concrete local acquisition flow; equipment, bait and resources remain the final objective.']
    assessment=OUT/'exit-route-audit-20261029/assessment.json'
    if assessment.exists():
        audit=json.loads(assessment.read_text(encoding='utf-8'))
        completed['strategy_audit']={'report':str(assessment.relative_to(OUT)),
            'original_error_state_layout_identified':True,'alternative_game_quit_route_identified':True,
            'later_exit_root_cause_still_unproven':True,'readback_is_not_general_execution_proof':True}
        progress['next_steps']=audit['next_steps']
    comparison=OUT/'exit-route-audit-20261029/runtime-comparison.json'
    if comparison.exists():
        runtime=json.loads(comparison.read_text(encoding='utf-8'))
        completed['original_client_error_state_comparison']={'report':str(comparison.relative_to(OUT)),
            'read_only_sampling_verified':True,'same_baseline_original_and_compact_trials':True,
            'managed_emulator_error_queued_in_original_only':True,'later_native_mutex_abort_unresolved':True,
            'startup_packets_captured':runtime['startup_network_capture']['packets'],
            'traffic_decrypted':False,'guest_login_verified':False}
    evidence=progress.setdefault('evidence',[])
    for p in [proof,compact,workers,restored]:
        if p.exists() and str(p.relative_to(OUT)) not in evidence:evidence.append(str(p.relative_to(OUT)))
    return progress


def main():
    path=OUT/'analysis-progress-20261029.json'
    progress=integrate(json.loads(path.read_text(encoding='utf-8')))
    path.write_text(json.dumps(progress,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'hidden_protection_classes':183,'original_integrity_checks_match':True,
                      'stable_environment_fix_verified':progress['environment_fix_stable_verified']}))


if __name__=='__main__':main()
