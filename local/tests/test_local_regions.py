import json
import random
from collections import Counter

import pytest

from ace_local.regions import RegionalFish, grade_for_length, f32, regional_gold
from ace_local.backend import LocalBackend
from ace_local.profile import LocalProfile


def selector(tmp_path):
    rows=[]
    for ident in ('Fi_9991_01','Fi_9992_01','Hf_9991_01','Hf_9992_01','Fi_9993_01'):
        rows.append({'m2':ident,'m18':'feb_'+ident,'m16':40,'m62':.055,'m63':.0585,
                     'm64':.0635,'m65':.071,'m66':.084,'m67':.0985,'m68':.1075})
        if ident!='Fi_9993_01':
            (tmp_path/(ident+'.unity3d')).write_bytes(b'local-model-placeholder')
    fish=tmp_path/'fish.json'
    fish.write_text(json.dumps({'FishData':rows}),encoding='utf8')
    maps=tmp_path/'maps.json'
    maps.write_text(json.dumps({'MapFishData':[
        {'m2':'M_9991_01','m3':ident,'m5':.04,'m6':.05}
        for ident in ('Fi_9991_01','Fi_9992_01','Hf_9991_01','Hf_9992_01','Fi_9993_01')]}),encoding='utf8')
    return RegionalFish(fish,maps,tmp_path), {'fish_path':str(fish),'map_fish_path':str(maps),'asset_root':str(tmp_path)}


def test_source_membership_models_bait_targets_and_native_grade_boundaries(tmp_path):
    content,_=selector(tmp_path)
    assert content.summary()['species']==4
    assert content.summary()['missing_original_model_count']==1
    seen={content.descriptor('M_9991_01',rng=random.Random(i))['fish_id'] for i in range(40)}
    assert seen=={'Fi_9991_01','Fi_9992_01'}
    special=content.descriptor('M_9991_01',{'m12':'Hf_9991_01','m13':10000.0},random.Random(10))
    assert special['fish_id']=='Hf_9991_01'
    assert special['fish_grade']==grade_for_length(content.fish[special['fish_id']],special['fish_len'])
    row=content.fish['Fi_9991_01']
    assert grade_for_length(row,.055)==1
    assert grade_for_length(row,.055001)==2
    assert grade_for_length(row,.08)==5
    assert grade_for_length(row,f32(.1075))==7
    with pytest.raises(ValueError):content.descriptor('M_9999_99')


