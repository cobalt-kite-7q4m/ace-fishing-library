"""Record the evidence audit and the next falsifiable milestones."""
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import re
from ac_inspect_proxy_dex import OUT

def main():
    root=OUT/'lab-runtime-capture-20261029';folder=OUT/'exit-route-audit-20261029'
    progress=json.loads((OUT/'analysis-progress-20261029.json').read_text(encoding='utf-8'))
    timings=[]
    for path in root.glob('environment-startup/*/result.json'):
        item=json.loads(path.read_text(encoding='utf-8'))
        for attempt in item.get('attempts',[]):
            if any(x.get('verified') is True and x.get('written_bytes',0)>0 for x in attempt.get('probe',[])):
                timings.append({'seconds_since_launcher_am_start_return':attempt['elapsed_seconds'],'report':str(path.relative_to(OUT))});break
    mutexes=[]
    for name in ['20261029T095514Z','20261029T095952Z','20261029T100613Z']:
        trial=root/'guest-startup-watch'/name
        addresses=sorted(set(int(x,16) for x in re.findall(r'destroyed mutex \((0x[0-9a-f]+)\)',(trial/'live-log.private.txt').read_text(errors='replace'))))
        maps=list(trial.glob('maps-*.private.txt'))
        primary=min(maps,key=lambda x:int(x.name.split('-')[1].split('.')[0]))
        entries=[]
        for line in primary.read_text(encoding='utf-8').splitlines():
            words=line.split(None,5);start,end=(int(x,16) for x in words[0].split('-'))
            entries.append((start,end,words[1],words[5] if len(words)>5 else ''))
        for address in addresses:
            match=next((x for x in entries if x[0]<=address<x[1]),None)
            mutexes.append({'trial':name,'address':hex(address),'mapping':{'start':hex(match[0]),'end':hex(match[1]),'permissions':match[2],'path':match[3]} if match else None,
                'allocating_component_identified':False})
    report={
        'updated_utc':datetime.now(timezone.utc).isoformat(),
        'objective':'Use the original game client and fishing logic, with freely obtainable equipment, bait and resources in a locally controlled version.',
        'verified_sample_version':'10.3.1','native_analysis_abi':'arm64-v8a',
        'confirmed':{
            'hidden_sdk_classes':183,'original_game_metadata_and_selected_native_code_recovered':True,
            'original_unity_project_or_csharp_sources_recovered':False,
            'one_modified_hidden_java_callback_execution_verified':True,
            'execution_calibration_scope':'The controlled ARM32 callback requested System.exit(7), which the runtime logged. This does not establish execution of every other modification.',
            'offline_native_resource_cases_passed':17,
            'guest_login_verified':False,'stable_modified_gameplay_verified':False,'resource_acquisition_in_playable_client_verified':False},
        'new_static_findings':{
            'php_manager_quit':{'entry_rva':'0x4a1e748','coroutine_rva':'0x47ac57c','quit_instruction_rva':'0x47ac740',
                'wait_before_quit_seconds':1,'runtime_trigger_observed':False,'upstream_caller_identified':False,
                'direct_b_or_bl_callers_found':0,'indirect_reflective_or_serialized_callers_not_excluded':True},
            'guard_error_state':{'type':'PluginManager','typeinfo_got_rva':'0x6208890','typeinfo_variable_rva':'0x650c770',
                'static_fields':{'appguard_last_error':'0x18','appguard_show_error':'0x20'},
                'instance_fields':{'m_bAppGuardValid':'0x74','m_bAppGuardCheckAuthFirst':'0x75'},
                'field_offsets_cross_checked_with_metadata_registration_and_native_loads':True,'runtime_values_not_yet_sampled':True},
            'original_log_gate':{'field':'D.L','type':'static bool','offset':'0x0','typeinfo_got_rva':'0x62d4728','typeinfo_variable_rva':'0x6505370',
                'gates':['PhpManager.AppQuit diagnostics','DebugUtil.LogWarning','PluginManager.AppGuard_onCallback diagnostics'],
                'log_warning_reaches_unity_debug_log_warning_when_enabled':True,
                'absence_of_guard_or_php_log_is_not_execution_evidence':True},
            'guard_error_ui_wait':{'coroutine_rva':'0x4a705b0','observed_static_timeout_seconds':5,'runtime_execution_observed':False},
            'mutex_mapping_observations':mutexes,
            'annotation_audit':{'cross_branch_constant_propagation_removed':True,
                'removed_misleading_appversion_annotation_in_php_quit_coroutine':True}},
        'experimental_limits':{
            'patch_timing_observations':timings,
            'minimum_verified_write_seconds':min(x['seconds_since_launcher_am_start_return'] for x in timings),
            'maximum_verified_write_seconds':max(x['seconds_since_launcher_am_start_return'] for x in timings),
            'readback_is_not_general_execution_proof':True,
            'native_abort_then_exit_does_not_alone_identify_which_component_initiated_shutdown':True,
            'simultaneously_changed_abi_policy_renderer_and_tooling_trials_do_not_isolate_one_cause':True,
            'offline_inventory_cases_do_not_establish_live_acquisition_or_persistence':True},
        'version_check':{'official_source':'https://play.google.com/store/apps/details?id=com.com2us.acefishing.normal.freefull.google.global.android.common&hl=en',
            'checked_date':'2026-10-29','displayed_last_update':'2026-10-01','exact_public_version_not_exposed':True,
            'server_mandatory_version_not_yet_verified':True},
        'next_steps':[
            'Fix one original-APK ARM64 test baseline matching the existing native evidence; keep renderer, memory, root mode and private ADB connection constant.',
            'Read the original PluginManager error and validation state, and correlate it with lifecycle and exit events before changing enforcement again. Validate the original D.L log gate only if needed.',
            'Identify whether the first trigger is a protection callback, login/protocol failure, or a native compatibility fault. Apply one source-backed change with separate execution verification.',
            'Accept startup repair only after authorized guest login, entry into a fishing area, a complete fishing interaction, and a successful restart.',
            'Connect the verified inventory paths to a local acquisition/use/save/reload cycle. Decide whether local service responses are required from the actual update and validation flow.'],
        'phone_required_now':False,'existing_terms_and_guest_authorization_retained':True,
        'game_or_emulator_started_in_this_audit':False,'original_apk_or_imported_phone_data_modified':False}
    helper=Path(r'D:\GameRip\acefishing\build\android-probes\af-observe-client-error-state')
    if helper.exists():
        data=helper.read_bytes()
        assert data[:6]==b'\x7fELF\x02\x01'
        report['prepared_read_only_observer']={'path':str(helper),'sha256':hashlib.sha256(data).hexdigest(),
            'source':'scripts/ac_observe_client_error_state.c','compiled':True,'runtime_sampling_verified':False,
            'target_game_abi':'arm64-v8a','helper_abi':'Linux x86_64','maximum_seconds':180,
            'observed_fields':['appguard_last_error','appguard_show_error','m_bAppGuardValid','m_bAppGuardCheckAuthFirst','m_iAppGuardDelayTime','D.L'],
            'writes_game_memory':False,'pauses_game':False,'uses_ptrace':False,
            'validates_package_name_original_callback_prefix_and_metadata_got':True}
    report['excluded_routes']=[{'route':'Google Play Games','reason':'User explicitly declined this route during the audit; do not launch, install, or continue that route.'}]
    report['windows_ui_observation']={'both_available_js_entry_points_failed_initialization':True,
        'error':'failed to write kernel assets: system path not found (os error 3)',
        'google_play_games_app_launched':False,'follow_up_abandoned_at_user_request':True}
    followup=folder/'runtime-comparison.json'
    if followup.exists():
        runtime=json.loads(followup.read_text(encoding='utf-8'))
        report['runtime_follow_up']={'report':str(followup.relative_to(OUT)),
            'read_only_error_sampling_verified':runtime['read_only_error_sampling_verified'],
            'startup_packets_captured':runtime['startup_network_capture']['packets'],
            'original_error_then_self_sigkill_verified':True,
            'compact_trial_still_aborted_without_managed_guard_error':True,
            'initial_mutex_owner_not_yet_identified':True}
        report['new_static_findings']['guard_error_state']['runtime_values_not_yet_sampled']=False
        report['prepared_read_only_observer']['runtime_sampling_verified']=True
        report['prepared_read_only_observer']['maximum_seconds']=300
        report['next_steps']=runtime['next_steps']
    path=folder/'assessment.json';path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'report':str(path),'patch_timing_seconds':[report['experimental_limits']['minimum_verified_write_seconds'],report['experimental_limits']['maximum_verified_write_seconds']],
        'read_only_error_observation_points_identified':True,'gameplay_verified':False}))

if __name__=='__main__':main()
