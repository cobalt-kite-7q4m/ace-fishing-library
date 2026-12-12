"""Restore only the owned local VM's disconnected control network.

MEmu's documented execcmd does not depend on ADB. Before connect, restore the
existing local-only firewall policy, and pin both the host UUID and guest token.
Never restarts adbd, changes authentication, or touches another emulator.
"""
from datetime import datetime, timezone
import argparse
import json
import ipaddress
from pathlib import Path
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from ac_isolate_local_client import local_control_rules

ROOT = Path(__file__).resolve().parents[1]
MEMUC = r'D:\Program Files\Microvirt\MEmu\memuc.exe'
PACKAGE = 'com.com2us.acefishing.normal.freefull.google.global.android.common'
DEST = ROOT / 'artifacts/local-game'
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
MEMU_INDEX = 2


def guest(command):
    path = DEST / 'restore-control-command.private.txt'
    with path.open('wb') as stream:
        result = subprocess.run([MEMUC, '-i', str(MEMU_INDEX), 'execcmd', command],
                                stdout=stream, stderr=subprocess.STDOUT,
                                timeout=20, creationflags=NO_WINDOW)
    if result.returncode:
        raise RuntimeError('MEmu guest command failed; private diagnostic retained')
    # memuc's return code alone does not prove a guest command succeeded.
    # All important mutations below have independent, exact readback checks.
    return path.read_text(encoding='utf8', errors='replace').strip()


def has_guest_address(addresses):
    # MEmu exposes a synthetic WLAN address (observed 192.168.232.2),
    # which need not equal the hypervisor NAT forwarding address.
    return any(not ipaddress.ip_address(value).is_loopback
               and not ipaddress.ip_address(value).is_unspecified
               for value in re.findall(r'\binet ([0-9.]+)/', addresses))


