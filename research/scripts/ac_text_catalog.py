# -*- coding: utf-8 -*-
"""
ac_text_catalog.py -- 用真机 dump 的新数据表生成「文字版图鉴」供人工审阅。

输入（默认 D:/GameRip/acefishing/src/phone/）:
    data_plain.txt                  解密后的 FishData / MapData
    patch_font/patch_font/font5.txt 字体与本地化表 [{k,v}]
    patch_asset_2021357_1/...       unity3d bundle（用于判断资源是否到手）

输出（默认 D:/GameRip/acefishing/packs/acefishing/）:
    图鉴审阅.html   按地图分组的审阅页，可搜索 / 筛选 / 只看有模型
    鱼类总表.csv    全量明细，方便他自己改

用法: python ac_text_catalog.py [--src ...] [--out ...]
"""
import argparse
import csv
import json
import os
import sys
from collections import defaultdict

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# m2 前缀 → (中文分类, 是否已确认)。
# 确认依据：该前缀的 ID 被游戏的哪张数据表引用（data3_plain.txt 等）+ 中文名特征。
#   Fi   FishData 主表                         —— 常规鱼
#   Hf   FishCardData（卡片）                  —— 进阶鱼
#   Df   DungeonFishData 256 / DungeonTurnData —— 副本鱼，中文名"狂暴的XXX"
#   Nf   中文名 藤壶"斯托林"、暴君"吉拉斯"      —— 藏品
#   Wf   GodFishV2StageData / GodFish_base      —— 鱼神，中文名"XX鱼神"
#   Cn   DeepSeaFishInfoData 494               —— 深海鱼，中文名"裂缝的XXX"
#   Cb   DeepSeaBossFishInfoData 36            —— 深海 Boss，中文名"裂缝的XXX"/血天使
#   Cf   DuelFishingFishData 180               —— 对决钓鱼
#   MS   MirageStraitStageData 100             —— 幻影海峡，中文名"XX的蜃景"
#   Mf   HardModeFishData 210                  —— 困难模式，中文名"着迷的XXX"
#   Of   中文名"漂流中的XXX"                    —— 漂流鱼
#   Wb/We FantasyFishBaseData / AquaFishData   —— 梦幻鱼（水族馆）
#   ie   MapFishData(1932) 等                  —— 地图鱼实例，非独立鱼种
#   Ie   ItemData/AchievementData 等           —— 是道具 ID，不是鱼
#   Gf/Gb/Gh/Gn —— 只出现在 FishData，无其他表引用；中文名是普通大鱼名
#                  （大白鲨、旗鱼、黄金鲹、好斗的"布拉迪"），用途待确认
KIND = {
    "Fi": ("常规", 0), "Hf": ("进阶", 0), "Df": ("狂暴", 0), "Nf": ("藏品", 0),
    "Wf": ("鱼神", 0), "Cn": ("深海", 0), "Cb": ("深海Boss", 0), "Cf": ("对决", 0),
    "MS": ("蜃景", 0), "Mf": ("困难", 0), "Of": ("漂流", 0),
    "Wb": ("梦幻", 0), "We": ("梦幻", 0),
    "Gf": ("大奖·f", 1), "Gb": ("大奖·b", 1), "Gh": ("大奖·h", 1), "Gn": ("大奖·n", 1),
    "ie": ("地图实例", 0), "Ie": ("道具(非鱼)", 0), "EF": ("事件", 1),
}

DEFAULT_SRC = r"D:/GameRip/acefishing/src/phone"
DEFAULT_OUT = r"D:/GameRip/acefishing/packs/acefishing"


def load_font(src):
    p = os.path.join(src, "patch_font", "patch_font", "font5.txt")
    if not os.path.exists(p):
        p = os.path.join(src, "patch_font", "font5.txt")
    arr = json.load(open(p, encoding="utf-8"))
    return {x["k"]: x["v"] for x in arr}, p


