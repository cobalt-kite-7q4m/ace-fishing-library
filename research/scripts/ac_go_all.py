# -*- coding: utf-8 -*-
"""Ace Fishing: 全量导出 GameObject 名 -> _research/ac_go_all.txt（file|name）。

用法:
  <venv python> ac_go_all.py
"""
import os

import UnityPy

ROOT = r"D:\GameRip\acefishing\src\data\data\assets\bin\Data"
OUT = r"C:\Users\LOCAL_USER\Desktop\ai大学习\blender一号基地！\_game_assets\_research\ac_go_all.txt"

n = 0
with open(OUT, "w", encoding="utf-8") as f:
    for dp, _, fns in os.walk(ROOT):
        for fn in sorted(fns):
            p = os.path.join(dp, fn)
            if os.path.getsize(p) < 512:
                continue
            try:
                env = UnityPy.load(p)
            except Exception:
                continue
            names = []
            for o in env.objects:
                if o.type.name == "GameObject":
                    try:
                        nm = o.read().m_Name
                    except Exception:
                        nm = ""
                    if nm:
                        names.append(nm)
            for nm in sorted(set(names)):
                f.write("%s|%s\n" % (fn, nm))
                n += 1
print("写出 %d 条（去重后）-> %s" % (n, OUT))
