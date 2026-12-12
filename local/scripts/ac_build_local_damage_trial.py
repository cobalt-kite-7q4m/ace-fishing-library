"""Build a four-byte, clone-only damage experiment and verify its ARM64 math.

This is an isolated experiment, not a working official-server trainer. The
original setter overwrites its unused incoming MethodInfo argument; replacing
the caller's zeroing instruction leaves room to subtract base damage again.
Additional skill damage is a separate later subtraction and is not scaled.
"""
import hashlib
import json
from pathlib import Path
import struct

from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
from capstone.arm64_const import ARM64_REG_X0, ARM64_REG_W0
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM
from unicorn.arm64_const import UC_ARM64_REG_SP, UC_ARM64_REG_D0, UC_ARM64_REG_S9, UC_ARM64_REG_X0, UC_ARM64_REG_CPACR_EL1

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'artifacts/acefishing-source-review/latest-10.3.1'
STAGE = Path(r'D:\GameRip\acefishing\build\android-probes')
CONTEXT = 0x13155f0
PATCH = 0x1315600
SETTER = 0x208c8f4


def argument_is_overwritten(code):
    """Check all reachable prologue paths before the first x0 write/call."""
    cs = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    cs.detail = True
    instructions = {i.address: i for i in cs.disasm(code, SETTER)}
    pending = [SETTER]
    visited = set()
    while pending:
        address = pending.pop()
        if address in visited:
            continue
        visited.add(address)
        ins = instructions[address]
        reads, writes = ins.regs_access()
        if ARM64_REG_X0 in reads or ARM64_REG_W0 in reads:
            return False
        if ARM64_REG_X0 in writes or ARM64_REG_W0 in writes:
            continue
        if ins.mnemonic in {'bl', 'blr', 'ret'}:
            return False
        if ins.mnemonic in {'tbnz', 'tbz', 'cbnz', 'cbz'} or ins.mnemonic.startswith('b.'):
            pending.append(int(ins.op_str.rsplit('#', 1)[1], 16))
        elif ins.mnemonic == 'b':
            pending.append(int(ins.op_str.removeprefix('#'), 16))
            continue
        pending.append(address + 4)
    return True


def run_slice(code, hp, damage):
    uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    uc.mem_map(0x100000, 0x1000)
    uc.mem_map(0x200000, 0x2000)
    uc.mem_write(0x100000, code)
    uc.reg_write(UC_ARM64_REG_CPACR_EL1, 3 << 20)
    uc.reg_write(UC_ARM64_REG_SP, 0x200000)
    uc.reg_write(UC_ARM64_REG_X0, 0x12345678)
    uc.reg_write(UC_ARM64_REG_S9, struct.unpack('<I', struct.pack('<f', damage))[0])
    uc.reg_write(UC_ARM64_REG_D0, struct.unpack('<Q', struct.pack('<d', hp))[0])
    uc.emu_start(0x100000, 0x100000 + len(code), count=3)
    return struct.unpack('<d', struct.pack('<Q', uc.reg_read(UC_ARM64_REG_D0)))[0]


def main():
    image = (OUT / 'emulated-game-library/libil2cpp.virtual-memory.bin').read_bytes()
    context = image[CONTEXT:CONTEXT + 24]
    assert struct.unpack_from('<I', context, PATCH - CONTEXT)[0] == 0xaa1f03e0
    replacement = bytearray(context)
    replacement[PATCH - CONTEXT:PATCH - CONTEXT + 4] = image[PATCH - 4:PATCH]
    cs = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    assert [(i.mnemonic, i.op_str) for i in cs.disasm(replacement[16:20], PATCH)] == [('fsub', 'd0, d0, d1')]
    setter = image[SETTER:0x208c968]
    assert argument_is_overwritten(setter), 'Incoming x0 is used; patch is invalid'
    original_slice, doubled_slice = context[8:20], bytes(replacement[8:20])
    cases = []
    for hp, damage in [(1e9, 0), (1e9, 1), (1e9, 123.75), (1e9, 164767), (1e9, 123456.789), (20, 15)]:
        damage32 = struct.unpack('<f', struct.pack('<f', damage))[0]
        original = run_slice(original_slice, hp, damage)
        doubled = run_slice(doubled_slice, hp, damage)
        assert original == hp - damage32 and doubled == (hp - damage32) - damage32
        cases.append({'hp': hp, 'damage_float32': damage32, 'original_hp_after': original, 'doubled_hp_after': doubled})
    def array(name, data):
        return f'static const unsigned char {name}[{len(data)}]={{' + ','.join(hex(x) for x in data) + '};\n'
    header = f'#define DAMAGE_CONTEXT_RVA {hex(CONTEXT)}UL\n#define DAMAGE_PATCH_RVA {hex(PATCH)}UL\n#define DAMAGE_SETTER_RVA {hex(SETTER)}UL\n'
    header += array('damage_original_context', context)
    header += array('damage_double_context', replacement)
    header += array('damage_setter_guard', setter)
    (STAGE / 'local_damage_trial_signature.h').write_text(header, encoding='ascii')
    report = {
        'scope': 'Original ARM64 slice emulation; isolated clone experiment only',
        'native_image_sha256': hashlib.sha256(image).hexdigest(),
        'patch_rva': hex(PATCH), 'changed_bytes': 4,
        'original_instruction': 'mov x0, xzr', 'replacement_instruction': 'fsub d0, d0, d1',
        'setter_incoming_x0_overwritten_before_read_on_all_prologue_paths': True,
        'arm64_math_cases_passed': len(cases), 'cases': cases,
        'critical_skill_and_other_modes_scaled': False,
        'scaled_component': 'Ordinary default damage recorded by DamageReportData.m_DefaultDamage; rod/reel/badge options, buff bonus and additional skill bonus remain unchanged.',
        'superseded_candidates': [
            {'patch_rva': '0x1316878', 'actual_component': 'Additional skill damage only; never applied on Android.'},
            {'patch_rva': '0x1316758', 'actual_component': 'Buff bonus only; never applied on Android.'}
        ],
        'android_execution_verified': False,
        'official_server_modified_battle_verified': False,
        'code_translation_cache_caution': 'Use a fresh process before the first combat call. Memory readback/restoration alone does not prove translated execution has changed/restored.'
    }
    folder = OUT / 'online-modifiability-20261031'
    previous = folder / 'isolated-damage-math.json'
    archived = folder / 'extra-skill-only-math-superseded.json'
    if previous.exists() and json.loads(previous.read_text()).get('patch_rva') == '0x1316878' and not archived.exists():
        archived.write_bytes(previous.read_bytes())
    (folder / 'isolated-damage-math.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf8')
    print(json.dumps({k: report[k] for k in ('changed_bytes', 'arm64_math_cases_passed', 'android_execution_verified', 'official_server_modified_battle_verified')}))


if __name__ == '__main__':
    main()
