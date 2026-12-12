# -*- coding: utf-8 -*-
"""Ace Fishing: 导出所有 Mesh / AnimationClip / Animation 的名字，定位鱼。

用法:
  <venv python> ac_mesh_names.py > _research/ac_names.txt
"""
import collections
import os

import UnityPy

ROOT = r"D:\GameRip\acefishing\src\data\data\assets\bin\Data"

meshes = []           # (file, name)
clips = []            # (file, name)
anims = []            # (file, obj_name, clip_count)
blend = collections.Counter()   # 有 blendshape 的 mesh 计数

for dp, _, fns in os.walk(ROOT):
    for fn in sorted(fns):
        p = os.path.join(dp, fn)
        if os.path.getsize(p) < 512:
            continue
        try:
            env = UnityPy.load(p)
        except Exception:
            continue
        for obj in env.objects:
            t = obj.type.name
            if t == "Mesh":
                try:
                    d = obj.read()
                    nm = getattr(d, "m_Name", "") or ""
                    meshes.append((fn, nm))
                    try:
                        sh = getattr(d, "m_Shapes", None)
                        if sh and getattr(sh, "channels", None):
                            blend[fn] += 1
                    except Exception:
                        pass
                except Exception:
                    meshes.append((fn, "<读取失败>"))
            elif t == "AnimationClip":
                try:
                    nm = obj.read().m_Name
                except Exception:
                    nm = ""
                clips.append((fn, nm))
            elif t == "Animation":
                try:
                    d = obj.read()
                    n = len(getattr(d, "m_Animations", []) or [])
                except Exception:
                    n = -1
                anims.append((fn, n))

print("=== Mesh 总数 %d，按名字前缀分组 ===" % len(meshes))
pref = collections.Counter()
for fn, nm in meshes:
    pref[(nm[:24] or "<无名>")] += 1
for k, v in pref.most_common(40):
    print("  %-28s %d" % (k, v))

print("\n=== 含 blendshape 的 Mesh（按文件）===")
for k, v in blend.most_common(15):
    print("  %-30s %d" % (k, v))

print("\n=== AnimationClip（%d）===" % len(clips))
for fn, nm in clips[:60]:
    print("  %-34s %s" % (fn, nm))

print("\n=== Animation 组件（%d）前 20 ===" % len(anims))
for fn, n in anims[:20]:
    print("  %-34s clip 数=%s" % (fn, n))

print("\n=== 全部 Mesh 名（file|name）===")
for fn, nm in meshes:
    print("%s|%s" % (fn, nm))