def find_bundle_dir(src):
    base = os.path.join(src, "patch_asset_2021357_1", "patch_asset_2021357_1")
    if os.path.isdir(base):
        return base
    for root, dirs, fs in os.walk(os.path.join(src, "patch_asset_2021357_1")):
        if any(f.endswith(".unity3d") for f in fs):
            return root
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=DEFAULT_SRC)
    ap.add_argument("--out", default=DEFAULT_OUT)
    a = ap.parse_args()

    F, fontpath = load_font(a.src)
    print(f"字体表: {len(F)} 条  <- {fontpath}")

    d = json.load(open(os.path.join(a.src, "data_plain.txt"), encoding="utf-8"))
    fd = d["FishData"]
    md = d["MapData"]
    print(f"FishData {len(fd)} 条 / MapData {len(md)} 条")

    bdir = find_bundle_dir(a.src)
    have = set()
    if bdir:
        for f in os.listdir(bdir):
            if f.endswith(".unity3d"):
                have.add(f[:-8].lower())
    print(f"bundle 目录: {bdir}  已有 {len(have)} 个")

    # ---------- 地图表 ----------
    maps = {}
    for r in md:
        mid = r.get("m2", "")
        maps[mid] = {"id": mid, "cn": F.get(mid + "_Name", ""), "order": len(maps)}

    # ---------- 逐条鱼 ----------
    rows = []
    for r in fd:
        m2 = str(r.get("m2", ""))
        m18 = str(r.get("m18", ""))
        m59 = str(r.get("m59", ""))
        m61 = str(r.get("m61", ""))
        pre = m2[:2]
        kind, unsure = KIND.get(pre, (pre, 1))
        # 产地：m61 形如 M_0002_05_Name，去掉 _Name 得地图 ID
        area_id = m61[:-5] if m61.endswith("_Name") else m61
        area_cn = F.get(m61, "")
        if not area_cn and area_id in maps:
            area_cn = maps[area_id]["cn"]
        rows.append({
            "m2": m2,
            "cn": F.get(m2, ""),
            "kind": kind,
            "unsure": unsure,
            "area": area_cn or "(无/活动)",
            "area_id": area_id,
            "prefab": m18,
            "bundle": m59,
            "has_bundle": (m59.lower() in have),
        })

    os.makedirs(a.out, exist_ok=True)

    # ---------- CSV ----------
    csv_path = os.path.join(a.out, "鱼类总表.csv")
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["条目ID", "中文名", "分类", "产地", "产地ID", "prefab", "bundle", "资源到手"])
        for r in rows:
            w.writerow([r["m2"], r["cn"], r["kind"], r["area"], r["area_id"],
                        r["prefab"], r["bundle"], "是" if r["has_bundle"] else "否"])
    print(f"CSV -> {csv_path}  ({len(rows)} 行)")

    # ---------- 统计 ----------
    uniq_prefab = len(set(r["prefab"] for r in rows))
    uniq_bundle = len(set(r["bundle"] for r in rows))
    named = sum(1 for r in rows if r["cn"])
    withb = sum(1 for r in rows if r["has_bundle"])

    # 按地图聚合
    bymap = defaultdict(list)
    for r in rows:
        bymap[r["area"]].append(r)
    map_stat = []
    for k, v in bymap.items():
        real = [x for x in v if x["area_id"] in maps]
        map_stat.append({
            "name": k,
            "n": len(v),
            "nmodel": len(set(x["prefab"] for x in v)),
            "withbundle": sum(1 for x in v if x["has_bundle"]),
            "real": bool(real),
        })
    map_stat.sort(key=lambda x: (not x["real"], -x["n"]))

    payload = {
        "stat": {
            "rows": len(rows), "uniq_prefab": uniq_prefab, "uniq_bundle": uniq_bundle,
            "named": named, "withbundle": withb, "maps": len(maps),
        },
        "maps": map_stat,
        "rows": rows,
    }

    html = HTML.replace("/*DATA*/", json.dumps(payload, ensure_ascii=False))
    html_path = os.path.join(a.out, "图鉴审阅.html")
    open(html_path, "w", encoding="utf-8").write(html)
    print(f"HTML -> {html_path}")

    print()
    print(f"条目 {len(rows)} | 唯一 prefab {uniq_prefab} | 唯一 bundle {uniq_bundle}")
    print(f"有中文名 {named} ({named/len(rows)*100:.1f}%) | bundle 到手 {withb} ({withb/len(rows)*100:.1f}%)")
    print(f"地图/产地分组 {len(map_stat)} 个（其中正式地图 {sum(1 for m in map_stat if m['real'])} 个）")


HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>Ace Fishing 图鉴审阅（文字版）</title>
<style>
:root{
  --bg:#f7f8fa; --card:#fff; --line:#e3e6ea; --text:#1f2328; --dim:#6b7280;
  --accent:#2563eb; --ok:#16a34a; --warn:#d97706; --bad:#dc2626;
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);
  font:14px/1.6 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:24px 20px 60px}
h1{font-size:22px;margin:0 0 4px}
.sub{color:var(--dim);font-size:13px;margin-bottom:18px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px;margin-bottom:18px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px}
.card .n{font-size:22px;font-weight:600}
.card .l{color:var(--dim);font-size:12px;margin-top:2px}
.bar{background:var(--card);border:1px solid var(--line);border-radius:10px;
  padding:12px;margin-bottom:16px;display:flex;gap:10px;flex-wrap:wrap;align-items:center}