def test_wild_fish_uses_separate_settlement_and_resumes_remaining_health_after_restart(tmp_path):
    _, config = selector(tmp_path)
    fish_file, map_file = tmp_path/'fish.json', tmp_path/'maps.json'
    place, ident = 'M_0003_01', 'Nf_9991_01'
    data = json.loads(fish_file.read_text(encoding='utf8'))
    data['FishData'].append(dict(data['FishData'][0], m2=ident, m18='feb_Fi_9991_01',
                                 m61='M_0003_Name', m62=2.2, m63=2.34, m64=2.54, m6=.12, m7=.1))
    fish_file.write_text(json.dumps(data), encoding='utf8')
    data = json.loads(map_file.read_text(encoding='utf8'))
    data['MapFishData'] = [dict(row, m2=place, m11=2., m17=3., m23=10, m24=25) for row in data['MapFishData']]
    map_file.write_text(json.dumps(data), encoding='utf8')
    bait = 'Ba_5001_01'
    items = tmp_path/'baits.json'
    items.write_text(json.dumps({'ItemBaitData': [{'m2': bait, 'm46': 'M_0003', 'm12': 'M_0003',
                                                  'm13': 10000.}],
                                 'ItemEtcData': [{'m2': 'bs_1102_01', 'm59': 'G_', 'm60': 15000}]}), encoding='utf8')
    options = {'regional_fish': config, 'item_table_paths': [str(items)]}
    path = tmp_path/'profile.json'
    catalog = {bait: {'ItemBaitData'}}
    game = LocalBackend(path, catalog, '123', '456', options)
    preview = {'api': 'named_fish_reward_list_2', 'fish_id': ident}
    listed = game.dispatch(preview)
    assert listed == {'code': 100, 'data': {'reward_list': [{'id': 'Ie_9998_01', 'min': 50, 'max': 150}]}}
    before = path.read_bytes()
    with pytest.raises(ValueError, match='Unknown wild fish'):
        game.dispatch(dict(preview, fish_id='Fi_9991_01'))
    assert path.read_bytes() == before
    owned = game.dispatch({'api': 'FishingReqBuyItem', 'item_id': bait, 'buy_count': 1})['res']['reward_item_list'][0]
    cast = {'api': 'FishingReqFish2', 'map_id': place, 'equip_lure_uid': owned['uid'], 'night': True}
    fish = game.dispatch(cast)['res']
    assert fish['stamp_wild'] is True and fish['fish_id'] == ident and fish['fish_flee_dist'] == 3.0
    assert fish['fish_max_hp'] == fish['fish_cur_hp'] > 0
    remaining = fish['fish_max_hp'] // 3
    report = {'api': 'FishingReqFishRewardNamed2', 'fish_create_time': fish['fish_create_time'],
              'max_hp': fish['fish_max_hp'], 'cur_hp': remaining, 'dec_hp': fish['fish_max_hp'] - remaining}
    assert game.dispatch(dict(report, catch=False), request_key='a'*64)['res']['gold'] == 0
    assert LocalProfile.load(path).current_cast.status == 'failed'

    game = LocalBackend(path, catalog, '123', '456', options)
    resumed = game.dispatch(cast)['res']
    assert resumed['fish_create_time'] > fish['fish_create_time']
    assert resumed['fish_id'] == fish['fish_id'] and resumed['fish_len'] == fish['fish_len']
    assert resumed['fish_max_hp'] == fish['fish_max_hp'] and resumed['fish_cur_hp'] == remaining
    game.dispatch(dict(report, catch=False), request_key='a'*64)
    assert game.profile.current_cast.status == 'fighting'
    completed = dict(report, catch=True, fish_create_time=resumed['fish_create_time'], cur_hp=0, dec_hp=remaining)
    reward = game.dispatch(completed, request_key='b'*64)['res']
    assert reward['add_gold'] == reward['gold'] == 50
    assert resumed['fish_reward_list'][0]['count'] == reward['add_gold']
    assert game.dispatch(completed)['res']['add_gold'] == 0
    game = LocalBackend(path, catalog, '123', '456', options)
    assert game.profile.caught_count == 1 and game.profile.fish_records[ident]['fish_len'] == fish['fish_len']
    assert game.dispatch(preview) == listed


def test_source_shared_bundle_counts_only_confirmed_fish_model(tmp_path):
    _, config = selector(tmp_path)
    fish = tmp_path / 'fish.json'
    data = json.loads(fish.read_text(encoding='utf8'))
    confirmed, unknown = data['FishData'][-1], dict(data['FishData'][-1])
    confirmed.update(m18='feb_Fi_0006_01', m59='tex_0006_0018')
    unknown.update(m2='Fi_9994_01', m18='feb_Fi_9994_01', m59='tex_0006_0018')
    data['FishData'].append(unknown)
    fish.write_text(json.dumps(data), encoding='utf8')
    maps = tmp_path / 'maps.json'
    data = json.loads(maps.read_text(encoding='utf8'))
    data['MapFishData'].append(dict(data['MapFishData'][-1], m3='Fi_9994_01'))
    maps.write_text(json.dumps(data), encoding='utf8')

    assert RegionalFish(**config).missing_models == {'Fi_9993_01', 'Fi_9994_01'}
    (tmp_path / 'tex_0006_0018.unity3d').write_bytes(b'local-bundle-placeholder')
    content = RegionalFish(**config)
    assert content.missing_models == {'Fi_9994_01'}
    bait = {'m12': 'Fi_9993_01', 'm13': 10000}
    assert content.descriptor('M_9991_01', bait=bait)['fish_id'] == 'Fi_9993_01'


def test_multiple_bait_targets_share_local_points_without_hiding_later_targets(tmp_path):
    content,_=selector(tmp_path)
    rng=random.Random(91)
    bait={'m12':'Hf_9991_01','m13':2500.0,'m14':'Hf_9992_01','m15':2500.0,
          'm16':'Fi_9993_01','m17':10000.0}  # Missing model is ineligible.
    counts=Counter(content.descriptor('M_9991_01',bait,rng)['fish_id'] for _ in range(1800))
    assert set(counts)=={'Fi_9991_01','Fi_9992_01','Hf_9991_01','Hf_9992_01'}
    # Under the documented local convention, half the mass remains ordinary;
    # each hidden target has a quarter. The previous loop always picked Hf_9991.
    assert all(350<=count<=550 for count in counts.values())
    assert content.summary()['official_bait_target_probability_units_verified'] is False


