"""Pin the host bridge's fatal path without modifying its code or the APK."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from capstone import Cs, CS_ARCH_X86, CS_MODE_64

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'artifacts/acefishing-source-review/latest-10.3.1'
LIB = OUT / 'lab-runtime-capture-20261029/memu-system-libraries/libhoudini.so'
SHA = '852d545fefbec5f216f9beb202306df0c255c31d3bf6ee569e2fee7eaa088291'
RANGES = [(0x2f1a40, 0x2f1b0c), (0x2fc4a0, 0x2fc8a0)]


def main():
    data = LIB.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA:
        raise ValueError('Bridge differs from the source-matched runtime sample')
    md = Cs(CS_ARCH_X86, CS_MODE_64)
    decoded = {i.address: i for start, end in RANGES for i in md.disasm(data[start:end], start)}
    expected = {
        0x2f1aa8: ('movabs', 'rax, 0xdead0000'),
        0x2f1ab7: ('mov', 'byte ptr [rax], 0x61'),
        0x2fc755: ('cmp', 'r12d, 1'),
        0x2fc76f: ('cmp', 'r12d, 2'),
        0x2fc773: ('jne', '0x2fc85d'),
        0x2fc85d: ('call', '0x2f1a40'),
    }
    if any((decoded[a].mnemonic, decoded[a].op_str) != expected[a] for a in expected):
        raise ValueError('Source instructions no longer match the trace plan')
    folder = OUT / 'bridge-fatal-audit-20261030'
    folder.mkdir(exist_ok=True)
    for start, end in RANGES:
        lines = [f'{i.address:08x}  {i.bytes.hex():24s} {i.mnemonic:8s} {i.op_str}'
                 for i in md.disasm(data[start:end], start)]
        (folder / f'bridge-{start:x}.asm.txt').write_text('\n'.join(lines) + '\n')
    plan = {
        'updated_utc': datetime.now(timezone.utc).isoformat(),
        'host_library_sha256': SHA,
        'fault_instruction_file_offset': '0x2f1ab7',
        'fatal_function_file_offset': '0x2f1a40',
        'signal_handler_entry_file_offset': '0x2fc4a0',
        'signal_dispatch_context_file_offset': '0x2fc715',
        'fatal_dispatch_call_file_offset': '0x2fc85d',
        'verified_instructions': {hex(a): f'{m} {o}' for a, (m, o) in expected.items()},
        'existing_crash_r12_status': 3,
        'existing_crash_status_takes_fatal_branch': True,
        'initiating_guest_fault_identified': False,
        'trace_purpose': 'Capture the original incoming signal and translated ARM PC before the bridge deliberately faults.',
        'limits': [
            'The later 0xdead0000 write is a terminal action, not the original guest fault address.',
            'Status 3 follows this fatal dispatch branch; its full semantic name is not established.',
            'The generic bridge fatal routine has multiple callers.',
            'Kernel software probes can affect timing or protection response.',
        ],
        'android_context_reference': 'https://android.googlesource.com/platform/bionic/+/refs/tags/ndk-r20/libc/include/sys/ucontext.h',
    }
    (folder / 'plan.json').write_text(json.dumps(plan, indent=2) + '\n')
    print(json.dumps({'plan': str(folder / 'plan.json'), 'source_instructions_verified': True}))


if __name__ == '__main__':
    main()
