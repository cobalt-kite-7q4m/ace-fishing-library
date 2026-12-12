"""Prepare a fresh, disconnected Android 12 guest without editing existing VMs.

Uses the shipped MEmu template and native disk cloning/registration commands.
The output directory is exclusive to this operation; reruns stop for inspection.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryFile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
MANAGER = Path(r'D:\Program Files\Microvirt\MEmuHyperv\MEmuManage.exe')
TEMPLATE = Path(r'D:\Program Files\Microvirt\MEmu\image\120')
DEST = Path(r'D:\Program Files\Microvirt\MEmu\MemuHyperv VMs\MEmu_9')
REPORT = ROOT / 'artifacts/local-game/memu-independent-android12-native-20261116.json'
VM_UUID = '20261116-aaaa-aaaa-aaaa-000000000009'
VM_NAME = 'MEmu_9'
NS = 'http://www.memuhyperv.org/'


def main():
    if DEST.exists() or REPORT.exists():
        raise RuntimeError('Existing preparation must be inspected before another attempt')
    report = {'utc': datetime.now(timezone.utc).isoformat(), 'native_vm_name': VM_NAME,
              'name': 'AceFishing-Standalone12', 'uuid': VM_UUID,
              'source': str(TEMPLATE), 'actions': [], 'existing_instances_changed': False,
              'network_cable_connected': False, 'android_boot_verified': False}

    def save():
        REPORT.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')

    def manage(*args, timeout=30):
        with TemporaryFile(mode='w+t', errors='replace') as out:
            result = subprocess.run([str(MANAGER), *args], stdout=out,
                                    stderr=subprocess.STDOUT, timeout=timeout,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
            out.seek(0)
            output = out.read()
        report['actions'].append({'args': args, 'exit_code': result.returncode, 'output': output})
        save()
        if result.returncode:
            raise RuntimeError(output)
        return output

    existing = manage('list', 'vms')
    if '"' + VM_NAME + '"' in existing or VM_UUID in existing:
        raise RuntimeError('Target machine is already registered')
    DEST.mkdir()
    disks = []
    disk_names = ['MEmu120-2026102700037FFF-disk1.vmdk',
                  'MEmu120-2026102700008000-disk2.vmdk']
    for source, name in [
        (disk_names[0], disk_names[0]),
        (disk_names[1], disk_names[1]),
    ]:
        manage('clonemedium', 'disk', str(TEMPLATE / source), str(DEST / name),
               '--format', 'VHD', timeout=300)
        info = manage('showmediuminfo', 'disk', str(DEST / name))
        disks.append(re.search(r'^UUID:\s*(\S+)', info, re.M)[1])
    manage('modifymedium', 'disk', disks[0], '--type', 'readonly')

    ET.register_namespace('', NS)
    tree = ET.parse(TEMPLATE / 'MEmu.memu')
    machine = tree.find(f'{{{NS}}}Machine')
    machine.set('uuid', '{' + VM_UUID + '}')
    machine.set('name', VM_NAME)
    machine.set('lastStateChange', datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))
    for node in machine.iter():
        kind = node.tag.rsplit('}', 1)[-1]
        if kind == 'CPU': node.set('count', '2')
        if kind == 'Memory': node.set('RAMSize', '2048')
        if kind == 'Adapter':
            node.set('cable', 'false')
            node.set('MACAddress', '080027AF1208')
        if kind == 'Forwarding': node.set('hostport', '21583')
        if kind == 'GuestProperty':
            values = {'resolution_width': '1280', 'resolution_height': '720',
                      'graphics_render_mode': '1', 'enable_su': '1'}
            if node.get('name') in values: node.set('value', values[node.get('name')])
    properties = machine.find(f'.//{{{NS}}}GuestProperties')
    ET.SubElement(properties, f'{{{NS}}}GuestProperty',
                  {'name': 'name_tag', 'value': report['name'], 'timestamp': '0', 'flags': ''})
    extra = machine.find(f'{{{NS}}}ExtraData')
    ET.SubElement(extra, f'{{{NS}}}ExtraDataItem',
                  {'name': 'MEmuInternal/TM/TSCMode', 'value': 'RealTSCOffset'})
    registry = machine.find(f'{{{NS}}}MediaRegistry/{{{NS}}}HardDisks')
    controller = machine.find(f'{{{NS}}}StorageControllers/{{{NS}}}StorageController')
    for number, (uid, name) in enumerate(zip(disks, disk_names)):
        ET.SubElement(registry, f'{{{NS}}}HardDisk', {'uuid': '{' + uid + '}',
                      'location': name, 'format': 'VHD', 'type': 'Readonly' if number == 0 else 'Normal'})
        device = ET.SubElement(controller, f'{{{NS}}}AttachedDevice',
                               {'type': 'HardDisk', 'port': '0', 'device': str(number)})
        ET.SubElement(device, f'{{{NS}}}Image', {'uuid': '{' + uid + '}'})
    config = DEST / (VM_NAME + '.memu')
    tree.write(config, encoding='utf-8', xml_declaration=True)
    for name in ['boot.vhd', 'hyperv.json']:
        shutil.copy2(TEMPLATE / name, DEST / name)
    manage('registervm', str(config))
    info = manage('showvminfo', VM_UUID, '--machinereadable')
    if ('name="' + VM_NAME + '"') not in info or ('UUID="' + VM_UUID + '"') not in info:
        raise RuntimeError('Registered VM identity readback failed')
    report['registered'] = True
    report['disk_uuids'] = disks
    save()
    print(json.dumps({'registered': True, 'native_vm_name': VM_NAME, 'network_cable_connected': False}))


if __name__ == '__main__':
    main()
