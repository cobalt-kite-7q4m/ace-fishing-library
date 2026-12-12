#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
ac_build_catalog2.py -- 用真机 v10.3.10 数据重建图鉴（v8 模型）。

与旧版 ac_build_catalog.py 的差别：
  1. 数据源换成真机 dump（825 个模型，不再是 313 个）
  2. 分类从 4 类扩到 14 类，依据是该前缀 ID 被哪张游戏表引用（见 KIND_CN 注释）
  3. 排除 Ie_（那是道具 ID，不是鱼）
  4. ie_（地图鱼实例）保留但单独归类，前端可一键隐藏
  5. **按模型聚合去重**：4434 条 FishData → 815 条主档

去重说明（2026-10-27）：
  游戏里同一条鱼会被多张表、多张地图重复引用，原始 4434 条里同一个 .glb 最多被
  引用 42 次（地图装饰位）或 14 次（事件）。直接铺开会让列表里同名条目连成一片。
  聚合成主档后：
      n      —— 该模型被引用的总次数
      maps   —— 它出现过的所有地图组（M_XXXX）
      kinds  —— 它用过的所有分类
      app    —— 逐条明细 [fid, kind, area, cn]，可在详情里展开
  前端按 maps 展开到各分册，因此「分册内不重复、跨分册仍完整」。

