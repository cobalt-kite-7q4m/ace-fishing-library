# -*- coding: utf-8 -*-
"""诊断：打印指定 bundle 里 Mesh 的顶点通道布局与解码结果。

用法: python ac_uv_diag2.py Fi_0471_01 Fi_0570_01
"""
import sys
import struct

import numpy as np
import UnityPy

BUNDLE_DIR = r"D:\GameRip\acefishing\src\phone\patch_asset_2021357_1\patch_asset_2021357_1"

SEM = {0: "Vertex", 1: "Normal", 2: "Color", 3: "UV0", 4: "UV1",
       5: "UV2", 6: "UV3", 7: "Tangent", 12: "BlendWeight", 13: "BlendIndices"}
FMT = {0: "F32", 1: "F16", 2: "UN8", 3: "SN8", 4: "UN16", 5: "SN16"}


def chan_sem(ch, i):
    """UnityPy 有时把 semantic 放在 ch.attribute 上。"""
    for attr in ("attribute", "m_Attribute"):
        v = getattr(ch, attr, None)
        if v is not None:
            return int(v)
    return i


def main():
    for stem in sys.argv[1:]:
        p = f"{BUNDLE_DIR}\\{stem}.unity3d"
        env = UnityPy.load(p)
        print("=" * 70)
        print(stem)
        for obj in env.objects:
            if obj.type.name != "Mesh":
                continue
            m = obj.read()
            vd = m.m_VertexData
            data = bytes(vd.m_DataSize)
            n = int(vd.m_VertexCount)
            print(f"\nMesh {m.m_Name}  verts={n}  dataSize={len(data)}  "
                  f"streams={vd.m_Streams}  idxFmt={getattr(m,'m_IndexFormat',None)}")
            total = 0
            for i, ch in enumerate(vd.m_Channels or []):
                s = getattr(ch, "stream", 0)
                off = getattr(ch, "offset", 0)
                dim = getattr(ch, "dimension", 0)
                fmt = getattr(ch, "format", 0)
                print(f"   ch{i:2d} sem={chan_sem(ch,i):2d}({SEM.get(chan_sem(ch,i),'?'):11}) "
                      f"stream={s} off={off:3d} dim={dim} fmt={fmt}({FMT.get(fmt,'?')})")
                if dim:
                    total = max(total, off + {0: 4, 1: 2, 2: 1, 3: 1, 4: 2, 5: 2}.get(fmt, 4) * dim)
            print(f"   -> 推断 stride={total}  n*stride={n*total}  dataSize={len(data)}")
            # 原始 float 视图，看每 4 字节漂移
            fl = np.frombuffer(data, dtype="<f4", count=min(len(data) // 4, n * total // 4))
            print(f"   float 视图: n={fl.size} min={fl.min():.3f} max={fl.max():.3f}")


if __name__ == "__main__":
    main()
