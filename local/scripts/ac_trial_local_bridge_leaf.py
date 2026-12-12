"""Explicit, reversible source-pinned leaf-function trial in MEmu instance 1.

The original getter at 0x86ce4 computes x0+8 using only pure ARM callees.
This experiment substitutes ADD X0,X0,#8; RET before Houdini loads the file.
It changes the extracted library, never the APK or any official account.
No launch is performed here. Restore requires the game to have stopped.
"""
from datetime import datetime, timezone
import argparse
import hashlib
import json
from pathlib import Path
import re

import ac_capture_lab_runtime as capture
from ac_start_environment_trial import EXPECTED_APK, GUEST

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'artifacts/acefishing-source-review/latest-10.3.1/inputs/arm64-v8a/libcompatible.so'
SOURCE_SHA = '81ebc2db13893210e0d6b562c1ac375f8115c70e467e230054ca3ad8805f4d80'
META = ROOT/'artifacts/local-game/bridge-leaf-trial-20261128.json'
RVA = 0x86ce4
LEAF = bytes.fromhex('00200091c0035fd6')
BACKUP = GUEST+'/bridge-leaf-original.private.so'
PATCH = GUEST+'/bridge-leaf-trial.private.so'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def equivalent_control(original):
    """Execute both shipped getter and substitute with independent ARM state."""
    from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM
    from unicorn import arm64_const as reg
    import random
    rng = random.Random(0x86ce4)
    cases = []
    # Every branch/callee reached by this source getter is included verbatim.
    code_end = 0x1b0000
    for index in range(32):
        argument = rng.randrange(0x200000, 0x2fffff)
        cookie = rng.getrandbits(64)
        preserved = [rng.getrandbits(64) for _ in range(11)]
        results = []
        for substitute in (False, True):
            uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
            uc.mem_map(0x1000000, code_end)
            uc.mem_write(0x1000000, original)
            if substitute:
                uc.mem_write(0x1000000+RVA, LEAF)
            uc.mem_map(0x3000000, 0x20000)
            uc.reg_write(reg.UC_ARM64_REG_SP, 0x3010000)
            uc.reg_write(reg.UC_ARM64_REG_TPIDR_EL0, 0x3018000)
            uc.mem_write(0x3018028, cookie.to_bytes(8, 'little'))
            uc.reg_write(reg.UC_ARM64_REG_X0, argument)
            for n, value in enumerate(preserved, 19):
                uc.reg_write(getattr(reg, 'UC_ARM64_REG_X'+str(n)), value)
            uc.reg_write(reg.UC_ARM64_REG_LR, 0x11a0000)
            uc.emu_start(0x1000000+RVA, 0x11a0000, count=128)
            results.append((uc.reg_read(reg.UC_ARM64_REG_X0),
                            uc.reg_read(reg.UC_ARM64_REG_SP),
                            [uc.reg_read(getattr(reg, 'UC_ARM64_REG_X'+str(n))) for n in range(19, 30)]))
        expected = (argument+8, 0x3010000, preserved)
        if results != [expected, expected]:
            raise ValueError('ARM getter equivalence control disagrees')
        cases.append(index)
    return {'arm_execution_cases': len(cases), 'return_pointer_verified': True,
            'stack_pointer_and_callee_saved_registers_preserved': True,
            'caller_saved_registers_and_flags_unspecified_by_abi': True,
            'emulator_runtime_not_proven_by_offline_control': True}


