from pathlib import Path
import struct

import pytest


@pytest.mark.parametrize('changed',['none','unscoped','missing','blocked','lock','popup','npc'])
def test_native_cast_preflight_rejects_overlays_even_when_fsm_is_ready(monkeypatch,changed):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_local_fishing_ui_trial as ui
    state={'local_only':True,'read_only':True,'blocked':0,'lock_count':0,'popup_stack':[],
           'npc_dialog_shown':0}
    if changed=='unscoped':state['local_only']=False
    if changed=='missing':state.pop('popup_stack')
    if changed=='blocked':state['blocked']=1
    if changed=='lock':state['lock_count']=1
    if changed=='popup':state['popup_stack']=['PopupQuestCamera']
    if changed=='npc':state['npc_dialog_shown']=1
    if changed=='none':ui.verify_clear_native_ui(state)
    else:
        with pytest.raises(RuntimeError,match='before casting'):ui.verify_clear_native_ui(state)


def test_compat_ui_trial_defaults_to_independent_run(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_local_fishing_ui_trial as trial
    assert trial.run_area('compat', 'local') == 'local-environment-compat'
    assert trial.run_area('compat', 'reference') == 'hybrid-reference'
    with pytest.raises(ValueError):
        trial.run_area('local', 'reference')


def test_partial_reel_pulse_releases_touch_on_transport_failure(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_local_fishing_ui_trial as ui
    commands=[]
    def shell(command):
        commands.append(command)
        if len(commands)==1:raise RuntimeError('lost ADB response')
    monkeypatch.setattr(ui.capture,'shell',shell)
    touch=ui.LocalTouch.__new__(ui.LocalTouch);touch.pressed=False
    with pytest.raises(RuntimeError,match='lost ADB response'):touch.pulse()
    assert not touch.pressed
    assert len(commands)==2 and ' 3 57 -1' in commands[-1]


@pytest.mark.parametrize('transport,event,wanted',[
    ('local',{'status':200,'api':'fighting_fail'},'failed'),
    ('local',{'status':200,'api':'FishingReqFishLandingSuccess'},'landed'),
    ('local',{'status':200,'api':'FishingReqFishLandingSuccess','local_error':True},None),
    ('local',{'http_status':200,'protocol_code':100,'result_code':100,'api':'FishingReqFishLandingSuccess'},None),
    ('reference',{'http_status':200,'protocol_code':100,'result_code':100,'api':'FishingReqFishLandingSuccess'},'landed'),
    ('reference',{'http_status':200,'protocol_code':100,'result_code':500,'api':'fighting_fail'},None),
])
def test_terminal_events_require_verified_transport(monkeypatch,transport,event,wanted):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_local_fishing_ui_trial as ui
    assert ui.terminal_fishing_event(event,transport)==wanted


@pytest.mark.parametrize('extra_header',[b'',struct.pack('<I',1)])
def test_raw_screen_keeps_rgba_channels_and_header_alignment(monkeypatch,extra_header):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_local_fishing_ui_trial as ui
    raw=struct.pack('<3I',2,1,1)+extra_header+bytes([255,0,0,255,0,0,255,255])
    picture=ui.decode_raw_screen(raw)
    assert picture.size==(2,1)
    assert [picture.getpixel((x,0)) for x in range(2)]==[(255,0,0),(0,0,255)]


@pytest.mark.parametrize('raw',[b'',struct.pack('<3I',2,1,1)+b'123',struct.pack('<3I',2,1,7)+b'0'*8])
def test_raw_screen_rejects_incomplete_or_unknown_layout(monkeypatch,raw):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_local_fishing_ui_trial as ui
    with pytest.raises(ValueError):ui.decode_raw_screen(raw)


@pytest.mark.parametrize('fixture,battle',[('jump-purple',True),('battle-red',True),('preparation',False)])
def test_original_battle_hud_survives_jump_color_change(monkeypatch,fixture,battle):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_local_fishing_ui_trial as ui
    from PIL import Image
    picture=Image.new('RGB',(720,1280))
    with Image.open(Path(__file__).parent/'fixtures/local-fishing'/f'{fixture}.png') as hud:
        picture.paste(hud,(0,0))
    value=ui.tension(picture)
    assert (value is not None)==battle
    if battle:assert 0<=value<=1


@pytest.mark.parametrize('fixture,wanted',[('jerk-left','left'),('jerk-right','right'),('preparation',None)])
def test_original_chevron_direction_controls_drag(monkeypatch,fixture,wanted):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_local_fishing_ui_trial as ui
    from PIL import Image
    picture=Image.new('RGB',(720,1280))
    with Image.open(Path(__file__).parent/'fixtures/local-fishing'/f'{fixture}.png') as frame:
        picture.paste(frame,(0,0))
    assert ui.jerk_direction(picture)==wanted


@pytest.mark.parametrize('changed', ['none', 'vm', 'sdk', 'upstream', 'health', 'port'])
def test_local_ui_run_must_match_exact_live_game_and_transport(monkeypatch,changed):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_local_fishing_ui_trial as ui
    trial={'created_by_this_task':True,'instance_index':1,'game_pid':1234,
           'relay_port':32001,'upstream':None}
    control={'created_by_this_task':True,'port':32001}
    health={'mode':'local-staged','ready':True,'upstream':None}
    pids=[1234,5678]
    if changed=='vm':trial['instance_index']=2
    if changed=='sdk':pids=[5678]
    if changed=='upstream':trial['upstream']='remote'
    if changed=='health':health['mode']='original-login-reference'
    if changed=='port':control['port']=32002
    if changed=='none':
        ui.verify_local_run(trial,control,health,pids,1)
    else:
        with pytest.raises(RuntimeError,match='identity mismatch'):
            ui.verify_local_run(trial,control,health,pids,1)
