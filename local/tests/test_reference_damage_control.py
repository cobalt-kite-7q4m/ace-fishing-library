import json
from pathlib import Path
import sys
import time

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import ac_reference_damage_control as control


def owned(tmp_path,monkeypatch):
    monkeypatch.setattr(control.capture,'DEST',tmp_path)
    folder=tmp_path/'hybrid-reference/run-fixture';folder.mkdir(parents=True)
    trial={'created_by_this_task':True,'instance_index':1,'upstream':control.ORIGIN,
           'local_resource_replies_enabled':False,'local_entry_patch_applied':False,'game_pid':1234}
    (folder/'trial.json').write_text(json.dumps(trial))
    (folder/'reference-control.private.json').write_text(json.dumps({'upstream':control.ORIGIN}))
    return folder,trial


def test_reference_trial_rejects_local_bootstrap_and_other_upstreams(tmp_path,monkeypatch):
    folder,trial=owned(tmp_path,monkeypatch)
    assert control.owned_run(folder)[0]['game_pid']==1234
    for changes in ({'local_entry_patch_applied':True},{'local_resource_replies_enabled':True},
                    {'instance_index':2},{'upstream':'https://other.invalid'}):
        (folder/'trial.json').write_text(json.dumps({**trial,**changes}))
        with pytest.raises(ValueError):control.owned_run(folder)
    with pytest.raises(ValueError):control.owned_run(tmp_path/'other')


@pytest.mark.parametrize('pids,expected_stop', [([1234,1235],True),([7777],False),([],False)])
def test_cleanup_stops_trial_and_leaves_replacement_process_untouched(tmp_path,monkeypatch,pids,expected_stop):
    folder,_=owned(tmp_path,monkeypatch)
    target=folder/'default-damage-2x-fixture';target.mkdir()
    (target/'trial.json').write_text(json.dumps({'reference_folder':str(folder),'game_pid':1234,
        'initial_package_pids':[1234,1235],'started_epoch':time.time()-200}))
    commands=[]
    monkeypatch.setattr(control.capture,'select_memu_compat',lambda profile:None)
    monkeypatch.setattr(control.capture,'shell',lambda command:commands.append(command))
    calls=iter([pids,[] if expected_stop else pids])
    monkeypatch.setattr(control.capture,'pids',lambda:next(calls))
    control.cleanup(target)
    assert any('am force-stop' in command for command in commands)==expected_stop
    result=json.loads((target/'cleanup.json').read_text())
    assert result['translated_execution_ended'] is True
    assert result['other_new_game_process_left_untouched']==(pids==[7777])
