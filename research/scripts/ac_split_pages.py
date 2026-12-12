# -*- coding: utf-8 -*-
"""
把图鉴拆成「总览 + 每地图一页」的多页站。

拆分维度：官方 MapData 的地图组（M_0001 夏威夷 … M_0014 凯美提亚）。

去重（2026-10-27）：
  catalog 已经是按模型聚合的 815 条主档（原始 FishData 4434 条，同一模型最多被引用 42 次）。
  分册按主档的 maps 展开：一条鱼出现在几张地图，就在几个分册里各列**一次**。
  所以页内绝不重复，跨页重复是地图视角的必然（查夏威夷图鉴不能漏掉也在地中海出现的鱼）。

性能要点：
  1. 每页只内联自己那份 JSON（总览页内联 0 条数据）
  2. 列表分批渲染（首屏 60 条，滚到底再补）
  3. 搜索防抖 160ms
  4. select() 只切 class，不重建列表（原来每次点鱼重建 4434 个 DOM）
"""
import json, os, re, sys, collections, html
from ac_display_order import sort_key, secret_boss_names

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = r"D:\GameRip\acefishing"
PACK = r"C:\Users\LOCAL_USER\Desktop\ai大学习\blender一号基地！\_game_assets\packs\acefishing"
CAT = os.path.join(PACK, "catalog.json")
PHONE = os.path.join(ROOT, "src", "phone")
OUT = os.path.join(PACK, "pages")
MOTIONVER = "20261029a"
FXVER = "20261028f"  # Keep the shared FX renderer when regenerating the 16 model pages.

# ---------- 载入 ----------
# 缓存断路器：模型重导后文件名不变，浏览器会继续用旧 GLB。
# 取 fish/ 目录里最新的 mtime 当版本号，任何模型变了，所有页的 ?v= 一起变。
_FISHDIR = os.path.join(PACK, "fish")
try:
    GLBVER = str(int(max(os.path.getmtime(os.path.join(_FISHDIR, f))
                         for f in os.listdir(_FISHDIR) if f.endswith(".glb"))))
except Exception:
    GLBVER = "1"

C = json.load(open(CAT, encoding="utf-8"))
SECRET_BOSSES = secret_boss_names(C)
F = {x["k"]: x["v"] for x in json.load(
    open(os.path.join(PHONE, "patch_font", "patch_font", "font5.txt"), encoding="utf-8"))}
D = json.load(open(os.path.join(PHONE, "data_plain.txt"), encoding="utf-8"))

# 渔场中文名 -> 地图组 ID（有些狂暴/深海鱼 m61 没填地图组，只有产地名，得靠这张表补）
area2map = {}
for r in D["FishData"]:
    m = re.match(r"^(M_\d{4})_", str(r.get("m61", "")))
    if not m:
        continue
    a = F.get(str(r.get("m61")), "")
    if a and a not in area2map:
        area2map[a] = m.group(1)

# 地图组 ID -> 中文名
MAPNAME = {}
for k, v in F.items():
    m = re.match(r"^(M_\d{4})_Name$", k)
    if m:
        MAPNAME[m.group(1)] = v

# 地图组内包含的子渔场（用于总览页副标题）
subs = collections.defaultdict(list)
for r in D["FishData"]:
    a = F.get(str(r.get("m61")), "")
    m = re.match(r"^(M_\d{4})_", str(r.get("m61", "")))
    if m and a and a not in subs[m.group(1)]:
        subs[m.group(1)].append(a)

# 页内排序权重：正式鱼在前，地图实例/事件压到最后
KRANK = {"常规": 0, "隐藏鱼": 1, "狂暴": 2, "野生鱼": 3, "鱼神": 4, "深海裂缝": 5,
         "裂缝Boss": 6, "对决": 7, "蜃景": 8, "月长石": 9, "漂流": 10, "梦幻": 11,
         "黄金鱼·f": 12, "黄金鱼·b": 13, "黄金鱼·h": 14, "黄金鱼·n": 15,
         "事件": 90, "地图实例": 99}

# 算「这条鱼属于哪张图」时只认这些池子（与 ac_build_catalog2.MAP_KINDS 保持一致）
MAP_KINDS = {"常规", "隐藏鱼", "狂暴", "野生鱼", "月长石"}


def sortkey(r, scopes=()):
    return sort_key(r, scopes)


def maps_of(r):
    """该模型出现过的所有地图组：先取 m61 解析出的，再用产地名补齐，最后兜一个空组。

    补齐时只看本体玩法池（MAP_KINDS）。蜃景/对决/事件/地图实例的产地名不属于该图本体，
    放进来会把澳洲、冰岛的鱼挂到百慕大页上（2026-10-27 修正）。
    """
    out = list(r.get("maps") or [])
    for a in dict.fromkeys(x[2] for x in r.get("app", []) if x[2] and x[1] in MAP_KINDS):
        m = area2map.get(a)
        if m and m not in out:
            out.append(m)
    return out or [""]


# ---------- 分组 ----------
groups = collections.defaultdict(list)
for r in C:
    for mid in maps_of(r):
        groups[mid or "X"].append(r)
for mid, g in groups.items():
    g.sort(key=lambda r: sortkey(r, [mid]))


# 活动类地图（M_10xx）合为一页，无产地的合为「活动与特殊」
MAIN = [f"M_{i:04d}" for i in range(0, 15) if any(f"M_{i:04d}" in g for g in groups)]
EVENT = sorted(g for g in groups if g.startswith("M_10"))

PAGES = []          # (slug, 标题, 副标题, rows, 排序键)


def kindstat(rows):
    """按「包含该分类」计数。同一条鱼可属多类（常规 + 深海裂缝 + 黄金鱼），所以分项之和会大于条目数。"""
    c = collections.Counter()
    for r in rows:
        for k in r["kinds"]:
            c[k] += 1
    return c


for mid in MAIN:
    rows = groups[mid]
    if not rows:
        continue
    PAGES.append((mid.lower().replace("m_", "m"), MAPNAME.get(mid, mid),
                  " · ".join(subs.get(mid, [])[:8]), rows, mid))

if EVENT:
    ev, seen = [], set()
    for g in EVENT:
        for r in groups[g]:
            if r["name"] in seen:      # 同一鱼出现在多张活动地图，合页时只留一条
                continue
            seen.add(r["name"])
            ev.append(r)
    ev.sort(key=lambda r: sortkey(r, EVENT))
    # M_10xx 的官方名叫「月长石世界」（字表 #HM_WORLD_NAME「月长石」、#WORLD_MAP_TAB_2「月长石世界」），
    # 数据前缀 Mf 对应 HardModeFishData。只做了前五章（M_1001 夏威夷 … M_1005 地中海）。
    # 里面的鱼与常规池同种、同贴图、同星级——区别在规则（抛竿耗金币、禁制作、禁汽水、适应度）。
    PAGES.append(("hard", "月长石世界",
                  "前五章的再次挑战 · 同种同星级，只换规则 · " + " · ".join(EVENT),
                  ev, "M_1000"))

if groups.get("X"):
    # 这张页面收的是「不属于任何一张图本体」的鱼：鱼神（世界Boss）、深海裂缝 Boss、
    # 梦幻鱼，以及只在活动期刷进各图场景的装饰鱼（黄金鲸鱼 / 樱花鱼 / 南瓜幽灵 /
    # 漂流物罐头瓶子…）。它们每个图都刷一遍，放进章节页会把真正的本地鱼挤下去。
    _n = collections.Counter()
    for _r in groups["X"]:
        _n[_r["kind"]] += 1
    _desc = " · ".join("%s %d" % (k, v) for k, v in
                       sorted(_n.items(), key=lambda kv: KRANK.get(kv[0], 50)))
    PAGES.append(("special", "活动与特殊",
                  "不属于任何一张图的玩法鱼 —— " + _desc,
                  groups["X"], "M_9999"))

