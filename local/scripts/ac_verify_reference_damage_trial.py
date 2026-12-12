"""Verify a measured multiplier and one original-server battle separately."""
import argparse
import json
import math
from pathlib import Path

from ac_verify_local_damage_trial import decoded
from ac_gateway_relay import ORIGIN


def restart_evidence(folder,trial):
    result={'official_modified_reward_persistence_after_restart_verified':False,
            'post_trial_original_damage_code_in_new_process_verified':False,'original_equipment_restored':False}
    record=folder/'post-restart-proof.json'
    if not record.exists():return result
    post=json.loads(record.read_text(encoding='utf8'))
    root=Path(trial['reference_folder']).resolve().parent
    fresh=Path(post['fresh_reference_folder']).resolve()
    if not fresh.is_relative_to(root) or fresh==Path(trial['reference_folder']).resolve():return result
    fresh_trial=json.loads((fresh/'trial.json').read_text(encoding='utf8'))
    if (fresh_trial.get('created_by_this_task') is not True or fresh_trial.get('instance_index')!=1
            or fresh_trial.get('upstream')!=ORIGIN or fresh_trial.get('game_pid')==trial['game_pid']
            or fresh_trial.get('game_pid')!=post.get('fresh_game_pid')):return result
    status=json.loads((fresh/'original-native-code-after-trial.json').read_text(encoding='utf8'))
    result['post_trial_original_damage_code_in_new_process_verified']=all(status.get(k) is True
        for k in ('owned_reference','original_account_entry_matched','original_damage_bytes_matched'))
    rows=[json.loads(z) for z in (fresh/'events.jsonl').read_text(encoding='utf8').splitlines() if z.strip()]
    def ok(api):return any(e.get('api')==api and e.get('protocol_code')==100
        and e.get('result_code')==100 and e.get('http_status')==200 for e in rows)
    reply=json.loads((Path(trial['reference_folder'])/'game-reference.private/FishingReqFishReward2.json').read_text(encoding='utf8'))
    login=json.loads((fresh/'game-reference.private/FishingReqLogin.json').read_text(encoding='utf8'))
    try:match=all(int(reply['res'][k])==int(login['res'][k]) for k in ('gold','cash','exp','level'))
    except (KeyError,TypeError,ValueError):match=False
    result['official_modified_reward_persistence_after_restart_verified']=(match and ok('FishingReqLogin')
        and result['post_trial_original_damage_code_in_new_process_verified'])
    result['original_equipment_restored']=(post.get('original_equipment_restored') is True
        and ok('equip_change') and (fresh/'original-equipment-restored.private.png').exists())
    return result


def verify(folder):
    trial=json.loads((folder/'trial.json').read_text(encoding='utf8'))
    evidence=json.loads((folder/'damage-measured.private.json').read_text(encoding='utf8'))
    sample=evidence['sample']
    if (sample.get('owned_reference') is not True or sample.get('read_only') is not True
            or sample.get('original_account_entry_matched') is not True
            or evidence.get('game_pid')!=trial['game_pid']):raise ValueError('Expected original reference damage observation')
    report=sample.get('damage_report',{});ordinary=report.get('ordinary_comparison',{})
    if report.get('active') is not True or ordinary.get('records',0)<10:
        raise ValueError('Insufficient ordinary damage evidence')
    actual,base,other=(decoded(ordinary[k]) for k in ('actual_damage_bits','default_damage_bits','other_components_bits'))
    if base<=0 or actual<=0:raise ValueError('Expected positive ordinary damage')
    ratio=(actual-other)/base
    lease=[json.loads(z) for z in (folder/'damage-lease.private.jsonl').read_text(encoding='utf8').splitlines()
           if z.startswith('{') and z.endswith('}')]
    cleanup=json.loads((folder/'cleanup.json').read_text(encoding='utf8'))
    with (Path(trial['reference_folder'])/'events.jsonl').open('rb') as stream:
        stream.seek(trial['event_log_offset']);events=[json.loads(z) for z in stream if z.strip()]
    apis=('FishingReqFish2','FishingReqFishLandingSuccess','FishingReqFishReward2')
    calls={api:[e for e in events if e.get('api')==api] for api in apis}
    preflight=trial.get('source_preflight',{})
    native_ok=(trial.get('created_by_this_task') is True and trial.get('combat_requests_before_patch')==0
        and all(preflight.get(k) is True for k in ('owned_reference','original_account_entry_matched','original_damage_bytes_matched'))
        and any(all(e.get(k) is True for k in ('owned_reference','original_account_entry_matched','original_damage_bytes_matched')) for e in lease)
        and any(e.get('double_default_damage_bytes_verified') is True for e in lease)
        and any(e.get('original_damage_bytes_restored') is True for e in lease)
        and any(e.get('original_diagnostic_flag_restored') is True for e in lease)
        and any(e.get('original_diagnostic_init_bytes_restored') is True for e in lease)
        and cleanup.get('translated_execution_ended') is True and cleanup.get('owned_trial_process_stopped') is True
        and trial.get('local_resource_fields_sent') is False)
    all_success=all(len(calls[api])==1 and calls[api][0].get('protocol_code')==100
        and calls[api][0].get('result_code')==100 and calls[api][0].get('http_status')==200
        and calls[api][0].get('game_payload_forwarded_unchanged') is True for api in apis)
    result={'game_pid':trial['game_pid'],'ordinary_records':ordinary['records'],
        'excluded_critical_jerk_power_records':ordinary['excluded_critical_jerk_power_records'],
        'measured_default_multiplier':ratio,'default_damage_2x_execution_verified':math.isclose(ratio,2,rel_tol=1e-6,abs_tol=1e-6),
        'native_patch_and_cleanup_verified':native_ok,'official_single_battle_apis_successful':all_success,
        'original_local_diagnostic_details_temporarily_enabled':any(e.get('original_local_damage_details_enabled') is True for e in lease),
        'official_detection_absence_verified':False,'official_ban_immunity_verified':False,
        'free_official_inventory_verified':False,'official_modified_reward_persistence_after_restart_verified':False,
        'local_resources_sent_upstream':trial.get('local_resource_fields_sent'),
        'battle_events':[e for e in events if e.get('api') in apis]}
    result['official_single_modified_battle_accepted']=(native_ok and all_success and result['default_damage_2x_execution_verified'])
    result.update(restart_evidence(folder,trial))
    return result


def main():
    parser=argparse.ArgumentParser();parser.add_argument('folder',type=Path);args=parser.parse_args()
    result=verify(args.folder)
    (args.folder/'measured-result.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps({k:result[k] for k in ('measured_default_multiplier','default_damage_2x_execution_verified',
        'official_single_battle_apis_successful','official_single_modified_battle_accepted')}))
    if not result['official_single_modified_battle_accepted']:raise SystemExit(1)


if __name__=='__main__':main()
