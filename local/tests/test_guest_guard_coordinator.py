import hashlib
import json
from pathlib import Path

import pytest


@pytest.mark.parametrize('case',['complete','no_cleanup','no_fixture','su_masks_error'])
def test_guest_self_test_needs_semantic_proof_not_only_su_exit_zero(monkeypatch,case):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_start_environment_trial as startup
    script=Path(startup.__file__).with_name('ac_guest_guard_coordinator.sh')
    digest=hashlib.sha256(script.read_bytes()).hexdigest()
    monkeypatch.setattr(startup,'shell',lambda expression:digest+'  coordinator.sh')
    row={'guest_coordinator_self_test':True,'paused_and_resumed':True,
         'probe_found_no_game_dex':True,'plan_fixture_verified':case!='no_fixture'}
    body=json.dumps(row)+'\n'
    if case!='no_cleanup':body+=json.dumps({'control_cleanup_verified':True})+'\n'
    if case=='su_masks_error':body='awk: illegal jump type 339\n'
    calls=[]
    def command(*args,**kwargs):
        calls.append(args)
        return b'' if args[0]=='push' else body.encode()
    monkeypatch.setattr(startup,'command',command)
    if case=='complete':
        proof=startup.prepare_guest_guard_coordinator()
        assert proof['self_test_verified'] is True
        assert proof['sha256']==digest
    else:
        with pytest.raises(RuntimeError,match='self-test'):startup.prepare_guest_guard_coordinator()
    assert calls[-1][0]=='exec-out'


def test_changed_guest_coordinator_is_rejected_before_execution(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_start_environment_trial as startup
    monkeypatch.setattr(startup,'shell',lambda expression:'0'*64+'  coordinator.sh')
    calls=[]
    monkeypatch.setattr(startup,'command',lambda *args,**kwargs:calls.append(args) or b'')
    with pytest.raises(RuntimeError,match='fingerprint'):startup.prepare_guest_guard_coordinator()
    assert len(calls)==1 and calls[0][0]=='push'


@pytest.mark.parametrize('case',['verified','write_only','read_only','reordered','no_readback','wrong_size','init_not_preserved'])
def test_live_guard_requires_read_only_match_then_exact_write_readback(monkeypatch,case):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    from ac_start_environment_trial import guest_guard_verified
    baseline={'matched':True,'baseline_read_only':True,'written_bytes':0}
    write={'verified':True,'written_bytes':4,'drop_detection_callbacks':True,'initialization_events_unchanged':True}
    rows=[baseline,write]
    if case=='write_only':rows=[write]
    elif case=='read_only':rows=[baseline]
    elif case=='reordered':rows.reverse()
    elif case=='no_readback':write['verified']=False
    elif case=='wrong_size':write['written_bytes']=32
    elif case=='init_not_preserved':write['initialization_events_unchanged']=False
    assert guest_guard_verified(rows,live=True) is (case=='verified')
    assert not guest_guard_verified(rows,live=False)


@pytest.mark.parametrize('proof_kind',['live','paused','cleanup_missing'])
def test_live_prepare_requires_its_own_control_proof(monkeypatch,proof_kind):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_start_environment_trial as startup
    script=Path(startup.__file__).with_name('ac_guest_guard_coordinator.sh')
    digest=hashlib.sha256(script.read_bytes()).hexdigest()
    monkeypatch.setattr(startup,'shell',lambda expression:digest+'  coordinator.sh')
    row={'guest_coordinator_self_test':True,'probe_found_no_game_dex':True,'plan_fixture_verified':True}
    row.update({'paused_and_resumed':True} if proof_kind=='paused' else {'read_only_first':True,'live_mode':True})
    body=json.dumps(row)+'\n'
    if proof_kind!='cleanup_missing':body+='{"control_cleanup_verified":true}\n'
    calls=[]
    def command(*args,**kwargs):
        calls.append(args)
        return b'' if args[0]=='push' else body.encode()
    monkeypatch.setattr(startup,'command',command)
    if proof_kind=='live':
        assert startup.prepare_guest_guard_coordinator(live=True)['live_mode'] is True
    else:
        with pytest.raises(RuntimeError,match='self-test'):startup.prepare_guest_guard_coordinator(live=True)
    assert '--self-test-live' in calls[-1][1]
