"""Persistent rewards for the original five in-game tutorial steps.

IDs and wire nesting follow TutorialRewardInfo.ParseRewardData 0x209e2b4.
Reward amounts and titles are standalone choices: 1,000 gold per completed
step, no cash. Completion/skip ensures at least 20 total XP: original
WorldMapUI.RefreshWorldMap 0x45c16e8 forces the first-map guide at XP <= 19.
Tutorial fish settlement itself grants no currency.
"""
from . import progression

STEP_IDS=tuple(f'Tut_Step_{i:02}' for i in range(1,6))
GOLD_PER_STEP=1000
SKIP_MARKER='tutorial:skipped'
WORLD_MAP_READY_EXPERIENCE=20


def completed(profile):
    if SKIP_MARKER in profile.notification_markers or 'Tut_Step_complete' in profile.claimed_events:
        return set(STEP_IDS)
    return {ident for ident in STEP_IDS if 'tutorial:reward:'+ident in profile.notification_markers
            or ident in profile.claimed_events}


def wire(profile):
    done=completed(profile)
    return {'current_tutorial_id':next((x for x in STEP_IDS if x not in done),'Tut_Step_complete'),
            'list':[{'idx':index,'tutorial_id':ident,'title':f'钓鱼教学 · 第{index}课',
                     'is_complete':ident in done,
                     'reward':{'id':'Ie_9998_01','count':GOLD_PER_STEP}}
                    for index,ident in enumerate(STEP_IDS,1)]}


def ensure_worldmap_ready(profile):
    """Migrate completed zero-XP tutorial saves without lowering later progress."""
    if STEP_IDS[0] not in completed(profile):
        return 0
    added=max(0,WORLD_MAP_READY_EXPERIENCE-profile.experience)
    profile.experience+=added
    return added


def reward(profile,request):
    ident=request.get('tutorial_id')
    # Original skip callback 0x2718ef4 sends this exact terminal ID. Skipping
    # forgoes the remaining tutorial rewards, matching the visible confirmation.
    if ident=='Tut_Step_complete':
        if SKIP_MARKER not in profile.notification_markers:
            profile.notification_markers.append(SKIP_MARKER)
        return _reply(profile,0)
    if ident not in STEP_IDS:
        raise ValueError('Unknown standalone tutorial step')
    done=completed(profile)
    index=STEP_IDS.index(ident)
    if ident not in done:
        if any(x not in done for x in STEP_IDS[:index]):
            raise ValueError('Complete the preceding tutorial step first')
        if index==0 and 'tutorial:first-fish-settled' not in profile.notification_markers:
            raise ValueError('Complete the scripted first fish before its tutorial reward')
        profile.notification_markers.append('tutorial:reward:'+ident)
        profile.gold+=GOLD_PER_STEP
        delta=GOLD_PER_STEP
    else:
        delta=0
    return _reply(profile,delta)


def _reply(profile,delta):
    experience_added=ensure_worldmap_ready(profile)
    # ProcCommonReward reads each add_* field and only updates nonzero totals.
    fields={key:0 for key in ('add_gold','add_cash','add_exp','add_coral','add_energy',
        'add_gacha','add_gacha_gold','add_gacha_cash','add_gacha_badge',
        'add_gacha_pearl_normal','add_gacha_pearl_premium','add_pearl_flour')}
    fields.update(progression.balances(profile),add_gold=delta,add_exp=experience_added,
                  tutorial_list=wire(profile))
    return {'result':{'code':100,'message':''},'res':fields}
