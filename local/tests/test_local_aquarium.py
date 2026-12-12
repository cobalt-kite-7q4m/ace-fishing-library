from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timedelta
import json

import pytest

from ace_local.backend import LocalBackend
from ace_local.profile import LocalAquarium, LocalAquariumFish, LocalProfile
from ace_local.protocol import login_payload
from ace_local import aquarium


def native_snapshot():
    return {'source': 'owned_android_local_native_save', 'client_version': '10.3.1',
            'aquariums': [asdict(LocalAquarium('Aq_0001_01', 6, 20))],
            'fish': [asdict(LocalAquariumFish(500, 'Aq_0001_01', 'Fi_0002_01', 'M_0001_01', .08,
                                            4, 40, '20261031210000', stamp_newfish=True))]}


def test_snapshot_merge_preserves_new_catches_and_is_durable_and_not_replayed(tmp_path):
    profile = LocalProfile(main_aquarium_id='Aq_0001_01')
    profile.aquarium_fish.append(LocalAquariumFish(9000000000000, 'Aq_0001_01', 'Fi_0003_01', 'M_0001_01',
                                                 .1, 3, 50, '20261031210100'))
    profile.next_aqua_fish_uid += 1
    snapshot = native_snapshot()
    assert profile.merge_aquarium_snapshot(snapshot)
    assert {f.uid for f in profile.aquarium_fish} == {500, 9000000000000}
    path = tmp_path / 'profile.json'
    profile.save(path)
    reopened = LocalProfile.load(path)
    assert not reopened.merge_aquarium_snapshot(snapshot)
    wire = login_payload(reopened)['m15']
    assert wire[0]['m4'] == 6 and len(wire[0]['m2']) == 2
    fish = next(f for f in wire[0]['m2'] if f['m9'] == 500)
    assert fish['m13'] is False and fish['m16'] is True and fish['m20'] == 4
    # A consumed snapshot must not resurrect a subsequently removed fish.
    reopened.aquarium_fish = [f for f in reopened.aquarium_fish if f.uid != 500]
    assert not reopened.merge_aquarium_snapshot(snapshot)
    assert len(reopened.aquarium_fish) == 1


def test_invalid_or_conflicting_snapshot_leaves_profile_unchanged():
    profile = LocalProfile(main_aquarium_id='Aq_0001_01')
    snapshot = native_snapshot()
    assert profile.merge_aquarium_snapshot(snapshot)
    before = asdict(profile)
    for field, value in [('length', .2), ('aquarium_id', 'Aq_9999_01'), ('uid', -1)]:
        bad = deepcopy(snapshot)
        bad['fish'][0][field] = value
        with pytest.raises(ValueError):
            profile.merge_aquarium_snapshot(bad)
        assert asdict(profile) == before


def test_backend_reconciles_only_once_and_returns_native_aquarium_wire(tmp_path):
    reference = tmp_path / 'reference'
    reference.mkdir()
    (reference / '.native-aquarium-cache.json').write_text(json.dumps(native_snapshot()), encoding='utf8')
    profile = tmp_path / 'profile.json'
    game = LocalBackend(profile, {}, '123', '456', {'reference_folder': str(reference)})
    assert len(game.profile.aquarium_fish) == 1
    first = profile.read_bytes()
    game = LocalBackend(profile, {}, '123', '456', {'reference_folder': str(reference)})
    assert profile.read_bytes() == first
    assert game.protocol_payload(45)['m15'][0]['m2'][0]['m9'] == 500


def test_sync_live_rebuilds_from_saved_fish_instead_of_replaying_old_capture(tmp_path):
    reference = tmp_path / 'reference'
    reference.mkdir()
    (reference / '.native-aquarium-cache.json').write_text(json.dumps(native_snapshot()), encoding='utf8')
    stale = {'result': {'code': 100}, 'res': {'aquarium_list': [], 'aquafish_list': [{'fish_id': 'STALE'}]}}
    (reference / 'FishingReqSyncLive.json').write_text(json.dumps(stale), encoding='utf8')
    path = tmp_path / 'profile.json'
    game = LocalBackend(path, {}, '123', '456', {'reference_folder': str(reference)})
    saved = LocalProfile.load(path)
    saved.aquarium_fish.append(LocalAquariumFish(saved.next_aqua_fish_uid, 'Aq_0001_01', 'Fi_0003_01',
                                                'M_0001_01', .1, 3, 50, '20261031210100'))
    saved.next_aqua_fish_uid += 1
    saved.save(path)
    game = LocalBackend(path, {}, '123', '456', {'reference_folder': str(reference)})
    wire = game.dispatch({'api': 'FishingReqSyncLive'})['res']
    assert wire['aquarium_list'] == [{'aqua_id': 'Aq_0001_01', 'aqua_upgrade': 6}]
    assert {fish['fish_id'] for fish in wire['aquafish_list']} == {'Fi_0002_01', 'Fi_0003_01'}
    assert wire['aquafish_list'][0]['stamp_newfish'] is True
    assert wire['aquafish_list'][0]['aquafish_uid'] == 500
    original = json.loads((reference / 'FishingReqSyncLive.json').read_text(encoding='utf8'))
    assert original == stale