PAGES.sort(key=lambda p: p[4])

# 同型鱼可能不在当前分册，得知道点过去该跳哪一页（取它出现的第一个分册）
NAME2SLUG = {}
for _s, _t, _a, _rs, _kk in PAGES:
    for _r in _rs:
        NAME2SLUG.setdefault(_r["name"], _s)
CN = {r["name"]: r for r in C}

# ---------- 共用 CSS ----------
CSS = """
:root{
  --bg:#0d1014; --panel:#141922; --panel2:#1b222c; --line:#252f3b;
  --tx:#e8eef5; --tx2:#8794a3; --tx3:#5d6875;
  --accent:#4cc2ff; --accent2:#f7b955; --ok:#4ade80;
}
*{box-sizing:border-box}
html,body{margin:0;height:100%;background:var(--bg);color:var(--tx);
  font:14px/1.5 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif;overflow:hidden}
a{color:inherit;text-decoration:none}

/* ---------- 总览页 ---------- */
.hero{padding:26px 32px 18px;border-bottom:1px solid var(--line);
  display:flex;align-items:flex-end;justify-content:space-between;gap:20px;flex-wrap:wrap}
.hero h1{margin:0;font-size:22px;letter-spacing:.5px}
.hero .sub{margin:6px 0 0;color:var(--tx2);font-size:12.5px}
.hero .kpis{display:flex;gap:26px}
.hero .kpi{text-align:right}
.hero .kpi b{display:block;font-size:22px;font-variant-numeric:tabular-nums;letter-spacing:.5px}
.hero .kpi span{font-size:11px;color:var(--tx3)}
.wrap{height:calc(100% - 92px);overflow-y:auto;padding:22px 32px 40px}
/* 印章说明条 */
.stampbox{background:var(--panel);border:1px solid var(--line);border-radius:12px;
  padding:16px 18px 14px;margin-bottom:16px}
.stampbox h2{margin:0 0 6px;font-size:14px;font-weight:600;letter-spacing:.3px}
.stampbox p{margin:0 0 12px;font-size:12px;line-height:1.75;color:var(--tx2)}
.stampbox p code{font:11.5px ui-monospace,Consolas,monospace;color:#d9b45c;
  background:#1d2733;padding:1px 5px;border-radius:4px}
.slist{display:flex;flex-wrap:wrap;gap:18px}
.slist figure{margin:0;display:flex;align-items:center;gap:9px}
.slist img{width:54px;height:54px;object-fit:contain;
  filter:drop-shadow(0 3px 8px rgba(0,0,0,.5))}
.slist figcaption{font-size:11.5px;color:var(--tx2);line-height:1.5}
.slist figcaption b{display:block;font-size:12px;color:var(--tx);letter-spacing:.4px}
.mgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(268px,1fr));gap:14px}
.mcard{display:block;background:var(--panel);border:1px solid var(--line);
  border-radius:12px;padding:15px 16px 13px;transition:.15s;position:relative;overflow:hidden}
.mcard:hover{border-color:#33506b;background:var(--panel2);transform:translateY(-2px)}
.mcard .no{font:600 11px ui-monospace,Consolas,monospace;color:var(--tx3);letter-spacing:1px}
.mcard h3{margin:8px 0 3px;font-size:17px;font-weight:600}
.mcard .areas{font-size:11.5px;color:var(--tx3);line-height:1.45;min-height:32px;
  overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
.mcard .nums{display:flex;gap:14px;margin-top:11px;font-size:11px;color:var(--tx2);
  font-variant-numeric:tabular-nums}
.mcard .nums b{color:var(--tx);font-size:13px}
.bar{display:flex;height:5px;margin-top:11px;border-radius:3px;overflow:hidden;background:#1a222c}
.bar i{height:100%}
.mcard .lk{display:flex;flex-wrap:wrap;gap:4px;margin-top:9px}
.mcard .lk span{font-size:10.5px;padding:2px 7px;border-radius:20px;background:#1d2733;color:var(--tx2)}
.mcard .arrow{position:absolute;right:14px;top:14px;color:var(--tx3);font-size:15px;
  transition:.15s}
.mcard:hover .arrow{color:var(--accent);transform:translateX(3px)}

/* ---------- 详情页 ---------- */
#app{display:flex;height:100%}
aside{width:330px;flex:0 0 330px;display:flex;flex-direction:column;
  background:var(--panel);border-right:1px solid var(--line)}
.brand{padding:13px 16px 11px;border-bottom:1px solid var(--line)}
.brand .top{display:flex;align-items:center;gap:8px}
.brand .back{font-size:12px;color:var(--tx2);padding:3px 9px;border-radius:6px;
  border:1px solid var(--line);white-space:nowrap;transition:.12s}
.brand .back:hover{color:var(--accent);border-color:#31465c}
.brand h1{margin:0;font-size:15px;font-weight:600;flex:1;min-width:0;
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.brand .areas{margin:7px 0 0;font-size:11.5px;color:var(--tx3);line-height:1.5;
  max-height:30px;overflow:hidden}
.brand .count{margin:4px 0 0;font-size:11px;color:var(--tx2)}
.search{padding:9px 12px 8px;border-bottom:1px solid var(--line);position:relative}
.search input{width:100%;padding:7px 28px 7px 10px;border-radius:8px;border:1px solid var(--line);
  background:var(--bg);color:var(--tx);font-size:13px;outline:none;transition:.12s}
.search input:focus{border-color:var(--accent)}
.search .clr{position:absolute;right:20px;top:50%;transform:translateY(-50%);
  color:var(--tx3);cursor:pointer;font-size:15px;line-height:1;display:none}
.search .clr:hover{color:var(--tx)}
.chips{display:flex;gap:6px;padding:8px 12px;border-bottom:1px solid var(--line);
  overflow-x:auto;flex:0 0 auto}
.chips::-webkit-scrollbar{height:0}
.chips button{flex:0 0 auto;padding:4px 10px;border-radius:20px;border:1px solid var(--line);
  background:transparent;color:var(--tx2);font-size:11.5px;cursor:pointer;white-space:nowrap;
  transition:.12s}
.chips button:hover{color:var(--tx)}
.chips button.on{background:#12324a;color:var(--accent);border-color:#2f6c92}
.chipsep{flex:0 0 1px;align-self:stretch;margin:2px 3px;background:var(--line)}
.chips button.star{letter-spacing:1px}
.chips button.star.on{background:#3a2f13;color:#d9b45c;border-color:#7a6327}
#list{flex:1;overflow-y:auto;padding:5px;overscroll-behavior:contain}
.item{display:flex;align-items:center;gap:9px;padding:7px 10px;border-radius:8px;
  cursor:pointer;border:1px solid transparent}
.item:hover{background:var(--panel2)}
.item.on{background:#12324a;border-color:#2a5f83}
.item .txt{min-width:0;flex:1}
.item .nm{font-size:13.5px;line-height:1.25;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.item .id2{font:10.5px ui-monospace,Consolas,monospace;color:var(--tx3);margin-top:1px;
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.item .rt{flex:0 0 auto;display:flex;flex-direction:column;align-items:flex-end;gap:3px}
.item .tag{flex:0 0 auto;font-size:10.5px;padding:2px 7px;border-radius:20px;
  background:#1d2733;color:var(--tx2);white-space:nowrap}
.item .tag.常规{color:#8fd0ff}
.item .tag.隐藏鱼{color:#a5e8b0}
.item .tag.狂暴{color:#ff9d7a}
.item .tag.深海裂缝,.item .tag.裂缝Boss{color:#7cc7ff}
.item .tag.鱼神{color:var(--accent2)}
.item .tag.地图实例{color:#6b7787}
.item .sub{flex:0 0 auto;font-size:10.5px;color:var(--tx3);font-variant-numeric:tabular-nums}
/* 印章：游戏里钓上鱼时盖的章（InGameLang01Material 图集），ac_stamps.py 切出来的 */
.item .stamp{flex:0 0 auto;width:31px;height:31px;object-fit:contain;
  filter:drop-shadow(0 2px 5px rgba(0,0,0,.45))}
.more{padding:12px;text-align:center;color:var(--tx3);font-size:12px}
.empty{padding:26px 16px;color:var(--tx2);font-size:13px;text-align:center;line-height:1.6}

main{flex:1;display:flex;flex-direction:column;min-width:0;position:relative}
#stage{flex:1;position:relative;background:
  radial-gradient(72% 62% at 50% 34%,#1a2330 0%,#0d1014 72%)}
#mv{width:100%;height:100%;--poster-color:transparent;background:transparent}
.motion-status{position:absolute;left:20px;right:20px;top:45%;z-index:4;text-align:center;pointer-events:none;font-size:13px;color:#a5b8ce}
.motion-status[hidden]{display:none}
#clips button:disabled,.ctl button:disabled{opacity:.4;cursor:wait}

.hud{position:absolute;left:18px;top:58px;pointer-events:none;width:calc(100% - 36px);max-width:calc(100% - 36px)}
.hud .name{font-size:21px;font-weight:600;letter-spacing:.3px;
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
/* HUD 左上角的大印章 */
.hud .top{display:flex;align-items:flex-start;gap:11px}
.hud .top>div:last-child{flex:1;min-width:0}
.asset-status{margin-top:8px;color:#e5b768;font-size:12px;line-height:1.6}
.asset-status[hidden]{display:none}
.hud .stamp{width:76px;height:76px;object-fit:contain;flex:0 0 auto;margin-top:-6px;
  filter:drop-shadow(0 4px 10px rgba(0,0,0,.55))}
.hud .stamp[hidden]{display:none}
.stamp-group{display:flex;align-items:center;gap:3px;flex-shrink:0}
.item .stamp-group{flex-direction:column}
.item .stamp-group:empty{display:none}
.item .stamp-group .stamp{width:29px;height:29px}
.hud .stamp-group .stamp{width:58px;height:58px;margin:0}
#hStamp[hidden]{display:none}
@media(max-width:640px){.hud .stamp-group .stamp{width:43px;height:43px}}

.hud .mesh{margin-top:3px;font:11.5px ui-monospace,Consolas,monospace;color:var(--tx2);
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.hud .ko{margin-top:2px;font-size:13px;color:#d9b45c;
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
/* 主渔场：一条鱼只写一个，比 rows 里的 maps 列表直接 */
.hud .area{margin-top:4px;font-size:12.5px;color:var(--accent);letter-spacing:.3px;
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.hud .area::before{content:"渔场 · ";color:var(--tx3)}
.hud .area:empty{display:none}
.hud .kinds{margin-top:7px;display:flex;gap:5px;flex-wrap:wrap}
.hud .kinds span{font-size:10.5px;padding:2px 8px;border-radius:20px;
  background:rgba(76,194,255,.13);color:var(--accent)}
/* 星级：游戏内 FishData.m8，1~5，Boss 恒 5 */
.st{color:#d9b45c;letter-spacing:1px;font-size:10.5px;white-space:nowrap}
.hud .st{display:block;margin-top:6px;font-size:13px;letter-spacing:2px}
.item .nm .st{margin-left:6px}
.ctl{position:absolute;right:16px;top:15px;display:flex;gap:6px}
.ctl button{padding:6px 11px;border-radius:7px;border:1px solid var(--line);
  background:rgba(20,25,34,.86);color:var(--tx2);font-size:12px;cursor:pointer;transition:.12s}
.ctl button:hover{color:var(--tx);border-color:#31465c}
.ctl button.on{color:var(--accent);border-color:#2f6c92;background:rgba(18,50,74,.9)}
#clips{position:absolute;left:16px;bottom:54px;display:flex;gap:6px;flex-wrap:wrap;max-width:calc(100% - 32px)}
#clips button{padding:5px 12px;border-radius:20px;border:1px solid var(--line);
  background:rgba(20,25,34,.86);color:var(--tx2);font-size:12px;cursor:pointer;transition:.12s}
#clips button:hover{color:var(--tx)}
#clips button.on{background:#12324a;color:var(--accent);border-color:#2f6c92}
.nav{position:absolute;right:16px;bottom:14px;display:flex;gap:6px}
.nav button{padding:5px 11px;border-radius:7px;border:1px solid var(--line);
  background:rgba(20,25,34,.86);color:var(--tx2);font-size:12px;cursor:pointer}
.nav button:hover{color:var(--accent)}
#stats{display:flex;flex:0 0 auto;border-top:1px solid var(--line);background:var(--panel)}
#stats div{flex:1;padding:8px 12px;border-right:1px solid var(--line);
  font-size:10.5px;color:var(--tx3);min-width:0}
#stats div:last-child{border-right:0}
/* 按内容长度分配宽度，免得产地/包名被截成一串省略号 */
#stats div:nth-child(5){flex:.72}
#stats div:nth-child(6){flex:.72}
#stats div:nth-child(7){flex:1.6}
#stats div:nth-child(8){flex:1.15}
#stats b{display:block;color:var(--tx);font-size:14px;font-weight:600;margin-top:1px;
  font-variant-numeric:tabular-nums;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#stats b.lnk{color:var(--accent);cursor:pointer;text-decoration:underline dotted;
  text-underline-offset:2px}
#stats b.lnk:hover{color:#7dd3fc}

/* 出现明细浮层：同一条鱼在游戏里被复用了多少次、分别在哪 */
.pop{position:absolute;right:16px;bottom:50px;width:440px;max-height:54%;display:none;
  background:rgba(16,21,28,.97);border:1px solid var(--line);border-radius:10px;
  overflow:hidden;box-shadow:0 12px 32px rgba(0,0,0,.55);z-index:6}
.pop.on{display:block}
.pop .ph{padding:9px 12px;border-bottom:1px solid var(--line);font-size:12.5px;
  display:flex;align-items:center;gap:7px;color:var(--tx2)}
.pop .ph b{color:var(--tx);font-size:13.5px}
.pop .ph button{margin-left:auto;background:none;border:0;color:var(--tx3);
  font-size:18px;line-height:1;cursor:pointer;padding:0 2px}
.pop .ph button:hover{color:var(--tx)}
.pop .pl{overflow-y:auto;max-height:calc(100% - 40px);padding:4px}
.pop .pr{display:flex;gap:8px;padding:4px 8px;font-size:11.5px;border-radius:6px}
.pop .pr:hover{background:var(--panel2)}
.pop .pf{font:11px ui-monospace,Consolas,monospace;color:var(--accent);
  flex:0 0 96px;overflow:hidden;text-overflow:ellipsis}
.pop .pk{color:var(--tx2);flex:0 0 56px}
.pop .pa{color:var(--tx3);flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.pop .pn{color:var(--tx2);flex:0 1 auto;max-width:44%;overflow:hidden;
  text-overflow:ellipsis;white-space:nowrap}
.tip{position:absolute;left:18px;bottom:14px;font-size:11px;color:var(--tx3);pointer-events:none}

/* 网格模式 */
#grid{display:none;flex:1;overflow-y:auto;padding:16px;
  grid-template-columns:repeat(auto-fill,minmax(200px,1fr));
  /* 行高必须 max-content：默认 auto 在这里被算成容器高度均分的残值（实测 69px），
     卡片（164px）会纵向压到相邻行上 */
  grid-auto-rows:max-content;
  gap:13px;align-content:start}
#grid.on{display:grid}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;
  overflow:hidden;cursor:pointer;transition:.12s;
  /* grid 项默认 align-self:stretch，配合 overflow:hidden 会把卡片高度压成行高，
     里面的 132px 缩略图整块被裁掉 —— 必须 start 让它按内容撑开 */
  align-self:start}
.card:hover{border-color:#33506b}
.card .shot{height:132px;background:#10151c;position:relative}
.card .shot model-viewer{width:100%;height:100%;--poster-color:transparent}
.card .cap{padding:7px 9px;display:flex;justify-content:space-between;gap:6px;align-items:baseline}
.card .cap .id{font:11.5px ui-monospace,Consolas,monospace;color:var(--tx);
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.card .cap span{color:var(--tx3);font-size:10.5px;flex:0 0 auto}

::-webkit-scrollbar{width:9px;height:9px}
::-webkit-scrollbar-thumb{background:#2a3542;border-radius:5px}
::-webkit-scrollbar-thumb:hover{background:#3a4756}
::-webkit-scrollbar-track{background:transparent}
"""

