import json
from pathlib import Path
import sys
from types import SimpleNamespace
import pytest


@pytest.mark.parametrize('offline_transport', [False, True])
def test_compat_control_attaches_only_selected_vm_after_both_firewalls(monkeypatch, tmp_path, offline_transport):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import ac_restore_local_control as recovery
    import ac_capture_lab_runtime as capture
    meta_dir = tmp_path / '.cache/emulator-analysis'
    meta_dir.mkdir(parents=True)
    uid = '{20261029-aaaa-aaaa-aaaa-000000000001}'
    (meta_dir/'memu-instance.json').write_text(json.dumps({
        'created_by_this_task': True, 'index': 1, 'name': 'AceFishing-Compat',
        'host_machine_uuid': uid, 'owned_guest_identity_token': 'own-test-marker',
    }))
    monkeypatch.setattr(recovery, 'ROOT', tmp_path)
    monkeypatch.setattr(recovery, 'DEST', tmp_path)
    monkeypatch.setattr(recovery, 'MEMU_INDEX', 2)
    monkeypatch.setattr(sys, 'argv', ['restore', '--profile', 'compat', '--attach-cable'])
    import xml.etree.ElementTree as ET
    monkeypatch.setattr(recovery.ET, 'parse', lambda p: ET.ElementTree(
        ET.fromstring('<Root><Machine uuid="' + uid + '"/></Root>')))
    seen = []
    rules = {'iptables': [], 'ip6tables': []}

    def guest(command):
        assert recovery.MEMU_INDEX == 1
        seen.append(command)
        if command.startswith('cat '): return 'own-test-marker'
        if command == 'getprop sys.boot_completed': return '1'
        if command.startswith('pidof '): return ''
        if command.startswith('pm list packages '): return 'package:' + recovery.PACKAGE + ' uid:10066'
        if command == 'ip -4 addr': return 'inet 192.168.232.2/24'
        tool, operation = command.split(' ', 1)
        if operation == '-S': return '\n'.join(rules[tool])
        if operation.startswith('-S '):
            chain = operation.split()[1]
            return '\n'.join(r for r in rules[tool] if r.startswith('-N '+chain) or r.startswith('-A '+chain+' '))
        if operation.startswith('-I OUTPUT '):
            rules[tool].append('-A OUTPUT -j AFACELOCAL_10066')
        elif operation.startswith('-I AFACELOCAL_'):
            _, name, position, remainder = operation.split(' ', 3)
            normalized = '-A ' + name + ' ' + remainder
            if '-m tcp' not in normalized:
                normalized = normalized.replace('--sport', '-m tcp --sport')
            rules[tool].append(normalized)
        else:
            rules[tool].append(operation.replace('--sport', '-m tcp --sport'))
        return ''

    def run(command, **kwargs):
        assert seen.count('ip6tables -S OUTPUT') == 2
        if 'disconnect' in command:
            assert command == ['adb-test', '-P', '5039', 'disconnect', '127.0.0.1:21513']
            seen.append('disconnect-owned-offline-transport')
        else:
            assert command[1:] == ['controlvm', uid, 'setlinkstate1', 'on']
            seen.append('attach-selected-cable')
        return SimpleNamespace(returncode=0)

    def select(profile):
        seen.append(('select', profile))
        if offline_transport and seen.count(('select', profile)) == 1:
            raise RuntimeError('ADB command returned 1: device offline')

    monkeypatch.setattr(recovery, 'guest', guest)
    monkeypatch.setattr(recovery.subprocess, 'run', run)
    monkeypatch.setattr(capture, 'select_memu_compat', select)
    monkeypatch.setattr(capture, 'adb_prefix', lambda: ['adb-test', '-P', '5039'])
    monkeypatch.setattr(capture, 'SERIAL', '127.0.0.1:21513')
    monkeypatch.setattr(capture, 'pids', lambda: [])
    recovery.main()
    report = json.loads((tmp_path/'compat-control-recovery.json').read_text())
    assert report['instance_index'] == 1
    assert len(report['firewall_readback']) == 2
    assert report['adb_boot_and_guest_marker_verified'] is True
    assert seen[-1] == ('select', 'compat')
    assert report.get('owned_offline_adb_transport_refreshed', False) is offline_transport
    v4,v6=report['firewall_readback']
    assert v4['nat_control_reply_rules'] == [
        '-A AFACELOCAL_10066 -d 10.0.2.2/32 -p tcp -m tcp --sport 21505 -j RETURN']
    assert v4['only_loopback_and_adb_source_port_allowed'] is False
    assert v6['nat_control_reply_rules'] == []
    assert v6['only_loopback_and_adb_source_port_allowed'] is True
    assert not (tmp_path/'control-recovery-20261103.json').exists()


def test_control_exception_does_not_apply_to_other_profiles_or_ipv6(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    from ac_isolate_local_client import local_control_rules
    assert local_control_rules('local','iptables','AFACELOCAL_10066') == []
    assert local_control_rules('compat','ip6tables','AFACELOCAL_10066') == []
    with pytest.raises(ValueError): local_control_rules('other','iptables','AFACELOCAL_10066')
    with pytest.raises(ValueError): local_control_rules('compat','other','AFACELOCAL_10066')