def test_named_bait_raises_base_probability_only_at_its_documented_spot(tmp_path):
    _, config = selector(tmp_path)
    fish_file, map_file = tmp_path/'fish.json', tmp_path/'maps.json'
    first, other = 'M_9991_01', 'M_9991_02'
    target = 'Fi_9991_01'
    data = json.loads(fish_file.read_text(encoding='utf8'))
    data['MapData'] = [{'m2': first, 'm9': 1}, {'m2': other, 'm9': 1}]
    fish_file.write_text(json.dumps(data), encoding='utf8')
    data = json.loads(map_file.read_text(encoding='utf8'))
    data['MapFishData'] += [dict(row, m2=other) for row in data['MapFishData']]
    map_file.write_text(json.dumps(data), encoding='utf8')
    locale = tmp_path/'font5.txt'
    locale.write_text(json.dumps([
        {'k': first + '_Name', 'v': '怀基基海滩'},
        {'k': other + '_Name', 'v': '恐龙湾'},
        {'k': 'Ba_2002_01_DESC', 'v': '在[#6fe8ff]怀基基海滩（夏威夷）[#ffffff]钓场使用时，海鲂的咬钩概率增加50%。'},
        {'k': 'Ba_2002_02_DESC', 'v': '在怀基基海滩（夏威夷）钓场使用时，海鲂的咬钩概率增加50%。'},
    ]), encoding='utf8')
    content = RegionalFish(**config, bait_text_path=locale)
    bait = {'m2': 'Ba_2002_01', 'm46': 'M_9991', 'm12': target, 'm13': 10000.0}

    def target_count(map_id, lure):
        rng = random.Random(613)
        return sum(content.descriptor(map_id, lure, rng)['fish_id'] == target for _ in range(4000))

    plain = target_count(first, None)
    assert 1900 <= plain <= 2100
    assert 2900 <= target_count(first, bait) <= 3100
    assert target_count(other, bait) == target_count(other, None)
    advanced = dict(bait, m2='Ba_2002_02', m43=10.0)
    rng = random.Random(762)
    home = [content.descriptor(first, advanced, rng) for _ in range(4000)]
    rng = random.Random(762)
    away = [content.descriptor(other, advanced, rng) for _ in range(4000)]
    assert 730 <= sum(row['fish_grade'] >= 4 for row in home) <= 870
    assert all(row['fish_grade'] == 1 for row in away)


def test_regional_bait_size_and_rarity_use_display_values_and_share_the_rarity_cap(tmp_path):
    content, _ = selector(tmp_path)
    map_id, rare_id = 'M_9991_01', 'Fi_9992_01'
    content.fish[rare_id]['m8'] = 4
    bait = {'m2': 'Ba_0004_01', 'm46': 'M_9991', 'm43': 10.0, 'm44': 15.0, 'm45': 950}

    def outcomes(lure, rarity=0):
        rng = random.Random(140)
        fish = [content.descriptor(map_id, lure, rng, rarity_bonus=rarity) for _ in range(8000)]
        return (sum(row['fish_id'] == rare_id for row in fish) / len(fish),
                sum(row['fish_grade'] >= 4 for row in fish) / len(fish))

    base_rare, base_big = outcomes(None)
    assert base_rare == pytest.approx(.16, abs=.012) and base_big == 0
    assert outcomes(dict(bait, m46='M_9992')) == (base_rare, base_big)
    improved_rare, improved_big = outcomes(bait)
    assert improved_rare == pytest.approx(.31, abs=.016)
    assert improved_big == pytest.approx(.20, abs=.014)
    assert outcomes(bait, .30)[0] == pytest.approx(.40, abs=.015)


