"""Prepare/remove one explicit per-package LD_PRELOAD address-layout control.

Only owned MEmu instance 1. The original APK and extracted libraries must match
their source fingerprints. This command does not launch the game.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess

import ac_capture_lab_runtime as capture
from ac_start_environment_trial import STAGE, GUEST, EXPECTED_APK
from ac_trial_local_bridge_leaf import checked_library, SOURCE_SHA

ROOT = Path(__file__).resolve().parents[1]
META = ROOT/'artifacts/local-game/address-layout-trial-20261128.json'
PROP = 'wrap.'+capture.PACKAGE
GUEST_LIB = '/data/local/tmp/af-address-reserve.so'
GUEST_WRAPPER = '/data/local/tmp/af-address-wrap.sh'
VALUE = GUEST_WRAPPER
ZIG = Path('D:/GameRip/acefishing/tools/native-analysis-portable/zig-windows-x86_64-0.13.0/zig.exe')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--remove', action='store_true')
    args = parser.parse_args()
    if args.remove:
        # Removing our launch property is safe with a live process and must
        # remain possible when a failed wrapper repeatedly restarts a service.
        capture.select_memu_compat('compat')
        before = capture.shell('getprop '+PROP)
        report = json.loads(META.read_text(encoding='utf8'))
        if report.get('created_by_this_task') is not True or report.get('property') != PROP or report.get('value') != VALUE:
            raise ValueError('Unowned address wrapper')
        if before not in {VALUE, report['previous_value']}:
            raise ValueError('Property now belongs to another operation')
        capture.shell(f"su -c 'setprop {PROP} \"{report['previous_value']}\"'")
        report['wrapper_removed_verified'] = capture.shell('getprop '+PROP) == report['previous_value']
        report['removed_at'] = datetime.now(timezone.utc).isoformat()
        META.write_text(json.dumps(report, indent=2)+'\n', encoding='utf8')
        if not report['wrapper_removed_verified']:
            raise RuntimeError('Wrapper restore readback failed')
        print(json.dumps({'wrapper_removed_verified': True}))
        return
    library = checked_library()
    if capture.shell(f'su -c "sha256sum {library}"').split()[0] != SOURCE_SHA:
        raise ValueError('Restore the original extracted native library first')
    before = capture.shell('getprop '+PROP)
    if before:
        raise ValueError('Existing package wrapper must not be overwritten')
    source = ROOT/'scripts/ac_local_address_reserve.c'
    target = STAGE/'libaf-address-reserve.so'
    command = [str(ZIG),'cc','-target','x86_64-linux-musl','-O2','-fPIC','-shared','-nostdlib',
               '-ffreestanding','-fno-builtin','-fno-stack-protector',str(source),'-o',str(target)]
    subprocess.run(command, check=True, timeout=90)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    capture.command('push', str(target), GUEST_LIB)
    capture.shell(f'su -c "chmod 644 {GUEST_LIB}"')
    if capture.shell(f'su -c "sha256sum {GUEST_LIB}"').split()[0] != digest:
        raise ValueError('Address control deployment fingerprint mismatch')
    # This owned shell exits after the constructor, releasing its reservation.
    capture.shell(f"su -c 'LD_PRELOAD={GUEST_LIB} /system/bin/sh -c true --af-address-reserve-control'")
    control = json.loads(capture.shell(f'su -c "cat {GUEST}/address-reserve-control.json"'))
    if control.get('control') is not True or control.get('exact_reservation') is not True or control.get('existing_mapping_overwritten') is not False:
        raise ValueError('Native constructor address control failed')
    wrapper = ROOT/'scripts/ac_local_address_wrap.sh'
    wrapper_bytes = wrapper.read_bytes()
    if b'\r' in wrapper_bytes:
        raise ValueError('Android wrapper must use LF line endings')
    capture.command('push', str(wrapper), GUEST_WRAPPER)
    capture.shell(f'su -c "chmod 755 {GUEST_WRAPPER}"')
    wrapper_sha = hashlib.sha256(wrapper_bytes).hexdigest()
    if capture.shell(f'su -c "sha256sum {GUEST_WRAPPER}"').split()[0] != wrapper_sha:
        raise ValueError('Wrapper deployment fingerprint mismatch')
    report = {'created_by_this_task': True, 'instance_index': 1,
              'created_at': datetime.now(timezone.utc).isoformat(),
              'property': PROP, 'previous_value': before, 'value': VALUE,
              'native_library': GUEST_LIB, 'helper_sha256': digest,
              'wrapper_sha256': wrapper_sha,
              'defers_package_alias_until_android_binds_actual_application': True,
              'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
              'control': control, 'apk_sha256': EXPECTED_APK,
              'original_extracted_library_sha256': SOURCE_SHA,
              'base': '0x09000000', 'end': '0x10000000',
              'reservation_is_virtual_prot_none': True, 'uses_map_fixed': False,
              'original_game_code_changed': False, 'default_launcher_changed': False,
              'game_startup_success': False, 'experimental': True}
    META.write_text(json.dumps(report, indent=2)+'\n', encoding='utf8')
    capture.shell(f"su -c 'setprop {PROP} \"{VALUE}\"'")
    report['property_readback_verified'] = capture.shell('getprop '+PROP) == VALUE
    META.write_text(json.dumps(report, indent=2)+'\n', encoding='utf8')
    if not report['property_readback_verified']:
        raise RuntimeError('Package wrapper readback failed; do not launch')
    print(json.dumps({'prepared': True, 'constructor_control_verified': True,
                      'property_readback_verified': True, 'default_launcher_changed': False}))


if __name__ == '__main__':
    main()
