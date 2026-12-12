from dataclasses import FrozenInstanceError
import importlib.util
import json
from pathlib import Path
import random
import threading
import urllib.error
import urllib.request

import pytest

from ace_local import balance
from ace_local.backend import LocalBackend, UnsupportedAPI
from ace_local.profile import LocalProfile
from ace_local.regions import RegionalFish, regional_gold
from ace_local.rules import Ruleset
from ace_local.services import Service, Services, default_services, static_reply


def regional_config(tmp_path):
    rows = []
    for index, star in ((1, 1), (2, 5)):
        ident = f'Fi_990{index}_01'
        rows.append({'m2': ident, 'm18': 'feb_'+ident, 'm8': star, 'm16': 40,
                     'm62': .055, 'm63': .0585, 'm64': .0635, 'm65': .071,
                     'm66': .084, 'm67': .0985, 'm68': .1075})
        (tmp_path/(ident+'.unity3d')).write_bytes(b'fixture-model')
    fish, maps = tmp_path/'fish.json', tmp_path/'maps.json'
    fish.write_text(json.dumps({'FishData': rows, 'MapData': [
        {'m2': 'M_9901_01', 'm16': 'Fi_9902_01', 'm9': 1}]}))
    maps.write_text(json.dumps({'MapFishData': [
        {'m2': 'M_9901_01', 'm3': row['m2'], 'm5': .04, 'm6': .05, 'm23': 10, 'm24': 100}
        for row in rows]}))
    return {'fish_path': str(fish), 'map_fish_path': str(maps), 'asset_root': str(tmp_path)}


def test_default_rules_preserve_existing_math_and_roundtrip(tmp_path):
    rules = Ruleset()
    for bonus in (0, .1, .4, .8, 1.6, 2.4, 3.):
        assert balance.promotion_odds(bonus, rules=rules) == balance.promotion_odds(bonus)
    assert balance.star_weights(range(1, 6), .25, rules=rules) == balance.star_weights(range(1, 6), .25)
    path = tmp_path/'rules.json'
    path.write_text(json.dumps(rules.to_mapping()))
    assert Ruleset.load(path).info() == rules.info()
    with pytest.raises(FrozenInstanceError):
        rules.boss_chance = 1.
    mutable = [[0, [0]*7], [.4, [1]*7]]
    independent = Ruleset(size_curve=mutable)
    mutable[1][1][0] = 0
    assert independent.size_curve[1][1][0] == 1.


@pytest.mark.parametrize('values', [
    {'boss_chance': True}, {'boss_chance': 1.1}, {'rare_chance_cap': float('nan')},
    {'star_weights': [1, 2]}, {'star_weights': [1, 1, 1, 1, 0]},
    {'star_weights': [10**400]*5}, {'experience_hidden_factor': -1},
    {'oversize_price_cap': .9}, {'oversize_price_half_gain': 0},
    {'unknown_probability': .2},
    {'size_curve': [[0, [0]*7], [.4, [.5, .6, 0, 0, 0, 0, 0]]]},
    {'size_curve': [[0, [0]*7], [.4, [.9]*7], [.8, [.8]*7]]},
])
def test_invalid_rules_cannot_create_or_modify_progress(tmp_path, values):
    path = tmp_path/'rules.json'
    path.write_text(json.dumps({'schema_version': 1, 'values': values}))
    save = tmp_path/'progress.json'
    with pytest.raises(ValueError):
        LocalBackend(save, {}, '123', '456', {'balance_rules_path': str(path)})
    assert not save.exists()


def test_unknown_versions_and_duplicate_json_keys_are_rejected(tmp_path):
    with pytest.raises(ValueError):
        Ruleset.from_mapping({'schema_version': 2})
    path = tmp_path/'duplicate.json'
    path.write_text('{"schema_version":1,"values":{"boss_chance":0,"boss_chance":1}}')
    with pytest.raises(ValueError, match='Duplicate'):
        Ruleset.load(path)


def test_two_backends_keep_independent_probabilities_and_rewards(tmp_path):
    config = regional_config(tmp_path)
    ordinary = LocalBackend(tmp_path/'ordinary.json', {}, '123', '456', {'regional_fish': config},
                            rules=Ruleset(revision='ordinary-only', boss_chance=0))
    bosses = LocalBackend(tmp_path/'bosses.json', {}, '123', '456', {'regional_fish': config},
                          rules=Ruleset(revision='boss-only', boss_chance=1))
    for seed in range(20):
        assert ordinary.regional_fish.descriptor('M_9901_01', rng=random.Random(seed))['fish_id'] == 'Fi_9901_01'
        assert bosses.regional_fish.descriptor('M_9901_01', rng=random.Random(seed))['fish_id'] == 'Fi_9902_01'
    regional = {'m5': 1., 'm6': 2., 'm23': 10, 'm24': 100}
    assert regional_gold(regional, 4, 0) == 133
    assert regional_gold(regional, 4, 0, rules=Ruleset(oversize_price_cap=2)) == 166
    assert balance.promotion_odds(.4)[0] == .95


