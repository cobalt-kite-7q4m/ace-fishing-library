from dataclasses import asdict
import pytest
from ace_local.profile import LocalProfile
from ace_local.aquarium import purchase
from ace_local.aquarium import growth
from ace_local.profile import LocalAquariumFish
from datetime import datetime


def content():
    return {f'Aq_0002_0{n}': {'m2': f'Aq_0002_0{n}', 'm3': 10 + (n - 1) * 2,
                             'm7': 'Aq_0002_01', 'm8': True} for n in range(1, 7)}


def test_buy_expand_retry_and_restart_preserve_original_capacity_and_balances(tmp_path):
    profile = LocalProfile(gold=1000, cash=10)
    req = {'action': 'BUY_AQUA', 'aqua_id': 'Aq_0002_01', 'aqua_upgrade': 1}
    purchase(profile, req, 'a' * 64, content())
    assert len(profile.aquariums) == 1 and profile.aquariums[0].capacity == 10
    purchase(profile, req, 'a' * 64, content())
    req.update(action='BUY_AQUASLOT', aqua_upgrade=2, aqua_size=12)
    reply = purchase(profile, req, 'b' * 64, content())
    assert reply['res']['aqua_size'] == profile.aquariums[0].capacity == 12
    assert (profile.gold, profile.cash) == (1000, 10)
    path = tmp_path / 'profile.json'
    profile.save(path)
    reopened = LocalProfile.load(path)
    assert purchase(reopened, req, 'b' * 64, content()) == reply
    assert len(reopened.aquariums) == 1 and reopened.aquariums[0].upgrade == 2
    purchase(reopened, dict(req, aqua_upgrade=3, aqua_size=14), 'c' * 64, content())
    purchase(reopened, dict(req, aqua_upgrade=4, aqua_size=16), 'd' * 64, content())
    reopened.gold += 25
    reopened.save(path)
    reopened = LocalProfile.load(path)

    retry = purchase(reopened, req, 'b' * 64, content())
    assert retry['res'] == dict(reply['res'], aqua_upgrade=4, aqua_size=16, gold=1025)
    tank = reopened.aquariums[0]
    assert (tank.upgrade, tank.capacity, reopened.gold) == (4, 16, 1025)


def test_expansion_rejects_unowned_skipped_forged_and_excessive_upgrades_atomically():
    profile = LocalProfile()
    req = {'action': 'BUY_AQUASLOT', 'aqua_id': 'Aq_0002_01', 'aqua_upgrade': 2}
    with pytest.raises(ValueError): purchase(profile, req, None, content())
    purchase(profile, dict(req, action='BUY_AQUA', aqua_upgrade=1), None, content())
    before = asdict(profile)
    for bad in [dict(req, aqua_upgrade=3), dict(req, aqua_size=999), dict(req, aqua_upgrade=True),
                dict(req, aqua_id='Aq_9999_01')]:
        with pytest.raises(ValueError): purchase(profile, bad, None, content())
        assert asdict(profile) == before
    for n in range(2, 7): purchase(profile, dict(req, aqua_upgrade=n), None, content())
    assert profile.aquariums[0].capacity == 20
    with pytest.raises(ValueError): purchase(profile, dict(req, aqua_upgrade=7), None, content())


def test_growth_uses_owned_aquarium_upgrade_factors_instead_of_base_variant():
    fish = LocalAquariumFish(1, 'Aq_0007_01', 'Fi_0001_01', 'M_0001_01', .08,
                             1, 100, '20261101000000')
    definitions = {'fish': {fish.fish_id: {'m48': 10, 'm49': 2, 'm51': 10}},
                   'aquariums': {'Aq_0007_01': {'m9': 1.0, 'm10': 1.0},
                                 'Aq_0007_03': {'m9': 1.5, 'm10': 1.0}},
                   'upgrades': {'Aq_0007_01': 3}}
    assert growth(fish, definitions, datetime(2026, 11, 1, 0, 10)) == (900, 115, False)