def test_sync_fish_times_are_elapsed_seconds_for_native_date_reconstruction():
    fish = LocalAquariumFish(500, 'Aq_0001_01', 'Fi_0002_01', 'M_0001_01', .08, 4, 40,
                             '20261031210000', moved='20261031210100')
    wire = fish.sync_wire(datetime(2026, 10, 31, 21, 3, 0))
    assert (wire['fish_aqua_time'], wire['fish_move_time']) == (180, 120)


def operation_profile():
    profile = LocalProfile(main_aquarium_id='Aq_0001_01', gold=100)
    profile.aquariums = [LocalAquarium('Aq_0001_01', 1, 10), LocalAquarium('Aq_0002_01', 1, 1)]
    profile.aquarium_fish = [LocalAquariumFish(500, 'Aq_0001_01', 'Fi_0002_01', 'M_0001_01',
                                             .08, 4, 40, '20261031210000', total_grow_gold=7)]
    return profile


def test_move_and_main_tank_persist_and_full_destination_is_atomic(tmp_path, monkeypatch):
    class Clock(datetime):
        current = datetime(2026, 10, 31, 21, 5)

        @classmethod
        def now(cls):
            return cls.current

    monkeypatch.setattr(aquarium, 'datetime', Clock)
    profile = operation_profile()
    request = {'api': 'FishingReqMoveAquaFish2', 'aquafish_uid': 500,
               'old_aqua_id': 'Aq_0001_01', 'aqua_id': 'Aq_0002_01'}
    reply = aquarium.transaction(profile, request, 'a' * 64)
    assert reply['res']['aquafish_time_list'][0]['aqua_id'] == 'Aq_0002_01'
    assert aquarium.transaction(profile, request, 'a' * 64) == reply
    Clock.current += timedelta(minutes=5)
    fresh = aquarium.transaction(profile, request, 'a' * 64)['res']['aquafish_time_list'][0]
    assert (fresh['fish_aqua_time'], fresh['fish_move_time']) == (600, 300)
    profile.shop_transactions['a' * 64]['res']['aquafish_time_list'].append({'aquafish_uid': 9999})
    repaired = aquarium.transaction(profile, request, 'a' * 64)
    assert [x['aquafish_uid'] for x in repaired['res']['aquafish_time_list']] == [500]
    assert aquarium.transaction(profile, request, None)['result']['code'] == 100
    profile.aquarium_fish.append(LocalAquariumFish(501, 'Aq_0001_01', 'Fi_0003_01', 'M_0001_01',
                                                  .1, 3, 50, '20261031210100'))
    repeated = aquarium.transaction(profile, request, None)
    assert [x['aquafish_uid'] for x in repeated['res']['aquafish_time_list']] == [500]
    before = asdict(profile)
    with pytest.raises(ValueError):
        aquarium.transaction(profile, dict(request, aquafish_uid=501), None)
    assert asdict(profile) == before
    aquarium.transaction(profile, {'api': 'FishingReqSetMainAqua', 'main_aqua_id': 'Aq_0002_01'}, None)
    path = tmp_path / 'profile.json'
    profile.save(path)
    reopened = LocalProfile.load(path)
    assert reopened.main_aquarium_id == 'Aq_0002_01'
    assert reopened.aquarium_fish[0].aquarium_id == 'Aq_0002_01'
    returned = dict(request, old_aqua_id='Aq_0002_01', aqua_id='Aq_0001_01')
    aquarium.transaction(reopened, returned, 'b' * 64)
    with pytest.raises(ValueError):
        aquarium.transaction(reopened, request, 'a' * 64)
    assert reopened.aquarium_fish[0].aquarium_id == 'Aq_0001_01'


