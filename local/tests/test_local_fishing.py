from copy import deepcopy
import json

import pytest

from ace_local.backend import LocalBackend
from ace_local.packet_v5 import decode_response_frame, request_frame
from ace_local.profile import LocalProfile
from ace_local.profile import LocalCatch, LocalAquarium
from ace_local.profile import LocalItem


FISH = {'result': {'code': 100, 'message': ''}, 'res': {
    'fish_id': 'Fi_0002_01', 'fish_len': .08, 'fish_grade': 4,
    'fish_gold': 40, 'fish_exp': 8, 'energy': 0, 'energy_left_time': 300,
}}
CAST = {'api': 'FishingReqFish2', 'map_id': 'M_0001_01'}
LAND = {'api': 'FishingReqFishLandingSuccess', 'fish_id': 'Fi_0002_01', 'fish_len': .08}
SELL = {'api': 'FishingReqFishReward2', 'map_id': 'M_0001_01', 'fish_id': 'Fi_0002_01',
        'fish_len': .08, 'fish_grade': 4, 'reward_action': 2, 'fish_time': 3.333496,
        'add_gold': 9999999, 'add_exp': 9999999}


def backend(tmp_path):
    folder = tmp_path / 'reference'
    folder.mkdir(exist_ok=True)
    (folder / 'FishingReqFish2.json').write_text(json.dumps(FISH), encoding='utf8')
    return LocalBackend(tmp_path / 'save.json', {}, '123', '456', {'reference_folder': str(folder)})


def test_catch_sell_is_atomic_durable_and_retries_do_not_duplicate_rewards(tmp_path):
    game = backend(tmp_path)
    first = game.dispatch(CAST)['res']
    assert first['fish_id'] == 'Fi_0002_01'
    assert (first['energy'], first['energy_left_time']) == (15, 0)
    game.dispatch(CAST)  # retrying a cast must not create another fish
    assert LocalProfile.load(game.path).next_cast_id == 2
    game.dispatch(LAND)
    game.dispatch(LAND)
    expected = game.dispatch(SELL)
    assert expected['res']['gold'] == 40  # client-supplied reward amounts ignored
    assert expected['res']['exp'] == 8
    game = backend(tmp_path)
    assert game.dispatch(SELL) == expected
    saved = LocalProfile.load(game.path)
    assert (saved.gold, saved.experience, len(saved.catches)) == (40, 8, 1)
    assert saved.caught_count == 1
    assert saved.catches[0].status == 'sold'
    game.dispatch(CAST)
    assert game.dispatch(SELL) == expected  # late retry while next fish is fighting
    game.dispatch(LAND)
    # Distinct local casts can have the same measured duration/size.
    assert game.dispatch(SELL)['res']['gold'] == 80
    assert len(LocalProfile.load(game.path).catches) == 2


@pytest.mark.parametrize('action', [1, 2])
def test_delayed_packet_does_not_settle_the_next_identical_landed_fish(tmp_path, action):
    game = backend(tmp_path)
    payload = json.dumps(dict(SELL, reward_action=action, aqua_id='Aq_0001_01', aqua_maxsize=5)).encode()
    packet_options = {'simple': False, 'first': False, 'duid': 'TEST', 'user_uid': '1', 'user_did': '2'}
    first_frame = request_frame(payload, '456', 321, **packet_options)
    next_frame = request_frame(payload, '456', 654, **packet_options)

    game.dispatch(CAST)
    game.dispatch(LAND)
    first = json.loads(decode_response_frame(game.handle_frame(first_frame), '456').payload)
    assert first['res']['exp'] == 8
    game.dispatch(CAST)
    game.dispatch(LAND)

    game = backend(tmp_path)
    assert json.loads(decode_response_frame(game.handle_frame(first_frame), '456').payload) == first
    saved = LocalProfile.load(game.path)
    assert saved.current_cast.status == 'landed' and len(saved.catches) == 1
    assert saved.experience == 8
    second = json.loads(decode_response_frame(game.handle_frame(next_frame), '456').payload)
    saved = LocalProfile.load(game.path)
    assert second['res']['exp'] == 16 and len(saved.catches) == 2
    if action == 1:
        assert len(saved.aquarium_fish) == 2
        assert first['res']['aquafish_uid'] != second['res']['aquafish_uid']
    else:
        assert saved.gold == 80
    game.set_resources({'cash': 7})
    game = backend(tmp_path)
    before = game.path.read_bytes()
    replay = json.loads(decode_response_frame(game.handle_frame(first_frame), '456').payload)
    assert replay == {**first, 'res': dict(first['res'], gold=saved.gold, exp=saved.experience, cash=7)}
    assert game.path.read_bytes() == before