# ---------- 共用 JS ----------
def js_for(slug, title, has_prev, prev_slug, has_next, next_slug,
           prev_title, next_title):
    # 直接拼在开头，避免给整段 JS 做 .format（里面全是花括号）
    return ("const SLUG = " + json.dumps(slug) + ";\n"
            + "const GLBVER = " + json.dumps(GLBVER) + ";\n"
            + "const SECRET_BOSSES = new Set(" + json.dumps(SECRET_BOSSES) + ");\n") + """
const ROWS = JSON.parse(document.getElementById('rows').textContent);
const mv = document.getElementById('mv');
const listEl = document.getElementById('list');
const gridEl = document.getElementById('grid');
const clipsEl = document.getElementById('clips');

let kind = '', view = 'single', cur = null, curClip = null;
let star = 0;                  // 星级筛选，0 = 不限
let shown = 0;                 // 已渲染到第几条
const STEP = 60;               // 每批渲染条数

// 搜索索引一次性建好：一条鱼的所有编号/别名/产地都并进去，
// 免得每次敲键都重拼 5~14 段字符串
ROWS.forEach(r => {
  let h = r.name + ' ' + (r.cn || '') + ' ' + (r.mesh || '') + ' ' + r.bones
          + ' ' + r.kinds.join(' ');
  for (let i = 0; i < r.app.length; i++){
    const a = r.app[i];
    h += ' ' + a[0] + ' ' + a[3] + ' ' + a[2];
  }
  r._h = h.toLowerCase();
});

const fmt = n => n.toLocaleString('en-US');
const esc = s => String(s == null ? '' : s);
// m8 星级：1~5，0 表示该行没填（极少）
const starHtml = n => n ? '<span class="st" title="游戏内星级 ' + n + '">'
                              + '★'.repeat(n) + '</span>' : '';
function setTxt(id, v){
  const e = document.getElementById(id);
  e.textContent = v || '—';
  e.title = v || '';
}

function filtered(){
  const q = document.getElementById('q').value.trim().toLowerCase();
  const out = [];
  for (let i = 0; i < ROWS.length; i++){
    const r = ROWS[i];
    // 一条鱼可能同时属于多个玩法（常规 + 深海裂缝 + 黄金鱼），按「包含」筛而不是相等
    if (kind && r.kinds.indexOf(kind) === -1) continue;
    if (star && r.star !== star) continue;
    if (q && r._h.indexOf(q) === -1) continue;
    out.push(r);
  }
  return out;
}

function makeItem(r){
  const d = document.createElement('div');
  d.className = 'item';
  d.dataset.name = r.name;
  const nm = r.cn ? r.cn : r.name;
  // 第二行：主渔场 + 游戏内编号。有明确渔场的鱼种，玩家最想先看到「在哪钓」；
  // 活动期满图刷的那 60 条没有唯一渔场（catalog 里 home 为空），就回落到模型名。
  const id2 = [r.home || r.name, r.app[0][0]].filter(Boolean).join('  ·  ');
  // 右侧副标：被多次引用时优先显示次数（骨骼数在底部参数栏也有）
  const rt2 = r.n > 1 ? ('×' + r.n) : (r.bones + '骨');
  // 正在按某个玩法筛时，标签跟着显示那个玩法，否则显示主分类
  const tagk = kind || r.kind;
  d.title = nm + ' —— 出现 ' + r.n + ' 次，涉及 ' + r.kinds.length + ' 种玩法：' + r.kinds.join('、');
  // 印章（钓到鱼时盖的章）：有就放在最左边
  const stamp = '<span class="stamp-group">' + stampImages(r, true) + '</span>';
  d.innerHTML = stamp
    + '<div class="txt"><div class="nm">' + esc(nm) + starHtml(r.star) + '</div>'
    + (id2 ? '<div class="id2">' + esc(id2) + '</div>' : '') + '</div>'
    + '<div class="rt"><span class="tag ' + esc(tagk) + '">' + esc(tagk) + '</span>'
    + '<span class="sub">' + esc(rt2) + '</span></div>';
  d.onclick = () => select(r);
  return d;
}

/* 分批渲染：首屏 60 条，滚到底再补 60 条 */
function resetList(){
  const rows = filtered();
  listEl.innerHTML = '';
  if (!rows.length){
    listEl.innerHTML = '<div class="empty">没有匹配的条目<br>换个关键词，或清空筛选</div>';
    document.getElementById('lc').textContent = '0 / ' + ROWS.length;
    return;
  }
  const n = Math.min(STEP, rows.length);
  const frag = document.createDocumentFragment();
  for (let i = 0; i < n; i++) frag.appendChild(makeItem(rows[i]));
  listEl.appendChild(frag);
  shown = n;
  if (rows.length > n){
    const m = document.createElement('div');
    m.className = 'more'; m.id = 'more';
    m.textContent = '滚动加载更多（' + n + ' / ' + rows.length + '）';
    listEl.appendChild(m);
  }
  document.getElementById('lc').textContent = n + ' / ' + rows.length;
  markCur();
}

listEl.addEventListener('scroll', () => {
  if (listEl.scrollTop + listEl.clientHeight < listEl.scrollHeight - 160) return;
  const rows = filtered();
  if (shown >= rows.length) return;
  const n = Math.min(STEP, rows.length - shown);
  const more = document.getElementById('more');
  const frag = document.createDocumentFragment();
  for (let i = shown; i < shown + n; i++) frag.appendChild(makeItem(rows[i]));
  if (more) more.remove();
  listEl.appendChild(frag);
  shown += n;
  if (shown < rows.length){
    const m = document.createElement('div');
    m.className = 'more'; m.id = 'more';
    m.textContent = '滚动加载更多（' + shown + ' / ' + rows.length + '）';
    listEl.appendChild(m);
  }
  document.getElementById('lc').textContent = shown + ' / ' + rows.length;
  markCur();
});

/* 只切 class，不重建 DOM —— 这是原来最卡的地方 */
function markCur(){
  const ns = listEl.children;
  for (let i = 0; i < ns.length; i++){
    const e = ns[i];
    if (e.classList.contains('item'))
      e.classList.toggle('on', !!cur && e.dataset.name === cur.name);
  }
}

/* 同型跳转：目标不在当前列表里时，先把搜索框设成它的名字 */
function jumpTo(r){
  select(r);
  let el = listEl.querySelector('.item[data-name="' + r.name + '"]');
  if (!el){
    document.getElementById('q').value = r.name;
    resetList();
    el = listEl.querySelector('.item[data-name="' + r.name + '"]');
  }
  if (el) el.scrollIntoView({block: 'nearest'});
}

/* 镜头倍数：catalog 里存了每段动画需要的放大系数（cam），默认 1。
   模型自带的根位移有多大就拉多远，免得一播鱼就飞出画面。
   半径用百分比，100% = model-viewer 自动取景，跟模型的绝对尺寸无关。 */
function clipRadius(r, clip){
  const base = (r && r.r) ? r.r : 1;
  const m = (r && r.cam && r.cam[clip]) ? r.cam[clip] : 1;
  return base * m;
}
function setCamRadius(mult){
  const cur = (mv.getAttribute('camera-orbit') || '90deg 78deg auto').trim().split(/\s+/);
  const theta = cur[0] || '90deg';
  const phi = cur[1] || '78deg';
  mv.setAttribute('camera-orbit', theta + ' ' + phi + ' ' + Math.round(mult * 100) + '%');
}

function stampImages(r, directory = false){
  // Directory/viewer policy requested by the user; original landing flags remain independent.
  const keys = r.stamp ? [r.stamp] : (r.star >= 4 ? ['special'] : []);
  if (r.stamp === 'secret' && SECRET_BOSSES.has(r.name)) keys.push('boss');
  const labels = {boss:'BOSS', hidden:'HIDDEN', wild:'WILD', worldfish:'WORLD FISH', secret:'SECRET', special:'SPECIAL FISH · 四星及以上'};
  return keys.map(key => '<img class="stamp" src="../_lib/stamp/' + key + '.png" alt="' + labels[key] + '" title="' + labels[key] + '">').join('');
}

function syncMotionUI(){
  const ready = mv.dataset.motionReady === 'true' && cur && mv.dataset.motionFish === cur.name;
  for (const b of clipsEl.children){
    b.disabled = !ready || !mv.availableAnimations.includes(b.dataset.clip);
    b.classList.toggle('on', !!ready && b.dataset.clip === mv.dataset.motionClip);
  }
  document.getElementById('bReset').disabled = !ready;
  const notice = document.getElementById('motionStatus');
  if (notice){
    const error = mv.dataset.motionStatus === 'error';
    notice.hidden = !!ready && !error;
    notice.textContent = error ? '模型加载失败，请重新选择' : '模型加载中…';
  }
}
mv.addEventListener('ac-motion-change', syncMotionUI);

function select(r){
  if (window.__ACSizeRanks) window.__ACSizeRanks.select(r);
  cur = r; curClip = null;
  document.getElementById('hName').textContent = r.cn || r.name;
  // 韩文原名（来自 FishCardData 卡片表，字表只有简中，这是唯一的原文来源）
  const hko = document.getElementById('hKo');
  if (hko) hko.textContent = r.ko || '';
  // 印章：BOSS / HIDDEN / WILD / WORLD FISH / SECRET / SPECIAL FISH
  const hs = document.getElementById('hStamp');
  if (hs){
    hs.innerHTML = stampImages(r);
    hs.hidden = !hs.childElementCount;
  }
  document.getElementById('hMesh').textContent = [r.name, r.mesh].filter(Boolean).join('  ·  ');
  // 主渔场（单条）。活动期满图刷的鱼没有唯一渔场，这里留空，CSS 会整行隐藏。
  const ha = document.getElementById('hArea');
  if (ha) ha.textContent = r.home || '';
  // 一条鱼可能挂多种玩法，全列出来
  const kk = document.getElementById('hKinds');
  kk.innerHTML = r.kinds.map(k => '<span>' + esc(k) + '</span>').join('');
  document.getElementById('hStars').innerHTML = starHtml(r.star);
  const assetStatus = document.getElementById('assetStatus');
  assetStatus.hidden = r.name.toLowerCase() !== 'feb_fi_0428_01';
  assetStatus.textContent = assetStatus.hidden ? '' : '源包将黑色蝾螈指向了鲨鱼贴图；网页与源图一致，正确皮肤尚未取得。';
  document.getElementById('sVert').textContent = fmt(r.verts);
  document.getElementById('sTri').textContent = fmt(r.tris);
  document.getElementById('sBone').textContent = r.bones;
  document.getElementById('sClip').textContent = r.clips;
  // 出现次数：点开可以看它到底散在哪些编号/地图/玩法里
  const sf = document.getElementById('sFreq');
  // 产地可能跨好几个渔场，只显示前两个 + 总数，全量在「出现」浮层里。
  // 2026-10-27 修：以前直接摊平 app 里的地区，把「蜃景」「地图实例」的场地也算成产地，
  // 于是鸢鲼（悉尼的海鲼）会挂上张家界。只用 catalog 里算好的 areas（只收五个真产地池）。
  const areas = (r.areas && r.areas.length)
    ? r.areas
    : Array.from(new Set(r.app.filter(a => a[1] === '常规' || a[1] === '隐藏鱼' ||
        a[1] === '狂暴' || a[1] === '野生鱼' || a[1] === '月长石').map(a => a[2]).filter(Boolean)));
  sf.textContent = r.n > 1 ? (r.n + ' 次') : '1 次';
  sf.className = r.n > 1 ? 'lnk' : '';
  sf.title = r.n > 1 ? '点击查看 ' + r.n + ' 次出现的明细' : '';
  setTxt('sArea', areas.length > 2
    ? areas.slice(0, 2).join(' / ') + ' 等 ' + areas.length + ' 处'
    : areas.join(' / '));
  // 贴图名/包名很长，加 title 让人能悬停看到全称
  setTxt('sTex', r.tex); setTxt('sSrc', r.src);
  // 同型：共用同一个网格的鱼，点击看这一组
  const ss = document.getElementById('sSib');
  const ns = r.sib ? r.sib.length : 0;
  ss.textContent = ns ? (ns + 1) + ' 条' : '—';
  ss.className = ns ? 'lnk' : '';
  ss.title = ns ? '和它共用一个网格的还有 ' + ns + ' 条' : '';

  const source = '../fish/' + encodeURIComponent(r.name) + '.glb?v=' + GLBVER;
  const orbit = '90deg 78deg ' + (r.r ? Math.round(r.r * 100) + '%' : '100%');
  if (window.__ACMotion) window.__ACMotion.select(mv, source, {orbit});
  else { mv.setAttribute('camera-orbit', orbit); mv.setAttribute('src', source); }
  syncMotionUI();

  clipsEl.innerHTML = '';
  (r.cliptags || []).forEach((c, i) => {
    const b = document.createElement('button');
    b.textContent = c;
    b.disabled = true; b.dataset.clip = c;
    b.onclick = () => {
      if (cur !== r || b.disabled) return;
      curClip = c;
      if (window.__ACMotion) window.__ACMotion.play(mv, c);
      else { mv.setAttribute('animation-name', c); mv.play(); }
    };
    clipsEl.appendChild(b);
  });

  markCur();                                   // 只切 class
  if (view === 'grid') setView('single');
}

/* 出现明细浮层：同一条鱼在游戏里被复用了多少次、分别在哪 */
document.getElementById('sFreq').onclick = () => {
  if (!cur || cur.n <= 1) return;
  const pop = document.getElementById('pop');
  pop.innerHTML = '<div class="ph"><b>' + esc(cur.cn || cur.name) + '</b>'
    + ' 共出现 ' + cur.n + ' 次<button id="pclose">&times;</button></div>'
    + '<div class="pl">' + cur.app.map(a =>
        '<div class="pr"><span class="pf">' + esc(a[0]) + '</span>'
        + '<span class="pk">' + esc(a[1]) + '</span>'
        + '<span class="pa">' + esc(a[2] || '—') + '</span>'
        + (a[3] && a[3] !== cur.cn ? '<span class="pn">' + esc(a[3]) + '</span>' : '')
        + '</div>').join('') + '</div>';
  pop.classList.add('on');
  document.getElementById('pclose').onclick = () => pop.classList.remove('on');
};

/* 同型浮层：共用同一个网格的其它鱼。美术按「科」建网格、按「种」换贴图，
   所以这一组通常就是一个科；点一下直接切到那条鱼（不在本册就跳页带上搜索词）。 */
document.getElementById('sSib').onclick = () => {
  if (!cur || !cur.sib || !cur.sib.length) return;
  const pop = document.getElementById('pop');
  const rows = cur.sib.map(s => '<div class="pr sib" data-n="' + esc(s[0]) + '" data-s="' + esc(s[3]) + '">'
      + '<span class="pf">' + esc(s[0]) + '</span>'
      + '<span class="pa">' + esc(s[1] || '—') + '</span>'
      + '<span class="pn">' + '★'.repeat(s[2] || 0) + (s[3] && s[3] !== SLUG ? '  ' + esc(s[3]) : '') + '</span>'
      + '</div>').join('');
  pop.innerHTML = '<div class="ph"><b>' + esc(cur.mesh) + '</b>'
    + ' 这个网格画了 ' + (cur.sib.length + 1) + ' 条鱼<button id="pclose">&times;</button></div>'
    + '<div class="pl">' + rows + '</div>';
  pop.classList.add('on');
  document.getElementById('pclose').onclick = () => pop.classList.remove('on');
  [].forEach.call(pop.querySelectorAll('.sib'), el => {
    el.style.cursor = 'pointer';
    el.onclick = () => {
      const nm = el.dataset.n, sl = el.dataset.s;
      if (sl === SLUG || !sl) {
        const t = ROWS.filter(x => x.name === nm)[0];
        if (t) { pop.classList.remove('on'); jumpTo(t); }
      } else {
        location.href = sl + '.html?q=' + encodeURIComponent(nm);
      }
    };
  });
};
let tid = 0;
const qEl = document.getElementById('q');
qEl.oninput = () => {
  document.getElementById('clr').style.display = qEl.value ? '' : 'none';
  clearTimeout(tid);
  tid = setTimeout(resetList, 160);
};
document.getElementById('clr').onclick = () => {
  qEl.value = ''; qEl.dispatchEvent(new Event('input')); qEl.focus();
};

/* 分类 chips：按「包含该分类」计数，一条鱼可落入多个 chip
   右半边是星级筛选（游戏内 m8），玩法和星级互斥，选一个就清另一个 */
(function buildChips(){
  const box = document.getElementById('chips');
  const cnt = {};
  ROWS.forEach(r => r.kinds.forEach(k => { cnt[k] = (cnt[k] || 0) + 1; }));
  const order = Object.keys(cnt).sort((a, b) =>
    (a === '地图实例') - (b === '地图实例') || cnt[b] - cnt[a]);
  const all = document.createElement('button');
  all.className = 'kbtn on'; all.dataset.kind = '';
  all.textContent = '全部 ' + ROWS.length;
  all.onclick = () => pickKind(all);
  box.appendChild(all);
  order.forEach(k => {
    const b = document.createElement('button');
    b.className = 'kbtn'; b.dataset.kind = k;
    b.textContent = k + ' ' + cnt[k];
    b.title = '含「' + k + '」玩法的模型 ' + cnt[k] + ' 个（一条鱼可能同时属于多种玩法）';
    b.onclick = () => pickKind(b);
    box.appendChild(b);
  });

  const sep = document.createElement('span');
  sep.className = 'chipsep';
  box.appendChild(sep);

  const scnt = {};
  ROWS.forEach(r => { if (r.star) scnt[r.star] = (scnt[r.star] || 0) + 1; });
  [1, 2, 3, 4, 5].forEach(n => {
    if (!scnt[n]) return;
    const b = document.createElement('button');
    b.className = 'kbtn star'; b.dataset.star = n;
    b.textContent = '★'.repeat(n) + ' ' + scnt[n];
    b.title = n + ' 星的模型 ' + scnt[n] + ' 个（Boss 恒 5 星）';
    b.onclick = () => pickStar(b);
    box.appendChild(b);
  });

  function pickKind(btn){ kind = btn.dataset.kind; star = 0; apply(); }
  function pickStar(btn){ star = Number(btn.dataset.star); kind = ''; apply(); }
  function apply(){
    [].forEach.call(box.children, x => {
      if (x.dataset.star) x.classList.toggle('on', Number(x.dataset.star) === star);
      else if (x.dataset.kind !== undefined)
        x.classList.toggle('on', (x.dataset.kind || '') === kind && !star);
    });
    resetList();
    const rows = filtered();
    if (rows.length) select(rows[0]);
  }
})();

document.getElementById('bRotate').onclick = e => {
  const on = mv.hasAttribute('auto-rotate');
  if (on) mv.removeAttribute('auto-rotate'); else mv.setAttribute('auto-rotate', '');
  e.target.classList.toggle('on', !on);
};
document.getElementById('bReset').onclick = () => {
  if (window.__ACMotion) window.__ACMotion.reset(mv);
};

/* 网格模式：卡片 + 3D 都懒加载
   root 不能传 gridEl —— 建 io 的时候它还是 display:none，
   观察器会一直判定所有卡片不可见，缩略图永远建不出来。用视口最稳。 */
const io = new IntersectionObserver(entries => {
  entries.forEach(en => {
    if (!en.isIntersecting) return;
    const box = en.target.querySelector('.shot');
    if (box.firstChild) return;
    const g = document.createElement('model-viewer');
    g.setAttribute('src', '../fish/' + encodeURIComponent(en.target.dataset.name) + '.glb?v=' + GLBVER);
    g.setAttribute('disable-zoom', ''); g.setAttribute('interaction-prompt', 'none');
    g.setAttribute('shadow-intensity', '0.5'); g.setAttribute('exposure', '1.05');
    g.setAttribute('environment-image', 'neutral');
    g.setAttribute('camera-orbit', '90deg 78deg ' + en.target.dataset.r);
    box.appendChild(g);
  });
}, { rootMargin: '320px' });

let gShown = 0;
function buildGrid(more){
  const rows = filtered();
  if (!more){ gridEl.innerHTML = ''; gShown = 0; }
  const n = Math.min(48, rows.length - gShown);
  const frag = document.createDocumentFragment();
  const cards = [];              // appendChild(frag) 之后 frag.children 就空了，得先留一份引用
  for (let i = gShown; i < gShown + n; i++){
    const r = rows[i];
    const c = document.createElement('div');
    c.className = 'card'; c.dataset.name = r.name; c.dataset.r = r.r || 'auto';
    c.innerHTML = '<div class="shot"></div><div class="cap"><span class="id">'
      + esc(r.cn || r.name) + '</span><span>' + (r.n > 1 ? '×' + r.n : r.bones + '骨')
      + '</span></div>';
    c.onclick = () => select(r);
    frag.appendChild(c);
    cards.push(c);
  }
  gridEl.appendChild(frag);
  cards.forEach(c => io.observe(c));
  gShown += n;
}
gridEl.addEventListener('scroll', () => {
  if (gridEl.scrollTop + gridEl.clientHeight < gridEl.scrollHeight - 300) return;
  if (gShown < filtered().length) buildGrid(true);
});

function setView(v){
  view = v;
  document.getElementById('stage').style.display = v === 'single' ? '' : 'none';
  const on = v === 'grid';
  gridEl.classList.toggle('on', on);
  document.getElementById('tabGrid').classList.toggle('on', on);
  if (on) buildGrid(false);
}
document.getElementById('tabGrid').onclick = () => setView(view === 'grid' ? 'single' : 'grid');

/* 键盘上下翻 */
document.addEventListener('keydown', e => {
  if (e.target.tagName === 'INPUT') return;
  const rows = filtered();
  if (!rows.length) return;
  let i = 0;
  if (cur) for (let j = 0; j < rows.length; j++) if (rows[j].name === cur.name){ i = j; break; }
  if (e.key === 'ArrowDown' || e.key === 'ArrowRight'){
    e.preventDefault(); select(rows[(i + 1) % rows.length]);
  }
  if (e.key === 'ArrowUp' || e.key === 'ArrowLeft'){
    e.preventDefault(); select(rows[(i - 1 + rows.length) % rows.length]);
  }
});

resetList();

/* 从别的分册跳过来时带 ?q=名字，直接把搜索结果摆好并选中第一条 */
const q0 = new URLSearchParams(location.search).get('q');
if (q0){
  document.getElementById('q').value = q0;
  document.getElementById('clr').style.display = '';
  resetList();
  const first = filtered()[0];
  if (first) select(first);
} else {
  const f0 = ROWS[0];
  if (f0) select(f0);
}
"""


