# -*- coding: utf-8 -*-
"""把「世界鱼」的归属改对。

证据链（字表 + 数据表）：
  · font5.txt：`#WorldBossFish = 世界鱼`、`#WorldBossFishBook = 世界图鉴`、
    `#WorldBossFishTank = 世界水族箱`、`Ie_9040_01 = 世界鱼鳞片`（世界商店货币）
  · data3.FantasyFishBaseData 只有 3 条：Wb_1001_01 涅克韦特鱼 / We_9001_01 不朽的水龙比亚坦 /
    Wb_1002_01 丹迪利安 —— 梦幻鱼就是世界鱼本体
  · 而 Wf_* 那 8 条「XX鱼神」属于另一套玩法 GodFishV2SeasonData（`#GODFISH = 鱼神战`，
    公会 PvE、每周一次、80 个关卡），不是世界鱼

所以：
  3 条梦幻  -> kind/kinds 改成「世界鱼」，挂 worldfish 印章
  8 条鱼神  -> 摘掉 worldfish 印章（它们本来就不是世界鱼）

用法：python _fix_worldfish.py [--dry]
"""
import json, os, re, sys

BASE = os.path.dirname(os.path.abspath(__file__))
PACK = os.path.abspath(os.path.join(BASE, "..", "..", "packs", "acefishing"))
DRY = "--dry" in sys.argv
sys.stdout.reconfigure(encoding="utf-8")

WOULD_BE_WORLD = {"feb_fi_0786_01", "feb_fi_0787_01", "feb_fi_0858_01"}  # 丹迪利安/涅克韦特/比亚坦


def patch_rows(rows):
    n_world = n_god = 0
    for r in rows:
        if r.get("name") in WOULD_BE_WORLD:
            r["kind"] = "世界鱼"
            r["kinds"] = ["世界鱼" if k == "梦幻" else k for k in (r.get("kinds") or ["梦幻"])]
            r["stamp"] = "worldfish"
            n_world += 1
        elif r.get("kind") == "鱼神":
            if r.get("stamp") == "worldfish":
                r["stamp"] = ""
                n_god += 1
    return n_world, n_god


def main():
    # 1) catalog.json
    fp = os.path.join(PACK, "catalog.json")
    rows = json.load(open(fp, encoding="utf-8"))
    a, b = patch_rows(rows)
    print(f"catalog.json: 世界鱼 {a} 条，鱼神撤章 {b} 条")
    if not DRY:
        json.dump(rows, open(fp, "w", encoding="utf-8"), ensure_ascii=False, indent=None)

    # 2) 页面内嵌 rows
    pdir = os.path.join(PACK, "pages")
    RX = re.compile(r'(<script id="rows" type="application/json">)(.*?)(</script>)', re.S)
    for fn in sorted(os.listdir(pdir)):
        if not fn.endswith(".html"):
            continue
        p = os.path.join(pdir, fn)
        s = open(p, encoding="utf-8").read()
        m = RX.search(s)
        if not m:
            continue
        data = json.loads(m.group(2))
        a2, b2 = patch_rows(data)
        if not (a2 or b2):
            continue
        new = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        s = s[:m.start(2)] + new + s[m.end(2):]
        # 文案：梦幻 -> 世界鱼（只动标题/小字里的计数描述）
        s = s.replace("梦幻 3 ·", "世界鱼 3 ·").replace("梦幻 3<", "世界鱼 3<")
        s = s.replace('title="事件 地图实例 梦幻 裂缝Boss 鱼神"',
                      'title="事件 地图实例 世界鱼 裂缝Boss 鱼神"')
        if not DRY:
            open(p, "w", encoding="utf-8").write(s)
        print(f"  {fn}: 世界鱼 {a2} / 撤章 {b2}")

    # 3) 总览页的占比条
    p = os.path.join(PACK, "index.html")
    s = open(p, encoding="utf-8").read()
    if 'title="梦幻 3"' in s:
        s = s.replace('title="梦幻 3"', 'title="世界鱼 3"')
        if not DRY:
            open(p, "w", encoding="utf-8").write(s)
        print("  index.html: 图例 梦幻 3 -> 世界鱼 3")


main()
