from dataclasses import asdict

import pytest

from ace_local.backend import LocalBackend
from ace_local.profile import LocalCatch
from ace_local import tutorial


def request():
    return {'api':'FishingReqFishReward2','map_id':'M_0003_02','fish_id':'ie_1005_05',
            'fish_grade':5,'fish_len':.1400606,'reward_action':2,'fish_create_time':0}


def test_scripted_tutorial_completion_persists_separately_from_normal_catches(tmp_path):
    path=tmp_path/'profile.json'
    game=LocalBackend(path,{},'123','456')
    game.profile.gold=123
    game.profile.save(path)
    reply=game.dispatch(request())['res']
    assert reply['gold']==123 and reply['add_gold']==reply['add_exp']==0
    assert not game.profile.catches and not game.profile.fish_records
    assert game.profile.current_cast is None and game.profile.caught_count==0
    restarted=LocalBackend(path,{},'123','456')
    assert restarted.profile.notification_markers==['tutorial:first-fish-settled']
    active=LocalCatch(1,'M_0001_01','Fi_0002_01',.1,1,50,20)
    restarted.profile.current_cast=active
    restarted.profile.next_cast_id=2
    restarted.profile.save(path)
    before=asdict(restarted.profile)
    assert restarted.dispatch(request())['res']['add_gold']==0
    assert asdict(restarted.profile)==before  # replay cannot disturb the next real fish


@pytest.mark.parametrize('changed',[{'map_id':'M_0001_01'},{'fish_grade':True},
    {'reward_action':1},{'fish_create_time':1},{'fish_len':float('nan')},
    {'fish_len':.8}])
def test_tutorial_exception_requires_exact_observed_protocol_shape(tmp_path,changed):
    game=LocalBackend(tmp_path/'profile.json',{},'123','456')
    before=asdict(game.profile)
    with pytest.raises(ValueError):
        game.dispatch({**request(),**changed})
    assert asdict(game.profile)==before


def test_new_tutorial_completion_cannot_replace_an_active_fish(tmp_path):
    game=LocalBackend(tmp_path/'profile.json',{},'123','456')
    game.profile.current_cast=LocalCatch(1,'M_0001_01','Fi_0002_01',.1,1,50,20)
    game.profile.next_cast_id=2
    game.profile.save(game.path)
    with pytest.raises(ValueError,match='cannot replace'):
        game.dispatch(request())


def test_five_tutorial_rewards_follow_native_shape_and_survive_restart(tmp_path):
    path=tmp_path/'profile.json'
    game=LocalBackend(path,{},'123','456')
    initial=game.profile.gold
    first={'api':'FishingReqTutorialReward','tutorial_id':'Tut_Step_01'}
    with pytest.raises(ValueError,match='scripted first fish'):
        game.dispatch(first)
    game.dispatch(request())
    with pytest.raises(ValueError,match='preceding'):
        game.dispatch({**first,'tutorial_id':'Tut_Step_03'})
    for ident in tutorial.STEP_IDS:
        result=game.dispatch({**first,'tutorial_id':ident})['res']
        assert result['add_gold']==1000
        assert result['add_exp']==(20 if ident==tutorial.STEP_IDS[0] else 0)
    game=LocalBackend(path,{},'123','456')
    assert game.profile.gold==initial+5000
    assert game.profile.experience==20
    assert game.dispatch(first)['res']['add_gold']==0
    state=game.dispatch({'api':'FishingReqSyncLive'})['res']['tutorial_list']
    assert state['current_tutorial_id']=='Tut_Step_complete'
    assert [x['idx'] for x in state['list']]==[1,2,3,4,5]
    assert all(x['is_complete'] and x['reward']['count']==1000 for x in state['list'])
    events=game.dispatch({'api':'FishingReqSyncDevice'})['res']['event_list']
    assert {x['id'] for x in events}==set(tutorial.STEP_IDS)


def test_explicit_original_skip_persists_and_forgoes_unclaimed_rewards(tmp_path):
    path=tmp_path/'profile.json'
    game=LocalBackend(path,{},'123','456')
    initial=game.profile.gold
    skip={'api':'FishingReqTutorialReward','tutorial_id':'Tut_Step_complete'}
    first=game.dispatch(skip)['res']
    assert first['add_gold']==0 and first['add_exp']==20
    game=LocalBackend(path,{},'123','456')
    assert game.dispatch(skip)['res']['add_gold']==0
    assert game.dispatch({**skip,'tutorial_id':'Tut_Step_01'})['res']['add_gold']==0
    assert game.profile.gold==initial and not game.profile.catches
    assert game.profile.experience==20
    assert game.dispatch({'api':'FishingReqSyncLive'})['res']['tutorial_list']['current_tutorial_id']=='Tut_Step_complete'


@pytest.mark.parametrize('experience,expected',[(0,20),(19,20),(20,20),(1000,1000)])
def test_completed_legacy_tutorial_save_gets_only_missing_initial_experience(tmp_path,experience,expected):
    path=tmp_path/'profile.json'
    game=LocalBackend(path,{},'123','456')
    game.profile.notification_markers.append(tutorial.SKIP_MARKER)
    game.profile.experience=experience
    game.profile.save(path)
    restarted=LocalBackend(path,{},'123','456')
    assert restarted.profile.experience==expected
    assert LocalBackend(path,{},'123','456').profile.experience==expected
