# -*- coding: utf-8 -*-
"""自动找出「贴图和建模对不上」的鱼：同包多条鱼共用一张图集时，
如果两条鱼的 UV 覆盖区域高度重叠，说明它们抢同一块贴图区域。

原理：把每个 mesh 的 UV 三角形栅格化成 mask，两两算 IoU。
    IoU > 0.55  ->  重叠，两条鱼在抢同一块贴图
"""
import os
import struct
import sys

import numpy as np
import UnityPy

ROOT = sys.argv[1] if len(sys.argv) > 1 else r"D:\GameRip\acefishing\src\patch46\patch46_fish"
G = 64


def mesh_uv(env):
    out = {}
    for o in env.objects:
        if o.type.name != "Mesh":
            continue
        try:
            m = o.read()
            vd = m.m_VertexData
            data = bytes(vd.m_DataSize)
            n = int(vd.m_VertexCount)
            st = vd.m_Streams
            uv = None
            for ch in vd.m_Channels:
                if getattr(ch, "dimension", 0) == 2:
                    s = st[ch.stream]
                    uv = np.zeros((n, 2), np.float32)
                    for i in range(n):
                        uv[i] = struct.unpack_from("<2f", data, s.offset + i * s.stride + ch.offset)
                    break
            if uv is None:
                continue
            ib = bytes(m.m_IndexBuffer)
            subs = m.m_SubMeshes or []
            idx = []
            off = 0
            wide = len(ib) // max(1, sum(s.indexCount for s in subs)) > 2
            for s in subs:
                cnt = s.indexCount
                sz = 4 if wide else 2
                dt = "<u4" if wide else "<u2"
                idx.append(np.frombuffer(ib[off:off + cnt * sz], dtype=dt))
                off += cnt * sz
            I = np.concatenate(idx).astype(np.int64).reshape(-1, 3)
            out[m.m_Name] = (uv, I)
        except Exception:
            continue
    return out


def raster(uv, I, size=G):
    m = np.zeros((size, size), dtype=bool)
    tri = uv[I]
    for t in tri:
        p = (t * (size - 1)).astype(np.int64)
        x0, x1 = max(0, p[:, 0].min()), min(size - 1, p[:, 0].max())
        y0, y1 = max(0, p[:, 1].min()), min(size - 1, p[:, 1].max())
        if x1 < x0 or y1 < y0:
            continue
        xs = np.arange(x0, x1 + 1)
        ys = np.arange(y0, y1 + 1)
        d = (p[1, 1] - p[2, 1]) * (p[0, 0] - p[2, 0]) + (p[2, 0] - p[1, 0]) * (p[0, 1] - p[2, 1])
        if abs(d) < 1e-9:
            continue
        gx, gy = np.meshgrid(xs + 0.5, ys + 0.5)
        w0 = ((p[1, 1] - p[2, 1]) * (gx - p[2, 0]) + (p[2, 0] - p[1, 0]) * (gy - p[2, 1])) / d
        w1 = ((p[2, 1] - p[0, 1]) * (gx - p[2, 0]) + (p[0, 0] - p[2, 0]) * (gy - p[2, 1])) / d
        w2 = 1 - w0 - w1
        m[y0:y1 + 1, x0:x1 + 1] |= ((w0 >= 0) & (w1 >= 0) & (w2 >= 0))
    return m


def iou(a, b):
    u = (a | b).sum()
    return float((a & b).sum() / u) if u else 0.0


hits = []
for f in sorted(os.listdir(ROOT)):
    if not f.endswith(".unity3d"):
        continue
    p = os.path.join(ROOT, f)
    try:
        env = UnityPy.load(p)
    except Exception:
        continue
    meshes = mesh_uv(env)
    if len(meshes) < 2:
        continue
    masks = {k: raster(*v) for k, v in meshes.items()}
    names = list(masks)
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            v = iou(masks[names[i]], masks[names[j]])
            if v > 0.45:
                hits.append((v, f, names[i], names[j]))
hits.sort(reverse=True)
print("同包 UV 区域重叠（IoU>0.45）：%d 组" % len(hits))
for v, f, a, b in hits:
    print("  IoU=%.3f  %-26s  %-26s / %s" % (v, f, a, b))
