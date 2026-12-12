# -*- coding: utf-8 -*-
"""从 index.html 内联 catalog 恢复 catalog.json，并把 v6 的实测字段合并回去，
同时把内联 catalog 刷新一遍（贴图选择修正了 7 条）。"""
import json
import os
import re

PKG = r"C:\Users\LOCAL_USER\Desktop\ai大学习\blender一号基地！\_game_assets\packs\acefishing"
V6 = r"D:\GameRip\acefishing\build\fish_glb\manifest.json"

html = open(os.path.join(PKG, "index.html"), encoding="utf-8").read()
m = re.search(r'<script id="catalog" type="application/json">(.*?)</script>', html, re.S)
old = json.loads(m.group(1))
print("旧 catalog:", len(old))

new = {e["name"]: e for e in json.load(open(V6, encoding="utf-8"))}
KEYS = ("mesh", "verts", "tris", "bones", "clips", "tex", "src", "cliptags")
merged, miss, changed = [], 0, []
for e in old:
    o = new.get(e["name"])
    if o is None:
        miss += 1
        merged.append(e)
        continue
    if o.get("tex") != e.get("tex"):
        changed.append((e["name"], e.get("tex"), o.get("tex")))
    for k in KEYS:
        if k in o:
            e[k] = o[k]
    merged.append(e)
print("合并", len(merged), "缺", miss, "贴图改动", len(changed))
for c in changed:
    print("  ", c)

with open(os.path.join(PKG, "catalog.json"), "w", encoding="utf-8") as f:
    json.dump(merged, f, ensure_ascii=False, indent=1)

payload = json.dumps(merged, ensure_ascii=False, separators=(",", ":"))
html2 = html[:m.start(1)] + payload + html[m.end(1):]
open(os.path.join(PKG, "index.html"), "w", encoding="utf-8").write(html2)
print("index.html 内联 catalog 已刷新")
