# -*- coding: utf-8 -*-
"""Ace Fishing: 扫 assets/bin/Data 全量，统计对象类型，定位含 Mesh / SMR / 动画的文件。

用法（必须用装了 UnityPy 的解释器）:
  C:\\Users\\LOCAL_USER\\.workbuddy\\binaries\\python\\envs\\default\\Scripts\\python.exe ac_audit.py
"""
import collections
import os
import sys

import UnityPy

ROOT = r"D:\GameRip\acefishing\src\data\data\assets\bin\Data"
WANT = ("Mesh", "SkinnedMeshRenderer", "AnimationClip", "Animator", "Avatar", "Texture2D")

types = collections.Counter()
hits = {}
fails = []
nfile = 0

for dp, _, fns in os.walk(ROOT):
    for fn in fns:
        p = os.path.join(dp, fn)
        if os.path.getsize(p) < 512:
            continue
        nfile += 1
        try:
            env = UnityPy.load(p)
            c = collections.Counter()
            for obj in env.objects:
                c[obj.type.name] += 1
        except Exception as e:
            fails.append((fn, str(e)[:70]))
            continue
        types.update(c)
        if any(c.get(w) for w in ("Mesh", "SkinnedMeshRenderer", "AnimationClip")):
            hits[fn] = {w: c.get(w, 0) for w in WANT}

print("扫描文件数:", nfile, " 失败:", len(fails), file=sys.stderr)
print("=== 对象类型总计 ===")
for k, v in types.most_common(25):
    print("  %-24s %d" % (k, v))

print("\n=== 含 Mesh / SMR / clip 的文件 ===")
for fn, d in sorted(hits.items(), key=lambda kv: -sum(kv[1].values()))[:40]:
    print("  %-40s %s" % (fn, d))
print("  合计", len(hits), "个文件")

if fails:
    print("\n=== 读取失败样例 ===")
    for fn, e in fails[:10]:
        print("  ", fn, "|", e)