input[type=search]{flex:1;min-width:200px;padding:8px 12px;border:1px solid var(--line);
  border-radius:8px;font-size:14px;background:#fff;color:var(--text)}
label.chk{display:flex;align-items:center;gap:5px;font-size:13px;color:var(--dim);cursor:pointer}
.mgroup{background:var(--card);border:1px solid var(--line);border-radius:10px;margin-bottom:10px;overflow:hidden}
.mhead{padding:11px 14px;cursor:pointer;display:flex;align-items:center;gap:10px;user-select:none}
.mhead:hover{background:#f2f4f7}
.mname{font-weight:600}
.mmeta{color:var(--dim);font-size:12px}
.arrow{color:var(--dim);font-size:11px;transition:transform .15s}
.mgroup.open .arrow{transform:rotate(90deg)}
.mbody{display:none;border-top:1px solid var(--line);padding:6px 0}
.mgroup.open .mbody{display:block}
table{width:100%;border-collapse:collapse;font-size:13px}
th{text-align:left;color:var(--dim);font-weight:500;padding:6px 14px;font-size:12px;
  background:#fafbfc;border-bottom:1px solid var(--line);position:sticky;top:0}
td{padding:5px 14px;border-bottom:1px solid #f0f2f4}
tr:last-child td{border-bottom:0}
.tag{display:inline-block;padding:1px 7px;border-radius:4px;font-size:11px;
  background:#eef2ff;color:#4338ca;margin-right:4px}
.tag.u{background:#fef3c7;color:#92400e}
.yes{color:var(--ok)} .no{color:var(--bad)}
.mono{font-family:ui-monospace,Consolas,monospace;font-size:12px;color:var(--dim)}
.empty{padding:24px;text-align:center;color:var(--dim)}
</style>
</head>
<body>
<div class="wrap">
<h1>Ace Fishing 图鉴审阅（文字版）</h1>
<div class="sub">数据源：真机 dump v10.3.10 · 4783 条 FishData · 825 个唯一模型</div>

<div class="cards" id="cards"></div>

<div class="bar">
  <input type="search" id="q" placeholder="搜鱼名 / ID / 产地 / prefab…">
  <label class="chk"><input type="checkbox" id="onlyBundle"> 只看资源到手</label>
  <label class="chk"><input type="checkbox" id="onlyNamed"> 只看有中文名</label>
  <label class="chk"><input type="checkbox" id="hideEvent"> 隐藏活动条目</label>
  <span class="mmeta" id="cnt"></span>
</div>

<div id="list"></div>
</div>

<script id="payload" type="application/json">/*DATA*/</script>
<script>
const P = JSON.parse(document.getElementById('payload').textContent);
const S = P.stat;

document.getElementById('cards').innerHTML = [
  ['条目总数', S.rows], ['唯一模型', S.uniq_prefab], ['唯一 bundle', S.uniq_bundle],
  ['有中文名', S.named + ' (' + (S.named/S.rows*100).toFixed(1) + '%)'],
  ['资源到手', S.withbundle + ' (' + (S.withbundle/S.rows*100).toFixed(1) + '%)'],
  ['地图/产地', S.maps],
].map(([l,n]) => `<div class="card"><div class="n">${n}</div><div class="l">${l}</div></div>`).join('');

const q = document.getElementById('q');
const oB = document.getElementById('onlyBundle');
const oN = document.getElementById('onlyNamed');
const hE = document.getElementById('hideEvent');

function match(r){
  const kw = q.value.trim().toLowerCase();
  if(kw && !(r.cn.toLowerCase().includes(kw) || r.m2.toLowerCase().includes(kw)
      || r.area.toLowerCase().includes(kw) || r.prefab.toLowerCase().includes(kw)
      || r.bundle.toLowerCase().includes(kw))) return false;
  if(oB.checked && !r.has_bundle) return false;
  if(oN.checked && !r.cn) return false;
  if(hE.checked && r.kind.includes('活动')) return false;
  return true;
}

function render(){
  const groups = {};
  let total = 0;
  P.rows.forEach(r => {
    if(!match(r)) return;
    (groups[r.area] = groups[r.area] || []).push(r);
    total++;
  });
  document.getElementById('cnt').textContent = `命中 ${total} 条 / 共 ${P.rows.length} 条`;
  const keys = Object.keys(groups).sort((a,b) => groups[b].length - groups[a].length);
  if(!keys.length){ document.getElementById('list').innerHTML =
    '<div class="mgroup"><div class="empty">没有匹配的条目</div></div>'; return; }
  document.getElementById('list').innerHTML = keys.map(k => {
    const rs = groups[k];
    const nb = rs.filter(r => r.has_bundle).length;
    return `<div class="mgroup">
      <div class="mhead" onclick="this.parentNode.classList.toggle('open')">
        <span class="arrow">▶</span>
        <span class="mname">${k}</span>
        <span class="mmeta">${rs.length} 条 · 资源到手 ${nb}</span>
      </div>
      <div class="mbody"><table>
        <thead><tr><th style="width:190px">中文名</th><th style="width:150px">ID</th>
          <th style="width:110px">分类</th><th style="width:190px">prefab</th>
          <th style="width:150px">bundle</th><th style="width:60px">资源</th></tr></thead>
        <tbody>${rs.map(r => `<tr>
          <td>${r.cn || '<span class="mmeta">(无中文名)</span>'}</td>
          <td class="mono">${r.m2}</td>
          <td><span class="tag${r.unsure?' u':''}">${r.kind}</span></td>
          <td class="mono">${r.prefab}</td>
          <td class="mono">${r.bundle}</td>
          <td class="${r.has_bundle?'yes':'no'}">${r.has_bundle?'是':'否'}</td>
        </tr>`).join('')}</tbody>
      </table></div></div>`;
  }).join('');
}

[q,oB,oN,hE].forEach(el => el.addEventListener('input', render));
render();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
