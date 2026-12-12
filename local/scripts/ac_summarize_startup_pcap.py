"""Summarize bounded lab PCAP metadata; never print HTTP paths or payloads."""
import argparse
from collections import Counter, defaultdict
import hashlib
import ipaddress
import json
from pathlib import Path
import struct


def dns_name(data, offset, depth=0):
    if depth > 10:
        raise ValueError('DNS pointer depth')
    labels = []
    while offset < len(data):
        size = data[offset]; offset += 1
        if not size:
            return '.'.join(labels), offset
        if size & 0xc0 == 0xc0:
            if offset >= len(data):
                raise ValueError('Truncated DNS pointer')
            name, _ = dns_name(data, ((size & 63) << 8) | data[offset], depth + 1)
            labels.append(name)
            return '.'.join(labels), offset + 1
        if size > 63 or offset + size > len(data):
            raise ValueError('Invalid DNS label')
        labels.append(data[offset:offset + size].decode('ascii', errors='replace'))
        offset += size
    raise ValueError('Truncated DNS name')


def server_names(data):
    """Read visible SNI in a complete initial TLS ClientHello record."""
    if len(data) < 9 or data[0] != 22 or data[5] != 1:
        return []
    end = 5 + int.from_bytes(data[3:5], 'big')
    if end > len(data):
        return []
    try:
        at = 9 + 2 + 32
        at += 1 + data[at]
        at += 2 + int.from_bytes(data[at:at + 2], 'big')
        at += 1 + data[at]
        ext_end = at + 2 + int.from_bytes(data[at:at + 2], 'big'); at += 2
        if ext_end > end:
            return []
        names = []
        while at + 4 <= ext_end:
            kind, size = struct.unpack_from('!HH', data, at); at += 4
            if at + size > ext_end:
                return []
            if kind == 0:
                pos = at + 2
                while pos + 3 <= at + size:
                    name_type = data[pos]
                    n = int.from_bytes(data[pos + 1:pos + 3], 'big'); pos += 3
                    if pos + n > at + size:
                        return []
                    if name_type == 0:
                        names.append(data[pos:pos + n].decode('ascii', errors='replace'))
                    pos += n
            at += size
        return names
    except (IndexError, struct.error):
        return []


def main():
    parser = argparse.ArgumentParser(); parser.add_argument('pcap', type=Path); args = parser.parse_args()
    raw = args.pcap.read_bytes()
    if len(raw) > 8 * 1024 * 1024 or len(raw) < 24:
        raise ValueError('Unexpected bounded capture size')
    magic = raw[:4]
    if magic not in (b'\xd4\xc3\xb2\xa1', b'\xa1\xb2\xc3\xd4', b'\x4d\x3c\xb2\xa1', b'\xa1\xb2\x3c\x4d'):
        raise ValueError('Not a supported classic PCAP')
    order = '<' if magic in (b'\xd4\xc3\xb2\xa1', b'\x4d\x3c\xb2\xa1') else '>'
    link = struct.unpack_from(order + 'I', raw, 20)[0]
    if link not in (1, 113, 276, 101):
        raise ValueError('Unsupported link type')
    counts, dns, responses = Counter(), Counter(), Counter()
    flows = defaultdict(list); connections = Counter()
    offset, timestamps = 24, []
    while offset + 16 <= len(raw):
        seconds, fraction, captured, original = struct.unpack_from(order + 'IIII', raw, offset); offset += 16
        if captured > original or captured > 65536 or offset + captured > len(raw):
            raise ValueError('Invalid or truncated packet record')
        packet = raw[offset:offset + captured]; offset += captured
        counts['packets'] += 1
        timestamps.append(seconds + fraction / (1e9 if magic in (b'\x4d\x3c\xb2\xa1', b'\xa1\xb2\x3c\x4d') else 1e6))
        start = {1: 14, 113: 16, 276: 20, 101: 0}[link]
        if len(packet) < start + 20:
            continue
        data = packet[start:]; version = data[0] >> 4
        if version == 4:
            hlen = (data[0] & 15) * 4
            if hlen < 20 or len(data) < hlen or struct.unpack_from('!H', data, 6)[0] & 0x1fff:
                continue
            protocol = data[9]; src = str(ipaddress.ip_address(data[12:16])); dst = str(ipaddress.ip_address(data[16:20]))
            body = data[hlen:min(len(data), int.from_bytes(data[2:4], 'big'))]
        elif version == 6 and len(data) >= 40:
            protocol = data[6]; src = str(ipaddress.ip_address(data[8:24])); dst = str(ipaddress.ip_address(data[24:40]))
            body = data[40:40 + int.from_bytes(data[4:6], 'big')]
        else:
            continue
        if protocol == 17 and len(body) >= 20:
            sport, dport = struct.unpack_from('!HH', body)
            if 53 in (sport, dport):
                msg = body[8:]; flags, questions = struct.unpack_from('!HH', msg, 2)
                try:
                    name, _ = dns_name(msg, 12)
                    if questions:
                        dns[name] += 1
                        if flags & 0x8000:
                            responses[str(flags & 15)] += 1
                except ValueError:
                    counts['unparsed_dns_messages'] += 1
        elif protocol == 6 and len(body) >= 20:
            sport, dport, sequence = struct.unpack_from('!HHI', body)
            hlen = (body[12] >> 4) * 4
            if hlen < 20 or hlen > len(body):
                continue
            flags = body[13]; counts['tcp_packets'] += 1
            if flags & 4: counts['tcp_rst_packets'] += 1
            if flags & 2: counts['tcp_syn_packets'] += 1
            if dport in (80, 443):
                connections[(dst, dport)] += 1
                payload = body[hlen:]
                if payload and sum(len(x[1]) for x in flows[(src, sport, dst, dport)]) < 8192:
                    flows[(src, sport, dst, dport)].append((sequence, payload))
    names = Counter()
    for chunks in flows.values():
        merged, end = bytearray(), None
        for seq, payload in sorted(chunks):
            if end is None:
                end = seq
            if seq > end:
                break
            skip = max(0, end - seq)
            if skip < len(payload):
                merged.extend(payload[skip:]); end = seq + len(payload)
        names.update(server_names(merged))
    report = {'pcap_sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw), 'link_type': link,
              'capture_duration_seconds': round(max(timestamps) - min(timestamps), 3) if timestamps else 0,
              'counts': dict(counts), 'dns_question_names': dict(sorted(dns.items())),
              'dns_response_codes': dict(responses), 'visible_tls_server_names': dict(sorted(names.items())),
              'outbound_http_https_destinations': [{'ip': ip, 'port': port, 'packets': count} for (ip, port), count in sorted(connections.items())],
              'limits': ['Dedicated guest startup traffic; not a game-UID-only trace.',
                         'No TLS decryption, HTTP paths, credentials or payload contents in this summary.',
                         'SNI requires a captured initial ClientHello; absence does not imply no connection.',
                         'No IPv6 extension-header or fragmented-IP reconstruction.'],
              'resource_operations_captured': False, 'offline_backend_implemented': False}
    path = args.pcap.parent / 'network-summary.json'
    path.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'report': str(path), 'packets': counts['packets'], 'tls_server_names': sorted(names), 'dns_names': sorted(dns)}))


if __name__ == '__main__':
    main()
