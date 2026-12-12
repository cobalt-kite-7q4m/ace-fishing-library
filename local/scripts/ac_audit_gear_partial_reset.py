"""Exercise single and goal-directed equipment resets with imported tables."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from ace_local.backend import LocalBackend
from ace_local.profile import LocalItem, LocalProfile
from ace_local.shop import load_items


def main():
    source = Path('D:/GameRip/acefishing/src/phone')
    paths = [str(source / name) for name in ('data2_plain.txt', 'data3_plain.txt')]
    config = {'item_table_paths': paths}
    defs = load_items(paths)
    rod = next(ident for ident, (table, row) in defs.items()
               if table == 'ItemRodData' and row.get('m30') == 3)
    reel = next(ident for ident, (table, row) in defs.items()
                if table == 'ItemReelData' and row.get('m30') == 6)
    with TemporaryDirectory(prefix='ace-gear-reset-') as folder:
        path = Path(folder) / 'profile.json'
        LocalProfile(next_item_uid=5, gold=150, cash=100, items=[
            LocalItem(rod, 1, attributes='D_2/G_4/', upgrade=12),
            LocalItem(reel, 2, attributes='B_2/G_4/', upgrade=9),
            LocalItem('Ie_9009_01', 3, 10), LocalItem('Ie_9009_02', 4, 10),
        ]).save(path)
        game = LocalBackend(path, {}, '123', '456', config)
        continuous = {'api': 'FishingReqOptionMultiplePartialReset', 'target_item_uid': 1,
                      'ticket_item_uid': 3, 'reset_option': 'D_2/', 'goal_option': 'R_', 'try_count': 10}
        single = {'api': 'FishingReqOptionPartialReset', 'target_item_uid': 2,
                  'ticket_item_uid': 4, 'reset_option': 'B_2/'}
        chosen = game.dispatch(continuous, request_key='a' * 64)
        one = game.dispatch(single, request_key='b' * 64)
        history = chosen['res']['result_list']
        assert 1 <= len(history) <= 7 and history[-1].startswith('R_')
        assert len(history) == chosen['res']['used_ticket_count']
        reopened = LocalBackend(path, {}, '123', '456', config)
        assert reopened.dispatch(continuous, request_key='a' * 64) == chosen
        assert reopened.dispatch(single, request_key='b' * 64) == one
        inventory = {row['item_uid']: row for row in reopened.full_login_wire()['item_list']}
        assert inventory[1]['item_attr'] == history[-1] + 'G_4/' and inventory[1]['item_upgrade'] == 12
        assert inventory[2]['item_attr'].endswith('/G_4/') and inventory[2]['item_upgrade'] == 9
        assert inventory[3]['item_count'] == 10 - len(history) and inventory[4]['item_count'] == 9
        assert reopened.profile.gold == 150 and reopened.profile.cash == 100
        result = {'scope': 'local backend with imported 10.3.1 tables and a temporary profile',
                  'three_star_rod': rod, 'six_star_reel': reel, 'goal_reset_history': history,
                  'six_star_result': inventory[2]['item_attr'],
                  'retries_and_login_inventory_verified': True, 'native_client_observed': False}
    output = ROOT / 'artifacts/local-game/gear-partial-reset-audit-20261116.json'
    output.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(output)


if __name__ == '__main__':
    main()
