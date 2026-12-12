"""Decode the bounded bridge samples and correlate signal/guest/fatal records."""
import argparse
from bisect import bisect_right
from collections import Counter
import json
from pathlib import Path
import struct
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
from ac_decode_perf_exit import mappings


def source_report(folder, report):
    pid=report['pid']
    for line in (folder/'watcher.private.txt').read_text(errors='replace').splitlines():
        if not line.startswith('{'):continue
        try:row=json.loads(line)
        except json.JSONDecodeError:continue
        if row.get('pid')==pid and 'client-error-state' in row.get('report',''):
            return Path(row['report'])
        if report.get('local_service_route') and row.get('game_pid')==pid and row.get('run_folder'):
            path=Path(row['run_folder'])/'trial.json'
            trial=json.loads(path.read_text(encoding='utf8'))
            if (trial.get('created_by_this_task') is not True or trial.get('game_pid')!=pid
                    or trial.get('instance_index')!=1 or trial.get('upstream') is not None):
                raise ValueError('Local trace source ownership mismatch')
            return path
    if report.get('created_by_this_task') is True and (folder/f'maps-{pid}.private.txt').exists():
        return folder/'result.json'
    raise RuntimeError('Source-matched watcher folder not found')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('folder', type=Path)
    parser.add_argument('--summary-only',action='store_true',help='Avoid exporting all events or disassembling routine nonfatal signals')
    args = parser.parse_args()
    report = json.loads((args.folder / 'result.json').read_text())
    pid = report['pid']
    origin=source_report(args.folder,report)
    source=origin.parent
    own_maps = args.folder / f'maps-{pid}.private.txt'
    map_file = own_maps if own_maps.exists() else source / f'maps-{pid}.private.txt'
    entries = mappings(map_file)
    entries.sort(key=lambda item: item['start'])
    starts = [item['start'] for item in entries]

    def resolve(address):
        index = bisect_right(starts, address) - 1
        if index < 0 or address >= entries[index]['end']:
            return {'address': hex(address), 'mapped': False}
        entry = entries[index]
        return {'address': hex(address), 'mapped': True, 'path': entry['path'],
                'permissions': entry['permissions'],
                'file_offset': hex(address - entry['start'] + entry['file_offset'])}

    events, lost, incomplete, ignored = [], Counter(), Counter(), Counter()
    for round_data in report['rounds']:
        for name, filename in round_data['files'].items():
            for line in (args.folder / filename).read_text(errors='replace').splitlines():
                if not line.startswith('{'):
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    incomplete[name] += 1; continue
                if 'record_hex' not in row:
                    continue
                raw = bytes.fromhex(row['record_hex'])
                kind, _, length = struct.unpack_from('<IHH', raw)
                if length != len(raw):
                    raise ValueError('Partial binary perf record')
                if kind == 2:
                    lost[name] += struct.unpack_from('<Q', raw, 16)[0]; continue
                if kind != 9:
                    ignored[name] += 1; continue
                tgid, tid, timestamp, raw_size = struct.unpack_from('<IIQI', raw, 8)
                if tgid != pid or not 8 <= raw_size <= 1024 or 28 + raw_size > len(raw):
                    raise ValueError('Wrong PID or oversized raw trace payload')
                payload = raw[28:28 + raw_size]
                fmt = report['events'][name]['fields']
                values = {key: int.from_bytes(payload[field['offset']:field['offset'] + field['size']],
                                              'little', signed=key in {'signal', 'sigcode'})
                          for key, field in fmt.items()}
                row = {'event': name, 'pid': tgid, 'tid': tid, 'timestamp_ns': timestamp,
                       'round': round_data['number'], 'values': {k: (v if k in {'signal', 'sigcode', 'status'} else hex(v))
                                                             for k, v in values.items()}}
                for key in ('host_pc', 'arm_pc', 'arm_lr', 'sigaddr'):
                    if key in values:
                        row[key] = resolve(values[key])
                if name == 'dispatch' and (not args.summary_only or values.get('signal')==6):
                    code = b''.join(values[f'arm_code{i}'].to_bytes(8, 'little') for i in range(8))
                    row['arm_pc_instructions'] = [f'{ins.address:x} {ins.mnemonic} {ins.op_str}'
                                                  for ins in Cs(CS_ARCH_ARM64, CS_MODE_ARM).disasm(code, values['arm_pc'])]
                    row['arm_stack_mapped_values'] = [
                        {'index': i, 'location': resolve(values[f'arm_s{i}'])} for i in range(16)
                        if resolve(values[f'arm_s{i}'])['mapped']]
                events.append(row)
    events.sort(key=lambda row: row['timestamp_ns'])
    seen = set()
    unique = []
    for row in events:
        key = (row['event'], row['tid'], row['timestamp_ns'])
        if key not in seen:
            unique.append(row); seen.add(key)
    events = unique
    fatalities = []
    for row in events:
        if row['event'] != 'fatal':
            continue
        nearby = [event for event in events if event['tid'] == row['tid'] and event['event'] != 'fatal'
                  and 0 <= row['timestamp_ns'] - event['timestamp_ns'] <= 1_000_000_000]
        fatalities.append({'fatal': row, 'preceding_same_thread_records_within_one_second': nearby[-8:]})
    summary = {
        'pid': pid, 'watcher_report': str(origin), 'map_snapshot': str(map_file),
        'events_by_kind': dict(Counter(row['event'] for row in events)),
        'incoming_signal_counts': dict(Counter(str(row['values'].get('signal')) for row in events if row['event'] == 'entry')),
        'dispatch_status_counts': dict(Counter(str(row['values'].get('status')) for row in events if row['event'] == 'dispatch')),
        'lost_records': dict(lost), 'incomplete_text_records': dict(incomplete),
        'correlated_fatalities': fatalities,
        'full_events_private_file': None if args.summary_only else 'events-decoded.private.json',
        'summary_only':args.summary_only,
        'limits': ['Temporary software probes can change timing or protection response.',
                   'Mapped stack words are candidates, not a fully unwound guest call stack.',
                   'Failure to observe a fatal event in this bounded run does not establish stable gameplay.'],
    }
    if not args.summary_only:
        (args.folder / 'events-decoded.private.json').write_text(json.dumps(events, indent=2) + '\n')
    (args.folder / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps({'report': str(args.folder / 'summary.json'), 'events': summary['events_by_kind'],
                      'signals': summary['incoming_signal_counts'], 'fatalities': len(fatalities), 'lost': dict(lost)}))


if __name__ == '__main__':
    main()
