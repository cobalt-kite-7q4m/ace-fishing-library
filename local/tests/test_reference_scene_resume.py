import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from ac_resume_reference_scene import recovery_ready,resumed_activity
from ac_capture_lab_runtime import PACKAGE


def success(api):return {'api':api,'protocol_code':100,'result_code':100,'http_status':200}


def test_only_completed_login_and_initialization_allow_overlay_recovery():
    hive=PACKAGE+'/com.hive.ui.HiveUiActivity'
    login=success('FishingReqLogin');init=success('FishingReqDotSaveList')
    assert not recovery_ready([],hive)
    assert not recovery_ready([login],hive)
    assert not recovery_ready([login,{**init,'result_code':-1}],hive)
    assert recovery_ready([login,init],hive)
    assert not recovery_ready([login,init],PACKAGE+'/.MainActivity')
    assert not recovery_ready([login,init],'another.package/com.hive.ui.HiveUiActivity')
    assert not recovery_ready([login,init,success('FishingReqMainTitleEnter')],hive)


def test_activity_parser_does_not_accept_historical_or_paused_activity():
    text='mLastPausedActivity: ActivityRecord{aa u0 '+PACKAGE+'/com.hive.ui.HiveUiActivity t1}\n'
    assert resumed_activity(text) is None
    assert resumed_activity(text+' mResumedActivity: ActivityRecord{bb u0 '+PACKAGE+'/.MainActivity t1}')==PACKAGE+'/.MainActivity'
