"""Verify the Mariana bait and catch lifecycle in a disposable local save."""

from collections import Counter
import json
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from ace_local.backend import LocalBackend
from ace_local.balance import MARIANA_HIDDEN_BAIT
from ace_local.catalog import existing_catalog
from ace_local.profile import LocalProfile


def dispatch(backend, api, **fields):
    reply = backend.dispatch({'api': api, **fields})
    assert reply.get('code', reply.get('result', {}).get('code')) == 100, api
    return reply.get('res', reply.get('data'))


def main():
    source = Path('D:/GameRip/acefishing/src/phone')
    item_tables = [source / 'data2_plain.txt', source / 'data3_plain.txt']
    catalog, _ = existing_catalog(item_tables)
    assets = source / 'files_all/files/patch_asset_2021357_1'
    maps = ('M_0003_01', 'M_0003_02', 'M_0003_03')
    hidden_points = (
        {'Hf_0364_01': 25, 'Hf_0373_01': 25, 'Hf_0382_01': 5},
        {'Hf_0365_01': 25, 'Hf_0374_01': 25, 'Hf_0385_01': 5},
        {'Hf_0366_01': 25, 'Hf_0375_01': 5, 'Hf_0388_01': 5},
    )
    sample_size = 10000
    report = {'scope': 'direct local backend with imported tables and synthetic client calls',
              'samples_per_group': sample_size, 'draws': [], 'settled': [],
              'native_client_observed': False, 'reference_replies_used': False}
    with TemporaryDirectory(prefix='ace-mariana-audit-') as temp:
        folder = Path(temp)
        save = folder / 'profile.json'
        config = {'item_table_paths': list(map(str, item_tables)),
                  'regional_fish': {'fish_path': source / 'data_plain.txt',
                                    'map_fish_path': source / 'data1_plain.txt', 'asset_root': assets}}
        rng = random.Random(36541)

        def open_save():
            backend = LocalBackend(save, catalog, '123', '456', config)
            original = backend.regional_fish.descriptor
            backend.regional_fish.descriptor = lambda *args, **kwargs: original(*args, rng=rng, **kwargs)
            return backend, original

        backend, draw = open_save()
        _, bait = backend.item_definitions[MARIANA_HIDDEN_BAIT]
        _, other_bait = backend.item_definitions['Ba_0001_01']
        draw_rng = random.Random(367)
        for map_id, expected in zip(maps, hidden_points):
            observed = Counter(draw(map_id, bait, draw_rng)['fish_id'] for _ in range(sample_size))
            hidden = {key: count for key, count in observed.items() if key.startswith('Hf_')}
            assert hidden.keys() == expected.keys()
            assert all(abs(hidden[key] * 100 / sample_size - chance) < 1.6
                       for key, chance in expected.items())
            assert all(draw(map_id, other_bait, draw_rng)['fish_id'].startswith('Fi_')
                       for _ in range(2000))
            report['draws'].append({'map_id': map_id, 'expected_percent': expected,
                                    'hidden_counts': hidden, 'ordinary_bait_hidden_count': 0})
        assert all(draw('M_0001_01', bait, draw_rng)['fish_id'].startswith('Fi_') for _ in range(2000))

        item_ids = ('Ro_0002_01', 'Re_0002_01', 'Ba_0001_01', MARIANA_HIDDEN_BAIT)
        owned = {}
        for item_id in item_ids:
            count = 5 if item_id.startswith('Ba_') else 1
            bought = dispatch(backend, 'FishingReqBuyItem', item_id=item_id, buy_count=count)
            assert bought['add_gold'] == bought['add_cash'] == 0
            owned[item_id] = bought['reward_item_list'][0]['uid']
        loadout = {'equip_rod_uid': owned[item_ids[0]], 'equip_reel_uid': owned[item_ids[1]],
                   'equip_lure_uid': owned[item_ids[2]], 'equip_line_uid': -2}
        dispatch(backend, 'equip_change', **loadout)

        def catch(map_id, *, target=None, store=False, time=12.0):
            for attempt in range(1, 121):
                wire = dispatch(backend, 'FishingReqFish2', map_id=map_id, **loadout)
                assert all(row['uid'] > 0 for row in wire['list_equip_item'])
                identity = {key: wire[key] for key in ('fish_id', 'fish_len', 'fish_grade')}
                identity['map_id'] = map_id
                if target is None or wire['fish_id'] == target:
                    break
                dispatch(backend, 'fighting_fail', **identity)
            else:
                raise AssertionError(f'No {target} within 120 seeded draws')
            assert wire['stamp_hidden'] == (target is not None)
            assert wire == dispatch(backend, 'FishingReqFish2', map_id=map_id, **loadout)
            dispatch(backend, 'FishingReqFishLandingSuccess', **identity)
            settlement = dict(identity, reward_action=1 if store else 2, fish_time=time)
            if store:
                settlement.update(aqua_id='Aq_0001_01', aqua_maxsize=5)
            result = dispatch(backend, 'FishingReqFishReward2', **settlement)
            assert result['add_gold'] == (0 if store else wire['fish_gold'])
            assert result['add_exp'] == wire['fish_exp']
            report['settled'].append({'map_id': map_id, 'fish_id': wire['fish_id'], 'attempts': attempt,
                                      'action': 'stored' if store else 'sold', 'length_m': wire['fish_len'],
                                      'gold': result['add_gold'], 'experience': result['add_exp']})
            return settlement, result

        catch(maps[0])
        loadout['equip_lure_uid'] = owned[MARIANA_HIDDEN_BAIT]
        dispatch(backend, 'equip_change', **loadout)
        sell, sold = catch(maps[0], target='Hf_0382_01', time=18.0)
        keep, stored = catch(maps[2], target='Hf_0388_01', store=True, time=22.0)
        before = LocalProfile.load(save)
        backend, _ = open_save()
        dispatch(backend, 'FishingReqLogin')
        assert dispatch(backend, 'FishingReqFishReward2', **sell) == sold
        assert dispatch(backend, 'FishingReqFishReward2', **keep) == stored
        after = LocalProfile.load(save)
        assert after.gold == before.gold and after.experience == before.experience
        assert len(after.catches) == 3 and len(after.aquarium_fish) == 1
        assert after.aquarium_fish[0].fish_id == 'Hf_0388_01'
        assert after.aquarium_fish[0].uid == stored['aquafish_uid']
        assert {'Hf_0382_01', 'Hf_0388_01'} <= after.fish_records.keys()
        assert after.equipment['equip_lure_uid'] == owned[MARIANA_HIDDEN_BAIT]
        assert after.equipment['equip_line_uid'] == 0
        assert next(item.count for item in after.items if item.uid == owned[MARIANA_HIDDEN_BAIT]) == 5
        report.update({'opening_balance': 0, 'saved_gold': after.gold, 'saved_experience': after.experience,
                       'buy_and_equip_verified': True, 'default_line_sentinel_verified': True,
                       'settlement_retry_after_reload_verified': True})

    output = ROOT / 'artifacts/local-game/mariana-local-audit-20261116.json'
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(output)


if __name__ == '__main__':
    main()
