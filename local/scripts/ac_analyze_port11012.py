"""Summarize length-prefixed TCP/11012 frames in saved captures."""

import argparse
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from itertools import pairwise
import json
from pathlib import Path
from statistics import median
import sys

try:
    import dpkt
except ModuleNotFoundError:
    capture_dependencies = Path(__file__).resolve().parents[1] / '.cache/ace-live-capture/python'
    sys.path.insert(0, str(capture_dependencies))
    try:
        import dpkt
    except ModuleNotFoundError as error:
        raise SystemExit('dpkt is required to read capture files.') from error


PORT = 11012
TAIPEI = timezone(timedelta(hours=8))
SEQUENCE_MODULUS = 1 << 32
PCAPNG_MAGIC = bytes.fromhex('0a0d0d0a')


@dataclass
class Direction:
    first_sequence: int | None = None
    segments: list[tuple[int, float, bytes]] = field(default_factory=list)


@dataclass
class Connection:
    first_seen: float
    last_seen: float
    sent: Direction = field(default_factory=Direction)
    received: Direction = field(default_factory=Direction)


def sequence_offset(sequence, origin):
    half = SEQUENCE_MODULUS // 2
    return (sequence - origin + half) % SEQUENCE_MODULUS - half


def summarize_direction(direction):
    frames = defaultdict(list)
    stream = bytearray()
    offsets, arrival_times = [], []
    missing_bytes = 0

    if direction.segments:
        origin = direction.first_sequence
        if origin is None:
            origin = direction.segments[0][0]
        ordered = sorted(
            (sequence_offset(sequence, origin), timestamp, payload)
            for sequence, timestamp, payload in direction.segments
        )
        cursor = 0 if direction.first_sequence is not None else ordered[0][0]
        for position, timestamp, payload in ordered:
            if position > cursor:
                missing_bytes = position - cursor
                break
            overlap = cursor - position
            if overlap < len(payload):
                offsets.append(len(stream))
                arrival_times.append(timestamp)
                stream.extend(payload[overlap:])
                cursor = position + len(payload)

    offset = 0
    while offset + 2 <= len(stream):
        size = int.from_bytes(stream[offset:offset + 2], 'big')
        if size < 2 or offset + size > len(stream):
            break
        frames[size].append(arrival_times[bisect_right(offsets, offset) - 1])
        offset += size

    sizes = {}
    for size, timestamps in sorted(frames.items()):
        gaps = [later - earlier for earlier, later in pairwise(sorted(timestamps))]
        sizes[str(size)] = {'count': len(timestamps), 'median_interval_seconds': round(median(gaps), 3) if gaps else None}

    return {
        'captured_initial_sequence': direction.first_sequence is not None,
        'frames': sum(len(timestamps) for timestamps in frames.values()),
        'sizes_bytes_including_length_prefix': sizes,
        'unparsed_bytes_before_first_gap': len(stream) - offset,
        'missing_bytes_at_first_gap': missing_bytes,
    }


def analyze(path):
    active, connections = {}, []
    matched_packets = 0

    with path.open('rb') as file:
        magic = file.read(4)
        file.seek(0)
        reader = dpkt.pcapng.Reader(file) if magic == PCAPNG_MAGIC else dpkt.pcap.Reader(file)
        link_type = reader.datalink()
        if link_type not in (1, 12, 101):
            raise ValueError(f'Unsupported link type {link_type}. Expected raw IP or Ethernet.')

        for timestamp, packet in reader:
            try:
                if link_type == 1:
                    ip = dpkt.ethernet.Ethernet(packet).data
                elif packet and packet[0] >> 4 == 4:
                    ip = dpkt.ip.IP(packet)
                else:
                    ip = dpkt.ip6.IP6(packet)
            except (dpkt.UnpackError, IndexError):
                continue
            if not isinstance(ip, (dpkt.ip.IP, dpkt.ip6.IP6)):
                continue
            tcp = ip.data
            if not isinstance(tcp, dpkt.tcp.TCP) or PORT not in (tcp.sport, tcp.dport):
                continue
            matched_packets += 1
            timestamp = float(timestamp)
            sent = tcp.dport == PORT
            source, destination = (ip.src, tcp.sport), (ip.dst, tcp.dport)
            endpoints = (source, destination) if sent else (destination, source)
            syn = bool(tcp.flags & dpkt.tcp.TH_SYN)
            opening = sent and syn and not (tcp.flags & dpkt.tcp.TH_ACK)
            payload_sequence = (tcp.seq + int(syn)) % SEQUENCE_MODULUS

            connection = active.get(endpoints)
            if connection is None or (opening and connection.sent.first_sequence != payload_sequence):
                connection = Connection(timestamp, timestamp)
                active[endpoints] = connection
                connections.append(connection)
            connection.last_seen = timestamp

            direction = connection.sent if sent else connection.received
            if syn and direction.first_sequence is None:
                direction.first_sequence = payload_sequence
            if tcp.data:
                direction.segments.append((payload_sequence, timestamp, tcp.data))

    results = []
    for connection in connections:
        results.append({
            'first_seen_taipei': datetime.fromtimestamp(connection.first_seen, TAIPEI).isoformat(timespec='milliseconds'),
            'observed_seconds': round(connection.last_seen - connection.first_seen, 3),
            'client_to_server': summarize_direction(connection.sent),
            'server_to_client': summarize_direction(connection.received),
        })
    return {'file': str(path), 'port': PORT, 'matching_tcp_packets': matched_packets, 'connections': results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture', type=Path, nargs='+', help='Saved PCAP or single-interface PCAPNG file.')
    args = parser.parse_args()
    try:
        reports = [analyze(path) for path in args.capture]
    except (OSError, ValueError, dpkt.UnpackError) as error:
        parser.exit(1, f'{parser.prog}: {error}\n')
    print(json.dumps(reports, indent=2, ensure_ascii=True))


if __name__ == '__main__':
    main()