def page_html(slug, title, areas, rows, idx, total, prev_p, next_p):
    """生成一个地图页。"""
    kinds = kindstat(rows)
    uniq = len(set(r["name"] for r in rows))
    chips = " ".join(sorted(kinds.keys()))
    # 同型（共用网格）改成 [名字, 中文名, 星级, 分册] —— 前端要知道点过去跳哪页
    packed = []
    for r in rows:
        sib = []
        for nm in (r.get("sib") or []):
            o = CN.get(nm) or {}
            sib.append([nm, o.get("cn", ""), o.get("star", 0), NAME2SLUG.get(nm, "")])
        d = dict(r)
        d["sib"] = sib
        packed.append(d)
    data = json.dumps(packed, ensure_ascii=False, separators=(",", ":"))
    kn = "、".join("%s %d" % (k, v) for k, v in kinds.most_common(5))

    pv = ('<button onclick="location.href=\'%s.html\'">← %s</button>' % (prev_p[0], prev_p[1])
          if prev_p else '<button disabled style="opacity:.35">← 无</button>')
    nx = ('<button onclick="location.href=\'%s.html\'">%s →</button>' % (next_p[0], next_p[1])
          if next_p else '<button disabled style="opacity:.35">无 →</button>')

    return """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Cache-Control" content="no-store, no-cache, must-revalidate">
<meta http-equiv="Pragma" content="no-cache">
<meta http-equiv="Expires" content="0">
<title>{title} · Ace Fishing 鱼模型档案</title>
<script type="module" src="../_lib/model-viewer.min.js?v={fxver}"></script>
<script src="../_lib/fx/booster.js?v={fxver}"></script>
<script src="../_lib/motion.js?v={motionver}"></script>
<script src="../_lib/size-ranks.js?v=20261028c"></script>
<style>{css}</style>
</head>
<body>
<div id="app">
  <aside>
    <div class="brand">
      <div class="top">
        <a class="back" href="../index.html">← 总览</a>
        <h1 title="{klist}">{title}</h1>
      </div>
      <div class="areas">{areas}</div>
      <div class="count"><span id="lc">0</span> · 本图 {uniq} 种</div>
    </div>
    <div class="search">
      <input id="q" placeholder="搜索：中文名 / 编号 / 网格名" autocomplete="off">
      <span class="clr" id="clr">&times;</span>
    </div>
    <div class="chips" id="chips"></div>
    <div id="list"></div>
  </aside>
  <main>
    <div id="stage">
      <model-viewer id="mv" camera-controls animation-crossfade-duration="0" interaction-prompt="none"
        camera-orbit="90deg 78deg auto" shadow-intensity="0.75" exposure="1.05"
        max-camera-orbit="auto auto 900%"
        environment-image="neutral" touch-action="pan-y" auto-rotate-delay="0"></model-viewer>
      <div class="motion-status" id="motionStatus" role="status">模型加载中…</div>
      <div class="hud">
        <div class="top">
          <div class="stamp-group" id="hStamp" hidden></div>
          <div style="min-width:0">
            <div class="name" id="hName">—</div>
            <div class="ko" id="hKo"></div>
            <div class="area" id="hArea"></div>
            <div class="mesh" id="hMesh"></div>
          </div>
        </div>
        <div class="kinds" id="hKinds"></div>
        <div id="hStars"></div>
        <div class="asset-status" id="assetStatus" hidden></div>
      </div>
      <div class="ctl">
        <button id="bRotate">环绕</button>
        <button id="bReset">复位</button>
        <button id="tabGrid">网格</button>
      </div>
      <div id="clips"></div>
      <div class="nav">{pv}{nx}</div>
      <div class="pop" id="pop"></div>
    </div>
    <div id="grid"></div>
    <div id="stats">
      <div>顶点<b id="sVert">—</b></div>
      <div>三角面<b id="sTri">—</b></div>
      <div>骨骼<b id="sBone">—</b></div>
      <div>动画<b id="sClip">—</b></div>
      <div>出现<b id="sFreq">—</b></div>
      <div>同型<b id="sSib">—</b></div>
      <div>产地<b id="sArea">—</b></div>
      <div>来源包<b id="sSrc">—</b></div>
      <div>贴图<b id="sTex" style="font-size:12px">—</b></div>
    </div>
  </main>
</div>
<script id="rows" type="application/json">{data}</script>
<script>{js}</script>
</body>
</html>""".format(
        title=html.escape(title), css=CSS, areas=html.escape(areas) or "—", fxver=FXVER, motionver=MOTIONVER,
        uniq=uniq, kinds5=html.escape(kn), klist=html.escape(chips),
        pv=pv, nx=nx, data=data, js=js_for(slug, title, bool(prev_p),
                                            prev_p[0] if prev_p else "",
                                            bool(next_p), next_p[0] if next_p else "",
                                            prev_p[1] if prev_p else "",
                                            next_p[1] if next_p else ""))