def test_relogin_keeps_landed_fish_and_timestamp_recovers_the_right_one(tmp_path, monkeypatch):
    monkeypatch.setattr('ace_local.fishing.time', lambda: 1780000000)
    game = backend(tmp_path)
    first_time = game.dispatch(CAST)['res']['fish_create_time']
    game.dispatch(LAND)

    game = backend(tmp_path)
    for _ in range(2):
        login = game.dispatch({'api': 'FishingReqLogin'})['res']
        assert (login['gold'], login['exp']) == (0, 0)
    saved = LocalProfile.load(game.path)
    assert saved.current_cast is None and [c.cast_id for c in saved.pending_landings] == [1]

    second_time = game.dispatch(CAST)['res']['fish_create_time']
    assert second_time == first_time + 1
    game.dispatch(LAND)
    before = game.path.read_bytes()
    with pytest.raises(ValueError, match='unique landed fish'):
        game.dispatch(SELL)
    with pytest.raises(ValueError, match='Land the active local fish'):
        game.dispatch(dict(SELL, fish_create_time=second_time + 10))
    assert game.path.read_bytes() == before

    keep = dict(SELL, fish_create_time=first_time, reward_action=1, aqua_id='Aq_0001_01', aqua_maxsize=5)
    kept = game.dispatch(keep, request_key='a' * 64)
    game = backend(tmp_path)
    assert game.dispatch(keep, request_key='b' * 64) == kept
    assert game.profile.current_cast.cast_id == 2 and game.profile.current_cast.status == 'landed'
    assert [(fish.uid, fish.fish_id) for fish in game.profile.aquarium_fish] == [
        (kept['res']['aquafish_uid'], 'Fi_0002_01')]
    assert game.profile.pending_landings == []

    sold = game.dispatch(dict(SELL, fish_create_time=second_time))['res']
    saved = LocalProfile.load(game.path)
    assert (sold['gold'], sold['exp']) == (40, 16)
    assert [(catch.cast_id, catch.status) for catch in saved.catches] == [(1, 'stored'), (2, 'sold')]


def test_previous_save_can_recover_a_landing_with_an_old_wire_timestamp(tmp_path):
    game = backend(tmp_path)
    first_time = game.dispatch(CAST)['res']['fish_create_time']
    game.dispatch(LAND)
    legacy = json.loads(game.path.read_text(encoding='utf-8'))
    legacy.pop('pending_landings')
    legacy['current_cast'].pop('creation_time_sent')
    game.path.write_text(json.dumps(legacy), encoding='utf-8')
    game = backend(tmp_path)
    game.dispatch({'api': 'FishingReqLogin'})
    first = game.dispatch(dict(SELL, fish_create_time=first_time - 1000))
    assert first['res']['gold'] == 40

    time_now = game.dispatch(CAST)['res']['fish_create_time']
    game.dispatch(LAND)
    game.dispatch({'api': 'FishingReqLogin'})
    second = game.dispatch(dict(SELL, fish_create_time=time_now))
    assert second['res']['gold'] == 80 and second['res']['exp'] == 16


def test_hp_calculation_length_is_independent_durable_and_backwards_compatible(tmp_path):
    game = backend(tmp_path)
    value = json.loads((tmp_path / 'reference/FishingReqFish2.json').read_text(encoding='utf8'))
    value['res']['fish_len_for_hp'] = .07843137
    (tmp_path / 'reference/FishingReqFish2.json').write_text(json.dumps(value), encoding='utf8')
    reply = game.dispatch(CAST)['res']
    assert reply['fish_len'] == .08 and reply['fish_len_for_hp'] == .07843137
    restarted = backend(tmp_path)
    # The fixture may change, but a retried cast keeps its selected HP input.
    assert restarted.dispatch(CAST)['res']['fish_len_for_hp'] == .07843137
    old = json.loads(game.path.read_text(encoding='utf8'))
    old['current_cast'].pop('hp_length')
    game.path.write_text(json.dumps(old), encoding='utf8')
    assert restarted.dispatch(CAST)['res']['fish_len_for_hp'] == .08


