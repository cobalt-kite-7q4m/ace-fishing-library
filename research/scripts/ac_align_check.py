# -*- coding: utf-8 -*-
"""验证 Unity 顶点流 16 字节对齐假设。

对每个 mesh 按 m_Channels 推出各 stream 的 stride，
比较两种累加方式得到的总字节数与 m_DataSize 是否一致：
  A) base += stride * n            （旧做法，无对齐）
  B) base += align16(stride * n)   （新假设）
"""
import os

import UnityPy

BUNDLE_DIR = r"D:\GameRip\acefishing\src\phone\patch_asset_2021357_1\patch_asset_2021357_1"


def fmt_size(fmt, dim):
    if fmt == 0:
        return dim * 4
    if fmt == 1:
        return dim * 2
    if fmt == 2:
        return 4
    if fmt in (3, 4, 6, 7):
        return dim * 1
    if fmt in (5, 8, 9):
        return dim * 2
    return dim * 4


def a16(x):
    return (x + 15) // 16 * 16


def check(path):
    out = []
    try:
        env = UnityPy.load(path)
    except Exception:
        return out
    for obj in env.objects:
        if obj.type.name != "Mesh":
            continue
        try:
            m = obj.read()
            vd = m.m_VertexData
            n = int(vd.m_VertexCount)
            data = bytes(vd.m_DataSize)
            if n <= 0 or not data:
                continue
            strd = {}
            for ch in vd.m_Channels or []:
                dim = getattr(ch, "dimension", 0) or 0
                if not dim:
                    continue
                s = getattr(ch, "stream", 0) or 0
                off = getattr(ch, "offset", 0) or 0
                f = getattr(ch, "format", 0) or 0
                strd[s] = max(strd.get(s, 0), off + fmt_size(f, dim))
            if not strd:
                continue
            top = max(strd)
            A = sum(strd.get(s, 0) for s in range(top + 1)) * n
            B = 0
            for s in range(top + 1):
                B = a16(B + strd.get(s, 0) * n)
            out.append((os.path.basename(path), m.m_Name, n, top + 1,
                        len(data), A, B, strd))
        except Exception:
            continue
    return out


def main():
    files = [f for f in sorted(os.listdir(BUNDLE_DIR)) if f.endswith(".unity3d")]
    import random
    random.seed(7)
    sample = random.sample(files, 260)
    okA = okB = tot = 0
    multi = 0
    show = []
    for f in sample:
        for r in check(os.path.join(BUNDLE_DIR, f)):
            tot += 1
            if r[3] > 1:
                multi += 1
            if r[5] == r[4]:
                okA += 1
            if r[6] == r[4]:
                okB += 1
            elif r[6] != r[4] and r[5] != r[4] and len(show) < 12:
                show.append(r)
    print(f"mesh 总数 {tot}，其中多流 {multi}")
    print(f"无对齐假设吻合 {okA}/{tot}  ({okA/tot*100:.1f}%)")
    print(f"16字节对齐吻合 {okB}/{tot}  ({okB/tot*100:.1f}%)")
    print("\n两种都不吻合的样本：")
    for r in show:
        print(f"  {r[1][:28]:28} n={r[2]:5} streams={r[3]} data={r[4]} "
              f"无对齐={r[5]} 对齐={r[6]} {r[7]}")


if __name__ == "__main__":
    main()
