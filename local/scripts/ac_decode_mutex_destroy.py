"""Match bounded host-mutex entry samples to the actual abort address."""
import argparse
from bisect import bisect_right
from collections import Counter
import json
from pathlib import Path
import re
import struct
from ac_decode_perf_exit import mappings


def main():
    parser = argparse.ArgumentParser(); parser.add_argument('folder', type=Path)
    parser.add_argument('--exit-entry', action='store_true')
    parser.add_argument('--arm-exit-source', action='store_true'); args = parser.parse_args()
    report = json.loads((args.folder / 'result.json').read_text(encoding='utf-8'))
    pid = report['initial_pid']
    entries = mappings(args.folder / f'maps-{pid}.private.txt')
    entries.sort(key=lambda x: x['start'])
    starts = [x['start'] for x in entries]
    def resolve(address, _entries):
        index = bisect_right(starts, address) - 1
        if index < 0 or address >= entries[index]['end']:
            return None
        e = entries[index]
        return {'address': hex(address), 'path': e['path'], 'permissions': e['permissions'],
                'file_offset': hex(address - e['start'] + e['file_offset'])}
    logs = (args.folder / 'logcat.private.txt').read_text(errors='replace')
    addresses = sorted(set(re.findall(r'destroyed mutex \((0x[0-9a-f]+)\)', logs)))
    names, events, lost, diagnostics = {}, [], 0, []
    prefix = 'arm-exit-source' if args.arm_exit_source else ('exit-entry' if args.exit_entry else 'mutex-destroy')
    for line in (args.folder / f'{prefix}-{pid}.private.jsonl').read_text(errors='replace').splitlines():
        if not line.startswith('{'):
            continue
        row = json.loads(line)
        if 'thread_name' in row:
            names[row['observed_tid']] = row['thread_name']
        if 'record_hex' not in row:
            diagnostics.append(row); continue
        data = bytes.fromhex(row['record_hex']); kind, _, length = struct.unpack_from('<IHH', data)
        if length != len(data):
            raise ValueError('Incomplete record')
        if kind == 2:
            lost += struct.unpack_from('<Q', data, 16)[0]; continue
        if kind != 9:
            continue
        tgid, tid, timestamp = struct.unpack_from('<IIQ', data, 8)
        at = 24; trace_values = None
        if 'arm_context_observer' in report:
            raw_size = struct.unpack_from('<I', data, at)[0]
            if raw_size > 1024 or at + 4 + raw_size > len(data):
                raise ValueError('Unexpected tracepoint payload size')
            payload = data[at + 4:at + 4 + raw_size]
            fields = report['arm_context_observer'].get('arm_exit_source_fields', report['arm_context_observer']['fields']) if args.arm_exit_source else report['arm_context_observer']['fields']
            trace_values = {key: int.from_bytes(payload[v['offset']:v['offset'] + v['size']], 'little')
                            for key, v in fields.items()}
            at += 4 + raw_size
        abi = struct.unpack_from('<Q', data, at)[0]; at += 8
        if tgid != pid or abi != 2:
            raise ValueError('Unexpected process or register ABI')
        regs = struct.unpack_from('<17Q', data, at); at += 17 * 8
        size = struct.unpack_from('<Q', data, at)[0]; at += 8
        if size > 2048 or at + size + (8 if size else 0) > len(data):
            raise ValueError('Unexpected bounded stack size')
        stack = data[at:at + size]
        dynamic = struct.unpack_from('<Q', data, at + size)[0] if size else 0
        if dynamic > size:
            raise ValueError('Stack length out of bounds')
        caller = struct.unpack_from('<Q', stack)[0] if dynamic >= 8 else 0
        event = {'pid': tgid, 'tid': tid, 'thread_name': names.get(tid), 'timestamp_ns': timestamp,
                 'mutex': hex(regs[5]), 'instruction': resolve(regs[8], entries), 'caller': resolve(caller, entries),
                 'caller_raw': hex(caller), 'stack_bytes': dynamic,
                 'callee_saved_registers': {key: hex(regs[index]) for key, index in [('rbx', 1), ('rbp', 6),
                     ('r12', 13), ('r13', 14), ('r14', 15), ('r15', 16)]},
                 'mapped_stack_code_words': []}
        if trace_values is not None:
            event['arm_register_candidates'] = {key: hex(trace_values[key]) for key in ('context', 'arm_x0', 'arm_lr', 'arm_sp', 'arm_pc')}
            event['arm_x0_matches_native_argument'] = trace_values['arm_x0'] == regs[5]
            event['arm_lr_location'] = resolve(trace_values['arm_lr'], entries)
            event['arm_pc_location'] = resolve(trace_values['arm_pc'], entries)
            if args.arm_exit_source:
                event['mutex'] = hex(trace_values['mutex'])
                event['argument_0_semantics'] = 'Translated ARM exit status; not the host RDI value at this internal probe.'
                event['arm_x0_matches_native_argument'] = trace_values['arm_x0'] == trace_values['mutex']
                if 'code0' in trace_values:
                    code = b''.join(trace_values[f'code{i}'].to_bytes(8, 'little') for i in range(80))
                    name = f'arm-exit-caller-{len(events)}.private.bin'
                    (args.folder / name).write_bytes(code)
                    event['caller_code_snapshot'] = {'file': name, 'base': hex(trace_values['arm_lr']-512), 'bytes': len(code),
                        'scope': 'Synchronous kernel fetch around the translated exit return address.'}
            event['guest_stack_code_candidates'] = [
                {'byte_offset': index*8, 'value': hex(trace_values[f'arm_s{index}']), 'location': location}
                for index in range(16) if f'arm_s{index}' in trace_values
                and (location := resolve(trace_values[f'arm_s{index}'], entries))]
        for at in range(0, min(len(stack), dynamic) - 7, 8) if event['mutex'] in addresses else ():
            value = struct.unpack_from('<Q', stack, at)[0]; location = resolve(value, entries)
            if location and 'x' in location['permissions']:
                event['mapped_stack_code_words'].append({'byte_offset': at, 'location': location})
        events.append(event)
    matched = [e for e in events if e['mutex'] in addresses]
    callers = Counter((e['caller'] or {}).get('path', 'unmapped') for e in events)
    summary = {'pid': pid, 'decoded_destroy_calls': len(events), 'lost_records': lost,
               'abort_mutex_addresses': addresses, 'matched_destroy_calls': matched,
               'calls_by_caller_module': dict(callers), 'diagnostics': diagnostics,
               'thread_names': names, 'full_events_private_file': 'mutex-destroy-decoded.private.json',
               'limits': ['Entry samples do not establish a successful destroy return.',
                          'Kernel software probes can change timing and protection response.',
                          'Mapped stack words beyond the entry return address are not an unwound call chain.']}
    (args.folder / f'{prefix}-decoded.private.json').write_text(json.dumps(events, indent=2) + '\n', encoding='utf-8')
    if args.exit_entry or args.arm_exit_source:
        summary['event'] = 'exit(int) entry; mutex field contains exit status'
        summary['exit_entries'] = events
    output = args.folder / ('arm-exit-source-summary.json' if args.arm_exit_source else ('exit-entry-summary.json' if args.exit_entry else 'mutex-lifecycle-summary.json'))
    output.write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'report': str(output), 'destroy_calls': len(events), 'lost_records': lost,
                      'abort_mutex_addresses': addresses, 'matched_calls': len(matched), 'caller_modules': dict(callers)}))


if __name__ == '__main__':
    main()
