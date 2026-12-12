"""Audit imported reward coverage and migrate a COPY of the current local save.

No Android input, live profile writes, network requests or original-source edits.
"""
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ace_local.backend import LocalBackend
from ace_local.catalog import existing_catalog
from ace_local.profile import LocalProfile
from ace_local import progression, equipment


def main():
    source = Path('D:/GameRip/acefishing/src/phone')
    paths = [source / name for name in ('data1_plain.txt', 'data2_plain.txt', 'data3_plain.txt')]
    catalog, _ = existing_catalog(paths[1:])
    tables = progression.load_tables(paths)
    pearls = equipment.load_pearls(paths)
    rejected = Counter()
    supported = 0
    for ident in tables['quests']:
        try:
            progression.event_reward(LocalProfile(), {'event_id': ident}, tables, catalog, pearls)
            supported += 1
        except ValueError as exc:
            rejected[str(exc)] += 1
    path = ROOT / 'artifacts/local-game/local-profile.json'
    before = LocalProfile.load(path)
    original_bytes = path.read_bytes()
    with tempfile.TemporaryDirectory(prefix='progression-audit-', dir=ROOT / '.cache') as name:
        copied = Path(name) / 'profile.json'
        shutil.copy2(path, copied)
        backend = LocalBackend(copied, catalog, '123', '456', {
            'item_table_paths': [str(x) for x in paths[1:]],
            'reference_folder': str(ROOT / 'artifacts/local-game/reference.private')})
        after = backend.profile
        checks = {
            'live_profile_unchanged': path.read_bytes() == original_bytes,
            'balances_preserved': progression.balances(before) == progression.balances(after),
            'inventory_preserved': before.items == after.items,
            'pearls_preserved': before.pearls == after.pearls,
            'pearl_resources_preserved': (before.pearl_point, before.pearl_evo_frag) ==
                                        (after.pearl_point, after.pearl_evo_frag),
            'all_stored_fish_preserved': before.aquarium_fish == after.aquarium_fish,
            'catch_history_preserved': before.catches == after.catches,
            'record_wire_has_elapsed_seconds': all(type(progression.record_wire(x)['left']) is int
                                                  for x in after.fish_records.values()),
            'profile_roundtrip_valid': LocalProfile.load(copied).fish_records == after.fish_records}
        counts = {'stored_fish': len(after.aquarium_fish), 'settled_catches': len(after.catches),
                  'persisted_species_records': len(after.fish_records)}
    result = {'utc': datetime.now(timezone.utc).isoformat(), 'local_only': True,
              'live_profile_modified': False, 'original_source_modified': False,
              'story_quests_in_original_content': len(tables['quests']),
              'story_reward_content_supported': supported, 'unsupported_source_rewards': dict(rejected),
              'collection_rows_in_original_content': len(tables['books']),
              'collection_leaf_rows': sum(any(x.get('m' + str(k)) not in ('0', '', None)
                                              for k in (5, 6, 7)) for x in tables['books'].values()),
              'checks': checks, 'counts': counts,
              'original_android_ui_verified': False,
              'limitations': ['Aggregate collection books remain unsupported; growth uses normal unbuffed aquarium formulas.',
                              'Quest conditions are evaluated by the original local client; official server logic is not recovered.']}
    target = ROOT / 'artifacts/local-game/progression-batch-audit-20261101.json'
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(json.dumps({key: result[key] for key in ('story_reward_content_supported', 'unsupported_source_rewards',
                                                   'checks', 'counts')}))
    if not all(checks.values()): raise SystemExit(1)


if __name__ == '__main__': main()
