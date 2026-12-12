import hashlib
import pytest
from ace_local.packet_v5 import (decode_request_frame, decode_response_frame,
                                normalize_shared_secret, request_frame, response_frame,
                                secret_key, seal, unseal)


def test_decimal_key_normalization_zero_and_sign():
    assert secret_key('0').hex() == 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'
    assert normalize_shared_secret(' -000255 ') == b'\xff'
    assert normalize_shared_secret('+256') == b'\x01\x00'
    for value in ('1_000', '1e3', '0xff', '', '12-34'):
        with pytest.raises(ValueError): secret_key(value)


def test_envelope_padding_sizes_and_damaged_or_truncated_data():
    key = bytes(range(32))
    for size in (0, 1, 15, 16, 17, 31, 32, 255):
        raw = bytes(range(size))
        envelope = seal(raw, key)
        assert len(envelope) == 96 + 16 * (size // 16 + 1)
        assert unseal(envelope, key) == raw
        for bad in (envelope[:96], envelope[:-1], envelope + b'x'):
            with pytest.raises(ValueError): unseal(bad, key)


def test_request_digest_checked_before_decryption():
    frame = request_frame(b'local-only', '123', 321, simple=False, first=False,
                          duid='device', user_uid='1', user_did='2')
    request = decode_request_frame(frame, '456', '123')
    assert request.payload == b'local-only' and not request.simple and not request.first
    changed = frame[:-1] + bytes([frame[-1] ^ 1])
    with pytest.raises(ValueError, match='MD5'): decode_request_frame(changed, '456', '123')
    with pytest.raises(ValueError): decode_request_frame(b'321\nunknown\nbody', '456', '123')


def test_response_digest_and_gzip_output_limit():
    payload = b'x' * 100000
    frame = response_frame(payload, '123', '321', gzip_flag=True)
    assert decode_response_frame(frame, '123', gzip_flag=True, max_output=len(payload)).payload == payload
    with pytest.raises(ValueError, match='limit'):
        decode_response_frame(frame, '123', gzip_flag=True, max_output=1000)
    with pytest.raises(ValueError, match='MD5'):
        decode_response_frame(frame[:-1] + bytes([frame[-1] ^ 1]), '123', gzip_flag=True)


def test_native_tryparse_failure_leaves_zero_code():
    body = b'plain-dh'
    for code in ('1_0', '2147483648', 'invalid'):
        frame = f'{code},{hashlib.md5(body).hexdigest()}\n'.encode() + body
        assert decode_response_frame(frame, 'unused', is_dh=True).code == 0


def test_delimiters_and_incorrect_random_source_rejected():
    with pytest.raises(ValueError):
        request_frame(b'', '123', 1, simple=True, first=True, duid='device\nnew-header')
    with pytest.raises(ValueError):
        seal(b'', bytes(32), random_bytes=lambda size: bytes(size+1))