def test_sale_uid_wire_rewards_once_and_new_snapshot_cannot_resurrect_sold_fish(tmp_path):
    profile = operation_profile()
    request = {'api': 'FishingReqSellAquaFish2', 'aqua_id': 'Aq_0001_01', 'aquafish_uid': 500}
    reply = aquarium.transaction(profile, request, 'a' * 64)
    assert reply['res']['sellfish_list'] == [500] and reply['res']['add_gold'] == 47
    assert profile.gold == 147 and not profile.aquarium_fish
    assert aquarium.transaction(profile, request, 'a' * 64) == reply
    assert aquarium.transaction(profile, request, 'b' * 64)['res']['add_gold'] == 0
    assert profile.gold == 147
    # A newly exported cache has another digest; the sold-UID tombstone still wins.
    snapshot = native_snapshot()
    snapshot['captured'] = 'later'
    assert profile.merge_aquarium_snapshot(snapshot)
    assert not profile.aquarium_fish
    path = tmp_path / 'profile.json'
    profile.save(path)
    reopened = LocalProfile.load(path)
    assert reopened.removed_aquarium_fish_uids == [500] and reopened.gold == 147
    reopened.gold += 25
    assert aquarium.transaction(reopened, request, 'a' * 64)['res'] == dict(reply['res'], gold=172)
    assert reopened.gold == 172 and not reopened.aquarium_fish


def test_bulk_sale_with_new_fish_is_a_new_action_and_unknown_growth_is_not_sell_all():
    profile = operation_profile()
    request = {'api': 'FishingReqSellAquaFish2', 'aqua_id': 'Aq_0001_01', 'aquafish_uid': 0}
    before = asdict(profile)
    with pytest.raises(ValueError):
        aquarium.transaction(profile, dict(request, max_fish_only=True), None)
    assert asdict(profile) == before
    aquarium.transaction(profile, request, None)
    profile.aquarium_fish.append(LocalAquariumFish(501, 'Aq_0001_01', 'Fi_0003_01', 'M_0001_01',
                                                  .1, 3, 50, '20261031210100'))
    assert aquarium.transaction(profile, request, None)['res']['sellfish_list'] == [501]


def test_original_growth_value_elapsed_time_and_move_checkpoint():
    profile = operation_profile()
    fish = profile.aquarium_fish[0]
    fish.gold, fish.grade = 82, 3
    definitions = {'fish': {fish.fish_id: {'m48': 10, 'm49': 2, 'm53': 18}},
                   'aquariums': {ident: {'m9': 1.0, 'm10': 1.0}
                                 for ident in ('Aq_0001_01', 'Aq_0002_01')}}
    assert aquarium.growth(fish, definitions, datetime(2026, 10, 31, 21, 5, 0)) == (300, 91, False)
    assert aquarium.growth(fish, definitions, datetime(2026, 11, 1)) == (1200, 118, True)
    aquarium.transaction(profile, {'api': 'FishingReqMoveAquaFish2', 'aquafish_uid': 500,
                                   'aqua_id': 'Aq_0002_01', 'old_aqua_id': 'Aq_0001_01'}, None, definitions)
    fish = profile.aquarium_fish[0]
    assert fish.total_grow_time == 1200 and fish.total_grow_gold == 36
    assert aquarium.growth(fish, definitions)[1:] == (118, True)
    reply = aquarium.transaction(profile, {'api': 'FishingReqSellAquaFish2', 'aquafish_uid': 500,
                                          'aqua_id': 'Aq_0002_01', 'max_fish_only': True}, None, definitions)
    assert reply['res']['add_gold'] == 118


def test_bulk_max_sale_excludes_immature_fish():
    profile = operation_profile()
    definitions = {'fish': {'Fi_0002_01': {'m48': 10, 'm49': 2, 'm54': 25}},
                   'aquariums': {'Aq_0001_01': {'m9': 1.0, 'm10': 1.0}}}
    fresh = deepcopy(profile.aquarium_fish[0])
    fresh.uid, fresh.created, fresh.moved = 501, datetime.now().strftime('%Y%m%d%H%M%S'), ''
    fresh.total_grow_time = fresh.total_grow_gold = 0
    profile.aquarium_fish.append(fresh)
    reply = aquarium.transaction(profile, {'api': 'FishingReqSellAquaFish2', 'aqua_id': 'Aq_0001_01',
                                          'max_fish_only': True}, None, definitions)
    assert reply['res']['sellfish_list'] == [500]
    assert [x.uid for x in profile.aquarium_fish] == [501]
