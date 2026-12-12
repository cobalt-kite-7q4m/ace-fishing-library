"""从运行时解密镜像 libil2cpp.virtual-memory.bin 按 RVA 反汇编 (AppGuard 已破: 真码在此).

用法:
  python ac_disasm_vmem.py <rva_hex> [size_hex]
  python ac_disasm_vmem.py @rv list  (从文件读 RVA 列表, 每行一个 hex)
输出到 stdout; 也可重定向到文件.

注: virtual-memory.bin 是平坦虚拟内存映射, RVA 即文件偏移.
"""
import sys
from pathlib import Path

VMEM = Path(r'D:\钓鱼发烧友脚本\artifacts\acefishing-source-review\latest-10.3.1\emulated-game-library\libil2cpp.virtual-memory.bin')

def disasm_at(rva, size=0x200):
    data = VMEM.read_bytes()
    if rva + size > len(data):
        size = len(data) - rva
    code = data[rva:rva + size]
    try:
        from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
        md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
        md.detail = False
        out = []
        for ins in md.disasm(code, rva):
            out.append(f'{ins.address:#010x}:\t{ins.mnemonic}\t{ins.op_str}')
        return out, len(out)
    except ImportError:
        return [f'(capstone 缺失) hex: {code.hex()}'], 0

if __name__ == '__main__':
    args = sys.argv[1:]
    if not args:
        print('用法: ac_disasm_vmem.py <rva_hex> [size]  |  @file')
        sys.exit(1)
    if args[0].startswith('@'):
        lst = Path(args[0][1:]).read_text(encoding='utf-8-sig').splitlines()
        for line in lst:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            parts = line.split()
            rva = int(parts[0], 16)
            size = int(parts[1], 16) if len(parts) > 1 else 0x200
            print(f'\n=== RVA {rva:#010x} (size {size:#x}) ===')
            out, n = disasm_at(rva, size)
            print('\n'.join(out))
            print(f'--- {n} 条指令 ---')
    else:
        rva = int(args[0], 16)
        size = int(args[1], 16) if len(args) > 1 else 0x200
        out, n = disasm_at(rva, size)
        print('\n'.join(out))
        print(f'--- {n} 条指令 ---')
