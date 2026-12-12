#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
按游戏官方 FishData 重建图鉴数据。

以前图鉴是"导出了哪些模型就展示哪些"，漏了 Df_（狂暴版）/ Hf_ / Nf_（收藏品）
共 107 条复用模型的鱼。现在反过来：以官方表为准，358 条真鱼逐条展示，
每条指向它实际使用的 3D 模型。

产出 packs/acefishing/catalog.json，字段与前端已兼容。
"""
import json
import os
import re
import sys
import collections

DATA_PLAIN = r"D:\GameRip\acefishing\src\decrypted\data_plain.txt"
FONT5 = (r"D:\GameRip\acefishing\src\patch46\patch46\com.com2us.acefishing.normal."
         r"freefull.google.global.android.common__files__patch_font__font5.txt")
MANIFEST = r"D:\GameRip\acefishing\build\fish_glb_v7\manifest.json"
PACK = r"C:\Users\LOCAL_USER\Desktop\ai大学习\blender一号基地！\_game_assets\packs\acefishing"

FISH_PRE = ("Fi_", "Hf_", "Df_", "Nf_")
KIND_CN = {"Fi": "常规", "Hf": "进阶", "Df": "狂暴", "Nf": "藏品"}


def radius_of(mesh_name, verts):
    """取景半径兜底（正常情况走 r 字段）"""
    return None


def main():
    kv = {a["k"]: a["v"] for a in json.loads(open(FONT5, encoding="utf-8", errors="replace").read())
          if "k" in a and "v" in a}
    d = json.load(open(DATA_PLAIN, encoding="utf-8"))
    man = json.load(open(MANIFEST, encoding="utf-8"))
    by_prefab = {e["name"].lower(): e for e in man}

    fish = [r for r in d["FishData"] if r["m2"].startswith(FISH_PRE)]
    print("官方真鱼", len(fish))

    rows = []
    missing_model = []
    for r in fish:
        fid = r["m2"]
        prefab = (r.get("m18") or "").lower()
        m = by_prefab.get(prefab)
        if m is None:
            missing_model.append((fid, prefab))
            continue
        rows.append({
            "name": m["name"],                       # 3D 模型文件名（前端拼 fish/<name>.glb）
            "fid": fid,                              # 游戏资源 ID
            "cn": kv.get(fid, ""),                   # 中文名
            "kind": KIND_CN.get(fid.split("_")[0], ""),
            "area": kv.get(r.get("m61", ""), ""),    # 产地
            "mesh": m.get("mesh", ""),
            "verts": m.get("verts", 0),
            "tris": m.get("tris", 0),
            "bones": m.get("bones", 0),
            "clips": m.get("clips", 0),
            "tex": m.get("tex", ""),
            "bundle": r.get("m59", ""),
            "src": (r.get("m59", "") + ".unity3d"),   # 前端沿用旧字段名
            "cliptags": m.get("cliptags", []),
            "r": m.get("r", 1.0),
            "users": m.get("fish_ids", []),          # 这个模型还被哪些鱼共用
        })

    print("生成条目", len(rows), "无模型的", len(missing_model))
    for f, p in missing_model[:20]:
        print("   无模型:", f, "->", p)

    # 排序：按资源 ID（Fi_0002_01 < Hf_ < Df_ < Nf_ 按字母即可）
    rows.sort(key=lambda e: (e["fid"].split("_")[0], e["fid"]))

    out = os.path.join(PACK, "catalog.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=1)
    print("写出", out)

    stat = collections.Counter(e["kind"] for e in rows)
    print("分类:", dict(stat))
    n_cn = sum(1 for e in rows if e["cn"])
    print("有中文名 %d / %d" % (n_cn, len(rows)))
    # 共用模型的鱼
    shared = [e for e in rows if len(e["users"]) > 1]
    print("模型被多条鱼共用的条目:", len(shared))


if __name__ == "__main__":
    main()
