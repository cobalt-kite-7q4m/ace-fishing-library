import json
import io
from pathlib import Path
import subprocess

import pytest
from PIL import Image


@pytest.fixture
def runner(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_verify_local_catch
    return ac_verify_local_catch


class Touch:
    def __init__(self,events):self.events=events;self.pressed=True
    def set(self,value):self.events.append(('touch',value));self.pressed=value


class Child:
    def __init__(self,events,error=None):self.events=events;self.error=error
    def wait(self,timeout):
        self.events.append(('wait',timeout))
        if self.error:raise self.error


def test_jerk_stops_existing_press_before_injecting_drag(runner,monkeypatch):
    events=[]
    def shell(command):
        events.append(('shell',command))
        return json.dumps({'fsm_state_known':True,'fsm_state':11}) if 'af-read-' in command else ''
    monkeypatch.setattr(runner.capture,'shell',shell)
    touch=Touch(events)
    assert runner.perform_visible_jerk(Child(events),touch,'/local',1234,'right')
    drag=next(i for i,row in enumerate(events) if row[0]=='shell' and row[1].startswith('input '))
    assert events.index(('wait',5))<drag
    assert ('touch',False) in events[:drag]
    assert events[drag][1]=='input touchscreen swipe 360 1057 600 1057 350'
    assert not touch.pressed


@pytest.mark.parametrize('state',[12,13,14,17])
def test_old_arrow_cannot_drag_after_native_landing_or_failure(runner,monkeypatch,state):
    events=[]
    def shell(command):
        events.append(command)
        return json.dumps({'fsm_state_known':True,'fsm_state':state}) if 'af-read-' in command else ''
    monkeypatch.setattr(runner.capture,'shell',shell)
    assert not runner.perform_visible_jerk(Child([]),Touch([]),'/local',1234,'left')
    assert not any(command.startswith('input ') for command in events)


def test_controller_stop_failure_releases_touch_and_does_not_drag(runner,monkeypatch):
    events=[]
    monkeypatch.setattr(runner.capture,'shell',lambda command:events.append(('shell',command)))
    touch=Touch(events)
    with pytest.raises(subprocess.TimeoutExpired):
        runner.perform_visible_jerk(Child(events,subprocess.TimeoutExpired('worker',5)),
                                    touch,'/local',1234,'right')
    assert not touch.pressed
    assert not any(row[0]=='shell' and row[1].startswith('input ') for row in events)


def test_drag_transport_failure_still_releases_touch(runner,monkeypatch):
    events=[]
    def shell(command):
        if command.startswith('input '):raise RuntimeError('lost drag acknowledgment')
        return json.dumps({'fsm_state_known':True,'fsm_state':11}) if 'af-read-' in command else ''
    monkeypatch.setattr(runner.capture,'shell',shell)
    touch=Touch(events)
    with pytest.raises(RuntimeError,match='lost drag'):
        runner.perform_visible_jerk(Child(events),touch,'/local',1234,'left')
    assert not touch.pressed


def test_terminal_wait_ignores_old_receipt_and_waits_for_new_landing(runner,monkeypatch):
    states=iter([{'cast_id':9,'status':'sold'},{'cast_id':10,'status':'fighting'},
                 {'cast_id':10,'status':'landed'}])
    class Profile:
        def read_text(self,encoding):return json.dumps({'current_cast':next(states)})
    clock=[0.0]
    monkeypatch.setattr(runner.time,'monotonic',lambda:clock[0])
    monkeypatch.setattr(runner.time,'sleep',lambda seconds:clock.__setitem__(0,clock[0]+seconds))
    assert runner.wait_terminal_cast(Profile(),9,10)=={'cast_id':10,'status':'landed'}
    assert clock[0]==.4


def test_screenshot_prefers_small_png_and_keeps_valid_viewport(runner,monkeypatch):
    data=io.BytesIO();Image.new('RGB',(720,1280)).save(data,format='PNG');calls=[]
    def command(*args,timeout):calls.append((args,timeout));return data.getvalue()
    monkeypatch.setattr(runner.capture,'command',command)
    picture,errors=runner.capture_picture()
    assert picture.size==(720,1280) and errors==[]
    assert calls==[(('exec-out','screencap','-p'),4)]


def test_failed_screenshot_channels_return_recorded_observation_not_fake_failure(runner,monkeypatch):
    calls=[]
    def command(*args,timeout):
        calls.append(args)
        raise subprocess.TimeoutExpired('capture',timeout)
    monkeypatch.setattr(runner.capture,'command',command)
    picture,errors=runner.capture_picture()
    assert picture is None and [x['format'] for x in errors]==['png','raw']
    assert all(x['type']=='TimeoutExpired' and x['timeout_seconds']==4 for x in errors)
    assert len(calls)==2


def test_resume_binds_existing_fish_and_does_not_claim_a_new_cast(runner):
    previous,target=runner.cast_scope({'cast_id':11,'status':'fighting'},True)
    assert (previous,target)==(11,11)
    assert runner.cast_in_scope({'cast_id':11,'status':'landed'},previous,target)
    assert not runner.cast_in_scope({'cast_id':12,'status':'landed'},previous,target)
    with pytest.raises(ValueError,match='Finish the existing'):
        runner.cast_scope({'cast_id':11,'status':'fighting'},False)


@pytest.mark.parametrize('prior',[None,{'cast_id':11,'status':'sold'}, {'cast_id':11,'status':'landed'}])
def test_resume_requires_an_actually_fighting_fish(runner,prior):
    with pytest.raises(ValueError,match='Only the current fighting'):
        runner.cast_scope(prior,True)
