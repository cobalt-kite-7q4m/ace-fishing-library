import json
import random

import pytest

from ace_local.profile import LocalItem, LocalPearl, LocalProfile
from ace_local.regions import display_length, f32
from ace_local.size_modifiers import SizeModifiers, map_size_key


def values(tmp_path):
    path = tmp_path / 'source-options.json'
    path.write_text(json.dumps({
        'RodOptionData': [{'m1': k, 'm2': .02, 'm3': .008, 'm6': .002}
                          for k in ('B_', 'M2', 'A1')]
                         + [{'m1': k, 'm2': v, 'm3': 0, 'm6': 0}
                            for k, v in (('G_', .25), ('X_', .50))],
        'RandomJewelleryData': [{'m1': 'M2', 'm3': 2}, {'m1': 'B_', 'm3': 2}, {'m1': 'X_', 'm3': 2}],
        'JewelleryProbability01Data': [{'m1': 3, 'm2': .03, 'm3': .011}],
        'JewelleryUpgProbabilityData': [{'m1': 'M2', **{'m'+str(i+1): .003*i for i in range(1, 11)}}],
    }), encoding='utf8')
    return SizeModifiers([path])


def test_only_equipped_options_and_region_matched_pearls_affect_size(tmp_path):
    source = values(tmp_path)
    profile = LocalProfile(items=[
        LocalItem('Ro_0025_01', 11, attributes='B_0/M25/A12/', socket_uids=[21]),
        LocalItem('Re_0002_01', 12, attributes='B_1/'),
        LocalItem('Ro_9999_01', 13, attributes='B_999/'),
    ], pearls=[LocalPearl('Je_1001_01', 21, attributes='M23')])
    request = {'equip_rod_uid': 11, 'equip_reel_uid': 12}
    common = f32(f32(.02) + f32(f32(.02) + f32(f32(.008) * f32(1))))
    assert source.equipment_bonus(profile, request, 'M_0001_01') == common
    assert source.equipment_bonus(profile, request, 'M_0002_01') > common
    assert source.equipment_bonus(profile, request, 'M_0011_01') > common
    # The regional options have different ranks and a pearl applies only in M2.
    assert source.equipment_bonus(profile, request, 'M_0002_01') != source.equipment_bonus(profile, request, 'M_0011_01')
    assert map_size_key('M_0010_01') == 'A0'
    assert map_size_key('M_0014_03') == 'A4'
    assert map_size_key('M_0015_01') is None


def test_infinite_upgrade_uses_its_own_source_coefficient_and_rod_tokens_are_terminated(tmp_path):
    source = values(tmp_path)
    ordinary = source.rod_value('B_', 5, 10)
    assert source.rod_value('B_', 5, 0) == ordinary
    assert source.rod_value('B_', 5, 12) == f32(ordinary + f32(f32(.002) * f32(2)))
    p = LocalProfile(items=[LocalItem('Ro_0025_01', 11, attributes='B_0')])
    assert source.equipment_bonus(p, {'equip_rod_uid': 11}, 'M_0001_01') == 0
    p.items[0].attributes = 'B_bad/B_-1/B_2147483648/B_0/'
    assert source.equipment_bonus(p, {'equip_rod_uid': 11}, 'M_0001_01') == f32(.02)


def test_display_bonus_does_not_scale_the_sampled_hp_input(tmp_path):
    from test_local_regions import selector
    content, _ = selector(tmp_path)
    base = content.descriptor('M_9991_01', rng=random.Random(40))
    boosted = content.descriptor('M_9991_01', rng=random.Random(40), size_bonus=.25)
    assert boosted['fish_id'] == base['fish_id']
    assert boosted['fish_len_for_hp'] == base['fish_len_for_hp']
    assert boosted['fish_len'] >= display_length(base['fish_len_for_hp'], .25)
    assert boosted['fish_len'] > base['fish_len']
    for invalid in (-.01, float('inf'), float('nan'), True):
        with pytest.raises(ValueError):
            display_length(.5, invalid)


def test_pearl_extra_upgrade_selects_one_source_entry_and_only_in_its_region(tmp_path):
    source = values(tmp_path)
    pearl = LocalPearl('Je_1001_01', 21, attributes='M23', extra_attributes='M210')
    profile = LocalProfile(items=[LocalItem('Ro_0025_01', 11, socket_uids=[21])], pearls=[pearl])
    request = {'equip_rod_uid': 11}
    assert source.equipment_bonus(profile, request, 'M_0002_01') == f32(f32(.011)+f32(.03))
    assert source.equipment_bonus(profile, request, 'M_0001_01') == 0
    pearl.extra_attributes = 'M211'
    with pytest.raises(ValueError):
        source.equipment_bonus(profile, request, 'M_0002_01')


def test_pearl_extra_options_require_same_position_and_key(tmp_path):
    source = values(tmp_path)
    assert list(source.pearl_options('/D_3//M23/', '/D_1//M26/')) == [('D_', 3, 1), ('M2', 3, 6)]
    assert list(source.pearl_options('D_3/M23', 'M26/D_1')) == [('D_', 3, 0), ('M2', 3, 0)]
    assert list(source.pearl_options('bad/M23', 'M26')) == [('M2', 3, 0)]
    assert list(source.pearl_options('M20/M23', 'M26/M22')) == [('M2', 3, 2)]


def test_regional_cast_uses_source_equipment_bonus_and_retry_does_not_rescale(tmp_path):
    from test_local_regions import selector
    from ace_local.backend import LocalBackend
    _, config = selector(tmp_path)
    source = values(tmp_path)
    reference = tmp_path / 'reference'
    reference.mkdir()
    (reference / 'FishingReqFish2.json').write_text(json.dumps({'res': {
        'fish_id': 'Fi_0002_01', 'fish_len': .08, 'fish_grade': 4, 'fish_gold': 40, 'fish_exp': 8,
    }}), encoding='utf8')
    game = LocalBackend(tmp_path / 'profile.json', {}, '123', '456', {
        'regional_fish': config, 'reference_folder': str(reference),
    })
    game.size_modifiers = source
    game.profile.items = [LocalItem('Ro_0025_01', 11, attributes='B_5/G_0/X_0/', socket_uids=[12])]
    game.profile.pearls = [LocalPearl('Je_1001_01', 12, grade=1, attributes='X_3')]
    game.profile.next_item_uid = 13
    game.profile.save(game.path)
    request = {'api': 'FishingReqFish2', 'map_id': 'M_9991_01', 'equip_rod_uid': 11}
    cast = game.dispatch(request)['res']
    bonus = source.rod_value('B_', 5)
    assert cast['fish_len'] >= display_length(cast['fish_len_for_hp'], bonus)
    assert cast['fish_gold'] == 50 and cast['booster_before_gold'] == 40
    assert cast['fish_exp'] == 12 and cast['booster_before_exp'] == 8
    assert source.reward_bonuses(game.profile, request) == (.25, f32(.50 + f32(.011)))
    game.profile.items[0].attributes = ''
    game.profile.save(game.path)
    assert game.dispatch(request)['res'] == cast
