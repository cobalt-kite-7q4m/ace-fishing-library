"""Offline PacketV5 framing from the supplied 10.3.1 client.

These functions have no network/account access. Callers provide their own
decimal shared secret and already serialized payload bytes. Request JSON,
DH negotiation, Bit7 conversion and request dispatch are separate layers.
"""
from dataclasses import dataclass, field
import gzip
import hashlib
import re
import secrets

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad


def normalize_shared_secret(value: str) -> bytes:
    """BigInteger.Parse(Integer), Abs, minimal even-length hex, then hex bytes.

    Zero becomes an empty byte sequence in the original TrimStart('0') path.
    The misleading native GetSecretKeyBase64 name actually returns SHA256
    bytes; it does not return a Base64 string.
    """
    if not isinstance(value, str) or not re.fullmatch(r'[ \t\r\n\v\f]*[+-]?[0-9]+[ \t\r\n\v\f]*', value):
        raise ValueError('Expected a decimal shared-secret string')
    number = abs(int(value))
    if number == 0:
        return b''
    return number.to_bytes((number.bit_length() + 7) // 8, 'big')


def secret_key(value: str) -> bytes:
    return hashlib.sha256(normalize_shared_secret(value)).digest()


def encrypt(payload: bytes, key: bytes, iv: bytes) -> bytes:
    if not isinstance(payload, bytes) or not isinstance(key, bytes) or not isinstance(iv, bytes):
        raise ValueError('Expected byte payload, AES key and IV')
    return AES.new(key, AES.MODE_CBC, iv).encrypt(pad(payload, AES.block_size))


def decrypt(payload: bytes, key: bytes, iv: bytes) -> bytes:
    if not isinstance(payload, bytes) or not isinstance(key, bytes) or not isinstance(iv, bytes):
        raise ValueError('Expected byte payload, AES key and IV')
    return unpad(AES.new(key, AES.MODE_CBC, iv).decrypt(payload), AES.block_size)


def seal(payload: bytes, wrapping_key: bytes, *, random_bytes=secrets.token_bytes) -> bytes:
    wrapping_iv, body_key, body_iv = (random_bytes(size) for size in (16, 32, 16))
    if tuple(map(len, (wrapping_iv, body_key, body_iv))) != (16, 32, 16):
        raise ValueError('Random source returned incorrect byte lengths')
    return (wrapping_iv + encrypt(body_key, wrapping_key, wrapping_iv)
            + encrypt(body_iv, wrapping_key, wrapping_iv)
            + encrypt(payload, body_key, body_iv))


def unseal(payload: bytes, wrapping_key: bytes) -> bytes:
    if len(payload) < 112 or len(payload) % 16:
        raise ValueError('Truncated or misaligned PacketV5 envelope')
    iv = payload[:16]
    key = decrypt(payload[16:64], wrapping_key, iv)
    body_iv = decrypt(payload[64:96], wrapping_key, iv)
    if len(key) != 32 or len(body_iv) != 16:
        raise ValueError('Incorrect unwrapped key/IV lengths')
    return decrypt(payload[96:], key, body_iv)


def _header_field(value: str):
    if not isinstance(value, str) or any(char in value for char in ',\r\n'):
        raise ValueError('Header fields must be strings without delimiters')
    return value


def request_frame(payload: bytes, shared_secret: str, seed: int, *, simple: bool,
                  first: bool, duid='', user_uid='', user_did='', gzip_flag=False,
                  random_bytes=secrets.token_bytes) -> bytes:
    """The native encrypt coroutine takes compressed/Bit7 data as its input.

    gzip_flag writes the native `,b` marker only. It does not compress input.
    Unlike PacketV4, this layer returns binary bytes, not Base64 text.
    """
    if type(seed) is not int or not -(1 << 31) <= seed < 1 << 31:
        raise ValueError('seed must fit a signed 32-bit integer')
    if any(type(value) is not bool for value in (simple, first, gzip_flag)):
        raise ValueError('Frame flags must be boolean')
    duid, user_uid, user_did = map(_header_field, (duid, user_uid, user_did))
    body = seal(payload, secret_key(shared_secret + str(seed)), random_bytes=random_bytes)
    digest = hashlib.md5(body).hexdigest()
    if simple:
        line = ('A,' if first else 'B,') + digest + ',' + duid
    elif first:
        line = digest + ',' + duid
    else:
        line = user_uid + ',' + user_did + ',' + digest + ',' + duid
    header = str(seed) + '\n' + line + (',b\n' if gzip_flag else '\n')
    return header.encode('utf-8') + body


@dataclass(frozen=True)
class Response:
    code: int
    payload: bytes


@dataclass(frozen=True)
class Request:
    seed: int
    simple: bool
    first: bool
    gzip_flag: bool
    payload: bytes


@dataclass(frozen=True)
class RequestHeader:
    seed: int
    mode: str
    simple: bool
    first: bool
    gzip_flag: bool
    device_id: str = field(repr=False)
    body: bytes = field(repr=False)


def parse_request_header(frame: bytes) -> RequestHeader:
    try:
        seed_text, line, body = frame.split(b'\n', 2)
        seed = int(seed_text)
        if not re.fullmatch(rb'[+-]?[0-9]+', seed_text) or not -(1 << 31) <= seed < 1 << 31:
            raise ValueError('Invalid request seed')
        fields = line.decode('utf8').split(',')
    except (ValueError, UnicodeError) as error:
        raise ValueError('Malformed request header') from error
    zipped = bool(fields and fields[-1] == 'b')
    if zipped:
        fields.pop()
    simple = len(fields) == 3 and fields[0] in {'A', 'B', 'C'}
    if simple:
        first, digest = fields[0] == 'A', fields[1]
        mode, device_id = fields[0], fields[2]
    elif len(fields) == 2:
        first, digest = True, fields[0]
        mode, device_id = 'session', fields[1]
    elif len(fields) == 4:
        first, digest = False, fields[2]
        mode, device_id = 'game', fields[3]
    else:
        raise ValueError('Unsupported request header shape')
    if digest != hashlib.md5(body).hexdigest():
        raise ValueError('Request body MD5 mismatch')
    return RequestHeader(seed, mode, simple, first, zipped, device_id, body)


def request_dh_frame(payload: bytes, seed: int, *, duid='', gzip_flag=False) -> bytes:
    if type(seed) is not int or not -(1 << 31) <= seed < 1 << 31:
        raise ValueError('seed must fit a signed 32-bit integer')
    _header_field(duid)
    header = f'{seed}\nC,{hashlib.md5(payload).hexdigest()},{duid}' + (',b\n' if gzip_flag else '\n')
    return header.encode('utf8') + payload


def decode_request_frame(frame: bytes, initial_secret: str, game_secret: str) -> Request:
    """Decode encrypted request frames; DH plaintext is handled separately."""
    header = parse_request_header(frame)
    seed, simple, first, zipped, body = header.seed, header.simple, header.first, header.gzip_flag, header.body
    if header.mode == 'C': raise ValueError('DH request requires bootstrap dispatch')
    shared = initial_secret if simple or first else game_secret
    return Request(seed, simple, first, zipped, unseal(body, secret_key(shared + str(seed))))


def decode_response_frame(frame: bytes, shared_secret: str, *, is_dh=False,
                          gzip_flag=False, max_output=8 * 1024 * 1024) -> Response:
    split = frame.find(b'\n')
    if split <= 0:
        raise ValueError('Missing response header')
    header, body = frame[:split].decode('utf-8', errors='replace').split(','), frame[split + 1:]
    if len(header) < 2 or header[1] != hashlib.md5(body).hexdigest():
        raise ValueError('Response body MD5 mismatch or missing digest')
    try:
        if not re.fullmatch(r'[ \t\r\n\v\f]*[+-]?[0-9]+[ \t\r\n\v\f]*', header[0]):
            raise ValueError('Invalid Int32')
        code = int(header[0])
        if not -(1 << 31) <= code < 1 << 31:
            code = 0
    except ValueError:
        code = 0  # Original Int32.TryParse result is not checked.
    if not is_dh:
        body = unseal(body, secret_key(shared_secret + (header[2] if len(header) >= 3 else '')))
    if gzip_flag:
        # Bound output without expanding an untrusted gzip stream in full.
        import io
        with gzip.GzipFile(fileobj=io.BytesIO(body)) as stream:
            body = stream.read(max_output + 1)
    if len(body) > max_output:
        raise ValueError('Response exceeds output limit')
    return Response(code, body)


def response_frame(payload: bytes, shared_secret: str, salt: str, *, code=100,
                   is_dh=False, gzip_flag=False, random_bytes=secrets.token_bytes) -> bytes:
    """Construct a local-service response, with no upstream transport."""
    if type(code) is not int or not -(1 << 31) <= code < 1 << 31:
        raise ValueError('Response code must fit a signed 32-bit integer')
    _header_field(salt)
    body = gzip.compress(payload, mtime=0) if gzip_flag else payload
    if not is_dh:
        body = seal(body, secret_key(shared_secret + salt), random_bytes=random_bytes)
    return f'{code},{hashlib.md5(body).hexdigest()},{salt}\n'.encode('utf-8') + body