def test_service_extensions_preserve_core_routes_and_unknown_api_errors(tmp_path):
    called = []
    services = default_services((
        Service('FutureLocalFeature', lambda request, backend: {'revision': backend.rules.revision}, 'future feature'),
        Service('first_data', lambda *args: called.append(True) or {}, 'attempted core override'),
    ))
    game = LocalBackend(tmp_path/'progress.json', {}, '123', '456', services=services)
    assert game.dispatch({'api': 'FutureLocalFeature'}) == {'revision': balance.VERSION}
    assert game.dispatch({'api': 'first_data'})['code'] == 100
    assert called == []
    with pytest.raises(UnsupportedAPI):
        game.dispatch({'api': 'UnknownFeature'})
    with pytest.raises(ValueError, match='Duplicate'):
        default_services((Service('send_log', static_reply({}), 'duplicate'),))
    first = game.dispatch({'api': 'FishingReqFriendV4GetList'})
    first['res']['friend_list'].append({'unexpected': True})
    assert game.dispatch({'api': 'FishingReqFriendV4GetList'})['res']['friend_list'] == []
    invalid = Services((Service('InvalidReply', lambda *args: None, 'invalid reply'),))
    with pytest.raises(ValueError):
        invalid.dispatch({'api': 'InvalidReply'}, game)


def test_authenticated_reload_keeps_cast_snapshot_custom_handlers_and_last_valid_rules(tmp_path):
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location('extension_server_test', root/'scripts/ac_local_backend_server.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    rules_path = tmp_path/'rules.json'
    rules_path.write_text(json.dumps(Ruleset(revision='before', boss_chance=0).to_mapping()))
    services = default_services((Service('FutureLocalFeature', static_reply({'enabled': True}), 'test extension'),))
    provider_revisions = []

    def factory(**options):
        provider_revisions.append(options['rules'].revision)
        return RegionalFish(**options)

    game = LocalBackend(tmp_path/'progress.json', {}, '123', '456', {
        'balance_rules_path': str(rules_path), 'regional_fish': regional_config(tmp_path)},
        services=services, regional_factory=factory)
    cast = {'api': 'FishingReqFish2', 'map_id': 'M_9901_01'}
    original = game.dispatch(cast)['res']
    saved = LocalProfile.load(game.path).current_cast
    assert saved.rules_revision == 'before'
    assert saved.rules_sha256 == game.rules.info()['sha256']
    session = game.sessions.begin()
    server = module.Server(game, 'TEST_CONTROL', folder=tmp_path)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    base = f'http://127.0.0.1:{server.server_port}'

    def reload():
        return opener.open(urllib.request.Request(base+'/local/reload', data=b'',
            headers={'X-Local-Control': 'TEST_CONTROL'}), timeout=30)

    try:
        with pytest.raises(urllib.error.HTTPError) as rejected:
            opener.open(base+'/local/capabilities', timeout=3)
        assert rejected.value.code == 403
        with opener.open(urllib.request.Request(base+'/local/capabilities',
                headers={'X-Local-Control': 'TEST_CONTROL'}), timeout=3) as response:
            info = json.load(response)
        assert info['rules']['revision'] == 'before'
        assert any(x['api'] == 'FutureLocalFeature' for x in info['optional_services'])
        rules_path.write_text(json.dumps(Ruleset(revision='after', boss_chance=1).to_mapping()))
        with reload() as response:
            assert json.load(response)['rules']['revision'] == 'after'
        assert server.backend.sessions.get(session.device_id) is session
        assert server.backend.services is services
        assert server.backend.regional_factory is factory
        assert provider_revisions == ['before', 'after']
        assert game.rules.revision == 'before'
        continued = server.backend.dispatch(cast)['res']
        assert all(continued[key] == original[key] for key in ('fish_id', 'fish_len', 'fish_gold', 'fish_exp'))
        assert server.backend.profile.current_cast.rules_sha256 == saved.rules_sha256
        assert len(list((tmp_path/'rules-snapshots').glob('*.json'))) == 2
        before = game.path.read_bytes()
        active = server.backend
        rules_path.write_text('{"schema_version":1,"values":{"boss_chance":-1}}')
        with pytest.raises(urllib.error.HTTPError) as rejected:
            reload()
        assert rejected.value.code == 400
        assert server.backend is active
        assert game.path.read_bytes() == before
        assert server.backend.rules.revision == 'after'
        assert server.backend.dispatch({'api': 'FutureLocalFeature'}) == {'enabled': True}
        with pytest.raises(UnsupportedAPI):
            server.backend.dispatch({'api': 'StillUnknown'})
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=3)