def test_main_map_experience_uses_the_average_through_the_next_required_level(tmp_path):
    _, config = selector(tmp_path)
    source = tmp_path/'fish.json'
    data = json.loads(source.read_text(encoding='utf8'))
    data['MapData'] = [{'m2': 'M_9991_01', 'm9': 11, 'm21': '0', 'm32': 1},
                       {'m2': 'M_9991_02', 'm9': 16, 'm21': 'M_9991_01', 'm32': 2},
                       {'m2': 'M_9991_05', 'm9': 12, 'm21': '0', 'm32': 3}]
    source.write_text(json.dumps(data), encoding='utf8')
    level_steps = {11: 500, 12: 600, 16: 2000}
    earlier = RegionalFish(**config, level_steps=level_steps)
    current = RegionalFish(**config, level_steps=level_steps, level_starts={11: 1000, 12: 1500, 16: 6000})
    assert current.map_experience_steps == {'M_9991_01': 1000.0}
    old = earlier.descriptor('M_9991_01', rng=random.Random(3))
    new = current.descriptor('M_9991_01', rng=random.Random(3))
    assert old['fish_id'] == new['fish_id'] and old['fish_len'] == new['fish_len']
    assert new['fish_exp'] == pytest.approx(2 * old['fish_exp'], abs=1)


def test_regional_hidden_bait_reaches_unlisted_fish_in_its_own_region(tmp_path):
    content, _ = selector(tmp_path)
    for map_id in ('M_0004_01', 'M_0005_01'):
        content.regions[map_id] = content.regions['M_9991_01']
    bait = {'m2': 'Ba_3002_01', 'm46': 'M_0004', 'm12': 'Hf_9991_01', 'm13': 2500}
    rng = random.Random(73)
    results = Counter(content.descriptor('M_0004_01', bait, rng)['fish_id'] for _ in range(2000))
    assert 440 <= results['Hf_9991_01'] <= 560
    assert 70 <= results['Hf_9992_01'] <= 130
    for map_id, lure in (('M_0004_01', None), ('M_0005_01', bait),
                         ('M_0004_01', dict(bait, m46='M_0005'))):
        assert all(content.descriptor(map_id, lure, rng)['fish_id'].startswith('Fi_')
                   for _ in range(100))


def test_cast_retry_keeps_selected_fish_and_login_cancels_interrupted_cast(tmp_path):
    _,config=selector(tmp_path)
    fish_path = tmp_path/'fish.json'
    source = json.loads(fish_path.read_text(encoding='utf8'))
    source['MapData'] = [{'m2': 'M_9991_01', 'm9': 30}]
    fish_path.write_text(json.dumps(source), encoding='utf8')
    level_path = tmp_path/'levels.json'
    level_path.write_text(json.dumps({'LevelData': [{'m1': 30, 'm5': '100', 'm2': '27100'}]}), encoding='utf8')
    backend_config = {'regional_fish': config, 'progression_table_paths': [str(level_path)]}
    game = LocalBackend(tmp_path/'profile.json', {}, '123', '456', backend_config)
    request={'api':'FishingReqFish2','map_id':'M_9991_01'}
    first=game.dispatch(dict(request, night=True))
    game = LocalBackend(game.path, {}, '123', '456', backend_config)
    again=game.dispatch(dict(request, night=False))
    assert first==again
    assert first['res']['night'] is True
    assert first['res']['fish_id'] in {'Fi_9991_01','Fi_9992_01'}
    assert first['res']['fish_create_time'] > 0
    assert first['res']['fish_max_hp'] == first['res']['fish_cur_hp'] == 0
    assert first['res']['fish_grade'] == 1
    assert 663 <= first['res']['fish_exp'] <= 897
    assert LocalProfile.load(game.path).current_cast.experience == first['res']['fish_exp']
    boosted = {**request, 'booster_big': 2.4}
    assert game.dispatch(boosted) == first
    game.dispatch({'api':'FishingReqLogin'})
    assert game.profile.current_cast.status=='failed'
    second = game.dispatch(boosted)['res']
    assert second['night'] is False
    assert second['fish_grade'] >= 4
    assert f32(.04) <= second['fish_len_for_hp'] <= f32(.05)
    assert game.profile.current_cast.cast_id==2


