"""Local-only DH sessions matching the supplied client's bootstrap group.

The 2048-bit prime and generator 2 come from the original ARM64 coroutine
<SendSReqSendClientPublicAfter>d__95. No official session keys are used.
"""
from dataclasses import dataclass, field
import json
import math
import os
from pathlib import Path
import re
import secrets
import tempfile
import time

PRIME = int(''.join('''
FFFFFFFF FFFFFFFF C90FDAA2 2168C234 C4C6628B 80DC1CD1
29024E08 8A67CC74 020BBEA6 3B139B22 514A0879 8E3404DD
EF9519B3 CD3A431B 302B0A6D F25F1437 4FE1356D 6D51C245
E485B576 625E7EC6 F44C42E9 A637ED6B 0BFF5CB6 F406B7ED
EE386BFB 5A899FA5 AE9F2411 7C4B1FE6 49286651 ECE45B3D
C2007CB8 A163BF05 98DA4836 1C55D39A 69163FA8 FD24CF5F
83655D23 DCA3AD96 1C62F356 208552BB 9ED52907 7096966D
670C354E 4ABC9804 F1746C08 CA18217C 32905E46 2E36CE3B
E39E772C 180E8603 9B2783A2 EC07A28F B5C55DF0 6F4C52C9
DE2BCBF6 95581718 3995497C EA956AE5 15D22618 98FA0510
15728E5A 8AACAA68 FFFFFFFF FFFFFFFF
'''.split()), 16)
GENERATOR = 2


def private_from_bytes(raw):
    if not isinstance(raw, bytes) or len(raw) != 32:
        raise ValueError('Expected the original 32-byte unsigned exponent source')
    # Verified against capture/dh_session.json: the client interprets the
    # 32-byte exponent source as a BIG-endian unsigned integer and uses it
    # directly (public_key == dh_session.my_public, shared_secret ==
    # dh_session.shared_secret). Applying "% (PRIME - 2) + 2" here breaks
    # that match, so the raw value is kept whenever it is a valid exponent.
    value = int.from_bytes(raw, 'big', signed=False)
    if 2 <= value < PRIME:
        return value
    return value % (PRIME - 3) + 2


def public_key(private):
    if type(private) is not int or not 2 <= private < PRIME:
        raise ValueError('Invalid local private exponent')
    return pow(GENERATOR, private, PRIME)


def shared_secret(peer_public, private):
    if not isinstance(peer_public, (str, int)):
        raise ValueError('Expected a decimal public key')
    peer = int(peer_public)
    if not 1 < peer < PRIME - 1:
        raise ValueError('Public key outside the original DH group')
    return str(pow(peer, private, PRIME))


@dataclass
class Session:
    device_id: str = field(repr=False)
    private: int = field(repr=False)
    secret: str | None = field(default=None, repr=False)
    master_secret: str = field(default_factory=lambda: str(secrets.randbits(512)), repr=False)
    created: float = field(default_factory=time.monotonic)
    last_used: float = field(default_factory=time.monotonic)

    @property
    def public(self): return str(public_key(self.private))


class Sessions:
    def __init__(self): self.items = {}

    def begin(self):
        now = time.monotonic()
        self.items = {key: value for key, value in self.items.items() if now - value.last_used < 1800}
        if len(self.items) >= 16: raise ValueError('Local handshake capacity reached')
        item = Session('LOCAL_' + secrets.token_hex(16), private_from_bytes(secrets.token_bytes(32)),
                       created=now,last_used=now)
        self.items[item.device_id] = item
        return item

    def get(self, device_id):
        item = self.items.get(device_id)
        now = time.monotonic()
        if item is None or now - item.last_used >= 1800:
            raise ValueError('Unknown or expired local handshake')
        item.last_used = now
        return item

    def complete(self, device_id, peer_public):
        item = self.get(device_id)
        negotiated = shared_secret(peer_public, item.private)
        if item.secret is not None and item.secret != negotiated:
            raise ValueError('Handshake already completed with a different peer')
        item.secret = negotiated
        return item

    def save(self, path, profile_path):
        now = time.monotonic()
        rows = [{'device_id': item.device_id, 'private': str(item.private), 'secret': item.secret,
                 'master_secret': item.master_secret, 'age': max(0, now - item.created),
                 'idle': max(0, now - item.last_used)}
                for item in self.items.values() if now - item.last_used < 1800]
        value = {'version': 1, 'profile': str(Path(profile_path).resolve()),
                 'saved_at': time.time(), 'sessions': rows}
        path = Path(path)
        fd, temporary = tempfile.mkstemp(prefix=path.name + '.', suffix='.tmp', dir=path.parent)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as output:
                json.dump(value, output)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)

    @classmethod
    def load(cls, path, profile_path):
        value = json.loads(Path(path).read_text(encoding='utf-8'))
        if (value.get('version') != 1 or value.get('profile') != str(Path(profile_path).resolve())
                or not isinstance(value.get('sessions'), list) or len(value['sessions']) > 16):
            raise ValueError('Invalid local session checkpoint')
        saved_at = value.get('saved_at')
        if type(saved_at) not in (int, float) or not math.isfinite(saved_at) or saved_at <= 0:
            raise ValueError('Invalid local session checkpoint time')
        elapsed = time.time() - saved_at
        # A clock rollback cannot extend the saved session's idle lease.
        if elapsed < -5:
            elapsed = 1800
        elapsed = max(0, elapsed)
        now = time.monotonic()
        sessions = cls()
        for row in value['sessions']:
            if not isinstance(row, dict):
                raise ValueError('Invalid saved local session entry')
            device_id, private = row.get('device_id'), row.get('private')
            secret, master_secret = row.get('secret'), row.get('master_secret')
            age, idle = row.get('age'), row.get('idle')
            if (not isinstance(device_id, str) or not re.fullmatch(r'LOCAL_[a-f0-9]{32}', device_id)
                    or device_id in sessions.items or not isinstance(private, str)
                    or not private.isascii() or not private.isdecimal() or len(private) > 617):
                raise ValueError('Invalid saved local handshake identity')
            exponent = int(private)
            if not 2 <= exponent < PRIME:
                raise ValueError('Invalid saved local handshake exponent')
            for key in (secret, master_secret):
                if (key is not None and (not isinstance(key, str) or not key.isascii()
                        or not key.isdecimal() or not 1 <= len(key) <= 700)):
                    raise ValueError('Invalid saved local session key')
            if (master_secret is None or type(age) not in (int, float) or type(idle) not in (int, float)
                    or not math.isfinite(age) or not math.isfinite(idle) or not 0 <= idle <= age):
                raise ValueError('Invalid saved local session lifetime')
            if idle + elapsed < 1800:
                sessions.items[device_id] = Session(device_id, exponent, secret, master_secret,
                    created=now - age - elapsed, last_used=now - idle - elapsed)
        return sessions
