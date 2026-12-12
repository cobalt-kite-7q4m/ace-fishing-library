"""Build an explicit experimental bridge guard A/B helper; not a default fix."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
STAGE = Path('D:/GameRip/acefishing/build/android-probes')
LIB = ROOT/'artifacts/acefishing-source-review/latest-10.3.1/inputs/arm64-v8a/libcompatible.so'
LIB_SHA = '81ebc2db13893210e0d6b562c1ac375f8115c70e467e230054ca3ad8805f4d80'
ZIG = Path('D:/GameRip/acefishing/tools/native-analysis-portable/zig-windows-x86_64-0.13.0/zig.exe')


def main():
    original = LIB.read_bytes()
    if hashlib.sha256(original).hexdigest() != LIB_SHA:
        raise ValueError('Original compatible bridge fingerprint changed')
    body = original[0x86ce4:0x86d38]
    offset = 0x86d20-0x86ce4
    if body[offset:offset+4] != bytes.fromhex('a1000054'):
        raise ValueError('Expected source conditional branch')
    header = ('#define BRIDGE_BODY_RVA 0x86ce4UL\n'
              f'#define BRIDGE_BODY_SIZE {len(body)}\n#define BRIDGE_GUARD_OFFSET {offset}\n'
              'static const unsigned char bridge_guard_trial[4]={0x1f,0x20,0x03,0xd5};\n'
              'static const unsigned char bridge_body_original[BRIDGE_BODY_SIZE]={'
              + ','.join(hex(v) for v in body) + '};\n')
    header_path = STAGE/'local_bridge_guard_trial_signature.h'
    header_path.write_text(header, encoding='ascii')
    source = ROOT/'scripts/ac_trial_local_bridge_guard.c'
    target = STAGE/'af-trial-local-bridge-guard'
    command = [str(ZIG), 'cc', '-target', 'x86_64-linux-musl', '-O2', '-nostdlib', '-static',
               '-ffreestanding', '-fno-builtin', '-fno-stack-protector', '-Wl,-e,_start',
               '-I'+str(STAGE), str(source), '-o', str(target)]
    subprocess.run(command, check=True, timeout=120)
    report = {'experimental': True, 'default_startup_changed': False, 'library_sha256': LIB_SHA,
              'source_function_rva': '0x86ce4', 'source_function_size': len(body),
              'guard_rva': '0x86d20', 'original_instruction': 'a1000054',
              'trial_instruction': '1f2003d5', 'changed_bytes': 4,
              'restore_supported': True, 'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
              'common_source_sha256': hashlib.sha256((ROOT/'scripts/ac_mem_probe.c').read_bytes()).hexdigest(),
              'header_sha256': hashlib.sha256(header.encode('ascii')).hexdigest(),
              'binary_sha256': hashlib.sha256(target.read_bytes()).hexdigest(), 'command': command,
              'limitation': 'Conditional stack-guard skip is an A/B hypothesis, not proof of a benign guard failure.'}
    dest = ROOT/'artifacts/local-game/local-bridge-guard-trial-build-20261128.json'
    dest.write_text(json.dumps(report, indent=2)+'\n', encoding='utf8')
    print(json.dumps({'build': str(dest), 'experimental': True, 'default_startup_changed': False}))


if __name__ == '__main__':
    main()