def test_failed_or_mismatched_fish_cannot_award_and_old_profiles_migrate(tmp_path):
    game = backend(tmp_path)
    game.dispatch(CAST)
    before = game.path.read_bytes()
    with pytest.raises(ValueError):
        game.dispatch(SELL)
    assert game.path.read_bytes() == before
    game.dispatch(LAND)
    before = game.path.read_bytes()
    bad = deepcopy(SELL)
    bad['fish_id'] = 'Fi_9999_99'
    with pytest.raises(ValueError):
        game.dispatch(bad)
    assert game.path.read_bytes() == before
    game.dispatch(SELL)
    game.dispatch(CAST)
    game.dispatch({'api': 'fighting_fail', 'map_id': 'M_0001_01', 'fish_id': 'Fi_0002_01', 'fish_len': .08})
    failed_sell = dict(SELL, fish_time=4.2)
    with pytest.raises(ValueError):
        game.dispatch(failed_sell)
    assert LocalProfile.load(game.path).gold == 40
    data = json.loads(game.path.read_text(encoding='utf8'))
    data.pop('caught_count')
    game.path.write_text(json.dumps(data), encoding='utf8')
    assert LocalProfile.load(game.path).caught_count == 1
    for key in ('current_cast', 'next_cast_id', 'catches'):
        data.pop(key)
    game.path.write_text(json.dumps(data), encoding='utf8')
    assert LocalProfile.load(game.path).current_cast is None


def test_original_formatted_failure_length_is_accepted_without_hiding_mismatches(tmp_path):
    game=backend(tmp_path)
    profile=LocalProfile.load(game.path)
    profile.current_cast=LocalCatch(1,'M_0014_03','Fi_0839_01',.7789437174797058,2,100,20)
    profile.next_cast_id=2
    profile.save(game.path)
    request={'api':'fighting_fail','map_id':'M_0014_03','fish_id':'Fi_0839_01',
             'fish_len':'0.7789','reason':'TensionHigh'}
    game.dispatch(request)
    assert LocalProfile.load(game.path).current_cast.status=='failed'
    profile.current_cast.status='fighting'
    profile.save(game.path)
    with pytest.raises(ValueError):game.dispatch(dict(request,fish_len='0.77'))
    assert LocalProfile.load(game.path).current_cast.status=='fighting'


def test_retry_resumes_the_same_fish_and_ignores_delayed_failure(tmp_path):
    game = backend(tmp_path)
    game.set_resources({'cash': 12})
    original = game.dispatch(dict(CAST, night=True))['res']
    failure = {'api': 'fighting_fail', 'map_id': CAST['map_id'], 'fish_id': original['fish_id'],
               'fish_len': '0.0800', 'retry_count': 0}
    retry = {'api': 'FishingReqBuyCashItem', 'action': 'RETRY',
             'item_id': original['fish_id'], 'cash_price': 7}
    game.dispatch(failure)
    with pytest.raises(ValueError, match='current local fish'):
        game.dispatch(dict(retry, item_id='Fi_9999_01'))
    result = game.dispatch(retry, request_key='1' * 64)
    assert result['res']['cash'] == 12 and result['res']['add_cash'] == 0

    game = backend(tmp_path)
    assert game.dispatch(retry, request_key='1' * 64) == result
    game.dispatch(failure)
    saved = LocalProfile.load(game.path)
    assert saved.current_cast.status == 'fighting' and saved.current_cast.retry_count == 1
    assert game.dispatch(CAST)['res'] == original

    game.dispatch(dict(failure, retry_count=1))
    game.dispatch(retry, request_key='2' * 64)
    game.dispatch(LAND)
    assert game.dispatch(SELL)['res']['add_gold'] == original['fish_gold']
    game = backend(tmp_path)
    saved = game.profile
    assert (saved.cash, saved.gold, saved.experience) == (12, 40, 8)
    assert saved.catches[0].retry_count == 2 and saved.catches[0].status == 'sold'
    with pytest.raises(ValueError, match='current local fish'):
        game.dispatch(retry, request_key='3' * 64)

    game.dispatch(CAST)
    assert game.dispatch(retry, request_key='1' * 64) == result
    assert game.profile.current_cast.retry_count == 0
    game.dispatch(retry, request_key='4' * 64)
    game.dispatch(failure)
    assert game.profile.current_cast.status == 'fighting' and game.profile.current_cast.retry_count == 1


