"""Original PacketV4 coroutine transform and framing; no network operations.

Inputs are already serialized payload bytes. Compression/Bit7 encoding,
gateway selection, signatures and complete HTTP transport are outside scope.
"""
import base64
import binascii


def feedback_xor(payload: bytes, table: bytes, seed: int, *, decrypt=False):
    if not isinstance(payload, bytes) or not isinstance(table, bytes) or not table:
        raise ValueError('Expected bytes and a nonempty byte table')
    if type(seed) is not int or not -(1 << 31) <= seed < 1 << 31:
        raise ValueError('seed must fit a signed 32-bit integer')
    output, previous = bytearray(len(payload)), 0
    for index, byte in enumerate(payload):
        total = (previous + seed + index) & 0xffffffff
        if total & 0x80000000:
            total -= 1 << 32
        # ARM SDIV/MSUB reproduces C# signed remainder, unlike Python's %.
        quotient = abs(total) // len(table)
        if total < 0:
            quotient = -quotient
        position = total - quotient * len(table)
        if position < 0:
            raise ValueError('Original transform would select a negative table index')
        output[index] = byte ^ table[position]
        previous = byte if decrypt else output[index]
    return bytes(output)


def request_frame(payload: bytes, table: bytes, seed: int, *, simple: bool,
                  first: bool, md5: str, duid='', user_uid='', user_did='',
                  proxy_data=None, bit7=False):
    for value in (md5, duid, user_uid, user_did, proxy_data):
        if value is not None and not isinstance(value, str):
            raise ValueError('Header fields must be strings or None')
    if any(type(value) is not bool for value in (simple, first, bit7)):
        raise ValueError('Frame flags must be boolean')
    header = str(seed) + (',' + proxy_data if proxy_data is not None else '') + '\n'
    md5, duid, user_uid, user_did = (value or '' for value in (md5, duid, user_uid, user_did))
    if simple:
        header += ('A,' if first else 'B,') + md5
    elif first:
        header += duid + ',' + md5
    else:
        header += user_uid + ',' + user_did + ',' + md5
    header += ',b\n' if bit7 else '\n'
    return base64.b64encode(header.encode('utf-8') + feedback_xor(payload, table, seed))


def decode_response_frame(text: str | bytes, table: bytes, seed: int):
    """Return the full frame, including its first cleartext header line.

    This mirrors PacketV4_Decrypt's callback result. Request and response
    framing differ; this is not an inverse of request_frame's two-line header.
    """
    try:
        encoded = text.encode('ascii') if isinstance(text, str) else text
        encoded = b''.join(encoded.split())
        data = base64.b64decode(encoded, validate=True)
    except (ValueError, UnicodeError, binascii.Error):
        return b''  # Original helper reports invalid Base64 as an empty result.
    if not data:
        return b''
    split = data.find(b'\n')
    if split < 0:
        raise ValueError('Original response decoder requires a header newline')
    split += 1
    return data[:split] + feedback_xor(data[split:], table, seed, decrypt=True)
