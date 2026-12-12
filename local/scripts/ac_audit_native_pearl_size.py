"""Execute copied ARM64 extra-rate lookup and addition, offline only.

Supplies decoded table objects; does not execute full parsing, initialization,
the device, or a server. Checks the independent local size implementation.
"""
import hashlib
import json
from pathlib import Path
import struct
import sys

from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM
from unicorn.arm64_const import UC_ARM64_REG_X0, UC_ARM64_REG_X19, UC_ARM64_REG_S0, UC_ARM64_REG_S8, UC_ARM64_REG_S9

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from ace_local.size_modifiers import SizeModifiers


def bits(value):
    return struct.unpack('<I', struct.pack('<f', value))[0]


def main():
    out = ROOT/'artifacts/acefishing-source-review/latest-10.3.1'
    image_path = out/'emulated-game-library/libil2cpp.virtual-memory.bin'
    image = image_path.read_bytes()
    source = Path('D:/GameRip/acefishing/src/phone')
    paths = [source/name for name in ('data_plain.txt', 'data1_plain.txt', 'data2_plain.txt', 'data3_plain.txt')]
    values = SizeModifiers(paths)
    profile = ROOT/'artifacts/local-game/local-profile.json'
    before = profile.read_bytes()
    base, obj, array = 0x8000000, 0x100000, 0x101000
    cpu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    blocks = ((0x37f62a8, 0x37f62cc), (0x37df1a4, 0x37df1a8))
    for page in {start & ~0xfff for start, end in blocks}:
        cpu.mem_map(base+page, 0x1000)
        cpu.mem_write(base+page, image[page:page+0x1000])
    cpu.mem_map(obj, 0x2000)
    cpu.mem_write(obj+0x68, struct.pack('<Q', array))
    cpu.mem_write(array+0x18, struct.pack('<I', 10))
    cases = []
    for key, row in sorted(values.pearl_extra.items()):
        if values.pearl_types.get(key) != 2:
            continue
        cpu.mem_write(array+0x20, struct.pack('<10f', *(row['m'+str(i)] for i in range(2, 12))))
        for extra in range(1, 11):
            cpu.reg_write(UC_ARM64_REG_X0, obj)
            cpu.reg_write(UC_ARM64_REG_X19, extra)
            cpu.emu_start(base+blocks[0][0], base+blocks[0][1], count=16)
            extra_bits = cpu.reg_read(UC_ARM64_REG_S8)
            cpu.reg_write(UC_ARM64_REG_S0, extra_bits)
            cpu.reg_write(UC_ARM64_REG_S9, bits(values.pearl_ranks[3]['m3']))
            cpu.emu_start(base+blocks[1][0], base+blocks[1][1], count=2)
            actual = cpu.reg_read(UC_ARM64_REG_S0)
            expected = bits(values.pearl_value(key, 3, extra))
            if actual != expected:
                raise AssertionError((key, extra, actual, expected))
            cases.append({'key': key, 'extra_rank': extra, 'native_result_bits': actual})
    result = {'scope': 'offline ARM64 lookup and float addition with supplied decoded table objects',
              'native_image_sha256': hashlib.sha256(image).hexdigest(),
              'blocks': [{'start': hex(start), 'end': hex(end), 'sha256': hashlib.sha256(image[start:end]).hexdigest()}
                         for start, end in blocks],
              'source_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
              'matched_cases': len(cases), 'cases': cases,
              'profile_unchanged': before == profile.read_bytes(),
              'full_native_parser_executed': False, 'original_ui_verified': False,
              'official_reward_formula_verified': False}
    (ROOT/'artifacts/local-game/native-pearl-extra-size-audit-20261103.json').write_text(
        json.dumps(result, indent=2)+'\n', encoding='utf8')
    if not cases or not result['profile_unchanged']:
        raise RuntimeError('Expected unchanged profile and nonempty source cases')
    print(json.dumps({k: result[k] for k in ('matched_cases', 'profile_unchanged', 'original_ui_verified')}))


if __name__ == '__main__':
    main()
