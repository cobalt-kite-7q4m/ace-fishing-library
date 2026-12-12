"""Query one Ace Fishing fish-book record from the original HTTPS gateway."""
import argparse
from datetime import datetime, timezone
import hashlib
import http.client
import json
import math
from pathlib import Path
import secrets
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ace_local.dh import private_from_bytes, public_key, shared_secret
from ace_local.packet_v5 import decode_response_frame, request_dh_frame, request_frame
from ac_gateway_relay import ORIGIN

GATEWAY = urlsplit(ORIGIN)
APP_VERSION = '10.3.1'
MAX_FRAME_BYTES = 1024 * 1024
HEADERS = {
    'Content-Type': 'application/x-www-form-urlencoded',
    'User-Agent': 'UnityPlayer/2021.3.20f1 (UnityWebRequest/1.0, libcurl/7.84.0-DEV)',
    'Accept': '*/*',
    'X-Unity-Version': '2021.3.20f1',
    'Connection': 'close',
}


def seed_for(prefix):
    # RandValV5 concatenates a decimal prefix and an unpadded random suffix.
    return int(f'{prefix}{secrets.randbelow(9_999_999)}')


def payload(api, fields):
    return json.dumps({'api': api, **fields}, separators=(',', ':')).encode('utf-8')


def exchange(api, frame, *, secret=None):
    connection = http.client.HTTPSConnection(GATEWAY.hostname, timeout=15)
    try:
        connection.request('POST', GATEWAY.path, frame, HEADERS)
        response = connection.getresponse()
        status = response.status
        if status != 200:
            raise ValueError(f'{api}: HTTP {status}')
        raw = response.read(MAX_FRAME_BYTES + 1)
    except (OSError, http.client.HTTPException) as exc:
        raise ValueError(f'{api}: HTTPS exchange failed ({exc})') from exc
    finally:
        connection.close()

    if not 0 < len(raw) <= MAX_FRAME_BYTES:
        raise ValueError(f'{api}: HTTP {status}, unexpected response length {len(raw)}')
    try:
        decoded = decode_response_frame(raw, secret or '', is_dh=secret is None)
        result = json.loads(decoded.payload)
    except ValueError as exc:
        raise ValueError(f'{api}: invalid PacketV5 response ({exc})') from exc
    result_code = result.get('code') if isinstance(result, dict) else None
    if decoded.code != 100 or result_code != 100:
        raise ValueError(f'{api}: protocol code {decoded.code}, application code {result_code}')
    data = result.get('data')
    if not isinstance(data, dict):
        raise ValueError(f'{api}: response missing its data object')
    evidence = {'api': api, 'http_status': status, 'protocol_code': decoded.code,
                'application_code': result_code, 'response_frame_bytes': len(raw),
                'response_frame_sha256': hashlib.sha256(raw).hexdigest()}
    return data, evidence


def query_record(fish_id):
    api = 'dh_server_pub_key'
    bootstrap_id = f'{secrets.token_hex(16)}_{1 + secrets.randbelow(9_999_998)}'
    request = request_dh_frame(payload(api, {'duid': bootstrap_id}), seed_for(3))
    hello, hello_evidence = exchange(api, request)
    duid, server_public = hello.get('duid'), hello.get('server_public')
    if not isinstance(duid, str) or not duid or not isinstance(server_public, str):
        raise ValueError(f'{api}: response missing the session identifier or server public key')

    private = private_from_bytes(secrets.token_bytes(32))
    secret = shared_secret(peer_public=server_public, private=private)
    api = 'dh_client_pub_key'
    fields = {'client_public': str(public_key(private)), 'duid': duid}
    request = request_dh_frame(payload(api, fields), seed_for(3), duid=duid)
    _, confirm_evidence = exchange(api, request)

    api = 'top_fish_record'
    fields = {'app_version': APP_VERSION, 'hub_uid': 0, 'fish_id': fish_id, 'my_best_record': 0}
    request = request_frame(payload(api, fields), secret, seed_for(1),
                            simple=True, first=False, duid=duid)
    record, record_evidence = exchange(api, request, secret=secret)
    length = record.get('worldbest_fish_len')
    if type(length) not in (int, float) or not math.isfinite(length) or length < 0:
        raise ValueError(f'{api}: response missing a valid worldbest_fish_len for {fish_id}')
    return {'queried_at_utc': datetime.now(timezone.utc).isoformat(), 'gateway': ORIGIN,
            'app_version': APP_VERSION, 'fish_id': fish_id, 'worldbest_fish_len': length,
            'worldbest_fish_len_cm': round(length * 100, 2),
            'exchanges': [hello_evidence, confirm_evidence, record_evidence]}


def handshake():
    """Return (duid, secret) from a fresh DH handshake against the real gateway."""
    api = 'dh_server_pub_key'
    bootstrap_id = f'{secrets.token_hex(16)}_{1 + secrets.randbelow(9_999_998)}'
    request = request_dh_frame(payload(api, {'duid': bootstrap_id}), seed_for(3))
    hello, _ = exchange(api, request)
    duid, server_public = hello.get('duid'), hello.get('server_public')
    if not isinstance(duid, str) or not duid or not isinstance(server_public, str):
        raise ValueError(f'{api}: response missing session identifier or server public key')
    private = private_from_bytes(secrets.token_bytes(32))
    secret = shared_secret(peer_public=server_public, private=private)
    api = 'dh_client_pub_key'
    fields = {'client_public': str(public_key(private)), 'duid': duid}
    request = request_dh_frame(payload(api, fields), seed_for(3), duid=duid)
    exchange(api, request)
    return duid, secret


def fish2(map_id='M_0001_02', rod_uid=4422022841, reel_uid=4422044400,
          line_uid=-2, lure_uid=4422043946, level=1):
    """Run the historical, incomplete fish2 transport probe.

    HTTP 200 with an empty body is only an HTTP observation. It does not
    confirm business-level acceptance or establish why the body was empty.
    """
    duid, secret = handshake()
    fields = {
        'api': 'fish2',
        'map_id': map_id,
        'level': level,
        'night': False,
        'casting_count': 0,
        'casting_mission': False,
        'casting_mission_perfect': False,
        'contest_id': '',
        'contest_rule_id': '',
        'contest_fish_id': '',
        'socket_exp': 0,
        'socket_gold': 0,
        'socket_big': 0,
        'socket_rare': 0,
        'equip_rod_uid': rod_uid,
        'equip_reel_uid': reel_uid,
        'equip_line_uid': line_uid,
        'equip_lure_uid': lure_uid,
    }
    request = request_frame(payload('fish2', fields), secret, seed_for(1),
                             simple=False, first=False, duid=duid)
    # Raw exchange to surface the exact gateway response (header + body bytes).
    import http.client as _hc
    connection = _hc.HTTPSConnection(GATEWAY.hostname, timeout=15)
    try:
        connection.request('POST', GATEWAY.path, request, HEADERS)
        response = connection.getresponse()
        status = response.status
        raw = response.read(MAX_FRAME_BYTES + 1)
    finally:
        connection.close()
    return {'duid': duid, 'request_fields': fields,
            'http_status': status, 'raw_response_bytes': len(raw),
            'raw_response_hexhead': raw[:64].hex()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fish_id', nargs='?', default='Fi_0661_01')
    parser.add_argument('--fish2', action='store_true',
                        help='run the historical, incomplete fish2 transport probe')
    args = parser.parse_args()
    try:
        if args.fish2:
            result = fish2()
        else:
            result = query_record(args.fish_id)
    except ValueError as exc:
        parser.exit(1, f'{exc}\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
