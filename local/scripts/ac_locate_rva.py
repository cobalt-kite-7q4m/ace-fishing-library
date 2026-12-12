"""按方法名从 dump.cs 取 RVA, 并在 annotated-*.asm.txt 里命中对应真码文件.

用法:
  python ac_locate_rva.py "UpdateTeasingJump" "UpdateJumping" "UpdateReelingDistance"
输出: 每个方法 -> RVA + 命中的 annotate 文件路径(若无则提示未解密覆盖)
"""
import re, sys, os
from pathlib import Path

DUMP = Path(r'D:\钓鱼发烧友脚本\artifacts\acefishing-source-review\latest-10.3.1\current-version-dump-runtime-layout\dump.cs')
IDX = Path(r'D:\钓鱼发烧友脚本\artifacts\acefishing-source-review\latest-10.3.1\current-version-metadata-index')
names = sys.argv[1:]

# 建 annotate 文件名索引: annotated-<rvahex>.asm.txt
annot = {}
for f in IDX.glob('annotated-*.asm.txt'):
    m = re.match(r'annotated-([0-9a-fA-F]+)\.asm\.txt', f.name)
    if m:
        annot[m.group(1).lower()] = f

text = DUMP.read_text(encoding='utf-8', errors='ignore')
for nm in names:
    # 在 dump.cs 里找 "方法名(...) // RVA: 0xXXXX" 或类内方法定义
    pat = re.compile(r'(?:public|private|protected|internal|static|virtual|override|sealed|abstract|\s)*?\b' + re.escape(nm) + r'\s*\([^)]*\)\s*(?://\s*RVA:\s*0x([0-9a-fA-F]+))?')
    found = []
    for m in pat.finditer(text):
        rva = m.group(1)
        if rva:
            found.append(rva.lower())
    # 去重保留前几个
    found = list(dict.fromkeys(found))[:5]
    if not found:
        # 退而求其次: 直接 grep 行
        for line in text.split('\n'):
            if nm in line and 'RVA' in line:
                mm = re.search(r'0x([0-9a-fA-F]+)', line)
                if mm: found.append(mm.group(1).lower())
                if len(found)>=5: break
    print(f'\n=== {nm} ===')
    if not found:
        print('  未在 dump.cs 找到带 RVA 的定义')
        continue
    for rva in found:
        key = rva.lower().lstrip('0') or '0'
        hit = annot.get(key) or annot.get(rva.lower())
        if hit:
            size = hit.stat().st_size
            print(f'  RVA 0x{rva} -> {hit.name} ({size} 字节)')
        else:
            print(f'  RVA 0x{rva} -> 未命中 annotate (解密材料未覆盖此函数)')
