"""Check ordinary and premium pearl growth against imported 10.3.1 tables."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from ace_local.backend import LocalBackend
from ace_local.profile import LocalItem, LocalPearl, LocalProfile


def main():
    data = Path('D:/GameRip/acefishing/src/phone')
    config = {'item_table_paths': [str(data / name) for name in ('data2_plain.txt', 'data3_plain.txt')]}
    with TemporaryDirectory(prefix='ace-pearl-growth-') as temp:
        path = Path(temp) / 'profile.json'
        equipped = {'equip_rod_uid': 1}
        LocalProfile(gold=1000, cash=500, next_item_uid=8, equipment=equipped,
                     items=[LocalItem('Ro_0002_01', 1, 90, socket_uids=[2]),
                            LocalItem('Ie_9020_01', 6), LocalItem('Ie_9021_01', 7)],
                     pearls=[LocalPearl('Je_3001_01', 2, grade=3, attributes='B_7/M26/B_8',
                                       extra_attributes='B_10/M210/B_2'),
                             LocalPearl('Je_1001_01', 3), LocalPearl('Je_1001_01', 4),
                             LocalPearl('Je_3001_01', 5)]).save(path)
        game = LocalBackend(path, {}, '123', '456', config)
        before = game.size_modifiers.equipment_bonus(game.profile, equipped, 'M_0002_01')
        gold_request = {'api': 'FishingReqPearlCompose', 'main_pearl_uid': 3, 'compose_type': 1,
                        'currency_id': 'Ie_9998_01', 'material_pearl_uid_list': [4]}
        premium_request = {'api': 'FishingReqPearlCompose', 'main_pearl_uid': 2, 'compose_type': 2,
                           'currency_id': 'Ie_9999_01', 'material_pearl_uid_list': [5],
                           'ticket_item_uid': 6, 'rainbow_pearl_uid': 7}
        gold = game.dispatch(gold_request, request_key='a' * 64)
        premium = game.dispatch(premium_request, request_key='b' * 64)
        reopened = LocalBackend(path, {}, '123', '456', config)
        assert reopened.dispatch(gold_request, request_key='a' * 64) == gold
        assert reopened.dispatch(premium_request, request_key='b' * 64) == premium
        login = reopened.dispatch({'api': 'FishingReqLogin'})['res']
        pearls = {row['socket_item_uid']: row for row in login['socket_item_data']}
        assert set(pearls) == {2, 3}
        assert pearls[3]['exp'] > 0 and pearls[3]['extra_attr'] == ''
        assert pearls[2]['attribute'] == 'B_7/M26/B_8' and pearls[2]['extra_attr'] == 'B_10/M210/B_3'
        assert premium['res']['picked_attr_order'] == 2
        after = reopened.size_modifiers.equipment_bonus(reopened.profile, equipped, 'M_0002_01')
        assert after > before and (login['gold'], login['cash']) == (1000, 500)
        assert all(item.count == 0 for item in reopened.profile.items if item.uid in {6, 7})
        report = {'scope': 'local backend with imported source tables and a temporary profile',
                  'gold_growth_earned_exp': pearls[3]['exp'],
                  'premium_pearl_exp': pearls[2]['exp'], 'premium_selected_zero_index': 2,
                  'extra_attrs_after_restore': pearls[2]['extra_attr'],
                  'equipped_size_bonus_before': before, 'equipped_size_bonus_after': after,
                  'retries_verified_after_reopen': True, 'native_client_observed': False}
    output = ROOT / 'artifacts/local-game/pearl-growth-audit-20261116.json'
    output.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(output)


if __name__ == '__main__':
    main()
