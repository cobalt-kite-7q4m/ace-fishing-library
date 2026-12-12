"""从解密态 partial-emulated.so 按 RVA 切字节并用 capstone 反汇编, 验证是真码.

用法: python ac_disasm_emulated.py <rva_hex> [size]
例:   python ac_disasm_emulated.py 1c9f154 0x200
     python ac_disasm_emulated.py 4beea80 0x100   # 已知 annotate 覆盖的对照
"""
import sys, re, struct
from pathlib import Path

SO = Path(r'D:\钓鱼发烧友脚本\artifacts\acefishing-source-review\latest-10.3.1\emulated-game-library\libil2cpp.partial-emulated.so')
DUMP = Path(r'D:\钓鱼发烧友脚本\artifacts\acefishing-source-review\latest-10.3.1\current-version-dump-runtime-layout\dump.cs')

rva = int(sys.argv[1], 16)
size = int(sys.argv[2], 16) if len(sys.argv) > 2 else 0x200

data = SO.read_bytes()
print(f'partial-emulated.so 大小: {len(data)} bytes ({len(data)/1048576:.1f} MB)')

# ELF64 头部解析: e_shoff(40), e_shentsize(58), e_shnum(60)
e_shoff = struct.unpack_from('<Q', data, 40)[0]
e_shentsize = struct.unpack_from('<H', data, 58)[0]
e_shnum = struct.unpack_from('<H', data, 60)[0]
print(f'ELF e_shoff={e_shoff:#x} shnum={e_shnum}')

# 找 PT_LOAD 段基址: 读 program headers (e_phoff=32, e_phentsize=54, e_phnum=56)
e_phoff = struct.unpack_from('<Q', data, 32)[0]
e_phnum = struct.unpack_from('<H', data, 56)[0]
e_phentsize = struct.unpack_from('<H', data, 54)[0]
base_addr = None
for i in range(e_phnum):
    off = e_phoff + i * e_phentsize
    p_type = struct.unpack_from('<I', data, off)[0]
    if p_type == 1:  # PT_LOAD
        p_vaddr, p_filesz, p_offset = struct.unpack_from('<QQQ', data, off + 0x10)
        if p_vaddr <= rva < p_vaddr + p_filesz:
            base_addr = p_vaddr
            file_off = p_offset + (rva - p_vaddr)
            print(f'命中 PT_LOAD: vaddr={p_vaddr:#x} filesz={p_filesz:#x} -> file_off={file_off:#x}')
            break

if base_addr is None:
    print('RVA 未落在任何 PT_LOAD 段 (可能是未映射/需重定位)')
    sys.exit(1)

code = data[file_off:file_off + size]
# capstone
try:
    from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    real = 0
    for ins in md.disasm(code, rva):
        real += 1
        print(f'{ins.address:#010x}:\t{ins.mnemonic}\t{ins.op_str}')
    print(f'--- 共反汇编 {real} 条指令 ---')
    if real == 0:
        print('WARNING: 0 条指令, 可能仍加密或段偏移不对')
except ImportError:
    print('capstone 未装; 仅打印 hex')
    print(code.hex())
