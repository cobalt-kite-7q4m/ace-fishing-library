"""Validate independent local state against the original native login reader.

Reuses existing imported content IDs. Original APK, phone and account saves are
not accessed or changed. No live service or emulator is started.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ace_local.catalog import existing_catalog
from ace_local.profile import LocalProfile
from ace_local.protocol import login_payload, session_payload
from ac_native_metadata import NativeMetadata
from ac_probe_native_login_reply import Fixture, ENTRIES


def native_roundtrip(native, kind, payload, semantic_expected=None):
    fixture = Fixture(native)
    pointer = fixture.instance(kind)
    fixture.call(ENTRIES[kind]['read'], pointer, fixture.json_node(payload))
    output = fixture.json_node({})
    fixture.call(ENTRIES[kind]['write'], pointer, output)
    failed = bool(fixture.call(0x4017ee8, pointer))
    decoded = fixture.semantic_snapshot(pointer)
    semantic_match = semantic_expected is None or all(decoded[key] == value for key, value in semantic_expected.items())
    return {'class': kind, 'source_read_write_returned': True,
            'exact_json_roundtrip': fixture.objects[output]['value'] == payload,
            'decoded_semantic_fields_match': semantic_match,
            'native_return_status_failed': failed,
            'passed': fixture.objects[output]['value'] == payload and semantic_match and not failed}


def main():
    source = Path(r'D:\GameRip\acefishing\src\phone')
    catalog, provenance = existing_catalog([source / 'data2_plain.txt', source / 'data3_plain.txt'])
    selected = {}
    for kind in ('ItemRodData', 'ItemReelData', 'ItemBaitData'):
        selected[kind] = next(iter(sorted(key for key, kinds in catalog.items() if kind in kinds)), None)
        if selected[kind] is None:
            raise ValueError('Required source content type is missing: ' + kind)
    native = NativeMetadata()
    digest = hashlib.sha256(native.image).hexdigest()
    if digest != '246b7f72427af2f1b4c70d0e32e019f835df1f91954c1c66985c51ef8ac6d79d':
        raise ValueError('Original native image mismatch')
    folder = native.folder.parent / 'local-profile-validation' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    folder.mkdir(parents=True, exist_ok=False)
    profile = LocalProfile(gold=(1 << 53) + 123, cash=10000, experience=789)
    profile.grant(selected['ItemRodData'], 1, catalog)
    profile.grant(selected['ItemReelData'], 1, catalog)
    bait = profile.grant(selected['ItemBaitData'], (1 << 33) + 7, catalog)
    profile.consume(bait.uid, 3)
    local_save = folder / 'local-profile.json'
    profile.save(local_save)
    reopened = LocalProfile.load(local_save)
    assert reopened == profile
    after = reopened.grant(selected['ItemBaitData'], 19, catalog)
    assert after.uid == 4 and after.uid != bait.uid
    reopened.save(local_save)
    reopened = LocalProfile.load(local_save)
    replies = {'session': session_payload(), 'login': login_payload(reopened)}
    results = [native_roundtrip(native, 'FishingResHubSession', replies['session']),
               native_roundtrip(native, 'FishingResLogin', replies['login'], {
                   'gold': reopened.gold, 'cash': reopened.cash, 'experience': reopened.experience,
                   'user_uid': reopened.user_uid,
                   'items': [{'template_id': item.template_id, 'count': item.count,
                              'attributes': item.attributes, 'uid': item.uid, 'upgrade': item.upgrade,
                              'socket_items': [], 'socket_slots': [], 'locked': item.locked,
                              'evolution_grade': item.evolution_grade, 'failure_count': item.failure_count,
                              'extra_attributes': item.extra_attributes} for item in reopened.items],
               })]
    for name, value in replies.items():
        (folder / f'{name}-payload.json').write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    report = {
        'updated_utc': datetime.now(timezone.utc).isoformat(),
        'scope': 'Independent local profile -> original game JSON payload contracts. No Android client integration yet.',
        'source_native_sha256': digest, 'catalog_sources_read_only': provenance,
        'catalog_template_count': len(catalog), 'selected_existing_template_ids': selected,
        'local_item_instances': len(reopened.items),
        'grant_consume_save_reload_verified': True, 'item_uids_unique_after_reload': True,
        'local_gold': reopened.gold, 'bait_count_after_consumption': reopened.items[2].count,
        'original_native_reply_results': results,
        'all_passed': all(item['passed'] for item in results),
        'original_android_client_connected': False, 'game_login_verified': False,
        'equipment_slot_assignment_or_stats_initialization_verified': False,
        'aquarium_friend_badge_initialization_implemented': False,
        'encrypted_http_or_binary_envelope_implemented': False,
        'personal_credentials_or_account_saves_read': False,
        'phone_reimported': False, 'official_server_calls': False,
        'outputs': ['local-profile.json', 'session-payload.json', 'login-payload.json'],
        'fixture_limits': ['Managed runtime, primitive wrapper, JSONObject and collection contracts are modeled.',
                           'Native protocol readers/writers and nested FishingItem JSON methods execute.',
                           'These payloads alone cannot complete the original game startup.'],
    }
    (folder / 'result.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'report': str(folder / 'result.json'), 'all_passed': report['all_passed'],
                      'item_instances': len(reopened.items), 'game_client_connected': False}))
    if not report['all_passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
