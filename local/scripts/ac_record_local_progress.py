"""Record measured Android-local milestones without promoting unverified UI claims."""
from datetime import datetime,timezone
import json
from pathlib import Path
import ac_capture_lab_runtime as capture


def main():
    out=capture.OUT
    evidence=capture.DEST/'local-environment/run-20261030T195151592580Z'
    now=datetime.now(timezone.utc).isoformat()
    measured={'updated_utc':now,'client_version':'10.3.1','phone_reimported':False,
        'online_reference_main_menu_verified':True,'online_resource_values_modified':False,
        'actual_original_android_local_backend_connected':True,'local_dh_bootstrap_verified':True,
        'original_android_local_login_and_initialization_verified':True,
        'original_android_local_main_menu_verified':True,'original_android_local_backpack_opened':True,
        'original_font_pipeline_verified':True,'bitmap_font_size':2048,'bitmap_character_count':2651,
        'separate_local_save_identity_verified':True,'local_hub_uid':1031,
        'local_game_save_readback_contains_bait_9999':True,
        'local_android_bait_9999_visually_verified':True,'local_bait_equipped_in_ui':True,'local_fishing_verified':True,
        'original_android_local_world_map_verified':True,
        'original_android_local_waikiki_preparation_verified':True,
        'original_android_local_casting_meter_and_animation_verified':True,
        'original_android_local_fixed_fish_battle_verified':True,
        'original_android_local_failure_return_verified':True,
        'local_successful_landing_and_reward_verified':True,
        'local_catch_reward_survives_android_and_backend_restart':True,
        'local_catch_reward_gold_delta':40,'local_catch_reward_experience_delta':8,
        'local_settled_catches_verified':1,
        'local_fishing_mode':'One fixed original fish; original casting, fighting, landing, Sell, return and persistence verified. Unlimited bait diagnostic mode.',
        'local_catch_evidence_folder':str(capture.DEST/'local-environment/run-20261030T232929406385Z'),
        'local_catch_ui_evidence':'verified-catch-sold.private.png',
        'local_catch_native_save_restart_evidence':str(capture.DEST/'local-environment/run-20261030T234243137484Z/reward-restart-save-proof.json'),
        'local_catch_ui_gold_after_sale':100000039,'local_catch_experience_after_sale':1217,
        'local_launch_entry':str(Path(__file__).resolve().parents[1]/'启动本地版.cmd'),
        'local_icon_relaunch_supervision_implemented':True,
        'local_icon_relaunch_bootstrap_reconnected':True,
        'local_fish_selection_scope':'One fixed Fi_0002_01 test fish; random regional selection pending',
        'fishing_evidence_folder':str(capture.DEST/'local-environment/run-20261030T205206426339Z'),
        'fishing_evidence':{'world_map':'screen-015.private.png','preparation':'screen-025.private.png',
            'casting':'screen-026.private.png','battle':'screen-029.private.png','failure':'screen-038.private.png'},
        'local_bait_quantity_and_equipped_state_survive_android_restart':True,
        'local_gold_and_cash_visually_verified':True,'local_gold':99999999,'local_cash':999999,
        'restart_evidence_folder':str(capture.DEST/'local-environment/run-20261030T200308879369Z'),
        'restart_evidence_screenshot':'screen-005.private.png',
        'local_resource_consumption_and_restart_verified_in_ui':False,
        'evidence_folder':str(evidence),
        'bait_evidence_folder':str(capture.DEST/'local-environment/run-20261030T195546925764Z'),
        'bait_evidence':'consumable-ui-proof.json',
        'evidence':{'main_menu':'screen-003.private.png','backpack':'screen-005.private.png',
                    'bait_category':'screen-006.private.png','api_chain':'events.jsonl'},
        'current_acceptance':'Verify icon-relaunch UI stability, then regional fish selection, aquarium and original inventory resource controls. Combat status fixture remains provisional.'}
    # Later measured milestones override the early fixed-fish checkpoint.
    # Keep observations separate from this historical bootstrap baseline so
    # rerunning the recorder cannot erase newer UI validation.
    milestones=Path(__file__).resolve().parents[1]/'artifacts/local-game/verified-ui-milestones.json'
    if milestones.exists():
        measured.update(json.loads(milestones.read_text(encoding='utf8')))
        measured['updated_utc']=now
    path=out/'local-backend-validation/latest.json'
    prior=json.loads(path.read_text(encoding='utf8'))
    prior.update(measured)
    prior.update({'dh_bootstrap_implemented':True,'packet_v5_source_native_cases_passed':38,
                  'native_dh_cases_passed':3,
                  'focused_python_tests_passed':max(prior.get('focused_python_tests_passed',0),measured.get('focused_python_tests_passed',19)),
                  'remaining_steps':['Complete regional landing, aquarium/collection and quest persistence against original native handlers.',
                    'Complete combat balance beyond the verified accessory table conversion.',
                    'Repair remaining tutorial overlays and broaden startup stability checks.']})
    path.write_text(json.dumps(prior,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    progress=out/'analysis-progress-20261029.json'
    p=json.loads(progress.read_text(encoding='utf8'));p['updated_utc']=now
    p['recent_original_client_localization']=measured
    p['completed'].update({k:v for k,v in measured.items() if type(v) is bool and v})
    progress.write_text(json.dumps(p,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    plan=out/'account-localization-20261030/plan-and-validation.json'
    p=json.loads(plan.read_text(encoding='utf8'));p['updated_utc']=now;p['local_android_progress']=measured
    plan.write_text(json.dumps(p,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    (evidence/'android-local-milestone.json').write_text(json.dumps(measured,indent=2)+'\n',encoding='utf8')
    print(json.dumps({'original_local_main_menu':True,'backpack_opened':True,'font_fixed':True,'consumable_9999_ui_verified':True}))


if __name__=='__main__':main()