产出 packs/acefishing/catalog.json
"""
import collections
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DATA_PLAIN = r"D:\GameRip\acefishing\src\phone\data_plain.txt"
DATA3_PLAIN = r"D:\GameRip\acefishing\src\phone\data3_plain.txt"
FONT5 = r"D:\GameRip\acefishing\src\phone\patch_font\patch_font\font5.txt"
MANIFEST = r"D:\GameRip\acefishing\build\fish_glb_v8\manifest.json"
PACK = r"C:\Users\LOCAL_USER\Desktop\ai大学习\blender一号基地！\_game_assets\packs\acefishing"

# 依据：该前缀 ID 被游戏哪张表引用 + 中文名特征（详见 ac_text_catalog.py 注释）
# 分类名一律用游戏内官方叫法，证据是「哪张玩法表引用了这个前缀」+ 字表文本。
#   Hf → 隐藏鱼：字表 #Fishbook_HiddenDesc「什么是隐藏鱼类…深藏在马里亚纳海域」；
#                 被 MapFishData（常规钓点刷鱼表）、FishBookData、FishCardData、
#                 ItemBaitData（隐藏鱼类专用鱼饵 Ba_3001~3012）引用 → 属常规地图，不是特殊玩法。
#   Cn → 深海裂缝：DeepSeaFishInfoData；Cb → DeepSeaBossFishInfoData
#   Df → 狂暴鱼，出处 DungeonFishData（Dungeon = 秘密钓场，#DungeonLocation）
#   Cf → 对决：DuelFishingFishData（#PvpRenewal「1对1对决」）
#   MS → 蜃景：MirageStraitStageData（蜃景海峡）
#   Mf → 月长石：HardModeFishData；字表 #HM_WORLD_NAME「月长石」、#WORLD_MAP_TAB_2「月长石世界」
#   Wf → 鱼神：GodFishV2SeasonData；字表 #WORLDBOSS「鱼神之战」
#   Nf → 野生鱼：FishBookData；字表 Ba_5001~5012「野生鱼饵」、#NAMED_HIDDEN_FISH_REWARD「野生/隐藏鱼奖励」
#   Wb/We → 梦幻：FantasyFishBaseData
#   Gf/Gb/Gh/Gn、Of、EF → 只在 FishData 里出现，没有任何玩法表引用（旧版活动残留）。
#       其中 G 组按构成判断是四类鱼的「黄金」版：Gf=常规种 18/18、Gb=Boss 种 18/18、
#       Gh=隐藏鱼模型 36/36、Gn=野生鱼模型 12/12。
KIND_CN = {
    "Fi": "常规", "Hf": "隐藏鱼", "Df": "狂暴", "Nf": "野生鱼",
    "Wf": "鱼神", "Cn": "深海裂缝", "Cb": "裂缝Boss", "Cf": "对决",
    "MS": "蜃景", "Mf": "月长石", "Of": "漂流",
    "Wb": "世界鱼", "We": "世界鱼",
    "Gf": "黄金鱼·f", "Gb": "黄金鱼·b", "Gh": "黄金鱼·h", "Gn": "黄金鱼·n",
    "ie": "地图实例", "EF": "事件",
}
SKIP_PRE = {"Ie"}   # Ie_ 是道具 ID，不是鱼

# m59（贴图图集 / 来源包）勘误表 —— 目前只有一条，证据见下。
#   Fi_0091_01（大西洋旗鱼）：
#     真机 v10.3.10 的 data_plain.txt（4783 行）m59 = tex_0019_0074（鲱鱼/鲣鱼图集）—— 错的；
#     老 patch46 的 data_plain.txt（780 行）同一条记录 m59 = tex_0091_0092 —— 对的。
#   实物核对：src/phone/.../feb_fi_0091_01.unity3d 自带 Mesh SailFish + Texture2D
#   tex_0091_0092(512²) + 材质 Tex_01_SailShark_Color，与 tex_0019_0074 无关。
#   这张 512 图集与 feb_fi_0351_01（白色光芒"怀特"，WhiteShark）共用，各占一半 UV。
M59_FIX = {"Fi_0091_01": "tex_0091_0092"}

# 挑「代表分类」的优先级：正式玩法在前，装饰位/事件在后
KIND_RANK = {
    "常规": 0, "隐藏鱼": 1, "狂暴": 2, "野生鱼": 3, "鱼神": 4, "深海裂缝": 5,
    "裂缝Boss": 6, "对决": 7, "蜃景": 8, "月长石": 9, "漂流": 10, "世界鱼": 11,
    "黄金鱼·f": 12, "黄金鱼·b": 13, "黄金鱼·h": 14, "黄金鱼·n": 15,
    "事件": 90, "地图实例": 99,
}

# 哪些池子算「这条鱼在这张图能钓到」（决定它进哪个章节分册）。
# 2026-10-27 修正：之前把 FishData 里所有 m61 都当地图归属，结果
#   · 蜃景 MS_0027（大型鼠鱼的蜃景）的 m61 抄的是它模仿的那张图的产地「波多黎各岛」，
#     于是澳洲的鱼挂到了百慕大页；
#   · 事件/地图实例（黄金鲸鱼、樱花鱼、南瓜幽灵、罐头瓶子、珍珠贝壳…）每个图都刷一遍，
#     43 条装饰鱼于是出现在全部 14 个章节页顶部。
# 只保留本体玩法：常规 / 隐藏鱼 / 狂暴（秘密钓场）/ 野生鱼 / 月长石（M_10xx 自成一体）。
# 深海裂缝与裂缝Boss 的 m61 本来就空，不参与；蜃景、对决、鱼神、梦幻、漂流、黄金鱼、
# 事件、地图实例一律不贡献地图 —— 这些统一落到「活动与特殊」页。
MAP_KINDS = {"常规", "隐藏鱼", "狂暴", "野生鱼", "月长石"}

# 挑「主渔场」时的池子优先级。月长石放最后：它是同图的复刻挑战，
# 一条鱼若同时有常规与月长石记录，玩家认的是常规那个钓点。
HOME_KINDS = ["常规", "隐藏鱼", "野生鱼", "狂暴", "月长石"]

# 这些池子的鱼是「活动期间每张图都刷」，没有唯一渔场，不给主渔场
ANYWHERE_KINDS = {"事件", "地图实例", "漂流",
                  "黄金鱼·f", "黄金鱼·b", "黄金鱼·h", "黄金鱼·n"}

# ---------- 印章 ----------
# 游戏里钓上鱼时盖的那个章，就在 InGameLang01Material 图集（Assets/Sprite Atlases/）里，
# AtlasDataStorage 记着每个章的 UV。ac_stamps.py 已经把需要的几张切到 _lib/stamp/。
# 这里只按「语义对得上」盖章，宁缺勿滥：
#   boss      → popup2_landing_stamp_boss       钓点 Boss（MapData.m16 指定，42 个钓点各一条）
#   hidden    → popup2_landing_stamp_hidden     隐藏鱼
#   wild      → popup2_landing_stamp_Wild3      野生鱼
#   worldfish → popup2_landing_stamp_worldboss  鱼神（世界 Boss）
#   secret    → popup2_landing_stamp_secret     狂暴鱼（秘密钓场）
#   special   → popup2_landing_stamp_specialfish 四星及以上
# 旧版 FishObject.cs:587 用 FishData._08E7 > 3 设置结算 special 标志；
# FishData.cs:960 对应 m8。它不是 GameData.IsSpecialFish（后者检查 m9 分类）。
# stamp 保留一个主身份章。原结算标志可并存；网页按用户要求优先身份章，
# 仅秘密渔场最终 Boss 双章。不要把网页展示优先级写成游戏结算规则。
STAMP_BY_KIND = {
    "隐藏鱼": "hidden",
    "野生鱼": "wild",
    "世界鱼": "worldfish",
    "狂暴": "secret",
    "裂缝Boss": "boss",
}


def pick_stamp(kind, boss, star=0):
    if boss:
        return "boss"
    return STAMP_BY_KIND.get(kind, "") or ("special" if star >= 4 else "")


def pick_main_cn(cands):
    """
    从同一模型的多个中文名里挑「本体名」。

    同一条鱼在不同玩法下名字带前缀：长尾鲨 / 狂暴的长尾鲨 / 漂流的真环岛鲨鱼。
    判据：本体名是其它名字的后缀。多级后缀取最长的那个，避免挑到只剩「鲨鱼」。
    没有后缀关系时退回众数（平票取短）。
    """
    uniq = list(dict.fromkeys(c for c in cands if c))
    if not uniq:
        return ""
    best = ""
    for a in uniq:
        for b in uniq:
            if a == b or not b.endswith(a):
                continue
            if len(a) > len(best):
                best = a
    if best:
        return best
    cnt = collections.Counter(c for c in cands if c)
    return sorted(cnt.items(), key=lambda kv: (-kv[1], len(kv[0])))[0][0]


def load_ko_names():
    """韩文原名：只在 FishCardData 里存着（m2 =「가숭어 A 카드」，m5 = 鱼 ID）。
    卡片有 A/S/SS/SSS/R/SR/SSR 七级，同名重复，取第一个即可。
    字表 font5 只有简中，这是本地包里唯一的原文来源。"""
    path = DATA3_PLAIN
    if not os.path.exists(path):
        print("   没找到 data3_plain.txt，跳过韩文名")
        return {}
    d3 = json.load(open(path, encoding="utf-8"))
    ko, pat = {}, re.compile(r"^(.*?)\s+[A-Za-z]+\s*카드$")
    for r in d3.get("FishCardData", []):
        m = pat.match(str(r.get("m2", "")))
        if m and r.get("m5"):
            ko.setdefault(str(r["m5"]), m.group(1).strip())
    return ko


def main():
    kv = {a["k"]: a["v"] for a in json.load(open(FONT5, encoding="utf-8"))
          if "k" in a and "v" in a}
    d = json.load(open(DATA_PLAIN, encoding="utf-8"))
    man = json.load(open(MANIFEST, encoding="utf-8"))
    ko = load_ko_names()
    by_prefab = {e["name"].lower(): e for e in man}
    print(f"字体 {len(kv)} 条 | FishData {len(d['FishData'])} 条 | 模型 {len(by_prefab)} 个 | 韩文名 {len(ko)} 条")

    # 所有鱼的中文名，用于识别「产地被填成鱼名」的脏数据
    fish_cn = set()
    for r in d["FishData"]:
        v = kv.get(str(r.get("m2", "")))
        if v:
            fish_cn.add(v)

    # 钓点 Boss：MapData.m16 就是每个钓点指定的大鱼，42 个钓点各一条（M_0001_01 … M_0014_03）
    boss_fids = {str(r.get("m16")) for r in d.get("MapData", [])
                 if str(r.get("m16")) not in ("0", "None", "", "0.0")}
    print(f"钓点 Boss {len(boss_fids)} 条（MapData.m16）")

    raw, missing = [], []
    for r in d["FishData"]:
        fid = str(r.get("m2", ""))
        pre = fid.split("_")[0]
        if pre in SKIP_PRE:
            continue
        prefab = (r.get("m18") or "").lower()
        m = by_prefab.get(prefab)
        if m is None:
            missing.append((fid, prefab))
            continue
        m61 = str(r.get("m61", ""))
        area = kv.get(m61, "")
        # m61 有时被填成鱼 ID，产地会解析成「七带石斑鱼」这种鱼名 —— 一律置空
        if area and area in fish_cn:
            area = ""
        mm = re.match(r"^(M_\d{4})_", m61)
        m59 = M59_FIX.get(fid) or str(r.get("m59", ""))
        kind = KIND_CN.get(pre, pre)
        raw.append({
            "name": m["name"],
            "fid": fid,
            "cn": kv.get(fid, ""),
            "kind": kind,
            "area": area,
            # 只有本体玩法池才把 m61 当作「这条鱼属于哪张图」，见 MAP_KINDS 注释
            "map": mm.group(1) if (mm and kind in MAP_KINDS) else "",
            "m": m,
            "bundle": m59,
            # src 用导出清单里的真实包名：其余 815 条与 m59 同名，
            # 只有 0091 特殊（模型在 feb_fi_0091_01.unity3d，贴图图集在 tex_0091_0092）
            "src": m.get("src") or (m59 + ".unity3d"),
            # m8 = 游戏内星级（1~5）。已用官方 Wiki 逐条核对：
            # 太平洋钓点 14 条全对；42 个钓点 Boss 全部 5★，与 Wiki「Boss 恒 5 星」一致。
            "star": int(r.get("m8") or 0),
            "ko": ko.get(fid, ""),
        })

    print(f"原始条目 {len(raw)}，无模型 {len(missing)}")
    for f, p in missing[:15]:
        print("   无模型:", f, "->", p)

    # ---------- 按模型聚合 ----------
    byname = collections.defaultdict(list)
    for e in raw:
        byname[e["name"]].append(e)

    rows = []
    for name, grp in byname.items():
        # 代表条目：正式分类优先，再按 fid
        grp.sort(key=lambda e: (KIND_RANK.get(e["kind"], 50), e["fid"]))
        head = grp[0]
        m = head["m"]

        kinds = list(dict.fromkeys(e["kind"] for e in grp))
        kinds.sort(key=lambda k: KIND_RANK.get(k, 50))
        maps = list(dict.fromkeys(e["map"] for e in grp if e["map"]))
        maps.sort()

        # 主渔场：本体池里最靠前那条的产地。
        # grp 已按代表分类优先级 + fid 排过序，所以这条就是「玩家最常在哪钓到它」。
        # 一条鱼可能同时挂在 常规章 与 月长石章（M_0010 + M_1010），但那是同一张图的
        # 复刻挑战，不该算两个渔场 —— 月长石在 HOME_KINDS 里排最后，只在单独出现时才用。
        home, home_map = "", ""
        for _k in HOME_KINDS:
            c = [e for e in grp if e["kind"] == _k and e["area"]]
            if c:
                home, home_map = c[0]["area"], c[0]["map"]
                break
        if not home:
            # 兜底：鱼神 / 裂缝Boss / 梦幻 也各自有产地名，可以用。
            # 但活动期满图刷的（事件、地图装饰、漂流、黄金鱼）不算 —— 它们没有「一个」渔场。
            c = [e for e in grp if e["area"] and e["kind"] not in ANYWHERE_KINDS]
            home, home_map = (c[0]["area"], c[0]["map"]) if c else ("", "")

        rows.append({
            "name": name,
            # User-authorized correction of the game's fish-god label; keep raw strings intact.
            "cn": "冰岛鱼神" if name.lower() == "feb_fi_0505_01" else pick_main_cn([e["cn"] for e in grp]),
            # 韩文名：图鉴池（Fi）和隐藏鱼（Hf）有卡片才有原文，其余池为空
            "ko": next((e["ko"] for e in grp if e.get("ko")), ""),
            "kind": head["kind"],                 # 代表分类
            # 源网格名可能为空（tex_0557 的 Mesh.m_Name 就是空串），回落到模型名
            "mesh": m.get("mesh") or m.get("name", ""),
            "verts": m.get("verts", 0),
            "tris": m.get("tris", 0),
            "bones": m.get("bones", 0),
            "clips": m.get("clips", 0),
            "tex": m.get("tex", ""),
            "bundle": head["bundle"],
            "src": head["src"],
            "cliptags": m.get("cliptags", []),
            "r": m.get("r", 1.0),
            "star": head.get("star", 0),
            "n": len(grp),
            "maps": maps,
            # 主渔场（单条）：展示用，比 maps 列表更直接
            "home": home,
            "homeMap": home_map,
            "kinds": kinds,
            # 钓点 Boss：MapData.m16 点名的大鱼
            "boss": any(e["fid"] in boss_fids for e in grp),
            # 印章（游戏内钓到鱼时盖的那个章），无对应语义时为空
            "stamp": pick_stamp(head["kind"], any(e["fid"] in boss_fids for e in grp), head.get("star", 0)),
            # 明细压成数组，页面要展开时再拼：[fid, kind, area, cn]
            "app": [[e["fid"], e["kind"], e["area"],
                     "冰岛鱼神" if name.lower() == "feb_fi_0505_01" and e["kind"] == "鱼神" else e["cn"]] for e in grp],
            # 产地（去重、只收真产地池）。页面别再自己从 app 里摊平 ——
            # 蜃景抄的是被模仿图的场地、地图实例是「摆在哪」，都不是产地。
            # 否则鸢鲼（悉尼的海鲼）会莫名其妙挂上张家界。
            "areas": list(dict.fromkeys(
                e["area"] for e in grp if e["area"] and e["kind"] in MAP_KINDS)),
        })

    rows.sort(key=lambda e: (KIND_RANK.get(e["kind"], 50), e["name"]))

    # 同型：共用同一个网格的鱼。美术按「科」建网格、按「种」换贴图，
    # 所以一组通常就是一个科（鲭科 7 条、鲽科 7 条、太阳鱼科 4 条…）。
    bymesh = collections.defaultdict(list)
    for r in rows:
        bymesh[r["mesh"].lower()].append(r["name"])
    for r in rows:
        sib = [n for n in bymesh[r["mesh"].lower()] if n != r["name"]]
        r["sib"] = sib

    # 动画取景系数：ani_jump / ani_splash 自带根位移（一跳一两倍体长），
    # 而取景框是按静止模型算的，所以一播鱼就飞出画面。
    # 跨度由 _scan_rootmotion.py 预先量好，这里换算成镜头放大倍数。
    rm_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_clipscan.json")
    if os.path.exists(rm_path):
        rm = json.load(open(rm_path, encoding="utf-8"))
        n_cam = 0
        for r in rows:
            sp = (rm.get(r["name"]) or {}).get("spans") or {}
            cam = {}
            for clip, s in sp.items():
                # 行程 s 以对角长为单位；要装下「半个身位 + 整段行程」，
                # 相对自动取景约等于 2.7×(0.5+s)。小位移不动镜头。
                if s <= 0.15:
                    continue
                m = round(min(8.0, 2.7 * (0.5 + s)), 2)
                if m > 1.05:
                    cam[clip] = m
            if cam:
                r["cam"] = cam
                n_cam += 1
        print("带根位移、需要拉远镜头的模型：", n_cam)

    os.makedirs(PACK, exist_ok=True)
    out = os.path.join(PACK, "catalog.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=1)
    print("写出", out)

    n_ref = sum(e["n"] for e in rows)
    n_ex = sum(len(e["maps"]) for e in rows)
    print(f"条目 {len(raw)} -> 主档 {len(rows)}（-{100 - len(rows) * 100 // len(raw)}%）")
    print(f"引用次数合计 {n_ref} | 按地图展开 {n_ex} 条")
    print("分类:", dict(collections.Counter(e["kind"] for e in rows).most_common()))
    print("钓点 Boss 命中的主档:", sum(1 for e in rows if e.get("boss")))
    print("印章分布:", dict(collections.Counter(e["stamp"] for e in rows if e.get("stamp"))))
    print(f"有中文名 {sum(1 for e in rows if e['cn'])} / {len(rows)}")
    print("单次出现 %d | 多次出现 %d"
          % (sum(1 for e in rows if e["n"] == 1), sum(1 for e in rows if e["n"] > 1)))
    print("下一步：运行 ac_split_pages.py 重建总览页与分册页")


if __name__ == "__main__":
    main()