def test_replayed_landing_and_failure_cannot_change_the_next_identical_cast(tmp_path):
    game = backend(tmp_path)
    failure = {'api': 'fighting_fail', 'map_id': CAST['map_id'], 'fish_id': 'Fi_0002_01',
               'fish_len': '0.0800', 'retry_count': 0}
    retry = {'api': 'FishingReqBuyCashItem', 'action': 'RETRY', 'item_id': 'Fi_0002_01'}
    landing = {'api': 'FishingReqFishLandingSuccess'}

    def frame(payload, sequence, simple=False):
        return request_frame(json.dumps(payload).encode(), '123' if simple else '456', sequence,
                             simple=simple, first=False, duid='TEST', user_uid='1', user_did='2')

    def send(payload, simple=False):
        return json.loads(decode_response_frame(game.handle_frame(payload), '123' if simple else '456').payload)

    old_failure = frame(failure, 31, simple=True)
    old_landing = frame(landing, 32)
    first = game.dispatch(CAST)['res']
    assert send(old_failure, simple=True)['code'] == 100
    game.dispatch(retry)
    assert send(old_landing)['result']['code'] == 100
    assert game.dispatch(SELL)['res']['exp'] == 8
    second = game.dispatch(CAST)['res']
    assert second['fish_create_time'] > first['fish_create_time']

    game = backend(tmp_path)
    assert send(old_landing)['result']['code'] == 100
    assert send(old_failure, simple=True)['code'] == 100
    assert game.profile.current_cast.status == 'fighting'
    assert game.profile.current_cast.retry_count == 0
    assert game.profile.caught_count == 1
    with pytest.raises(ValueError, match='different local cast'):
        game.dispatch(dict(LAND, fish_create_time=first['fish_create_time']))

    assert send(frame(failure, 41, simple=True), simple=True)['code'] == 100
    assert game.profile.current_cast.status == 'failed'
    game.dispatch(retry)
    assert send(frame(landing, 42))['result']['code'] == 100
    assert game.dispatch(SELL)['res']['exp'] == 16
    assert game.profile.caught_count == 2


def test_aquarium_storage_is_atomic_durable_and_idempotent(tmp_path):
    game = backend(tmp_path)
    keep = dict(SELL, reward_action=1, aqua_id='Aq_0001_01', aqua_maxsize=5)
    game.dispatch(CAST)
    game.dispatch(LAND)
    reply = game.dispatch(keep)
    assert reply['res']['reward_action'] == 1
    uid = reply['res']['aquafish_uid']
    assert uid > 0 and reply['res']['gold'] == 0 and reply['res']['exp'] == 8
    game = backend(tmp_path)
    assert game.dispatch(keep) == reply
    saved = LocalProfile.load(game.path)
    assert len(saved.aquarium_fish) == 1
    fish = saved.aquarium_fish[0]
    assert (fish.uid, fish.aquarium_id, fish.fish_id, fish.length, fish.grade) == (uid, 'Aq_0001_01', 'Fi_0002_01', .08, 4)
    assert saved.catches[0].status == 'stored'
    before = game.path.read_bytes()
    with pytest.raises(ValueError):
        game.dispatch(SELL)  # The same landed fish cannot also be sold.
    assert game.path.read_bytes() == before
    game.dispatch(CAST)
    assert game.dispatch(keep) == reply  # A delayed retry must not claim the new cast.
    game.dispatch(LAND)
    reply2 = game.dispatch(dict(keep, fish_time=5.0))
    assert reply2['res']['aquafish_uid'] != uid
    assert len(LocalProfile.load(game.path).aquarium_fish) == 2


def test_aquarium_full_or_invalid_destination_does_not_consume_catch(tmp_path):
    game = backend(tmp_path)
    profile = LocalProfile.load(game.path)
    profile.aquariums = [LocalAquarium('Aq_0001_01', 1, 1)]
    profile.save(game.path)
    keep = dict(SELL, reward_action=1, aqua_id='Aq_0001_01', aqua_maxsize=1)
    game.dispatch(CAST)
    game.dispatch(LAND)
    game.dispatch(keep)
    game.dispatch(CAST)
    game.dispatch(LAND)
    before = game.path.read_bytes()
    for bad in [dict(keep, fish_time=5), dict(keep, aqua_id='Gq_0001_01'), dict(keep, aqua_maxsize=True),
                dict(keep, aqua_maxsize=999, fish_time=5), dict(keep, aqua_id='Aq_0002_01')]:
        with pytest.raises(ValueError):
            game.dispatch(bad)
        assert game.path.read_bytes() == before
    game.dispatch(dict(SELL, fish_time=5))
    saved = LocalProfile.load(game.path)
    assert (saved.gold, saved.experience, len(saved.aquarium_fish)) == (40, 16, 1)


