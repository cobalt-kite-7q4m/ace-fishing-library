"""Execute the original ordinary-fish HP arithmetic offline, without a device.

The exact ARM64 arithmetic block is observed; surrounding getters are supplied
with retained reply/table values. This is neither full-game execution nor a
recovered server algorithm. No original files, saves or packets are modified.
"""
import hashlib
import json
from pathlib import Path
import random
import struct

from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM
from unicorn.arm64_const import (
    UC_ARM64_REG_S0, UC_ARM64_REG_S8, UC_ARM64_REG_S9,
    UC_ARM64_REG_S10, UC_ARM64_REG_D0,
)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'artifacts/acefishing-source-review/latest-10.3.1'
BASE = 0x8000000
START, END = 0x168efac, 0x168efdc
CONSTANT_PAGE = 0x4d52000


def f32(x):
    return struct.unpack('<f', struct.pack('<f', x))[0]


def bits(x):
    return struct.unpack('<I', struct.pack('<f', x))[0]


def main():
    image_path = OUT / 'emulated-game-library/libil2cpp.virtual-memory.bin'
    image = image_path.read_bytes()
    profile_path = ROOT / 'artifacts/local-game/local-profile.json'
    profile_before = profile_path.read_bytes()
    # The constructor binds m6/m7 to offsets 0x20/0x28; the two named
    # FishData getters read those same offsets. Keep exact supporting evidence.
    index = OUT / 'current-version-metadata-index'
    supporting = [index / name for name in (
        'annotated-3f6b580.asm.txt', 'annotated-3f6ac4c.asm.txt',
        'annotated-3f6ac68.asm.txt', 'annotated-168e3b0.asm.txt',
        'annotated-168eee8.asm.txt')]
    for path in supporting:
        if not path.is_file():
            raise RuntimeError('Missing retained input-flow evidence: ' + path.name)
    constants = {hex(rva): struct.unpack_from(fmt, image, rva)[0]
                 for rva, fmt in ((0x4d52838, '<f'), (0x4d5283c, '<f'),
                                  (0x4d52c00, '<d'), (0x4d52820, '<d'))}
    assert constants['0x4d52838'] == f32(4.188790321350098)
    assert constants['0x4d5283c'] == 5000000.0
    cpu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    for page in (START & ~0xfff, CONSTANT_PAGE):
        cpu.mem_map(BASE + page, 0x1000)
        cpu.mem_write(BASE + page, image[page:page + 0x1000])

    def check(display, hp_length, width, height):
        for register, value in ((UC_ARM64_REG_S8, hp_length),
                                (UC_ARM64_REG_S9, width),
                                (UC_ARM64_REG_S10, display),
                                (UC_ARM64_REG_S0, height)):
            cpu.reg_write(register, bits(value))
        cpu.emu_start(BASE + START, BASE + END, count=20)
        actual = struct.unpack('<d', struct.pack('<Q', cpu.reg_read(UC_ARM64_REG_D0)))[0]
        # Match the original fmul order and the final float-to-double conversion.
        expected = f32(f32(hp_length) * .5)
        expected = f32(expected * constants['0x4d52838'])
        expected = f32(expected * f32(width))
        side = f32(f32(display) * f32(height))
        expected = f32(expected * side)
        expected = f32(expected * constants['0x4d5283c'])
        if actual != expected:
            raise AssertionError((actual, expected))
        return actual

    fish_path = Path('D:/GameRip/acefishing/src/phone/data_plain.txt')
    fish = {r['m2']: r for r in json.loads(fish_path.read_text(encoding='utf-8-sig'))['FishData']}
    captures = OUT / 'lab-runtime-capture-20261029/hybrid-reference'
    samples = []
    for path in sorted(captures.glob('run-*/game-reference.private/FishingReqFish2.json')):
        packet = json.loads(path.read_text(encoding='utf8'))
        reply = packet.get('res', {})
        if packet.get('result', {}).get('code') != 100 or reply.get('fish_id') not in fish:
            continue
        row = fish[reply['fish_id']]
        display = reply['fish_len']
        hp_length = reply.get('fish_len_for_hp', 0) or display
        hp = check(display, hp_length, row['m6'], row['m7'])
        samples.append({'capture': path.parent.parent.name,
            'capture_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
            'fish_id': reply['fish_id'], 'fish_len': display,
            'fish_len_for_hp': hp_length, 'half_width_ratio': row['m6'],
            'half_height_ratio': row['m7'], 'computed_base_hp': hp,
            'computed_hp_with_regular_clamp': min(max(hp, constants['0x4d52c00']), constants['0x4d52820']),
            'server_fish_max_hp': reply.get('fish_max_hp'),
            'server_fish_cur_hp': reply.get('fish_cur_hp')})
    rng = random.Random(20261103)
    for _ in range(256):
        check(rng.uniform(.02, 30), rng.uniform(.02, 30),
              rng.uniform(.00001, .1), rng.uniform(.01, 2))
    report = {
        'scope': 'Original ARM64 arithmetic only, supplied getter values; no device/server execution',
        'native_image_sha256': hashlib.sha256(image).hexdigest(),
        'native_block_rva': [hex(START), hex(END)],
        'native_block_sha256': hashlib.sha256(image[START:END]).hexdigest(),
        'source_table_sha256': hashlib.sha256(fish_path.read_bytes()).hexdigest(),
        'supporting_evidence_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in supporting},
        'input_flow': {'s8': 'Fish2 fish_len_for_hp > 0, else fish_len',
                       's9': 'FishData m6 / m_fHalfWidthRatio',
                       's10': 'Fish2 fish_len', 's0': 'FishData m7 / m_fHalfHeightRatio'},
        'formula_in_native_order': 'float32(float32(float32(float32(hp_length * .5) * 4.188790321350098) * width_ratio) * float32(display_length * height_ratio)) * 5000000, rounded to float32 before conversion to double',
        'constants': constants, 'official_reply_input_cases': len(samples),
        'synthetic_arithmetic_cases': 256, 'native_arithmetic_matches': len(samples) + 256,
        'samples': samples, 'profile_unchanged': profile_path.read_bytes() == profile_before,
        'native_client_battle_verified': False,
        'limitations': [
            'Does not execute getter wrappers, service initialization or complete WaitingState.',
            'Named mode uses server current HP; GoldenWhale and Fantasy modes override the ordinary result.',
            'MapInfo.IsHpMaxLimit decides whether the regular clamp is skipped; its condition is not reconstructed here.',
            'Eight retained replies supply inputs, not independently measured runtime HP.',
            'No changes to official requests, rewards, equipment or detection behavior.'],
    }
    target = ROOT / 'artifacts/local-game/native-fish-hp-audit-20261103.json'
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(json.dumps({k: report[k] for k in ('official_reply_input_cases', 'synthetic_arithmetic_cases',
                                           'native_arithmetic_matches', 'profile_unchanged')}))
    if len(samples) != 8 or not report['profile_unchanged']:
        raise RuntimeError('Audit inputs or live profile changed')


if __name__ == '__main__':
    main()
