# -*- coding: utf-8 -*-
"""Ace Fishing: 导出带 Animation 组件的文件里的 GameObject 名字，定位鱼的预制体。

用法:
  <venv python> ac_go_names.py > ..\_research\ac_go.txt
"""
import collections
import os
import re

import UnityPy

ROOT = r"D:\GameRip\acefishing\src\data\data\assets\bin\Data"

KEY = re.compile(r"fish|msh_|ani_|shark|tuna|bass|salmon|marlin|cod|carp|catfish|"
                 r"eel|ray|whale|dolphin|piranha|goldfish|trout|swim|tail|body", re.I)

per_file = collections.defaultdict(list)
anim_files = set()

# 先找带 Animation 组件的文件
for dp, _, fns in os.walk(ROOT):
    for fn in fns:
        p = os.path.join(dp, fn)
        if os.path.getsize(p) < 512:
            continue
        try:
            env = UnityPy.load(p)
        except Exception:
            continue
        has_anim = any(o.type.name == "Animation" for o in env.objects)
        if not has_anim:
            continue
        anim_files.add(p)
        names = []
        for o in env.objects:
            if o.type.name == "GameObject":
                try:
                    names.append(o.read().m_Name)
                except Exception:
                    pass
        per_file[fn] = names

print("带 Animation 组件的文件: %d" % len(anim_files))
print()
for fn, names in sorted(per_file.items(), key=lambda kv: -len(kv[1])):
    hit = [n for n in names if KEY.search(n)]
    print("=== %s  (GameObject %d, 命中 %d)" % (fn, len(names), len(hit)))
    cnt = collections.Counter(names)
    for n, c in cnt.most_common(12):
        print("     %-38s x%d" % (n or "<空>", c))
    if hit:
        print("     -- 命中样例:", sorted(set(hit))[:14])
    print()