# ---------- 总览页 ----------
PALETTE = ["#4cc2ff", "#f7b955", "#4ade80", "#c084fc", "#fb7185",
           "#38bdf8", "#fbbf24", "#a3e635", "#f472b6", "#34d399"]


# 印章说明条：游戏里钓上鱼时盖的章，原图在 InGameLang01Material 图集
DIRECTION_NAV = '<nav class="stampbox" aria-label="动作预览"><a href="turn-sample/cruise/direction.html">三维自由游动</a> · <a href="turn-sample/index.html?fleet=1">全鱼库转向样片</a></nav>'

SCENEBOX = '<div class="stampbox" id="sceneCollection">\n  <h2><a href="scenes/assembled/index.html#M_8100_07">场景装配：昼夜、光照与粒子 →</a></h2>\n  <p>73 个场景 · <a href="scenes/assembled/index.html?v=20261029e#M_0012_02">原机位左右转头</a> · <a href="scenes/assembled/index.html?v=20261029e#M_0013_03">13-3 云雾叠层修正</a> · 14-1 倒悬金字塔 · 蜃景海峡亮环黑洞。<a href="scenes/index.html">原始资源与完整下载</a>；环境光、Noise/Trail、后处理和实机对照仍待核实。</p>\n</div>'

STAMPBOX = """<div class="stampbox">
  <h2>游戏内的「印章」 <a href="stamps.html">查看全部 12 枚原图 →</a></h2>
  <p>SPECIAL FISH 对应四星及以上。目录中的 Boss 仅展示 BOSS 章。BIG FISH、NEW FISH、NEW RECORD 随本次捕获结果出现，收藏页可逐张保存原图。</p>
  <div class="slist"><figure><img src="_lib/stamp/boss.png" alt="BOSS"><figcaption><b>BOSS</b>钓点 / 裂缝 Boss</figcaption></figure><figure><img src="_lib/stamp/hidden.png" alt="HIDDEN"><figcaption><b>HIDDEN</b>隐藏鱼</figcaption></figure><figure><img src="_lib/stamp/wild.png" alt="WILD"><figcaption><b>WILD</b>野生鱼</figcaption></figure><figure><img src="_lib/stamp/worldfish.png" alt="WORLD FISH"><figcaption><b>WORLD FISH</b>世界鱼</figcaption></figure><figure><img src="_lib/stamp/secret.png" alt="SECRET"><figcaption><b>SECRET</b>秘密钓场</figcaption></figure><figure><img src="_lib/stamp/special.png" alt="SPECIAL FISH"><figcaption><b>SPECIAL FISH</b>四星及以上</figcaption></figure><figure><img src="_lib/stamp/bigfish.png" alt="BIG FISH"><figcaption><b>BIG FISH</b>本次捕获的大鱼</figcaption></figure><figure><img src="_lib/stamp/newfish.png" alt="NEW FISH"><figcaption><b>NEW FISH</b>首次捕获</figcaption></figure><figure><img src="_lib/stamp/newrecord.png" alt="NEW RECORD"><figcaption><b>NEW RECORD</b>刷新纪录</figcaption></figure></div>
</div>"""