def test_cast_uses_owned_unlimited_counts_and_rejects_missing_inventory_atomically(tmp_path):
    game = backend(tmp_path)
    profile = LocalProfile.load(game.path)
    profile.items = [LocalItem('Ro_1000_01', 1, 90), LocalItem('Re_1000_01', 2, 90),
                     LocalItem('Li_1000_01', 3, 10000), LocalItem('Ba_3001_01', 4, 9999),
                     LocalItem('Ie_0101_01', 5, 10)]
    profile.equipment = {'equip_rod_uid': 1, 'equip_reel_uid': 2, 'equip_line_uid': 3,
                         'equip_lure_uid': 4, 'equip_booster1_uid': 5}
    profile.next_item_uid = 6
    profile.save(game.path)
    request = dict(CAST, equip_rod_uid=1, equip_reel_uid=2, equip_line_uid=3, equip_lure_uid=4)
    before = game.path.read_bytes()
    with pytest.raises(ValueError): game.dispatch(dict(request, equip_lure_uid=999))
    with pytest.raises(ValueError): game.dispatch(dict(request, equip_lure_uid=True))
    with pytest.raises(ValueError): game.dispatch(dict(request, equip_rod_uid=4))
    assert game.path.read_bytes() == before
    reply = game.dispatch(request)['res']
    assert reply['list_equip_item'] == [{'uid': 1, 'count': 90}, {'uid': 2, 'count': 90},
                                      {'uid': 3, 'count': 10000}, {'uid': 4, 'count': 9999}, {'uid': 5, 'count': 10}]
    assert backend(tmp_path).dispatch(CAST)['res']['list_equip_item'] == reply['list_equip_item']
    cleared = game.dispatch(dict(CAST, equip_line_uid=-2, equip_booster_uid_1=0))['res']['list_equip_item']
    assert [item['uid'] for item in cleared] == [1, 2, 4]
    assert [i.count for i in LocalProfile.load(game.path).items] == [90, 90, 10000, 9999, 10]


def test_native_default_tackle_sentinels_use_their_own_slots(tmp_path):
    game = backend(tmp_path)
    profile = LocalProfile.load(game.path)
    profile.items = [LocalItem('Li_1000_01', 1, 7)]
    profile.next_item_uid = 2
    profile.save(game.path)
    game.dispatch({'api': 'equip_change', 'equip_line_uid': 1})
    starter = {'equip_rod_uid': -1, 'equip_line_uid': -2, 'equip_lure_uid': -3, 'equip_reel_uid': -4}
    game.dispatch({'api': 'equip_change', **starter})
    assert LocalProfile.load(game.path).equipment == dict.fromkeys(starter, 0)
    request = dict(CAST, **starter)
    before = game.path.read_bytes()
    for bad in (dict(request, equip_lure_uid=-2), dict(request, equip_line_uid=-3),
                dict(request, equip_line_uid=-2.0)):
        with pytest.raises(ValueError):
            game.dispatch(bad)
    assert game.path.read_bytes() == before
    reply = game.dispatch(request)
    assert reply['res']['list_equip_item'] == []
    assert backend(tmp_path).dispatch(request) == reply
    game.dispatch(LAND)
    assert game.dispatch(SELL)['res']['add_gold'] == 40
    assert LocalProfile.load(game.path).items[0].count == 7


def test_cast_record_snapshot_survives_landing_and_same_cast_retry(tmp_path):
    game = backend(tmp_path)
    profile = LocalProfile.load(game.path)
    profile.fish_records['Fi_0002_01'] = {'fish_id': 'Fi_0002_01', 'fish_len': .07,
                                        'date': '20260101000000'}
    profile.save(game.path)
    first = game.dispatch(CAST)['res']
    assert first['myold_fish_len'] == .07 and first['myold_fish_left_time'] > 0
    assert first['stamp_record'] is True and first['stamp_new'] is False
    game.dispatch(LAND)
    assert LocalProfile.load(game.path).fish_records['Fi_0002_01']['fish_len'] == .08
    retry = game.dispatch(CAST)['res']
    assert retry['myold_fish_len'] == .07 and retry['stamp_record'] is True
    assert LocalProfile.load(game.path).current_cast.previous_best_length == .07


def test_hidden_and_new_species_flags_follow_selected_fish(tmp_path):
    game = backend(tmp_path)
    data = deepcopy(FISH)
    data['res'].update(fish_id='Hf_0364_01', stamp_hidden=False, stamp_new=False, stamp_record=True)
    (tmp_path / 'reference/FishingReqFish2.json').write_text(json.dumps(data), encoding='utf8')
    reply = game.dispatch(CAST)['res']
    assert reply['stamp_hidden'] is True and reply['stamp_new'] is True
    assert reply['stamp_record'] is False and reply['myold_fish_len'] == 0
