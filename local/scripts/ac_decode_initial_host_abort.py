"""Decode the initial native SIGABRT using that same crash's Unity map snapshot.

Offline only. No process launch, attachment, target write or address-space mixing.
Mapped stack words are candidates, not automatically a complete call chain.
"""
import argparse
import json
from pathlib import Path
import re
import struct


def tombstone_mappings(text, pid):
    owner = re.search(r'pid:\s*(\d+),\s*tid:\s*(\d+)', text)
    if owner is None or int(owner[1]) != pid:
        raise ValueError('Tombstone process ownership mismatch')
    pattern = re.compile(r"^\s*(?:--->\s*)?([0-9a-fA-F']+)-([0-9a-fA-F']+)\s+"
                         r"([rwx-]{3,4})\s+([0-9a-fA-F']+)\s+([0-9a-fA-F']+)(?:\s+(.*))?$")
    regions = []
    for line in text.splitlines():
        match = pattern.match(line)
        if match is None:
            continue
        start, last, offset, size = (int(match[i].replace("'", ''), 16) for i in (1, 2, 4, 5))
        if last < start or last-start+1 != size:
            raise ValueError('Unity memory-map size does not match inclusive bounds')
        regions.append({'start': start, 'end': last+1, 'permissions': match[3],
                        'file_offset': offset, 'path': (match[6] or '').split(' (BuildId:')[0]})
    if not regions:
        raise ValueError('No memory maps in this tombstone')
    regions.sort(key=lambda r: r['start'])
    if any(a['end'] > b['start'] for a, b in zip(regions, regions[1:])):
        raise ValueError('Overlapping tombstone memory maps')
    return int(owner[2]), regions


def resolve(address, regions):
    row = next((r for r in regions if r['start'] <= address < r['end']), None)
    if row is None:
        return None
    return {'address': hex(address), 'path': row['path'], 'permissions': row['permissions'],
            'file_offset': hex(address-row['start']+row['file_offset'])}


def decode_sample(data, pid, crash_tid, regions):
    if len(data) < 112 or struct.unpack_from('<H', data, 6)[0] != len(data):
        raise ValueError('Truncated native perf sample')
    tgid, tid, timestamp, abi = struct.unpack_from('<IIQQ', data, 8)
    if tgid != pid or abi != 2:
        raise ValueError('Native perf process or register ABI mismatch')
    regs = struct.unpack_from('<9Q', data, 32)
    if regs[3] != 6 or regs[5] != pid or regs[4] != crash_tid:
        raise ValueError('Signal target does not match the crash snapshot')
    size = struct.unpack_from('<Q', data, 104)[0]
    if size > 2048 or 112+size+(8 if size else 0) > len(data):
        raise ValueError('Invalid bounded native stack')
    stack = data[112:112+size]
    dynamic = struct.unpack_from('<Q', data, 112+size)[0] if size else 0
    if dynamic > size:
        raise ValueError('Invalid available native stack length')
    candidates = []
    for offset in range(0, dynamic-7, 8):
        loc = resolve(struct.unpack_from('<Q', stack, offset)[0], regions)
        if loc and 'x' in loc['permissions']:
            candidates.append({'stack_offset': offset, 'location': loc})
    chain, fp = [], regs[6]
    for _ in range(32):
        offset = fp-regs[7]
        if fp % 8 or offset < 0 or offset+16 > dynamic:
            break
        previous, ret = struct.unpack_from('<QQ', stack, offset)
        loc = resolve(ret, regions)
        if not loc or 'x' not in loc['permissions']:
            break
        chain.append({'frame_pointer': hex(fp), 'return': loc})
        if previous <= fp:
            break
        fp = previous
    return {'pid': pid, 'sender_tid': tid, 'receiver_tid': crash_tid, 'time_ns': timestamp,
            'instruction': resolve(regs[8], regions), 'stack_bytes': dynamic,
            'registers': dict(zip(('rax','rbx','rcx','rdx','rsi','rdi','rbp','rsp','rip'), map(hex, regs))),
            'frame_pointer_chain': chain, 'mapped_stack_candidates': candidates}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('folder', type=Path)
    parser.add_argument('--pid', type=int, required=True)
    args = parser.parse_args()
    text = (args.folder/'initial-abort-tombstone.private.txt').read_text(encoding='utf8')
    tid, regions = tombstone_mappings(text, args.pid)
    pc = re.search(r'\bsp\s+[0-9a-f]+\s+lr\s+[0-9a-f]+\s+pc\s+([0-9a-f]+)', text)
    first = re.search(r'#00 pc\s+([0-9a-f]+)\s+(\S+)', text)
    anchor = resolve(int(pc[1], 16), regions) if pc else None
    verified = bool(anchor and first and anchor['path'] == first[2]
                    and int(anchor['file_offset'], 16) == int(first[1], 16))
    if not verified:
        raise ValueError('Memory-map anchor does not match the original ARM backtrace')
    samples, diagnostics = [], []
    raw = args.folder/f'perf-abort-{args.pid}.private.jsonl'
    for line in raw.read_text(encoding='utf8').splitlines():
        row = json.loads(line)
        if 'record_hex' not in row:
            diagnostics.append(row)
            continue
        data = bytes.fromhex(row['record_hex'])
        kind = struct.unpack_from('<I', data)[0]
        if kind == 9:
            samples.append(decode_sample(data, args.pid, tid, regions))
        elif kind == 2:
            diagnostics.append({'kernel_lost_samples': struct.unpack_from('<Q', data, 16)[0]})
    report = {'mapping_source': 'Same-PID Unity crash snapshot; inclusive bounds verified',
              'pid': args.pid, 'crash_tid': tid, 'map_count': len(regions),
              'arm_backtrace_anchor_verified': verified, 'anchor': anchor,
              'samples': samples, 'diagnostics': diagnostics,
              'limits': ['Stack candidates alone do not establish a complete call chain.',
                         'Only x86-64 user registers 0..8 and up to 2048 stack bytes were retained.']}
    out = args.folder/'initial-host-abort-decoded.json'
    out.write_text(json.dumps(report, indent=2)+'\n', encoding='utf8')
    print(json.dumps({'report': str(out), 'samples': len(samples), 'anchor_verified': verified}))


if __name__ == '__main__':
    main()