def overview_html():
    kinds_all = collections.Counter()
    for r in C:
        for k in r["kinds"]:
            kinds_all[k] += 1
    tot_uniq = len(C)
    tot_area = len(set(a for r in C for a in (x[2] for x in r["app"]) if a))
    tot_ref = sum(r["n"] for r in C)

    cards = []
    for i, (slug, title, areas, rows, _k) in enumerate(PAGES):
        ks = kindstat(rows)
        uniq = len(set(r["name"] for r in rows))
        tot = sum(ks.values())
        # 分类占比条
        bars = []
        for j, (k, v) in enumerate(ks.most_common(6)):
            pct = v / tot * 100
            bars.append('<i style="width:%.2f%%;background:%s" title="%s %d"></i>'
                        % (pct, PALETTE[j % len(PALETTE)], html.escape(k), v))
        lk = "".join('<span>%s %d</span>' % (html.escape(k), v) for k, v in ks.most_common(4))
        cards.append("""<a class="mcard" href="pages/{slug}.html">
  <div class="no">{no}</div>
  <h3>{title}</h3>
  <div class="areas">{areas}</div>
  <div class="nums"><div><b>{n}</b> 鱼种</div><div><b>{k}</b> 玩法</div>
    <div><b>{ref}</b> 引用</div></div>
  <div class="bar">{bars}</div>
  <div class="lk">{lk}</div>
  <div class="arrow">→</div>
</a>""".format(
            slug=slug,
            no=("困难" if _k.startswith("M_10") else
                ("特殊" if _k.startswith("M_9") else
                 _k.upper())),
            title=html.escape(title),
            areas=html.escape(areas) or "—",
            n=uniq, k=len(ks), ref=sum(r["n"] for r in rows),
            bars="".join(bars), lk=lk))

    return """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Cache-Control" content="no-store, no-cache, must-revalidate">
<meta http-equiv="Pragma" content="no-cache">
<meta http-equiv="Expires" content="0">
<title>Ace Fishing · 鱼模型档案</title>
<style>{css}</style>
</head>
<body>
<div class="hero">
  <div>
    <h1>Ace Fishing · 鱼模型档案</h1>
    <p class="sub">数据源：真机资源快照 patch_asset_2021357_1 · 官方 FishData 表 · 名称取自本地化表 font5.txt</p>
    <p class="sub">已按模型去重：{ref} 条 FishData 引用聚合为 {uniq} 个模型，同一模型的多张地图/多种玩法收在各自主档里</p>
  </div>
  <div class="kpis">
    <div class="kpi"><b>{uniq}</b><span>鱼种</span></div>
    <div class="kpi"><b>{ref}</b><span>原始引用</span></div>
    <div class="kpi"><b>{area}</b><span>渔场</span></div>
    <div class="kpi"><b>{np}</b><span>分册</span></div>
  </div>
</div>
<div class="wrap">{stampbox}<div class="mgrid">{cards}</div></div>
</body>
</html>""".format(css=CSS, uniq=tot_uniq, ref=tot_ref, area=tot_area,
                 np=len(PAGES), cards="\n".join(cards), stampbox=DIRECTION_NAV+SCENEBOX+STAMPBOX)


# ---------- 输出 ----------
def main():
    os.makedirs(OUT, exist_ok=True)
    n = len(PAGES)
    for i, (slug, title, areas, rows, _k) in enumerate(PAGES):
        prev_p = (PAGES[i - 1][0], PAGES[i - 1][1]) if i > 0 else None
        next_p = (PAGES[i + 1][0], PAGES[i + 1][1]) if i < n - 1 else None
        p = os.path.join(OUT, slug + ".html")
        open(p, "w", encoding="utf-8").write(
            page_html(slug, title, areas, rows, i, n, prev_p, next_p))
        print("  %-10s %-12s %4d 条  唯一模型 %4d   %5.0f KB"
              % (slug, title, len(rows), len(set(r["name"] for r in rows)),
                 os.path.getsize(p) / 1024))

    ip = os.path.join(PACK, "index.html")
    open(ip, "w", encoding="utf-8").write(overview_html())
    print()
    print("总览页  %.0f KB  ->  %s" % (os.path.getsize(ip) / 1024, ip))
    print("分册 %d 页 -> %s" % (n, OUT))
    print("条目合计 %d" % sum(len(p[3]) for p in PAGES))


if __name__ == "__main__":
    main()