def main():
    global MEMU_INDEX
    parser=argparse.ArgumentParser();parser.add_argument('--profile',choices=['local','compat'],default='local')
    parser.add_argument('--attach-cable',action='store_true',help='Enable this VM cable after both isolation policies pass readback')
    args=parser.parse_args()
    index,name=(2,'AceFishing-Local') if args.profile=='local' else (1,'AceFishing-Compat')
    meta = json.loads((ROOT / '.cache/emulator-analysis' / ('memu-local-instance.json' if args.profile=='local' else 'memu-instance.json')).read_text(encoding='utf8'))
    config = Path(r'D:\Program Files\Microvirt\MEmu\MemuHyperv VMs')/f'MEmu_{index}'/f'MEmu_{index}.memu'
    machine = next(e for e in ET.parse(config).iter() if e.tag.rsplit('}', 1)[-1] == 'Machine')
    if (meta.get('created_by_this_task') is not True or meta.get('index') != index
            or meta.get('name') != name
            or machine.attrib.get('uuid') != meta.get('host_machine_uuid')):
        raise RuntimeError('Owned local VM identity mismatch')
    MEMU_INDEX=index
    if guest('cat /data/local/tmp/acefishing-fast-probe/lab-identity') != meta['owned_guest_identity_token']:
        raise RuntimeError('Owned guest marker mismatch')
    if guest('getprop sys.boot_completed') != '1':
        raise RuntimeError('Android boot is incomplete')
    if guest('pidof ' + PACKAGE):
        raise RuntimeError('Game is running; inspect it before restoring network')
    package = guest('pm list packages -U ' + PACKAGE)
    match = re.fullmatch('package:' + re.escape(PACKAGE) + r' uid:(\d+)', package)
    if not match or not 10000 <= int(match[1]) < 20000:
        raise RuntimeError('Game UID mismatch')
    chain = 'AFACELOCAL_' + match[1]
    report = {'utc': datetime.now(timezone.utc).isoformat(), 'instance_index': index,
              'host_uuid_and_guest_marker_verified': True,
              'game_running_before_repair': False, 'firewall_readback': [],
              'original_files_modified': False, 'official_requests_sent': False,
              'source': 'https://www.memuplay.com/blog/memucommand-reference-manual.html'}
    try:
        for tool, loopback in [('iptables', '127.0.0.0/8'), ('ip6tables', '::1/128')]:
            all_rules = guest(tool + ' -S')
            own = [s for s in all_rules.splitlines() if s == '-N ' + chain or s.startswith('-A ' + chain + ' ')]
            expected = ['-N ' + chain, f'-A {chain} -d {loopback} -j RETURN',
                        f'-A {chain} -p tcp -m tcp --sport 5555 -j RETURN']
            control = local_control_rules(args.profile, tool, chain)
            expected.extend(control)
            if own:
                if (any(s not in expected and not s.startswith(f'-A {chain} -j REJECT') for s in own)
                        or expected[1] not in own
                        or not any(s.startswith(f'-A {chain} -j REJECT') for s in own)):
                    raise RuntimeError('Existing local isolation differs from its owned policy')
            else:
                for rule in (f'-N {chain}', f'-A {chain} -d {loopback} -j RETURN',
                             f'-A {chain} -p tcp --sport 5555 -j RETURN', f'-A {chain} -j REJECT'):
                    guest(tool + ' ' + rule)
            if expected[2] not in guest(tool + ' -S ' + chain):
                guest(f'{tool} -I {chain} 2 -p tcp --sport 5555 -j RETURN')
            for rule in control:
                if rule not in guest(tool + ' -S ' + chain).splitlines():
                    guest(f'{tool} -I {chain} 3 {rule.split(" ",2)[2]}')
            hook = '-A OUTPUT -j ' + chain
            if hook not in guest(tool + ' -S OUTPUT').splitlines():
                guest(tool + ' -I OUTPUT 1 -j ' + chain)
            checked = guest(tool + ' -S ' + chain).splitlines()
            output = [s for s in guest(tool + ' -S OUTPUT').splitlines()
                      if s.startswith('-A OUTPUT ')]
            if (any(s not in checked for s in expected)
                    or not any(s.startswith(f'-A {chain} -j REJECT') for s in checked)
                    or not output or output[0] != hook):
                raise RuntimeError('Local isolation readback failed')
            report['firewall_readback'].append({'family': tool, 'verified': True,
                'only_loopback_and_adb_source_port_allowed': not bool(control),
                'nat_control_reply_rules': control})
        if args.attach_cable:
            with (DEST / 'restore-control-cable.private.txt').open('wb') as stream:
                subprocess.run([r'D:\Program Files\Microvirt\MEmuHyperv\MEmuManage.exe',
                                'controlvm', meta['host_machine_uuid'], 'setlinkstate1', 'on'],
                               stdout=stream, stderr=subprocess.STDOUT, check=True, timeout=20,
                               creationflags=NO_WINDOW)
            report['control_cable_attached_after_firewall_readback'] = True
        report['network_before'] = guest('ip -4 addr')
        if not has_guest_address(report['network_before']):
            with (DEST / 'restore-control-connect.private.txt').open('wb') as stream:
                subprocess.run([MEMUC, 'connect', '-i', str(index)], stdout=stream,
                               stderr=subprocess.STDOUT, check=True, timeout=20,
                               creationflags=NO_WINDOW)
            report['connect_requested'] = True
        # Observe this one request; do not repeat it or reboot on an observation timeout.
        for _ in range(12):
            addresses = guest('ip -4 addr')
            if has_guest_address(addresses):
                break
            time.sleep(1)
        report['network_after'] = addresses
        if not has_guest_address(addresses):
            raise RuntimeError('Guest control network address not yet present')
        sys.path.insert(0, str(ROOT / 'scripts'))
        import ac_capture_lab_runtime as capture
        try:
            capture.select_memu_compat(args.profile)
        except RuntimeError as exc:
            if 'device offline' not in str(exc):
                raise
            # A verified live guest can retain an offline ADB transport from
            # before its cable was attached. Replace only that exact transport.
            with (DEST / 'restore-offline-transport.private.txt').open('wb') as stream:
                subprocess.run([*capture.adb_prefix(), 'disconnect', capture.SERIAL],
                               stdout=stream, stderr=subprocess.STDOUT, check=True,
                               timeout=15, creationflags=NO_WINDOW)
            report['owned_offline_adb_transport_refreshed'] = True
            deadline = time.monotonic() + 30
            while True:
                try:
                    capture.select_memu_compat(args.profile)
                    break
                except RuntimeError as pending:
                    if (not any(message in str(pending) for message in ('device offline', 'not found'))
                            or time.monotonic() >= deadline):
                        raise
                    time.sleep(.5)
        report['adb_boot_and_guest_marker_verified'] = True
        print(json.dumps({'control_restored': True, 'local_isolation_verified': True,
                          'game_pids': capture.pids()}), flush=True)
    finally:
        (DEST / ('control-recovery-20261103.json' if args.profile=='local' else 'compat-control-recovery.json')).write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf8')


if __name__ == '__main__':
    main()
