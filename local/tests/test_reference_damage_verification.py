import json
from pathlib import Path
import struct
import sys

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from ac_verify_reference_damage_trial import verify


def fixture(tmp_path,ratio=2,code=100,ended=True):
    run=tmp_path/'reference';run.mkdir();folder=run/'default-damage-2x';folder.mkdir()
    def save(name,value): (folder/name).write_text(json.dumps(value),encoding='utf8')
    source={'owned_reference':True,'original_account_entry_matched':True,'original_damage_bytes_matched':True}
    save('trial.json',{'created_by_this_task':True,'game_pid':1234,'reference_folder':str(run),
        'event_log_offset':0,'combat_requests_before_patch':0,'source_preflight':source,'local_resource_fields_sent':False})
    def bits(value):return struct.unpack('<Q',struct.pack('<d',value))[0]
    save('damage-measured.private.json',{'game_pid':1234,'sample':{'owned_reference':True,'read_only':True,
        'original_account_entry_matched':True,'damage_report':{'active':True,'ordinary_comparison':{
            'records':30,'excluded_critical_jerk_power_records':2,'actual_damage_bits':bits(100*ratio+20),
            'default_damage_bits':bits(100),'other_components_bits':bits(20)}}}})
    (folder/'damage-lease.private.jsonl').write_text(json.dumps(source)+'\n'+json.dumps({'double_default_damage_bytes_verified':True})+'\n'+
        json.dumps({'original_damage_bytes_restored':True})+'\n'+json.dumps({'original_diagnostic_flag_restored':True})+'\n'+
        json.dumps({'original_diagnostic_init_bytes_restored':True})+'\n')
    save('cleanup.json',{'translated_execution_ended':ended,'owned_trial_process_stopped':ended})
    events=[{'api':api,'protocol_code':100,'result_code':code,'http_status':200,'game_payload_forwarded_unchanged':True}
            for api in ('FishingReqFish2','FishingReqFishLandingSuccess','FishingReqFishReward2')]
    (run/'events.jsonl').write_text(''.join(json.dumps(e)+'\n' for e in events))
    return folder


@pytest.mark.parametrize('ratio,code,ended,accepted',[(2,100,True,True),(1,100,True,False),
    (2,-1,True,False),(2,100,False,False)])
def test_acceptance_requires_measured_execution_official_success_and_cleanup(tmp_path,ratio,code,ended,accepted):
    result=verify(fixture(tmp_path,ratio,code,ended))
    assert result['official_single_modified_battle_accepted'] is accepted
    assert result['official_ban_immunity_verified'] is False
    assert result['free_official_inventory_verified'] is False


def test_duplicate_official_battles_do_not_prove_one_bounded_trial(tmp_path):
    folder=fixture(tmp_path)
    events=folder.parent/'events.jsonl';text=events.read_text();events.write_text(text+text.splitlines()[0]+'\n')
    assert verify(folder)['official_single_modified_battle_accepted'] is False