def checked_library():
    capture.select_memu_compat('compat')
    if capture.MEMU_INDEX != 1 or capture.pids():
        raise ValueError('This trial requires the stopped owned MEmu instance 1 game')
    apk = capture.shell('pm path '+capture.PACKAGE).removeprefix('package:')
    if (not apk.startswith('/data/app/'+capture.PACKAGE+'-')
            or not apk.endswith('/base.apk')
            or not re.fullmatch(r'[a-zA-Z0-9._/+=-]+', apk)):
        raise ValueError('Unexpected installed package path')
    if capture.shell(f'su -c "sha256sum {apk}"').split()[0] != EXPECTED_APK:
        raise ValueError('Original installed APK fingerprint changed')
    library = apk.removesuffix('base.apk')+'lib/arm64/libcompatible.so'
    if capture.shell(f'su -c "readlink -f {library}"') != library:
        raise ValueError('Extracted library resolves outside the expected package')
    return library


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--restore', action='store_true')
    args = parser.parse_args()
    if args.apply and args.restore:
        raise ValueError('Choose apply or restore')
    original = SOURCE.read_bytes()
    if digest(original) != SOURCE_SHA:
        raise ValueError('Original source library changed')
    modified = original[:RVA]+LEAF+original[RVA+len(LEAF):]
    trial_sha = digest(modified)
    if not args.apply and not args.restore:
        print(json.dumps({'equivalence': equivalent_control(original),
                          'original_sha256': SOURCE_SHA, 'trial_sha256': trial_sha,
                          'function_rva': hex(RVA), 'replacement': LEAF.hex(),
                          'changed_byte_window': len(LEAF), 'guest_modified': False}))
        return
    library = checked_library()
    current = capture.shell(f'su -c "sha256sum {library}"').split()[0]
    if args.restore:
        previous = json.loads(META.read_text(encoding='utf8'))
        if (previous.get('created_by_this_task') is not True
                or previous.get('instance_index') != 1 or previous.get('library') != library
                or previous.get('trial_sha256') != trial_sha):
            raise ValueError('Trial ownership mismatch')
        if current == SOURCE_SHA:
            previous['restored_original_verified'] = True
        elif current == trial_sha:
            # Copying into the existing inode preserves its owner/mode/label.
            if capture.shell(f'su -c "sha256sum {BACKUP}"').split()[0] != SOURCE_SHA:
                raise ValueError('Original guest backup fingerprint changed')
            capture.shell(f'su -c "cat {BACKUP} >{library}"')
            previous['restored_original_verified'] = capture.shell(f'su -c "sha256sum {library}"').split()[0] == SOURCE_SHA
        else:
            raise ValueError('Extracted library has unrelated changes; refusing restore')
        previous['restored_at'] = datetime.now(timezone.utc).isoformat()
        META.write_text(json.dumps(previous, indent=2)+'\n', encoding='utf8')
        if not previous['restored_original_verified']:
            raise RuntimeError('Original library restore readback failed')
        print(json.dumps({'restored_original_verified': True, 'apk_modified': False}))
        return
    if current != SOURCE_SHA:
        raise ValueError('Extracted library is not the verified original; do not repeat apply')
    control = equivalent_control(original)
    report = {'created_by_this_task': True, 'instance_index': 1, 'library': library,
              'applied_at': datetime.now(timezone.utc).isoformat(),
              'original_sha256': SOURCE_SHA, 'trial_sha256': trial_sha,
              'backup': BACKUP, 'function_rva': hex(RVA), 'replacement': LEAF.hex(),
              'changed_byte_window': len(LEAF), 'equivalence': control,
              'apk_modified': False, 'default_launcher_changed': False,
              'extracted_native_library_changed': True,
              'restore_requires_stopped_game': True}
    META.write_text(json.dumps(report, indent=2)+'\n', encoding='utf8')
    capture.shell(f'su -c "cp {library} {BACKUP} && chmod 600 {BACKUP}"')
    if capture.shell(f'su -c "sha256sum {BACKUP}"').split()[0] != SOURCE_SHA:
        raise ValueError('Full original backup readback failed')
    patch_file = ROOT/'artifacts/local-game/bridge-leaf-trial.private.so'
    patch_file.write_bytes(modified)
    capture.command('push', str(patch_file), PATCH)
    if capture.shell(f'su -c "sha256sum {PATCH}"').split()[0] != trial_sha:
        raise ValueError('Full trial staging readback failed before library write')
    write_error = None
    try:
        capture.shell(f'su -c "cat {PATCH} >{library}"')
        report['write_verified'] = capture.shell(f'su -c "sha256sum {library}"').split()[0] == trial_sha
    except Exception as exc:
        report['write_verified'] = False
        write_error = exc
        report['write_error'] = {'type': type(exc).__name__, 'message': str(exc)}
    if not report['write_verified']:
        capture.shell(f'su -c "cat {BACKUP} >{library}"')
        report['rollback_verified'] = capture.shell(f'su -c "sha256sum {library}"').split()[0] == SOURCE_SHA
    META.write_text(json.dumps(report, indent=2)+'\n', encoding='utf8')
    if not report['write_verified']:
        raise RuntimeError('Trial write failed; inspect rollback audit before launching') from write_error
    print(json.dumps({'write_verified': True, 'equivalence_control_cases': 32,
                      'apk_modified': False, 'default_launcher_changed': False, 'audit': str(META)}))


if __name__ == '__main__':
    main()
