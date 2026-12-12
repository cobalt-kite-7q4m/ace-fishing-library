# -*- coding: utf-8 -*-
"""Ace Fishing: 逐个读 Mesh，按顶点数筛出"真模型"（UI 面片一般 <100 顶点）。

用法:
  <venv python> ac_mesh_stat.py
输出写到 _research/ac_mesh_stat.txt
"""
import os

import UnityPy

ROOT = r"D:\GameRip\acefishing\src\data\data\assets\bin\Data"
OUT = r"C:\Users\LOCAL_USER\Desktop\ai大学习\blender一号基地！\_game_assets\_research\ac_mesh_stat.txt"

rows = []
for dp, _, fns in os.walk(ROOT):
    for fn in sorted(fns):
        p = os.path.join(dp, fn)
        if os.path.getsize(p) < 512:
            continue
        try:
            env = UnityPy.load(p)
        except Exception:
            continue
        for o in env.objects:
            if o.type.name != "Mesh":
                continue
            try:
                d = o.read()
                nv = getattr(getattr(d, "m_VertexData", None), "m_VertexCount", 0) or 0
                if not nv:
                    nv = len(getattr(d, "m_Vertices", []) or []) // 3
            except Exception as e:
                rows.append((fn, o.path_id, -1, 0, 0, 0, str(e)[:40]))
                continue
            if nv < 300:
                continue
            nsub = len(getattr(d, "m_SubMeshes", []) or [])
            bind = len(getattr(d, "m_BindPoses", []) or [])
            skin = 1 if getattr(d, "m_Skin", None) else 0
            rows.append((fn, o.path_id, nv, nsub, bind, skin, ""))

rows.sort(key=lambda r: -r[2])
with open(OUT, "w", encoding="utf-8") as f:
    f.write("file|path_id|verts|submeshes|bindposes|skin|note\n")
    for r in rows:
        f.write("%s|%d|%d|%d|%d|%d|%s\n" % r)
    f.write("\n合计 >=300 顶点的 Mesh: %d\n" % len(rows))
    from collections import Counter
    c = Counter(r[0] for r in rows)
    f.write("\n按文件统计:\n")
    for k, v in c.most_common(25):
        f.write("  %-40s %d\n" % (k, v))
print(">=300 顶点的 Mesh: %d -> %s" % (len(rows), OUT))
