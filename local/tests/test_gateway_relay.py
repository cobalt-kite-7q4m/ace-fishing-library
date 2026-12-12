import http.client
import importlib.util
import io
import json
from pathlib import Path
import threading
from email.message import Message
from unittest.mock import Mock
import pytest
from ace_local.packet_v5 import request_dh_frame

spec = importlib.util.spec_from_file_location('ac_gateway_relay', Path(__file__).resolve().parents[1] / 'scripts/ac_gateway_relay.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class Response(io.BytesIO):
    def __init__(self, data, code=200):
        super().__init__(data)
        self.code = code
        self.headers = Message()
        self.headers['Content-Type'] = 'application/octet-stream'


@pytest.fixture
def relay(tmp_path):
    server = module.Relay(tmp_path, 'OWNED_CONTROL_TOKEN')
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown(); thread.join(timeout=3); server.server_close()


def post(server, path, data=b'', headers=None):
    connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=3)
    try:
        connection.request('POST', path, body=data, headers=headers or {})
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


def test_relay_preserves_bytes_and_excludes_authentication_from_logs(relay):
    body = b'PRIVATE_REQUEST_AUTHENTICATION'
    response = bytes(range(256))
    relay.opener.open = Mock(return_value=Response(response))
    status, actual = post(relay, '/gw', body, {'Authorization': 'PRIVATE_AUTH_HEADER', 'Cookie': 'PRIVATE_COOKIE'})
    assert status == 200 and actual == response
    request = relay.opener.open.call_args.args[0]
    assert request.full_url == module.ORIGIN and request.data == body
    assert request.get_header('Authorization') == 'PRIVATE_AUTH_HEADER'
    log = (relay.folder / 'events.jsonl').read_text()
    assert 'PRIVATE' not in log
    assert json.loads(log)['request_body_retained'] is False
    assert not list(relay.folder.glob('*.bin'))


def test_relay_rejects_unexpected_routes_browser_origins_and_oversize_requests(relay):
    relay.opener.open = Mock()
    assert post(relay, '/gw?other=host')[0] == 400
    assert post(relay, '/gw', headers={'Origin': 'https://unrelated.example'})[0] == 400
    assert post(relay, '/gw', headers={'Content-Length': str(module.MAX_BODY + 1)})[0] == 413
    assert post(relay, '/__stop', headers={'X-Task-Control': 'WRONG'})[0] == 403
    relay.opener.open.assert_not_called()


def test_local_v5_identity_never_reaches_official_relay(relay):
    relay.opener.open = Mock()
    for duid, payload in [('LOCAL_INDEPENDENT_TEST', {'api': 'dh_server_pub_key'}),
                          ('', {'api': 'dh_client_pub_key', 'duid': 'LOCAL_INDEPENDENT_TEST'})]:
        frame = request_dh_frame(json.dumps(payload).encode(), 123, duid=duid)
        assert post(relay, '/gw', frame)[0] == 400
    relay.opener.open.assert_not_called()


def test_gateway_redirect_is_not_forwarded_to_another_origin(relay):
    response = Response(b'', 302)
    response.headers['Location'] = 'https://unrelated.example/'
    relay.opener.open = Mock(return_value=response)
    assert post(relay, '/gw', b'synthetic')[0] == 502
    log = json.loads((relay.folder / 'events.jsonl').read_text())
    assert log['error_type'] == 'ValueError'
    assert 'Location' not in json.dumps(log)


def test_same_length_route_is_exact_and_keeps_fixed_upstream(tmp_path):
    server = module.Relay(tmp_path, 'OWNED_CONTROL_TOKEN', same_length_path=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        server.opener.open = Mock(return_value=Response(b'accepted'))
        url = module.loopback_gateway_url(server.server_port)
        assert len(url) == 48
        assert post(server, server.gateway_path, b'synthetic') == (200, b'accepted')
        assert server.opener.open.call_args.args[0].full_url == module.ORIGIN
        assert post(server, '/gw', b'synthetic')[0] == 400
        assert post(server, server.gateway_path + 'x', b'synthetic')[0] == 400
    finally:
        server.shutdown(); thread.join(timeout=3); server.server_close()