def test_regional_cast_does_not_carry_combat_parameters_from_a_reference_fish(tmp_path):
    _, config = selector(tmp_path)
    stale = {'result': {'code': 100}, 'res': {'fish_max_hp': 3_000_000, 'fish_cur_hp': 1_000_000,
             'fish_fighting_play': 2, 'play_count': 3, 'stamp_boss': 1,
             'fish_status_value': {'attack': 900, 'dodge': 300}, 'user_status_value': {'stamina': 1000},
             'user_booster_value': [{'dmg': 99.0}]}}
    (tmp_path/'FishingReqFish2.json').write_text(json.dumps(stale), encoding='utf-8')
    game = LocalBackend(tmp_path/'profile.json', {}, '123', '456',
                        {'regional_fish': config, 'reference_folder': str(tmp_path)})
    fish = game.dispatch({'api': 'FishingReqFish2', 'map_id': 'M_9991_01'})['res']
    assert fish['fish_id'] in {'Fi_9991_01', 'Fi_9992_01'}
    assert fish['fish_max_hp'] == fish['fish_cur_hp'] == fish['fish_fighting_play'] == fish['play_count'] == 0
    assert fish['fish_status_value'] == {'is_ssr_stat': 1, 'attack': 0, 'critical_dodge': 0, 'defense': 0, 'dodge': 0}
    assert fish['stamp_boss'] == 0
    assert fish['user_status_value'] == {'critical_chance': 0.05, 'critical_damage': 1.5,
                                        'hit_rate': 1.0, 'stamina': 100.0}
    assert fish['user_booster_value'] == {
        'dmg': 0.0, 'stun': 0.0, 'stun_dmg': 0.0, 'named': 0.0, 'fixed_dmg': 0.0,
        'critical_chance': 0.0, 'critical_damage': 0.0, 'hit_rate': 0.0, 'stamina': 0.0}


def test_regional_cast_initializes_legacy_accessory_from_the_same_table_as_upgrades(tmp_path):
    _, config = selector(tmp_path)
    file = tmp_path/'accessory.json'
    file.write_text(json.dumps({
        'ItemAccData': [{'m19': 1, 'm6': 100, 'm21': 0}],
        'AccessoryData': [{'m1': 1, 'm2': 100, 'm3': 600, 'm4': 10000, 'm5': 700},
                          {'m1': 2, 'm2': 190, 'm3': 620, 'm4': 10090, 'm5': 750}],
    }), encoding='utf-8')
    path = tmp_path/'profile.json'
    LocalProfile().save(path)
    options = {'regional_fish': config, 'item_table_paths': [str(file)]}
    game = LocalBackend(path, {}, '123', '456', options)
    login = game.dispatch({'api': 'FishingReqLogin'})['res']['user_status_grade']
    assert login['status_level'] == login['hit_rate'] == login['stamina'] == 1
    cast = {'api': 'FishingReqFish2', 'map_id': 'M_9991_01'}
    expected = {'critical_chance': 0.06, 'critical_damage': 0.01, 'hit_rate': 1.0, 'stamina': 700.0}
    assert game.dispatch(cast)['res']['user_status_value'] == expected
    game.dispatch({'api': 'FishingReqUpgradeUserStatus', 'stat_type': 4, 'next_grade': 2})
    game = LocalBackend(path, {}, '123', '456', options)
    assert game.dispatch(cast)['res']['user_status_value'] == dict(expected, stamina=750.0)


