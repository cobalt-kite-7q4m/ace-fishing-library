#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
表驱动导出器 v7 —— 用官方 FishData 精确定位每条鱼，不再靠遍历猜。

v6 及以前的做法：遍历 patch46 里所有 bundle，靠 mesh 名字启发式挑鱼、挑贴图。
问题：同一个 prefab 名会出现在多个 bundle 里（0084_02/0084_03 就因此互换了贴图），
      贴图槽也曾经 fallback 到"包里第一张图"。

v7 的做法：游戏自己有一张表，每条鱼写明
    m2  = 资源 ID   (Fi_0002_01)
    m18 = prefab 名 (feb_Fi_0002_01)
    m59 = bundle 名 (tex_0002_0004)
    m61 = 中文名键   (M_0001_01_Name)
导出时严格按 (bundle, prefab) 取，别的同名 prefab 一概不碰。

用法：
  python ac_export_v7.py [输出目录]
"""
import json
import os
import re
import sys
import collections

import UnityPy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ac_export_fish as E

DATA_PLAIN = r"D:\GameRip\acefishing\src\phone\data_plain.txt"
BUNDLE_DIR = r"D:\GameRip\acefishing\src\phone\patch_asset_2021357_1\patch_asset_2021357_1"
DEFAULT_OUT = r"D:\GameRip\acefishing\build\fish_glb_v8"


def load_official():
    """返回 (bundle -> {prefab_lower: [m2, ...]}, prefab_lower -> {m2: 条目})"""
    d = json.load(open(DATA_PLAIN, encoding="utf-8"))
    fish = d["FishData"]
    by_bundle = collections.defaultdict(dict)   # bundle -> prefab_lower -> [m2]
    meta = {}                                    # prefab_lower -> {m2: row}
    for r in fish:
        prefab = (r.get("m18") or "").lower()
        bundle = r.get("m59") or ""
        if not prefab.startswith("feb_") or not bundle:
            continue
        by_bundle[bundle].setdefault(prefab, []).append(r["m2"])
        meta.setdefault(prefab, {})[r["m2"]] = r
    return by_bundle, meta, fish


def export_bundle_want(src, outdir, want, verify=False):
    """只导出 want（prefab 小写集合）里指定的鱼"""
    env = UnityPy.load(src)
    by_path = E.collect_transforms(env)
    if not by_path:
        return [], "无 Transform"
    smr_objs, clips = E.gather(env)
    infos = [i for i in (E.smr_info(env, by_path, s) for s in smr_objs) if i]
    infos = [i for i in infos if (i["fish_id"] or "").lower() in want]
    if not infos:
        return [], "包内无官方指定的 prefab"

    def tri_of(i):
        try:
            return sum(int(s.indexCount) for s in (i["mesh"].m_SubMeshes or [])) // 3
        except Exception:
            return 0

    def score(i):
        # 一个鱼根下偶尔挂多个带材质的 SMR：0791/0792（地图实例鱼）各有「鱼身 + Ribbon」两片。
        # 2026-10-27 修复：原先只按 (-材质数, 残差) 排，黑身唇齿鲿的 Ribbon（693 顶点飘带）
        # 残差比鱼身 BF_BlackLancerCatfish 更小，被选中 → 图鉴里显示的是一条碎飘带。
        # 加入三角面数作次级键：鱼身永远比附件大，取最大的一片。
        return (-i["n_mats"], -tri_of(i), i["resid"])

    picked, seen = {}, set()
    for i in sorted(infos, key=score):
        key = i["fish_id"].lower()
        if key in seen:
            continue
        seen.add(key)
        picked[key] = i

    results = []
    tr2clips = E.map_anim_clips(env)
    for key in sorted(picked):
        info = picked[key]
        allow, cur = None, info["tr"]
        while cur and cur in by_path:
            if cur in tr2clips:
                allow = set(tr2clips[cur])
                break
            cur = by_path[cur]["father"]
        info["clip_ids"] = allow
        try:
            results.append(E._export_one(env, by_path, clips, info, outdir, verify, src))
        except Exception as e:
            print("    [失败] %s: %s" % (key, e))
    return results, None


def main():
    outdir = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_OUT
    os.makedirs(outdir, exist_ok=True)

    by_bundle, meta, fish = load_official()
    print("官方 FishData %d 条，涉及 bundle %d 个，唯一 prefab %d 个"
          % (len(fish), len(by_bundle), len(meta)))

    files = sorted(f for f in os.listdir(BUNDLE_DIR) if f.endswith(".unity3d"))
    have = set(f[:-len(".unity3d")] for f in files)
    print("本地可用 bundle %d 个" % len(have))

    todo = {b: p for b, p in by_bundle.items() if b in have}
    gone = {b: p for b, p in by_bundle.items() if b not in have}
    print("将处理 %d 个 bundle，本地缺失 %d 个" % (len(todo), len(gone)))
    if gone:
        miss_pref = sum(len(v) for v in gone.values())
        print("  缺失 bundle 影响的 prefab 数:", miss_pref)
        for b in sorted(gone)[:10]:
            print("    ", b, sorted(gone[b])[:4])

    rows = []
    ok = skip = 0
    for i, b in enumerate(sorted(todo)):
        want = set(todo[b])
        p = os.path.join(BUNDLE_DIR, b + ".unity3d")
        try:
            res, err = export_bundle_want(p, outdir, want)
        except Exception as e:
            print("  FAIL %-24s %s" % (b, e))
            skip += 1
            continue
        if not res:
            print("  SKIP %-24s (%s)" % (b, err))
            skip += 1
            continue
        for out, r in res:
            prefab = (r["name"] or "").lower()
            used = meta.get(prefab, {})
            rec = {k: v for k, v in r.items() if k != "verify"}
            rec["prefab"] = prefab
            rec["bundle"] = b
            # 官方期望的 bundle（用于校验是否取错包）
            rec["fish_ids"] = sorted(used.keys())
            rec["name_keys"] = sorted({v.get("m61", "") for v in used.values() if v.get("m61")})
            rows.append(rec)
            ok += 1
        if (i + 1) % 40 == 0:
            print("  ...%d/%d" % (i + 1, len(todo)))

    print("\n导出 %d 个模型 / %d 个 bundle（跳过 %d）-> %s" % (ok, len(todo), skip, outdir))

    # 覆盖率自检
    got = set(r["prefab"] for r in rows)
    print("\n=== 覆盖自检 ===")
    print("官方要 %d 个 prefab，本次导出 %d 个" % (len(meta), len(got)))
    lack = sorted(set(meta) - got)
    print("仍缺 %d 个" % len(lack))
    for k in lack[:20]:
        print("   ", k, "被", sorted(meta[k])[:3], "使用，bundle",
              {r.get("m59") for r in meta[k].values()})

    with open(os.path.join(outdir, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=1)
    # prefab -> 被哪些鱼使用
    with open(os.path.join(outdir, "prefab_map.json"), "w", encoding="utf-8") as fh:
        json.dump({k: sorted(v) for k, v in meta.items()}, fh, ensure_ascii=False, indent=1)
    print("清单 -> %s/manifest.json（%d 条）" % (outdir, len(rows)))


if __name__ == "__main__":
    main()
