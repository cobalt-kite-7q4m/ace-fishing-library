# -*- coding: utf-8 -*-
"""诊断：贴图到底哪里不对。
对指定 bundle 打印：
  - Mesh 的 m_Channels 原始字段（stream/offset/format/dimension）
  - 各通道解出来的数值范围（判断哪个是 UV）
  - 材质全部 TexEnv 的 key -> texture 名/尺寸/格式
"""
import os
import struct
import sys

import numpy as np
import UnityPy

UNITY_ATTR = {0: "Position", 1: "Normal", 2: "Tangent", 3: "Color",
              4: "TexCoord0", 5: "TexCoord1", 6: "TexCoord2", 7: "TexCoord3"}


def dump(path):
    print("=" * 78)
    print(os.path.basename(path))
    env = UnityPy.load(path)

    meshes, smrs, texs, mats = [], [], [], []
    for o in env.objects:
        tn = o.type.name
        if tn == "Mesh":
            meshes.append(o)
        elif tn == "SkinnedMeshRenderer":
            smrs.append(o)
        elif tn == "Texture2D":
            texs.append(o)
        elif tn == "Material":
            mats.append(o)

    print("[对象] Mesh=%d SMR=%d Tex=%d Mat=%d" % (len(meshes), len(smrs), len(texs), len(mats)))

    # ---- 通道 ----
    for mo in meshes[:3]:
        m = mo.read()
        vd = m.m_VertexData
        data = bytes(vd.m_DataSize)
        n = int(vd.m_VertexCount)
        streams = vd.m_Streams or []
        print("\n  Mesh %-28s verts=%-6d streams=%d" % (m.m_Name, n, len(streams)))
        for si, st in enumerate(streams):
            print("    stream%d stride=%-3d offset=%d" % (si, st.stride, st.offset))
        for ci, ch in enumerate(vd.m_Channels or []):
            dim = getattr(ch, "dimension", 0)
            if dim == 0:
                continue
            sem_names = []
            for k, v in UNITY_ATTR.items():
                sem_names.append(v)
            guess = UNITY_ATTR.get(ci, "?")
            sem = getattr(ch, "stream", 0)
            off = getattr(ch, "offset", 0)
            fmt = getattr(ch, "format", 0)
            st = streams[sem]
            vals = np.zeros((n, dim), dtype=np.float32)
            for i in range(n):
                o2 = st.offset + i * st.stride + off
                try:
                    vals[i] = struct.unpack_from("<%df" % dim, data, o2)
                except Exception:
                    pass
            rng = " ".join("%.3f~%.3f" % (vals[:, d].min(), vals[:, d].max()) for d in range(dim))
            print("    ch%-2d [%s] stream=%d off=%-3d fmt=%d dim=%d  range: %s"
                  % (ci, guess, sem, off, fmt, dim, rng))

    # ---- 材质 ----
    for mo in mats:
        m = mo.read()
        props = getattr(m, "m_SavedProperties", None)
        envs = getattr(props, "m_TexEnvs", None) or []
        print("\n  Material %-30s shader=%s" % (m.m_Name,
              getattr(getattr(m, "m_Shader", None), "name", "?")))
        for te in envs:
            key = getattr(te, "first", None)
            if isinstance(key, tuple):
                key = key[1]
            tp = getattr(te, "second", None) or getattr(te, "m_Texture", None)
            if tp is None:
                continue
            try:
                t = tp.read()
                print("    %-22s -> %-28s %dx%d fmt=%s" % (
                    key, t.m_Name, t.m_Width, t.m_Height, getattr(t, "m_TextureFormat", "?")))
            except Exception as e:
                print("    %-22s -> ERR %s" % (key, e))

    # ---- 贴图总览 ----
    print("\n  [Texture2D 清单]")
    for to in texs:
        try:
            t = to.read()
            print("    %-30s %4dx%-4d fmt=%s mip=%s" % (
                t.m_Name, t.m_Width, t.m_Height,
                getattr(t, "m_TextureFormat", "?"), getattr(t, "m_MipCount", "?")))
        except Exception as e:
            print("    ERR", e)


if __name__ == "__main__":
    for p in sys.argv[1:]:
        dump(p)
