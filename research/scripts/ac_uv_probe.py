# -*- coding: utf-8 -*-
"""探针：对问题 mesh 试各种 (stream基准, stride, offset) 组合，找能落回 0~1 的那组。"""
import sys
import struct

import numpy as np
import UnityPy

BUNDLE_DIR = r"D:\GameRip\acefishing\src\phone\patch_asset_2021357_1\patch_asset_2021357_1"


def probe(stem, want_verts=None):
    env = UnityPy.load(f"{BUNDLE_DIR}\\{stem}.unity3d")
    for obj in env.objects:
        if obj.type.name != "Mesh":
            continue
        m = obj.read()
        vd = m.m_VertexData
        n = int(vd.m_VertexCount)
        if want_verts and n != want_verts:
            continue
        data = bytes(vd.m_DataSize)
        print(f"\n### {stem} / {m.m_Name}  n={n} data={len(data)} ({(len(data)/n):.2f} B/vert)")
        best = []
        # 遍历 stream1 可能的起始与 stride
        for stride0 in (40, 48, 44, 36, 32):
            for s1base_f, s1step in ((40, 8), (40, 16), (48, 8), (48, 16), (40, 12), (56, 16)):
                if s1base_f != stride0:
                    continue
                for off in (0, 8, 16, 24):
                    base = stride0 * n
                    if base + (n - 1) * s1step + off + 8 > len(data):
                        continue
                    arr = np.frombuffer(data, dtype="<f4", count=n * 2,
                                        offset=0)  # placeholder
                    vals = np.empty((n, 2), dtype=np.float32)
                    okall = True
                    for i in range(n):
                        o = base + i * s1step + off
                        if o + 8 > len(data):
                            okall = False
                            break
                        vals[i] = struct.unpack_from("<2f", data, o)
                    if not okall:
                        continue
                    lo, hi = float(np.nanmin(vals)), float(np.nanmax(vals))
                    frac = float(((vals < -0.01) | (vals > 1.01)).any(1).mean())
                    best.append((frac, lo, hi, stride0, s1step, off))
        best.sort()
        print("  frac_out  lo        hi        stride0 s1step off")
        for r in best[:6]:
            print(f"  {r[0]:7.3f}  {r[1]:9.3f} {r[2]:9.3f}   {r[3]:4d} {r[4]:4d} {r[5]:4d}")


if __name__ == "__main__":
    probe(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else None)