def test_local_sodas_supply_only_missing_cast_bonuses(tmp_path):
    _, config = selector(tmp_path)
    source = tmp_path/'sodas.json'
    source.write_text(json.dumps({'ItemEtcData': [
        {'m2': 'bs_0005_01', 'm13': 5, 'm59': 'B_', 'm60': 1500},
        {'m2': 'bs_1104_01', 'm13': -999, 'm59': 'B_', 'm60': 3000},
        {'m2': 'bs_1107_01', 'm13': -999, 'm59': 'R_', 'm60': 1500},
        {'m2': 'bs_0002_01', 'm13': 2, 'm59': 'G_', 'm60': 5000},
        {'m2': 'bs_1102_01', 'm13': -999, 'm59': 'G_', 'm60': 15000},
        {'m2': 'bs_1001_01', 'm13': -999, 'm59': 'X_', 'm60': 10000},
    ]}), encoding='utf-8')
    items = ('bs_0005_01', 'bs_1104_01', 'bs_1107_01', 'bs_0002_01', 'bs_1102_01', 'bs_1001_01')
    catalog = set(items)
    game = LocalBackend(tmp_path/'profile.json', catalog, '123', '456',
                        {'regional_fish': config, 'item_table_paths': [str(source)]})
    prices = game.dispatch({'api': 'FishingReqSyncLive'})['res']['shop_item_price_list']
    assert {item['id']: item['order'] for item in prices} == {'bs_0005_01': 5, 'bs_0002_01': 2}
    slots = {}
    for index, ident in enumerate(items, 1):
        reply = game.dispatch({'api': 'FishingReqBuyItem', 'item_id': ident, 'buy_count': 3})['res']
        assert reply['gold'] == reply['add_gold'] == 0
        slots[f'equip_booster{index}_uid'] = reply['reward_item_list'][0]['uid']
    game.dispatch({'api': 'equip_change', **slots})

    seen = []
    descriptor = game.regional_fish.descriptor

    def tracked(*args, **kwargs):
        seen.append(kwargs)
        return descriptor(*args, **kwargs)

    game.regional_fish.descriptor = tracked
    request = {'api': 'FishingReqFish2', 'map_id': 'M_9991_01'}
    cast = game.dispatch(request)['res']
    assert len(cast['list_equip_item']) == 6
    assert seen[-1]['big_bonus'] == .30 and seen[-1]['rarity_bonus'] == .15
    assert cast['fish_gold'] == cast['booster_before_gold'] * 5 // 2
    assert cast['fish_exp'] == cast['booster_before_exp'] * 2
    persisted = LocalProfile.load(game.path).current_cast
    assert (persisted.gold, persisted.experience) == (cast['fish_gold'], cast['fish_exp'])
    fish = {key: cast[key] for key in ('fish_id', 'fish_len', 'fish_grade', 'fish_create_time')}
    game.dispatch({'api': 'FishingReqFishLandingSuccess', **fish})
    sold = game.dispatch({'api': 'FishingReqFishReward2', 'map_id': 'M_9991_01',
                          'reward_action': 2, **fish})['res']
    assert (sold['gold'], sold['exp']) == (cast['fish_gold'], cast['fish_exp'])
    game.dispatch({'api': 'FishingReqLogin'})
    game.dispatch(dict(request, booster_big=.2, booster_rare=300, socket_rare=100))
    assert seen[-1]['big_bonus'] == .20 and seen[-1]['rarity_bonus'] == pytest.approx(.04)
    game.dispatch({'api': 'FishingReqLogin'})
    game.dispatch(dict(request, booster_big=0, booster_rare=0))
    assert seen[-1]['big_bonus'] == seen[-1]['rarity_bonus'] == 0


@pytest.mark.parametrize('length,lo,hi,minimum,maximum,expected', [
    (.2148,.2,.25,18,27,20), (.1844,.18,.23,21,31,21),
    (.1478,.12,.15,29,41,40), (.1095,.1,.12,46,61,53),
    (.0625,.06,.08,18,27,19), (.0815,.07,.09,113,150,134),
    (.3906,.32,.4,59,90,86), (.3442,.32,.4,59,90,68)])
def test_regional_price_matches_retained_official_pre_booster_rewards(length,lo,hi,minimum,maximum,expected):
    assert regional_gold({'m5':lo,'m6':hi,'m23':minimum,'m24':maximum}, f32(length), 99999)==expected


def test_ordinary_sizes_stay_in_original_range_without_unconditional_double_size(tmp_path):
    content,_=selector(tmp_path)
    bait={'m33':0,'m34':0,'m35':0,'m36':1}
    for seed in range(50):
        selected=content.descriptor('M_9991_01',bait,random.Random(seed))
        assert f32(.04)<=selected['fish_len']<=f32(.05)
        assert f32(.0475)<=selected['fish_len_for_hp']<=f32(.05)
        assert selected['fish_len']==f32(round(selected['fish_len_for_hp'],4))
    assert content.summary()['equipment_big_fish_size_modifiers_recovered'] is False


def test_regional_price_boundaries_and_invalid_source_ranges():
    row={'m5':.06,'m6':.08,'m23':18,'m24':27}
    assert regional_gold(row,f32(.06),99999)==18
    assert regional_gold(row,f32(.08),99999)==27
    assert 27 < regional_gold(row,.12,99999) < regional_gold(row,.32,99999) < 27*1.5
    with pytest.raises(ValueError):regional_gold(dict(row,m24=17),.07,20)
    assert regional_gold({'m5':.06,'m6':.08},.07,20)==20
