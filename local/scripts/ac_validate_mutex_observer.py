"""Validate the exact observer on its forked control before any game probe."""
import hashlib
import json
import struct
from elftools.elf.elffile import ELFFile
import ac_capture_lab_runtime as capture
from ac_start_environment_trial import STAGE, GUEST


def main():
    capture.select_memu_compat()
    if capture.pids():
        raise RuntimeError('Control runs with the owned game closed')
    helper = STAGE / 'af-observe-mutex-destroy'
    with helper.open('rb') as file:
        elf = ELFFile(file)
        symbol = next(s for s in elf.get_section_by_name('.symtab').iter_symbols() if s.name == 'af_uprobe_control')
        segment = next(s for s in elf.iter_segments() if s['p_type'] == 'PT_LOAD'
                       and s['p_vaddr'] <= symbol['st_value'] < s['p_vaddr'] + s['p_filesz'])
        offset = symbol['st_value'] - segment['p_vaddr'] + segment['p_offset']
    capture.command('push', str(helper), GUEST + '/' + helper.name)
    capture.shell(f'su -c "chmod 755 {GUEST}/{helper.name}"')
    pmu = int(capture.shell('su -c "cat /sys/bus/event_source/devices/uprobe/type"'))
    raw = capture.command('shell', f'su -c "{GUEST}/{helper.name} --self-test {pmu} {offset:x}"', timeout=20)
    folder = capture.DEST / 'mutex-lifecycle'; folder.mkdir(exist_ok=True)
    (folder / 'uprobe-control.private.jsonl').write_bytes(raw)
    rows = [json.loads(x) for x in raw.decode().splitlines() if x.startswith('{')]
    samples = [bytes.fromhex(x['record_hex']) for x in rows if 'record_hex' in x
               and int.from_bytes(bytes.fromhex(x['record_hex'])[:4], 'little') == 9]
    abi = struct.unpack_from('<Q', samples[0], 24)[0] if len(samples) == 1 else None
    regs = struct.unpack_from('<17Q', samples[0], 32) if len(samples) == 1 and abi == 2 else None
    verified = len(samples) == 1 and abi == 2 and regs[5] == 0x12345678
    report = {'verified': verified, 'event_count': len(samples), 'register_abi': abi,
              'argument_0': hex(regs[5]) if regs else None, 'control_file_offset': hex(offset),
              'helper_sha256': hashlib.sha256(helper.read_bytes()).hexdigest(), 'kernel_uprobe_pmu': pmu,
              'game_started': False, 'diagnostics': [x for x in rows if 'record_hex' not in x]}
    (folder / 'uprobe-control.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report), flush=True)
    if not verified:
        raise RuntimeError('Control did not verify the observer; do not use it on the game')
    temporary = STAGE / 'libtcb.so'
    capture.command('pull', '/system/lib64/arm64/nb/libtcb.so', str(temporary))
    data = temporary.read_bytes(); temporary.unlink()
    (capture.DEST / 'memu-system-libraries/libtcb.so').write_bytes(data)
    print(json.dumps({'system_translation_helper_bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}))


if __name__ == '__main__':
    main()
