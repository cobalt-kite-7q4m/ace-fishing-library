# Ace Fishing 鱼模型导出 —— 进展记录

## 目标

从 2014 年 Mono 版《Ace Fishing》(com2us.acefishing) 的热更资源里，导出全部鱼的
带骨骼 GLB（贴图、蒙皮、动画齐全），并做可检索的图鉴。

## 交付物

`packs/acefishing/`

| 文件 | 说明 |
|---|---|
| `index.html` | 图鉴主页面（model-viewer 预览 + 搜索 + 中文名 + 产地 + 动画切换） |
| `fish/*.glb` | 339 个模型（320 条鱼 + 19 件道具） |
| `catalog.json` | 模型清单：中文名 / 编号 / 产地 / 网格名 / 顶点数 / 骨骼数 / 动画 / 贴图 / 取景半径 |
| `鱼类清单.csv` | 同上的表格版（UTF-8 BOM，Excel 直接开） |
| `抽样12条_带贴图.png` | 软件光栅化抽样验收 |
| `浏览器实拍_4条.png` | 无头 Chromium + model-viewer 实拍 |

## 素材与工具

工作区在 `D:\GameRip\acefishing\`，结构说明见那里的 `README.md`。

- 鱼模型源：`src/patch46/patch46_fish/`（262 个 AssetBundle，433 个带骨骼网格）
- 鱼表（中文名 / 产地）：`src/decrypted/data_plain.txt`（data.txt 用 MD5 + 固定 256 字节 XOR 表 + LZF 解密得到）
- 脚本：`_game_assets/scripts/ac_*.py`

### 脚本地图

| 脚本 | 用途 |
|---|---|
| `ac_export_fish.py` | 主导出器：AssetBundle → GLB（贴图 / 蒙皮 / 动画 / 自检） |
| `ac_decrypt_data.py` | data.txt 解密 |
| `ac_tex_diag.py` | 查一个包里的网格、通道、材质槽、贴图格式 |
| `ac_tex_raster.py` | 软件光栅化渲染（看贴图对不对），可 `--flipv` / `--flat` / `--view` |
| `ac_tex_sheet.py` / `ac_sheet_all.py` | 抽样图 / 全量分页验收图 |
| `ac_uv_sheet.py` | UV 线框叠到贴图上 |
| `ac_uv_overlap.py` | 同包多条鱼抢同一块贴图的检测 |
| `ac_uv_fg.py` | UV 覆盖内容率体检 |
| `ac_tex_audit.py` | UV 面积 / 采样颜色的全量统计 |
| `ac_bake_skin.py` | 把蒙皮烘成静态网格（不依赖 GPU 验收） |
| `ac_browser_shot.py` | 无头 Chromium + model-viewer 实拍 |
| `ac_merge_catalog.py` | catalog.json 与 index.html 内联数据同步 |
| `ac_skin_diag.py` | 蒙皮数值诊断（bindpose / IBM / 骨骼世界矩阵） |

## 已修掉的问题

1. **蒙皮与坐标**（早期）
   - IBM 必须用真 `m_BindPose`（`convert * bindpose * convert`），不能反推
   - SkinnedMeshRenderer 不再额外乘自己的世界矩阵（bindpose 里已含）
   - Unity 左手系 → glTF 右手系：位置 Z 取反、矩阵 `F·M·F`、四元数 `(-x,-y,z,w)`
   - 动画按 Unity 三次 Hermite 采样，时长取关键帧真实最大时间
   - 三项数值自检（骨骼世界 / IBM / 蒙皮结果）现在全是 0

2. **glTF accessor 计数**（早期）
   - `accessor.count` 是元素个数不是 float 个数；MAT4 由 16 个 float 组成
   - 修之前浏览器完全加载不出模型，二进制自检却是"通过"

3. **UV 的 V 轴没翻转**（2026-10-26）
   - Unity 贴图原点在左下，glTF 在左上 → 每条鱼都采到同一张图集里另一条鱼的区域
   - 修法：写 accessor 前 `v' = 1 - v`

4. **贴图槽靠兜底取值**（2026-10-26）
   - UnityPy 把 `m_TexEnvs` 解析成 `[(名字, UnityTexEnv)]` 元组，属性访问永远失败
   - 全部落到"取包里第一张贴图"，出现 `Default-Particle`、`tex_fire001` 这类错图
   - 修法：优先 `_MainTex` / `_BaseMap` / `_Diffuse`，排除 `_Bump` / `_Spec` / `_Mask` / `_Ramp`
   - 一共修正 18 条

5. **重复条目 crown squirrelfish**（2026-10-26）
   - 同一 mesh 在 `tex_0365`（有松鼠鱼贴图）和 `tex_0367`（只有 amazon leaf fish）各一份
   - 删掉没有正式鱼编号的那份，保留 `feb_fi_0365_01`「皇冠松鼠鱼」

详细核对记录见 `D:\GameRip\acefishing\notes\diag\贴图核对清单.md`。

## 当前状态

- 全量导出：449 次导出 / 262 包 / 0 失败，340 个唯一 GLB
- 320 条鱼 + 19 件道具，339 个条目进图鉴（去重后）
- 340/340 都有 TEXCOORD_0 与材质
- 待办：`ac_uv_fg.py` 报出的 56 条低覆盖条目里还有 47 条没逐条放大核对

## 日志规范

- 每次全量导出重定向到 `D:\GameRip\acefishing\logs\export_v<N>.log`
- 验收图放 `D:\GameRip\acefishing\notes\diag\`（`pages/` 是全量分页图）
- 一次性试验产物放 `D:\GameRip\acefishing\scratch\`

---

# 2026-10-27 重大进展：找到官方资源映射表

## 一句话
游戏主 apk 里有**明文**鱼数据表，写明每条鱼从哪个 bundle 加载哪个 prefab。
按这张表重建后，图鉴从 319 条模型变成 **356 条游戏真鱼**。

## 权威字段（来自 `src/decrypted/data_plain.txt` 的 FishData 表）

| 字段 | 含义 | 样例 |
|---|---|---|
| `m2`  | 资源 ID | `Fi_0002_01` / `Df_0201` / `Hf_0365_01` / `Nf_0001_01` |
| `m18` | prefab 名（3D 模型真名） | `feb_Fi_0002_01` |
| `m59` | bundle 名（从哪个包加载） | `tex_0002_0004` |
| `m61` | 产地名键（**不是鱼名**） | `M_0001_01_Name` → 怀基基海滩 |

**鱼名的键 = `m2` 本身**，在 `patch_font/font5.txt`（`[{k,v}]` 结构）里查。

## 四类鱼

| 前缀 | 条数 | 含义 | 样例 |
|---|---|---|---|
| `Fi` | 256 | 常规鱼 | 蝴蝶鱼、狮子鱼 |
| `Hf` | 29  | 进阶鱼 | 桂鱼、皇冠松鼠鱼、亚马逊叶鱼 |
| `Df` | 64  | **狂暴版** | 狂暴的罗非鱼、狂暴的黑太阳鱼 |
| `Nf` | 9   | 藏品 | 藤壶"斯托林"、暴君"吉拉斯" |

`Df/Hf/Nf` 通过 `m18` 复用 `Fi` 的模型（如 `Df_0201` → `feb_Fi_0154_01`），
游戏靠换材质/改参数区分。所以 358 条鱼只需 313 个 prefab。

## 新脚本

| 脚本 | 作用 |
|---|---|
| `ac_export_v7.py` | **表驱动导出**：严格按 (m59, m18) 取，不靠遍历猜。312/313，0 失败 |
| `ac_build_catalog.py` | 按官方表重建图鉴数据（356 条） |
| `ac_phone.py` | 真机取证：adb 截图 / 拉资源 / 自动翻图鉴 |

## 状态
- 模型：312 个（`build/fish_glb_v7/`）
- 图鉴条目：356 条，中文名覆盖 352
- 分类筛选：全部 / 常规 / 进阶 / 狂暴 / 藏品，切换自动加载首条
- 浏览器实拍验证通过，无控制台错误

## 已知无法修复
- `Fi_0091_01`、`Df_0313`：官方声明用 `feb_fi_0091_01`，但该 prefab 在
  `tex_0091_0092` 里不存在（包里只有 `feb_fi_0351_01`），属官方表历史遗留
- `tex_0254_0256` 的 RedTigerOscar / SpannerBarb 共用图集且 UV 重叠（IoU 0.615）

---

# 2026-10-27（二）：确认后期地图的鱼全部缺失，根因是 patch46 太老

## 结论
我们的资源来自「2014 年装机 + 打到第 46 代补丁」的旧快照，
而当前 apk 是 v10.3.1。游戏 asset 100% 运行时下载，没有新补丁就补不上。

版本号证据：
```
src/patch46/patch46/*__patch46__ver.txt      = v0538
src/patch46/patch46/*__patch_data__ver.txt   = d0009_chating_05
src/patch46/patch46/*__patch_font__ver.txt   = f0280
配套 application.apk                          = 2014 原始包
```

## 当前版本（v10.3.1）鱼编号分段 vs 本地覆盖

| 前缀 | 当前条数 | 编号范围 | 本地有编号 | 覆盖率 |
|---|---|---|---|---|
| Fi | 546 | 2–260, 267–350, 447–488, 509–550, 570–611, 634–675, 703–744 | 138 | 25% |
| Hf | 90  | 398–684 | 33 | 37% |
| Df | 96  | 601–716 | 10 | 10% |
| Wf | 6   | 1–6（全新前缀） | 2 | 33% |
| **合计** | **738** | | **183** | **25%** |

patch46 实际只覆盖鱼编号 **2–265** 和 **352–413**。

## 后期地图确实存在（font5.txt 里有名字，但我们一条鱼都没有）
```
M_0007_01  加勒比海前海
M_0008_01  暴风雨海
M_0001_04  瓦伊阿莱海滩公园
M_0002_04  水晶湾
M_0003_04  塞班岛
M_0004_04  玛瑙斯
M_0005_04  直布罗陀海峡
```

## 补丁直链拿不到
dex / Assembly-CSharp.dll / resources.arsc 全扫过，没有 patch URL。
dll 里只有 `m_strModelPatch`、`IsPatchFishExists`、`LoadDataFromPatch`、`PatchInfo`，
URL 由 `hub.com2us.com` / `api.com2us.com` 网关运行时下发。

## 唯一路径：真机 dump
新脚本 `ac_phone_dump.py`：
- `probe` 探测设备 + 包名 + 数据目录可达性（先跑这个）
- `data`  只拉 patch_data/patch_font（几十 KB，先验证通路）
- `dump`  全量拉 patchNN/ 下所有 unity3d
- `backup` Android 11+ 读不到时的 adb backup 兜底

**关键**：`aquaFishTextData.txt`（主包自带明文）只有 m1~m30，
没有 `m59`(bundle) 和 `m61`(产地)，光靠它建不了图鉴。
必须拿到手机上的 `patch_data/data.txt`。

## 待办
1. 等真机接入 → `ac_phone_dump.py probe` → `dump`
2. 用新 data.txt 重跑 `ac_export_v7.py`，导出 738 条（而非现在的 312）
3. 重建图鉴，补上 M_0007 / M_0008 等后期地图

---

# 最新状态（2026-10-27）

上面那份待办已经全部完成。当前交付：**816 个模型 / 16 个分册 / 1578 条分册条目**。

## 补上最后一条真鱼：feb_fi_0091_01（大西洋旗鱼）

前一轮统计 825 个模型只导出 815 个，差的 10 个里 9 个是场景物件（海星、海胆、蛤蜊、瓶子、钥匙），
本就不该进图鉴；剩下 1 个是 `feb_fi_0091_01`，原因是 `patch46_fish/` 里没有这个包——
老补丁把它的 prefab 放在了别处，只有真机 v10.3.10 的 `patch_asset_2021357_1` 才有完整包。

处置：

- 从 `src/phone/files_all/files/patch_asset_2021357_1/feb_fi_0091_01.unity3d` 单独导出
  （667 顶点 / 962 三角 / 9 骨骼 / 4 个动画，三项自检全 0）
- 网格 `SailFish` 与 `feb_fi_0193_01`（旗鱼）、`feb_fi_0562_01`（黄金旗鱼）完全同源，只换贴图
- `catalog.json` 里 `bundle/src` 用勘误表修正为 `tex_0091_0092` / `feb_fi_0091_01.unity3d`
  （真机数据这两格填的是 `tex_0019_0074`，错的；老 patch46 数据填对了）

## 图鉴加了四件事

**1. 星级（FishData.m8）**
每条鱼标注 1~5 星，列表与详情都显示。判断依据是官方 Wiki 逐条核对：
太平洋钓点 14 条全对，42 个钓点 Boss 全部 5★（Wiki 明说「Boss 恒 5 星」）。

**2. 「活动海域」改名「困难模式」**
原来 210 条被标成"活动海域"，实际是 `M_1001~M_1005`——前五章的重编高难版，每图 42 条。
现在单独一页 `pages/hard.html`，与常规 14 章并列。

**3. 星级筛选**
筛选栏右半边加了 ★ ×1~5 五个按钮，和玩法筛选互斥。点 5★ 只剩 Boss 和稀有大鱼
（马里亚纳海域 92 条里 48 条是 5★）。

**4. 同型追溯**
816 个模型里有 234 个和别的鱼共用网格，分成 82 组，一组通常就是一个科（鲭科 7 条、
鲽科 7 条、太阳鱼科 4 条）。详情栏多一格「同型」，点开能看到这一整组，
可以直接切过去；不在本分册的会跳到对应页并自动选中。

## 数据字段语义（已验证）

| 字段 | 含义 | 验证方式 |
|---|---|---|
| `m8` | 星级 1~5 | Wiki 钓点页逐条对照 |
| `m9` | 钓点解锁等级 | Wiki Locations 页 42 点全对 |
| `m16` | 钓点 Boss 鱼 | Wiki Boss Fish 页逐条对照 |
| `m61` | 归属钓点 | 与 MapData 节点对齐 |

详细拆解见 `docs/acefishing_设计拆解.md`。

## 脚本

| 脚本 | 变更 |
|---|---|
| `ac_build_catalog2.py` | 加 `M59_FIX` 勘误表、`star` 字段 |
| `ac_split_pages.py` | 加星级显示、困难模式独立页 |
| `logs/_gen_csv.py` | 新增，从 catalog 重生成 `鱼类清单.csv`（816 条） |
| `logs/_sweep.py` | 新增，16 页全站巡检（列表 / 3D 加载 / 星级 / JS 报错） |


## 渔场与 Boss 精读（2026-10-27 第三轮）

本轮把渔场结构和 Boss 机制彻底拆完，**推翻了上一轮的一个结论**。

### 推翻：「每章鱼种数 42 → 63 → 21 的规模转向」

之前量的其实是登记行数。按 `m60` 去重后：

- 每个常规钓点恒 **14 种鱼**，星级配给恒 **1★3/2★3/3★3/4★3/5★2**，14 章无一例外；
- 章内三个钓点鱼池**互不重叠**，所以每章图鉴恒 42 种（第 3 章 46 是唯一例外）。

真正变的是「每种鱼登记几遍」：28 → 42 → 14 行/点（= 2/3/1 条记录/种），
差异集中在 `m6`（出率）与 `m38`，语义未定。

### 核实：秘密钓点是零新美术的数值重排

256 条狂暴鱼逐条对比：模型（m18）与贴图（m59）和对应常规鱼 **100% 相同，零例外**。
机制 = 14 种鱼按原星级降序装进 4/4/3/3 四个桶（整体降一档、下限 1★）
+ 每点 2 条专属 5★（共 24 种，常规池没有，只有「狂暴的」形态）。

### 核实：Boss 在 MapData.m16，不在 FishData.m16

FishData.m16 多数取值 100（概率类）。MapData 恰好 42 行 m16 指向 `Fi_*`：
14 章 × 3、全 5★、全部同时是本点常规池的一条。Boss 模型 ID 间距正好 14
（0522/0536/0550…），是按位置取的不是按鱼挑的。

### 异常三处

1. M_0010_05 有 18 条（两条专属各登记两遍），M_0010_06 只有 14 条且无 5★；
2. 第 10 章起 `_05/_06` 同名，`_06` 的前置解锁指向 `_05`，是串行；
3. 凯美提亚地图上有 `_05/_06` 两个秘密点（m9=16），但一条鱼都没配。

### 文档

- `docs/acefishing_设计拆解.md` 新增「七、渔场与 Boss 精读」，原「还没搞清楚的部分」顺延为八；
  字段表修正 m16 条目；Df 段落改为已核实结论。
- 本轮分析脚本：`logs/_df_check*.py`、`_spot_*.py`、`_dup_*.py`、`_chapter_species.py`、
  `_find_boss.py`、`_mapdata*.py`、`_boss.py`。

## 非常规鱼种全解（2026-10-27 第四轮）

### 鱼神 = 公会 World Boss（已核实）

- 第 4~11 章各一条鱼神（亚马逊河→地中海→长江→澳洲→尼罗河→冰岛→百慕大→亚特兰蒂斯），8 个赛季；
- 80 条 = 8 × 10，每鱼的 10 行数据一字不差（关卡分层在客户端）；
- 8 个独占模型，顶点 1418~2332、最高 24 骨骼，全游戏最贵单体资产；
- 前 5 个鱼神的 m60 全指向占位鱼种 Fi_0444_01（无 Fi 行），后 3 个才有自己的 ID——数据偷懒痕迹；
- 配套：鱼神鱼饵 ×8、鱼神汽水、6星重置券、制作装备「神秘伤害」。

### 月长石世界 = Mf 困难模式的官方中文名（已核实）

- 世界地图第二页签，只做前 5 章，210 条 = 5×3×14；
- m60/m59/m8 与常规池 **100% 相同**（连星级都没改），复用率高于狂暴鱼；
- 差异全在玩法：抛竿耗金币、禁制作装备、禁汽水、适应度系统（仅月长石内有效）、
  珍珠经验正常但金币/道具掉落加成不适用、黄金鱼饵。

### 16 池分账（A 类零新美术 vs B 类真新美术）

- A 类 1276 条零新美术：Cn 裂缝 494（m61 直接指 Fi 行）、Df 256、Mf 210、Cf 180、
  MS 100（模型贴图同 Fi 但 78 个鱼种身份自造）、Gf/Gb 36（同鱼种同星级）；
- B 类约 240 个独占模型：Hf 108（36 点 × 3 全 5★，唯一铺满全图的独占池）、
  Gh 36、Nf 36、Cb 20/36、Wf 8、Of 14/43、Gn 12（与 Nf 共享鱼种）、Wb/We 3、EF 1（黄金鲸鱼 ×14 章）；
- Gn 是藏品 Nf 的大奖镜像；EF 十四章共用一个黄金鲸鱼模型。

### 文档

- 设计拆解新增「八、非常规鱼种全解」，原「还没搞清楚的部分」顺延为九并更新 4 条；
- 前缀表全面改写（补独占模型数、归属结构）；
- 分析脚本：logs/_wf*.py、_mf.py、_rest*.py、_weird1.py。

## 命名纠正与韩文原名（2026-10-27 第五轮）

### 纠正：Hf 不是「进阶」，是「隐藏鱼」

**证据链**：
- 字表 `#Fishbook_HiddenDesc`：「什么是隐藏鱼类？是深藏在马里亚纳海域的特别且稀有的秘密鱼类…」
- `Hf` 被 **MapFishData**（常规钓点刷鱼表）引用 → 和 Fi 一样按钓点刷，属常规地图；
- `ItemBaitData` 有 12 支专属鱼饵 `Ba_3001~Ba_3012`，对应第 3~12 章；
- 分布：第 1、2 章 0 条，第 3 章（马里亚纳海域，即太平洋一带）起每点恰好 3 条，36 点 × 3 = 108 条；
- 字表 `#WEEKLY_MISSION_TOOL_TIP_22`：「从马里亚纳海域以上地区开始出没」；
- 图鉴豁免：`#MapOpenConditionDesc3`「隐藏鱼种图鉴可以不用完成」。

### 其余池的官方叫法（依据＝引用表 + 字表）

| 前缀 | 官方叫法 | 依据 |
|---|---|---|
| Cn | 深海裂缝 | DeepSeaFishInfoData / `#DeepSeaCrack_*` |
| Cb | 深海裂缝 Boss | DeepSeaBossFishInfoData |
| Df | 狂暴鱼（秘密钓场） | DungeonFishData / `#DungeonLocation` |
| Cf | 对决（1 对 1） | DuelFishingFishData / `#PvpRenewal_Tutorial_Desc03` |
| MS | 蜃景（蜃景海峡） | MirageStraitStageData / `#Mirage_Title` |
| Mf | 月长石世界 | HardModeFishData / `#HM_WORLD_NAME`、`#WORLD_MAP_TAB_2` |
| Wf | 鱼神（鱼神之战） | GodFishV2SeasonData / `#WORLDBOSS` |
| Nf | 野生鱼 | FishBookData / `Ba_5001~5012` 野生鱼饵 |
| Wb/We | 世界鱼（梦幻，全库仅 3 条） | FantasyFishBaseData |
| Gf/Gb/Gh/Gn | 黄金鱼（四档） | 构成推断：f=常规种、b=Boss 种、h=隐藏鱼模型、n=野生鱼模型 |
| Of | 漂流（旧版，无表引用） | 仅 FishData 有记录 |
| EF | 黄金鲸鱼事件（旧版） | 仅 FishData 有记录 |

Gf/Gb/Gh/Gn、Of、EF 在 data1/2/3 的 293 张表里**查不到任何引用**，属于旧版活动残留。

### 韩文原名：从 FishCardData 卡片表里挖出来

- 这个包只带简中（font5.txt）和一份无文本的 ResLang_InGame；2014 原版 APK 也不带字表。
- 但 `data3_plain.txt` 的 **FishCardData** 里，卡片名是未本地化的韩文：`"가숭어 A 카드"`，m5 指向鱼 ID。
- 抽出 **705** 个韩文名；图鉴 588（674 种里）、隐藏鱼 105/108，其余池 0。
- 卡片 7 档：A/S/SS/SSS/R/SR/SSR，ID 前缀 `C01~C07`。

### 图鉴与脚本改动

- `ac_build_catalog2.py`：KIND_CN 全面改为官方叫法；新增 `load_ko_names()`，catalog 每条加 `ko` 字段（693/816）。
- `ac_split_pages.py`：KRANK / tag 配色 / 分册名同步；困难页改名「月长石世界」；HUD 增加韩文名一行。
- 重建：catalog 816 条，16 个分册页 + 总览页；`鱼类清单.csv` 重生成（加「韩文名」列）。
- 浏览器验证：m0009 点「隐藏鱼」筛选 → 9 条，选中黑带鱼显示「검은갈치」，无 JS 报错（file:// 下 model-viewer 的 CORS 提示是协议限制，起 http 服务即正常）。

---

## 第六轮（2026-10-27）：四个 bug 修复 + 印章

### 1. 地图归属错乱（「这几个不是百慕大的吧」）

用户看百慕大页，顶上六条是大型鼠鱼（澳洲）、青鲸鹦嘴鱼（澳洲）、松球鱼（澳洲）、短角床杜父鱼（冰岛）、灯笼鱼（冰岛）、鮟鱇鱼（冰岛）。

根因：catalog 的 `maps` 汇总了 `FishData` 全部 4000+ 行的 `m61`，但 `m61` 的语义随池子不同 —— `MS`（蜃景）的 `m61` 抄的是它模仿的那张图的产地（`MS_0027_01` 大型鼠鱼的蜃景 → `M_0010_01` 波多黎各岛），`Cf` 借钓点当擂台，`ie`/`EF` 的 `m61` 是「刷在哪」不是「属于哪」。

修法：新增 `MAP_KINDS = {常规, 隐藏鱼, 狂暴, 野生鱼, 月长石}`，只有这五个池子贡献地图归属；`ac_build_catalog2.py` 的 `map` 字段与 `ac_split_pages.py` 的 `area2map` 兜底同步加过滤。

结果：百慕大 102 → 56，夏威夷 → 42，马里亚纳 → 59；用 MapFishData / DungeonFishData / FishBookData 三表交叉验证，差额全部对上（装饰鱼 38 + 事件 1 + 箱子 1）。

### 2. 黑身唇齿鲿模型是碎飘带

`feb_fi_0791_01` 导出的网格是 `Ribbon`（693 顶点），渲染出来只有几片红色飘带。

根因：`tex_0791_0792` 包里 0791 与 0792 两个 prefab 各有**两个**带材质的 SMR —— 鱼身（`BF_BlackLancerCatfish` / `BF_DarkAlligatorgar`）+ 附件 `Ribbon`。导出器 `score = (-材质数, 残差)`，0792 的鱼身残差更小侥幸选中，0791 的 Ribbon 残差 0.160 < 鱼身 0.180 就赢了。

修法：`ac_export_v8.py` 的 score 加三角面数次级键 `(-材质数, -三角数, 残差)`。全库只有这 2 条鱼有多个带材质 SMR，重导后 0791 = `BF_BlackLancerCatfish` 902 顶点 / 1398 面 / `Tex_0791_0792`，渲染正常。

### 3. 活动鱼归拢

黄金鲸鱼（`EF_0001_01~14`，14 章共用 1 个模型）+ 38 条地图装饰鱼（樱花鱼、南瓜幽灵、圣诞老人鱼、罐头 / 洋酒瓶 / 玩具熊 / 旅行箱、珍珠贝壳…）原本每张章节页都刷一遍。修 1 之后自动落到「活动与特殊」页，该页现有 60 条：鱼神 8 / 裂缝Boss 10 / 世界鱼 3 / 事件 1 / 地图装饰 38。

### 4. 印章图片

游戏里钓到鱼盖的章在 `Assets/Sprite Atlases/InGameLang01Material.png`（1024²），位置由 `AtlasDataStorage.json`（4.7 MB，129 张图集 / 3557 个精灵）的 `m_uv` 记录，左下原点、需翻 y。

- 新增 `ac_stamps.py`：按 UV 从 APK 提取的图集裁 12 张 → `_game_assets/stamps/`（含联系表 `_sheet.png`）。
- 挑了 6 张接入图鉴：`_lib/stamp/{boss,hidden,wild,worldfish,secret,special}.png`。
- 挂章按**代表分类**而不是「包含哪些玩法」：短角床杜父鱼同时是常规+狂暴+深海裂缝+对决+蜃景，按成员盖会把 305 条普通鱼盖成 SPECIAL FISH；按代表分类只有 10 条。分布：boss 42 / hidden 108 / wild 36 / worldfish 8 / secret 24 / special 10。
- 顺带拿到 Boss 判定：`MapData.m16` 每钓点一个鱼 ID，正好 42 条，全 5★，与 Wiki 一致。
- UI：列表条目左侧 31px 小章、HUD 左上 76px 大章（`.hud .top` 改成 flex），总览页加「游戏内的印章」说明条（六枚章 + 来源说明）。

### 产物

- catalog 816 条（新增 `boss` / `stamp` 字段），16 页 + 总览页重建，`鱼类清单.csv` 加「印章 / 钓点Boss」列。
- 巡检：16 页无 JS 报错、无坏图，每页印章正常加载。
- 脚本：`ac_stamps.py`、`_smr_audit.py`、`_reexport_0791.py`、`_shot.py`、`_view.html`、`_verify_ui.py`、`_sweep3.py`。

---

## 第七轮（2026-10-27）：主渔场字段 + 浏览器缓存问题

### 「这些也不是利莫里亚的」

用户截图里利莫里亚页顶上还是初始全颌鱼、沟鳞鱼、奇梦鱼、混鱼龙、真掌鳍鱼、矛齿鱼、莎卡班坝鱼、异刺鲨、黔鱼龙（全是百慕大的史前鱼）。

查过：**新页面里已经没有了**（`grep -c feb_fi_0512_01 pages/m0012.html` = 0；新首屏是阿玛达、苏鲁纳、飞行荷兰、阿格尼…）。原因是这些鱼带着 `MS_0040_01 初始全颌鱼的蜃景 → 玛雅森林(M_0012)`，上一轮修的就是这个，只是用户的浏览器还在用旧缓存。

修法两层：
1. 页面 `<head>` 加 `Cache-Control: no-store` / `Pragma` / `Expires` meta；
2. 新增 `serve.py` 替代 `python -m http.server` —— 后者不发任何 Cache-Control，Chrome 会按启发式缓存，重建后的页面可能继续显示旧内容。`serve.py` 每个响应都带 `no-store`，只监听 127.0.0.1。`启动图鉴.bat` 改成优先跑 `serve.py`，`-m http.server` 只作兜底。

### 主渔场（`home`）

用户建议「有明确渔场的鱼种写一个渔场」。catalog 新增两个字段：
- `home`：主渔场，具体到钓点级（波多黎各岛 / 玛雅森林 / 黄金海岸）
- `homeMap`：对应的地图组

取法按 **常规 → 隐藏鱼 → 野生鱼 → 狂暴 → 月长石** 优先级，取第一条有产地的 `m61`。月长石垫底是因为它是同图复刻，不该算第二个渔场。活动期满图刷的（事件 / 地图装饰 / 漂流 / 黄金鱼）不给主渔场。

分布：546 条 1 个地图、207 条 2 个（全是「常规章 + 月长石章」）、3 条 3 个、60 条 0 个。

UI：列表第二行从「编号 · 模型名」改成「渔场 · 编号」；HUD 增加一行 `渔场 · xxx`（无渔场时整行隐藏）；底部参数栏本来就有「产地」。

### 逐图交叉验证

新增 `_map_crosscheck.py`：拿 `MapFishData` + `DungeonFishData`(Df) + `FishBookData`(Nf) 反查每章该有哪些鱼，与图鉴页逐条比对。

结果：14 章**零多出**。唯一「表里没有」的 3 条都在马里亚纳（华丽蝴蝶鱼 `Fi_9002_01`、中国岩鱼 `Fi_9004_01`、安迪），它们产地写着「菲律宾海」（马里亚纳的子渔场）却不在刷鱼表里 —— 属于原始数据没接上，不是归属算错。反方向每章固定缺 46 条 = 1 个箱子 + 45 条活动装饰鱼，正是刻意移出的那批。

---

## 第八轮（2026-10-27）：剧情梳理

用户：「仔细研究游戏的剧情，梳理清楚发生了什么，npc啊鱼啊之间的故事」

### 先解决「剧情到底存在哪」

把 4 个数据包（data1~data4，data3 有 286 张表）全扫一遍，按「表里有没有字体键」筛出候选，再逐个抽查前缀内容。结论：

| 前缀 / 表 | 条数 | 实际是什么 |
|---|---|---|
| `QuestData`（data1） | 1395 | **唯一带完整对白的任务表** |
| `NPC_InfoData`（data3） | 30 | **唯一带人物小传的表** |
| `#DQ` | 972 | 日常任务（「使用拽钓」「积攒金币」），纯玩法动词 |
| `#GODFISH` / `#Mirage` / `#secretfishingspot` / `#DeepSeaCrack` | 142 / 96 / 116 / 311 | 全是玩法规则 UI，零叙事 |
| `#CollectionName` | 369 | 成就/勋章名 |
| `#MAIL` / `#S` / `#DT` / `#EB` | 343 / 529 / 166 / 108 | 礼包、商店、时间单位、精髓系统 |
| `#bubble` | 76 | 水滴活动（合成小游戏）教程 |
| `LeagueData` | 10 | 青铜/白银/黄金/铂金联赛分级 |
| `SeasonBookIndexData` | 24 | 赛季手册分卷 = 6 个 NPC 的「图鉴」轮流 |

**没有 cutscene / dialogue / story 表。** 这个游戏的剧情全部由「任务描述 + 完成语 + NPC 小传」三件东西撑起来，没有过场对白。这是后面写文档时必须先讲清楚的前提。

### 主线定位

`QuestData` 只有 4 个组：`m2=1`（425 条，`Q01001..Q01420`，主线）、`m2=11/12/13`（各 322~324 条，`DQ` 日常，`m24/m25` 全空）。

主线 425 条按 `m18` 落到 14 张图，除夏威夷 35 条（含新手引导支线）外每图正好 30 条。

**排序踩的坑**：直接按 `m5` 全局排会跨图交错（每图的 30 个 m5 区间互相重叠），必须按 `(地图 ID, m5)` 二维排。即便如此章内仍有少量跳跃（例：Q01011「恐龙湾」的 m5 在 Q01010 之前，但它的完成语说「跟夏威夷比起来有点不一样」，明显更晚）。**章内精确顺序无法 100% 复原**，文档里已标注。

### 产出

- `research/story_main.md`（185 KB，425 条主线逐条全文，按章节分段）
- `research/npc_info.md`（30 个小传）
- `research/quests.md` / `quests_narrative.md`（上一轮的全量/叙事型）
- **`docs/acefishing_剧情梳理.md`**（本轮主交付）

### 剧情骨架（写下来备查）

**核心不是组织战争，是戴维的死。** 三个人恨错了对象：

- 卡梅拉（遗孀）以为维特（小叔子）害死丈夫 → 恨他七年
- 维特以为斯蒂芬（老师）害死哥哥 → 恨老师七年
- 斯蒂芬早知道真相（孙小龙干的），怕两人去复仇送死，一直不说 → 「所有的错都是因我而起」

真凶孙小龙在澳洲自曝：「特别是那个戴维，总是输给我还那么执着…干掉他其实还费了些功夫。」（Q01200）

**两个组织**：七大海洋（孙小龙/阿巴赫/夏隆/罗兰/约翰/艾利亚斯/伊桑）vs 七大海豹（蕾切尔/伊桑/艾玛/诺玛/姜敏植/亚莉克莎/创立者迈克）。争夺物是**阿卡西记录**（宇宙与人类全部记录的超次元集合体），在冰岛碎成两半。

**四座失落大陆**：亚特兰蒂斯（神的金属奥利哈康）、利莫里亚（女巫西尔维娅预知流星毁灭、自我封印）、缪大陆（大满贯庆典）、凯美提亚（平行线埃及，神罚毁灭）。

**主题落点**：第 14 章把玩法写成了教义——「钓鱼是神圣的行为，只有被神选中的人才能钓鱼」「人类常会陷入错觉，以为是靠自己的能力钓上鱼的。他们想象不到鱼会去选择！」（Q01399）「神不会阻止杀生，只是希望人类做到'感应'」（Q01403）。

### 鱼的拟人化：野生鱼 36 条是「有名有姓的个体」

命名格式是**绰号 + 本名**，每图 2~3 条：

```
马里亚纳  白色光芒「怀特」／藤壶「斯托林」／大十字「迪普」
长江      河怪「格雷得」／藤曼「罗曼」／杀人者「润德」
尼罗河    湖中怪鱼「格利希斯」／死亡之沙「哥德尔」／七色彩虹「涅芙缇丝」
```

三组是成套的：
- **亚特兰蒂斯**：清澈之水「忒堤斯」／被遗忘的名字「福耳库斯」／原始力量「蓬托斯」= 希腊原始海神三代（Pontus → Phorcys → Tethys）
- **利莫里亚**：灿烂的荣耀「星尘仙女」→ 监视者「最终试验」→ 大海的堕落天使「黑暗天使」，与剧情「被流星毁灭」+ 离开时钓的守门鱼「堕落天使」同名
- **凯美提亚**：神的眼泪／尼罗河守护者／被遗忘的国王 = 安塔尔的三个切面（尼罗河水滴诞生、职责、被背叛夺去一切）

其余体系：鱼神 8（8 个渔场各一条，冰岛例外叫「北方塞鲸」）、狂暴 24（每图 2 条）、深渊裂缝 Boss 10（无地名，独立玩法）、世界鱼 3（丹迪利安/涅克韦特鱼/不朽的水龙比亚坦，`FantasyFishBaseData` 全库仅此 3 条，字表 `#WorldBossFish` 即世界鱼）、隐藏鱼 108（奥利哈康子区集中了斯库拉/美杜莎/拉弥亚/波塞冬——希腊神话怪物三姐妹 + 海神本人）。


---

## 尾焰/鱼身特效：改成「照游戏粒子还原」（2026-10-27）

之前用程序化火焰贴图 + 两片十字面片塞进 GLB，观感不对。现在直接读游戏资源：

**扒数据**（`scripts/_export_fx.py`）
- 扫全库 `tex_*/Fi_*` 包，含 `ParticleSystem` 的鱼只有 **10 条**：
  `0660 / 0661 / 0689`（4 个 PS，材质 `Booster_01`+`Booster_02`）、
  `0757`(8) / `0778`(17) / `0786`(31) / `0787`(6) / `0858`(8)、`0261`(1) / `0360`(1)。
- 德斯特罗（`Fi_0661`）真实结构：`Dummy root → Dummy effect → FishBooster_01 → 01 / 01 (1) / 02 / 03`，
  4 个 `ParticleSystem`，材质 `Booster_01`（`Flash_01` 水滴形贴图）/ `Booster_02`（`Default-Particle`），
  混合 `_SrcBlend=5 + _DstBlend=1`（SrcAlpha/One 加色）、`_ZWrite=0`。
- 参数原样搬进 `packs/acefishing/fx.json`：speed 5.0、life 0.6~0.8、size 0.3~0.7、sizeY 1.0~2.0、
  rate 10~20、startColor `(0.08, 0.54, 1.0) α0.5`（**是蓝色等离子焰**，不是橙色）、size-over-life 1→0。
- 贴图导到 `packs/acefishing/_lib/fx/*.png`（Flash_01 / Default-Particle / Fire / Dust_01 / Glow_3 …

**渲染**（`packs/acefishing/_lib/fx/booster.js`，16 个图鉴页已自动挂载）
- model-viewer 4.x 的 `mv.model` 只是材质 API，拿不到 Object3D；真正的 `THREE.Scene` 挂在
  元素的 `Symbol(scene)` 上，`.model` 是模型 Group、`.camera` 是透视相机 —— 直接用它的
  `projectionMatrix × matrixWorldInverse` 做投影，逐粒子画到一层 `mix-blend-mode: plus-lighter` 的 canvas 上。
- 锚点：把 Unity 的节点链（含被导出器剪掉的 `Dummy effect` 等空节点）矩阵连乘出来，
  逐帧跟随 `Dummy root` 的动画，所以游动/跳跃时尾焰不会脱体。
- 朝向：这套导出把骨骼重标定过（`Bone_mouth` 的四元数和 Unity 对不上），纯轴变换推不准，
  改成几何判定「身体包围盒中心 → 锚点」＝向后，实测四视图都对齐喷口。
- 两个为静止视角补的系数：`SPEED_K=0.55`（游戏里鱼在游，尾焰被压短；静止播会拖 3 个体长）、
  `MAX_LIFE=1.8s` / 行程封顶 `0.85×体对角`（幽灵鮟鱇那类 life=5s 的飞行拖尾，静止播会飞出画面）。
- 顺带修掉的坑：Unity 粒子贴图多是「白团 + 不透明黑底」，直接画会在 canvas 上留 alpha=1 的黑方块，
  叠到页面上是一片黑影 —— 染色时按 `a' = min(a, max(r,g,b))` 重压 alpha。
- 校验记录见 `glb_verify/`（多角度、带动作、动图 `尾焰_德斯特罗.gif`）。

### 常驻柔光的封顶（同日追加）

`尾焰总览.png` 一出来就暴露两个反例：**0778 九尾鱼**、**0757 亡灵万圣节鮟鱇** 的模型被一大团柔光糊住，
而 0661 德斯特罗的蓝尾焰是正常的。原因是数据层两件事叠加：

- 0778 的 `glow` 节点**累计缩放 6.883**，`startSize=1.0` 的粒子实际铺 6.9 个世界单位（整条鱼约 2.5）；
  且同一套特效预置体在 `bead_01/02/03` 三个身体部件上各挂一份（`glow` / `circle 1` / `back ground` 各 ×3）。
  加色混合叠几十片 → 死白。
- Unity 里这些常驻柔光靠**深度排序**压在鱼身后面；2D canvas 叠加层没有深度，只能盖在模型上。

修法在 `booster.js`，用「寿命 + 尺寸」双条件分类：

| 分类 | 判据 | 处理 |
|---|---|---|
| `aura`（常驻柔光） | `life ≥ 2.5s` **且** `startSize ≥ 0.45` | 单边封顶 `0.30 × 模型投影对角线`，不透明度 ×0.30 |
| 尾焰 / 小火星 | 其余 | 只做 `0.60 × 对角线` 安全上限，参数原样 |

只按寿命判会误伤：0778 那套里 `center fire`(0.03~0.05)、`Particle`(0.01~0.03)、`Particle_Trail`
寿命同样是 5s，但它们是要闪的小火星，一起压暗就没了光点。加上尺寸条件后：
0778 → aura 8 个（`glow`×3 / `circle 1`×3 / `feb_fox_glow`×2）、0757 → aura 1 个（`Glow`）、0661 → 0 个。

尺寸当判据也不能单独用：火焰的 `sizeY` 常被拉到 1.5~2.0 做火舌，尺寸天然偏大，
第一版按「相对尺寸」判 aura 时把 0661 的 `03` 号一起压了，像素量从 36 万掉到 24 万、尾焰明显变淡。
`?fxraw=1` 可关闭全部封顶，回到完全照搬参数做对比。

一条命令出总览图：`scripts/_fxshet.py` —— 10 条有粒子的鱼各拍 3 个角度，
按「特效 canvas 上 alpha>8 的像素数」自动挑最清楚的一张，拼成 `glb_verify/尾焰总览.png`。
（`_fxtest.html` 的 `#stage` 写死 900×700，playwright 视口必须同尺寸，否则画面被裁。）

---

## 2026-10-28：德斯特罗遗留问题实证修复（覆盖上文旧特效结论）

用户再次要求：必须符合游戏本身代码，不得把未核实内容编造成事实；进展同时写入日志与 memory。

本轮从 `tex_0660_0661.unity3d` 重新读取 typetree、shader 解析表，并检查浏览器实际模型树，修复了：

- **V 翻转实际未生效**：负 drawImage 高度不翻像素，改为显式反转变换的 Y 基向量。旧日志“用负高度已修好”是错误结论。
- **挂点漏过 Scene 包装层**：此前 0/6 节点匹配，整条链始终退回静态原始 TRS；现能接上动画 `Dummy_root`（3/6），仅对缺失的后续节点补原 TRS。
- **模拟空间/缩放遗漏**：导出 `simSpace`、`scalingMode`；0661 四发射器均为 Local(0)、Hierarchy(0)，零速粒子逐帧跟随喷口并保留约 0.9 的层级缩放。
- **尺寸语义错误**：01/01 (1) 实际 size3D=true，startSizeY=1.0–1.2 是独立尺寸，不是 X 的倍率；03/02 为 false，忽略其残留 sizeY。
- **尺寸曲线被改成线性**：保留原始 inSlope/outSlope（0661 为零切线），按 Hermite 采样；t=.25 为 .84375。
- **加色贴图重复乘暗**：黑底转透明时保持预乘加色贡献；灰度 128 测试实际输出 128。
- **取消默认的无依据模糊**：历史两档 blur 未追到本线游戏代码，默认关闭，仅 `?fxbloom=1` 作显式预览近似。这不证明游戏没有 Bloom。

原包 shader 为 `Mobile/Particles/Additive`，pass 混合 5/1、ZWrite Off、Cull Off 已核实。UnityPy 导出未包含完整 GPU 程序，不据此宣称全局渲染链已还原。

验证：三角度实拍、跳跃四相位、实际渲染器纹理方向、加色能量与曲线采样测试通过；零速火苗到当前锚点距离为 0，浏览器脚本错误为 0。0660 Pro 仍无发射器，9 条特效鱼均能加载并产生粒子（此为运行回归，不是逐条实机视觉验收）。16 页版本统一 `20261028a`；816 模型、816 清单、9 鱼/80 发射器保持可用。

完整日志和证据：`D:/GameRip/acefishing/logs/destro_20261028/修复记录.md`、`particle_raw.txt`、`material_raw.json`、`verify_{before,after}.json/.log`；回归脚本 `scripts/_ac_destro_verify.py`；验收图 `glb_verify/destro_20261028/`。

**待核实**：该真机版本展示场景的相机/后处理/色彩管理调用链，以及共享网格深度缓冲的准确遮挡。当前 Canvas 下叠层仍属网页近似；完整实机动态观感尚未验收，不允许为了凑截图自行乘长度/亮度系数。

### 页面生成器防回退

`ac_split_pages.py` 原模板没有 booster.js，重建会丢失特效。已补入 FXVER=20261028a 和挂载标签；在内存生成 16 个分册页面字符串验证引用均存在，没有执行整站重建。对应日志 `generator_verify.log`。新增本项目日记 `04_钓鱼发烧友/memory/2026-10-28.md`，同时追加原工作区当日日志。


## 2026-10-28 后续：共享深度、原生跳跃与新增勘误（覆盖前文旧状态）

- 用户已明确验收“德斯特罗修好了”。按钮曾被模型z-index盖住，已修；全部九条特效鱼已接入同场景WebGL深度，原80发射器首材质75加色/5透明混合，各自保留源pass。16页及生成器统一20261028f。
- 涅克韦特鱼0787的black原为透明混合，颜色白→橙→黑且保留alpha；现能显示黑颗粒。补齐TwoCurves、原生重力乘积、颜色/旋转/速度生命期、Stretch；水龙0858的3组定时爆发、九尾鱼0778的距离发射也已补回。九鱼实际出粒子回归通过，但Noise(0757一组/0787两组)、0778 Trail及Gamma/后处理仍未完整还原，不得称逐条实机视觉一致。
- 旧预览误删X/Z并压低Y：已对801模型1077轨道恢复原XYZ，先备份再写再逐位回读；新审计2212位移轨道有备份者差异0，22条无备份未凭空重建。815模型1092跳跃/splash已按蒙皮几何测量整段范围；相机目标固定于整段而非逐帧追鱼，单次预览可重播，切回游动恢复近景。普通鱼/德斯特罗/冰岛鱼神起止取景目标相同，均播到finished。这是预览策略，不是声称游戏相机数值。
- 用户授权：10条裂缝Boss用Boss章；0505及10条鱼神明细显示“冰岛鱼神”，不改0498狂暴北方塞鲸，不改原始字表。catalog/分册内嵌/17列CSV/生成器均同步。
- 黑色蝾螈0428仍未修好：原mtr_0428直接指向Tex_0427；与0427鲨鱼图逐像素同一张。两份源包MD5均4BBB2983AF0467A38522E6DA2CA2DFD0并匹配所附hash.txt。2119真机bundle+2453 APK资源文件扫描后仍无可确认的正确黑皮肤，禁止用粉色图或自绘图冒充。
- 当前APK已追出feb_efj001(跳水)/feb_efs001(拍水)/feb_efl001(线水花)、tex_efw001与msh_wave000..004。旧2014 FishObject/InGameProc确认按骨骼Y越水线触发、Jump出入水各一次、粒子位置Y=0；但现代IL2CPP触发、尺寸覆盖与基准偏移未证，正式jump尚未接入水面/水花。WaterRipple旧代码为屏幕扭曲，不能写成水面圆环。
- 版本勘误：APK PlayerSettings实读10.3.1、Gamma；protected metadata与真机快照逐字节一致。旧“真机10.3.10”由Update_10310推断不足，不能继续当已核实版本。
- 完整记录：docs/acefishing_跳跃与水花核对_20261028.md；日志/源树/备份/报告D:/GameRip/acefishing/logs/fx_jump_20261028/；验收图glb_verify/fx_jump_20261028/。最终按_ac_resource_scan.py实扫，逐GLB SHA256在归档模型文件校验_2026-10-28.json。

- 收尾边界：0858特效链来自.christmas变体，游戏启用条件未证；不能写成普通造型永远开启。当前ADB连接设备为0。catalog与修改前逐字段比较仅0505的cn/app和10条裂缝Boss的stamp变化；CSV仍816行、17列。


## 2026-10-28：鱼长大小评级与世界纪录

- 用户要求逐鱼长度与SSS等大小评级对应并录入网页；随后要求更高评级和世界纪录。用户明确“现在不能，先保留待核实项”，暂不能连接游戏手机。
- 16模型分册新增SSS参考入口和七档长度详情，同模型按玩法/原始鱼编号切换。数值来自已取得的真机资源FishData，D–SSS字段m62…m68及上界含等号的解读来自旧版Mono FishData/GetFishGrade；当前IL2CPP映射未证，网页显著标为旧版代码参考，不能称当前完整规则。D实际生成下限不填造。
- 816模型涉及4446原始编号，804模型有有效递增阈值，29模型有多组有效值。450条全零记录、13条顺序异常保留状态；12模型无有效组不填0cm。共192组（190有效/1全零/1异常）；厘米值按原表Decimal乘100保存，不平均玩法数值，不增加catalog/CSV列。
- R/SR/SSR的名称已证，长度区间待核实；SSSR仅表中名称已证，启用及长度均待证。m73/m75原值保存在日志extra_thresholds_unmapped.json，禁止直接拍定高档映射或自定SSR/SSSR倍数。
- 世界纪录尚未取得可信数值。开发者App Store版本记录明确地区Boss纪录在2025年改为赛季制；后续须附服务器/赛季/查询时间。本地存档只读解码通过MD5/JSON，捕获列表为个人纪录，未充作世界纪录。旧代码有top_fish_record/worldbest_fish_len，当前地址/认证/赛季协议未证，没有发送虚构请求。ADB设备0。
- 产品size-ranks.json、_lib/size-ranks.js，脚本ac_size_ranks.py及_ac_add_size_rank_ui.py；16页和ac_split_pages.py已同步，大小评级脚本缓存20261028c，FX/跳跃仍20261028f。原catalog、17列CSV及GLB未改。
- 浏览器已实测普通蝴蝶鱼七档、德斯特罗多玩法精度差异、空记录不生成范围、黄尾琥珀鱼异常记录提示及原出现明细按钮。验收图glb_verify/size_rank_20261028/；每个导出阈值逐项对原表，最终按_ac_resource_scan.py复扫。
- 完整核对：docs/acefishing_鱼长评级与世界纪录_20261028.md。日志、旧代码、候选字段和页面备份：D:/GameRip/acefishing/logs/size_rank_20261028/。新版代码受保护，已有本线另一工具目录的同源静态边界报告，公开历史APK下载未成功，未拿宣传资料充代码证据。


## 2026-10-29：印章勘误、原图收藏与遗留项复查

- 用户纠正 SPECIAL FISH 对应四星及以上，并要求收集 BIG FISH、NEW RECORD 等原图。直接证据：旧版 `FishData.cs:960` 把 m8 读入 `_08E7`；`FishObject.cs:587` 用 `_08E7 > 3` 设置 `TargetFishInfo.ࡘ`，2094 行交给结算的 `m_bStampSpecial`。`PopupLandingSuccessCamera.cs:1929–1975` 分别处理 Big/Special/NewFish/NewRecord，允许与身份章并存，并有玩法覆盖条件。不要混同 `GameData.IsSpecialFish`（后者检查 m9 类型标签，另一个标志）。新版运行调用仍待另一 agent 解读，未宣称旧版全部玩法条件等于当前版本。
- 已去掉“深海裂缝→SPECIAL FISH”的错误固定映射。catalog 仍保留单一主身份章，四星以上且没有身份章时主章为 special；网页对所有四星以上补独立 SPECIAL FISH。394 模型符合星级条件，其中187条保留身份章并同时展示；207个主章变化。10条裂缝Boss主章仍是 boss。catalog逐字段比较仅 stamp 变化；816模型与17列CSV未改，没有新增表格列。页面生成器及16个分册内嵌数据同步。
- 原来正式包仅有6张章，本轮把已有原图集里的12枚完整录入：SPECIAL FISH、BOSS、HIDDEN、WILD、WORLD FISH、SECRET、BIG FISH、NEW FISH、NEW RECORD、CLEAR、COMPLETE及其底图。`ac_stamp_gallery.py` 按 AtlasDataStorage 原始UV从 InGameLang01Material 直接裁切，保存尺寸、源文件SHA256、像素位置与PNG校验；没有重绘。`stamps.html` 提供单张PNG及全部ZIP下载，`stamps.json` 保留来源，总览增加入口。BIG/NEW不冒充鱼种常驻身份，NEW RECORD不冒充世界纪录；完成章具体条件待核实。
- 窄窗实际验收发现双印章挤鱼名、动作按钮与翻页按钮重叠；现将HUD置于顶部按钮下方，动作与翻页分行。四星普通鱼单章、五星彩Boss双章、低星无Special、环绕/复位/原生jump按钮及ZIP下载均通过浏览器检查；12张图加载成功、页面错误0。验收图/结果在 `glb_verify/stamps_20261029/`。这是网页运行验收，不是实机结算视觉验收。
- 黑色蝾螈 **仍未修好**，没有忽略：本轮继续追到原始层级。正式 `feb_fi_0428_01/msh_TigerSalamanderLarva/tiger salamander larva` Renderer指向mtr_0428，后者直接引用Tex_0427鲨鱼图；棕色SouthAmericanLungfish材质属于另一个FBX原网格层级，不是正式预置体材质，不能据此替换并称已修复。正确黑皮肤仍无可信资源。正式页已显示明确待核实状态，未改GLB/自绘/借粉红皮肤。证据：`D:/GameRip/acefishing/logs/particle_followup_20261029/black_axolotl/assignments.json`、black_axolotl.log。
- 纠正粒子旧待办：0787的black/fx_fire两组Noise虽enabled，但separateAxes=false、strength常数scalar=0、rotationAmount=0、sizeAmount=0且remap关闭；minScalar及Y/Z是无效残留，不应另加随机抖动。导出器及fx.json将这两组改记为inactive，所有视觉参数逐项保持。0757 Glitter的Noise有效，0778 Particle_Trail的Trail仍待实现/实证；不把Curl Noise替换成自定随机运动。原始4模块、来源判断与报告在 `logs/particle_followup_20261029/{original_modules,pending_audit}.json`。Unity官方说明仅用于解释引擎语义，不当作本游戏参数证据。
- 0778 Trail原值已保存：Renderer模式None(5)、第二材质Glow_3/加色、worldSpace=false、Local模拟、speed/gravity/velocity为零。启用Trail不等于能凭空加一条可见尾带；完整轨迹/动态效果仍保留待核实。0757/Trail、黑色蝾螈正确皮肤、现代水面水花触发、Gamma/后处理、高级长度评级/世界纪录仍未完成。用户说明新版代码由另一agent执行，本轮未改那条工作线。
- 本轮未改booster.js/motion.js或GLB，FX版本仍20261028f，长度评级仍20261028c。原8791服务已不可达，端口空闲后以既有serve.py隐藏启动localhost服务，HEAD=200且no-store；没有终止/替换其他进程。网页已打开。
- 日志与备份：`D:/GameRip/acefishing/logs/stamps_20261029/`；粒子/黑蝾螈续查：`D:/GameRip/acefishing/logs/particle_followup_20261029/`。最终资源核验使用 `_ac_resource_scan.py`，新快照及逐模型校验日期2026-10-29。


## 2026-10-29 续查：黑色蝾螈根因、CLEAR确切用途与目录Boss

- 用户要求查清黑色蝾螈和CLEAR，并追加“目录里面Boss不用Special”。目录列表现只显示BOSS；详情预览仍保留原有星级资格展示。仅调整展示策略，不改catalog/CSV/星级或游戏事实；16页及生成器同步。
- **黑色蝾螈：已定位这份离线资源的问题，尚未取得正确皮肤。** 原表只有42条 `ie_0428_01…42` 记录，m18=feb_Fi_0428_01、m59=tex_0428。m60=Fi_0411_01在旧版FishLoader.GetSafeSilhouette中用于剪影，不是可替换的身体贴图证据。其他表未检出字面引用不等于证明运行时不用它。
- 真实引用链：正式prefab `feb_fi_0428_01/msh_TigerSalamanderLarva/tiger salamander larva` 的Renderer → mtr_0428(id8430594973587225127) → `_MainTex`的Tex_0427(id8026469338163956772)。该图是0427鲨鱼图集，包中没有另一张黑蝾螈皮肤。mtr_0428的Shader=Mobile/Diffuse、颜色RGBA=(1,1,1,1)、纹理缩放(1,1)/偏移(0,0)，没有源材质染黑参数。另一个棕色SouthAmericanLungfish材质属于独立FBX原网格，未被正式prefab使用。
- 两份源包均299604字节，MD5=4BBB2983AF0467A38522E6DA2CA2DFD0，逐项匹配各自hash.txt，因此不是本次复制损坏或缓存文件不全。网页GLB内嵌图与源图均512×512，RGBA像素SHA256=573dd39b746753f70c1a1c0514874b6bd884a53e7e8e7895ec1c18dc76190787，逐像素一致。这里不是网页另选错图；原包自身已这样引用。不能据此断言当前实机也显示错，现代运行时是否再换材质/另下资源仍未证。
- 本轮扩查完整2014 APK、patch46压缩包/内含APK及10.3.1 APK；另两份历史下载文件缺少完整ZIP目录，未冒充完整安装包。从这两份局部档案额外恢复并CRC校验643、1137个完整本地条目，仍无可确认的0428/蝾螈候选皮肤。这是所取得资源范围内的结果，不是声称全网或所有游戏版本都没有。此前2119手机bundle/2453当前APK序列文件的名称扫描可作补充，不能把它写成每张未知贴图内容均已穷尽。未自绘、未染黑鲨鱼图、未用粉色皮肤，GLB保持原文件。网页状态改成明确“源包错引鲨鱼图；正确皮肤尚未取得”。
- **CLEAR：旧版好友连钓挑战每次钓获成功时盖的章。** 原2014 APK文件 `assets/bin/Data/1d7920209514e42bab7f9d31e79a05dc` 中，PopupLandingSuccessCamera组件768的m_imgStampBattleClear直接指向Sprite组件775；其GameObject为IMG_STAMP_BATTLE_CLEAR，序列化精灵名为 `popup2_landing_stamp_clear`（原始字节偏移201）。按原C#声明顺序读取引用/数组，前置Transform引用全部校验，BIG/BOSS相邻字段也分别指向对应控件，绑定已直接核实。
- 触发链：PopupFishingBattleDetailCamera.OnBattleStartAfter将BattleInfo._08CB置true（517行）；BattleInfo._089E返回它（124行）；InGameInfo._088F转发BattleInfo._089E（65行）；PopupLandingSuccessCamera.Show的1854–1864行在该模式下把CLEAR放到m_tmStamp1。1807–1814行清掉NewFish/NewRecord/Big/Special/Boss/Hidden标记；2202–2207行显示 `#BattleCountInLanding`。FishObject成功处理2135–2142行发送BattleReward的action=success。没有将CLEAR推断成鱼种常驻章。
- 字表交叉核对：#BattleCountInLanding=“第{0}次成功”、#BattleInfoCount=“连钓次数”、#BattleInfoFishNameTitle=“连钓鱼种”，#BattleTreeDesc另说每满5次可领奖。因此CLEAR对应一次成功，不能泛写成完成整张地图或满5次领奖。网页收藏卡已把“通关”改为“好友连钓挑战成功”，标注旧版已证、现版是否沿用待新版代码；stamps.json及ZIP来源说明同步。现代当前APK里保留精灵名称不等于证明现代实际触发仍相同。
- 重要读取坑：UnityPy加速typetree读取会先吞整个byte_size，部分MonoBehaviour头读后的reader.Position不是真实头长度。旧UI取字段偏移时禁用本脚本内的加速读取，按正常Python读取取得头长24；未改UnityPy安装或游戏文件。不能用尾部Position当头大小。旁边另一个根组件769只有28字节，不符合该相机字段布局，已作为其他组件排除。
- 证据及脚本输出：`D:/GameRip/acefishing/logs/black_clear_20261029/`，含provenance.json、fish_0428.json、labels.json、clear_legacy_binding.json、archive_report.json（archives子目录）及原代码快照。外层日志black_clear_source.log、black_archives_20261029.log、black_partial_archives_20261029.log、clear_legacy_binding_20261029.log。没有修改另一agent的新版解读工作；仅只读查看已有产物，没有从未解码内容推导事实。


## 2026-10-29：全局动画切换、排序、徽章优先级与原文名单

- 用户反馈“都有啊”：本轮按全局动画状态问题修复。motion.js 按模型/动作请求失效校验、等待当前模型及动作更新后播放；默认实际 swim，加载中禁用动作，零额外跨动作混合，恢复本模型百分比正常取景。16页及生成器 motion=20261029a；FX=20261028f、size=20261028c。原始 GLB/XYZ、catalog/17列CSV不改。全部816模型动作名对齐；8代表模型35项浏览器回归通过，正式页隐藏鱼jump→swim→复位及按钮通过、error为空。不可称逐条实机视觉已验收。
- 全16页按本体渔场的原MapData.m9等级→原渔场顺序→FishData.m8星级→源表次序排序。先选择本体出现位置，避免常规鱼被另一个秘密玩法的位置带走；无有效等级后置、不编等级。成员/内容不变，生成器逐页排序一致。
- 覆盖旧展示政策：目录及预览有身份章时不再叠SPECIAL；无身份章且四星以上才SPECIAL。仅秘密渔场最终Boss显示SECRET+BOSS；旧DungeonInfo最高阶段首目标算法与当前DungeonTurnData对应12条，未把Df_xx15也盖Boss。此为用户指定网页政策，原游戏结算星级资格并未被改写。
- 黑蝾螈又查2119包，解码3104贴图/2492不同RGBA；1个dynamic_font外部字体资源错误。相似度前35候选仍未确认正确黑皮肤。保守单编号包/同号材质/MainTex错号检查仅命中0428，但不能说游戏所有类型的错图只有它；0091的m59错图集是另一个已知问题。0428原包→鲨鱼图链及网页像素一致结论不变；未替图/染黑/借粉色，正确资源和运行时覆盖待证。
- 已交付去重MD“钓鱼发烧友_鱼名清单_中英韩.md”：803中文原文名（去6个非动物对象、合并7组中文同名），687项韩文来自真实鱼卡去明确评级/卡片后缀。只三列名字。英文完整字表尚未取得（0项），韩文缺116；—明确缺项，三语并未完成。0505名单保留字表原“北方塞鲸”，网页仍按用户授权“冰岛鱼神”。不得用Mesh英文或自译填空。
- 当前f6161 hash列出font2(KO)/font3(EN)的文件大小和校验，完整文件本地缺失；当前数据/APK和2014/patch46 font/font_mini未补出鱼名。未把失败推测CDN地址当采用值，未构造账号/认证请求。用户暂不能连接手机的待核实状态继续保留。
- 完整证据：docs/acefishing_动画切换排序与三语名单_20261029.md；日志/备份D:/GameRip/acefishing/logs/trilingual_order_20261029/；回归与图glb_verify/trilingual_order_20261029/。仍待黑皮肤、外语缺项、现代水面/水花、高级长度/纪录、0757 Noise/0778 Trail/后处理；未改另一agent代码解读线。

- 本轮最终实扫：816模型/17页/16新版动作页/9特效鱼80发射器/189脚本，缺失0；全部GLB SHA256与2026-10-28逐项一致，catalog/17列CSV/booster.js未改。资源核验与清单已更新。


## 2026-10-29：场景资源获取与静态检查

- 本对话转向场景资源，沿现有鱼库证据链获取本线资源。51个相关原包均匹配随包hash清单；23个主包含106场景和85船预置体，全部导出191 GLB；606份PNG按RGBA去重355份，另8音频。2个内置依赖逐字节对已取得的10.3.1 APK校验。不是当前线上完整性声明。
- MapData80行的m7可匹配73个不同预置体名；只记同名匹配，现代运行时是否按它选图未证。M_0001_01等后缀包实为鱼卡UI，真正场景在M_0001等主包；不能按文件名猜。场景含分层岸景/天空面片与三维船，非自绘地形。
- Custom/RGB_A原GPU已读出MainTex.xyz+AlphaTex.w，按源通道合成，未用灰度猜遮罩。boat12_5通道dimension=52含高位标志；使用正确MeshHandler并将交叉检查输入的分量数取低四位，306包内网格经两种读取比较；没有改鱼类导出器或鱼模型。
- 源检查通过：51原包、606PNG像素、191GLB、1967节点（世界矩阵误差0）、1176网格部分/UV、472内嵌图、190次RGB/Alpha合成、8音频。网页仅静态资源检查，不等于实机视觉还原。原预置体未绑定贴图的天空/水面会呈白色，未借图填充；个别关闭根仅为检查显式显示并标注，运行时启用条件未证。
- 现代运行时相机/根位移/赋图/昼夜天气/动态水面/粒子/船动画/后处理仍待核实。旧Mono代码只作为加载、根位移、水面和环境设置的历史证据，没有套用旧参数充现代采用值。
- 成品在packs/acefishing/scenes/：入口index.html、原包source/、glb/、textures/、raw/、shaders/、audio/、catalog.json、逐文件file_manifest.json及完整ZIP；总览和ac_split_pages.py均有场景入口。原鱼catalog/CSV/GLB/booster未改。
- 详见docs/acefishing_场景资源提取_20261029.md；脚本ac_scene_inventory/export/verify/delivery.py；日志D:/GameRip/acefishing/logs/scenes_20261029/；报告与截图glb_verify/scenes_20261029/。


### 2026-10-29 场景浏览与交付核验

8个代表场景/船的浏览器加载、图片/音频/搜索/筛选、390px窄屏及8个下载链接检查通过，页面脚本错误0。修正了预览库尚未注册时赋src的加载竞态。完整ZIP经逐项CRC检查；源数值和像素核验通过，实机动态场景仍未验收。最终总资源清单按_ac_resource_scan.py复扫。


## 2026-10-29：现版场景装配、水面天空船与蜃景阶段景物

- 已取得本线现版原生代码，直接读既有恢复产物，未修改另一代码分析线。MapData.m7→对象+0x20(__strFileName)，LoadingWaterReq调用get_m_strFileName已证；更新首轮仅同名匹配的待查结论。
- assembled/新增73场景装配，72个匹配原船、67个原生动画、131个源发射器定义（含互斥组）。水面使用源tex_wave001…004、源格数/帧率/尺寸比；天空绑定源Sky图；相机位置(0,4,0)、Unity旋转(30,0,0)、FOV60均来自现版代码，竖屏比例参考PlayerSettings默认640×960，不当固定实机分辨率。
- 14-1倒悬金字塔在原tex_sky_014_01_002岸景图集，已与草编船Bo_0014_01、动态水面及基础粒子同场。修正网页自动居中包装层的残余矩阵偏移，未挪模型凑图。
- 带亮环黑洞原名Black_Holl，在M_8100蜃景海峡；现版SetPyramidEffect按≤20、21–40、≥41互斥启用feb_pyramid_01/02/03，已按源规则接入三组黑洞/悬浮金字塔/石柱。是否另有用户所说的星球景物仍可继续核对，未将黑洞冒称土星或混用装备ring特效。
- 源数值/像素/动画核验：73场景、1349节点（世界矩阵误差0）、810网格部分、475内嵌图、73水面UV、67动画。8代表场景的浏览器水面/船/暂停/天空/相机/三组互斥景物/窄屏检查通过，脚本错误0；不等于逐场景实机视觉一致。
- 水面天空显示的是无光照原图绑定，网页显示材质系数不当游戏采用值；VertexLit/WC_Sky完整光照、Gamma/后处理、昼夜可见性、天气、水面网格形变、完整粒子形状/空间/Noise/Trail/碰撞等仍待核实。M_0014_05无可证对应船，未虚构替船。原始191静态GLB与816鱼GLB/catalog/17列CSV/booster未改。
- 成品入口scenes/assembled/index.html，数据与当前代码摘录在assembled/data、evidence；完整ZIP更新并附运行依赖。详见docs/acefishing_场景装配还原_20261029.md；日志D:/GameRip/acefishing/logs/scene_restore_20261029/；截图和报告glb_verify/scene_restore_20261029/。


### 场景装配独立包与最终实扫

完整ZIP为497986881字节（474.9 MiB），SHA256：`1e64b1ddf948d54db05998d86ecfa2d98d1b4c4059e007e562d8622cc2276b8a`。2275项场景文件与清单、5项根目录依赖/启动文件共2281项ZIP成员，打包时CRC逐项通过。用隔离HTTP源只服务ZIP成员，根页跳转、14-1及蜃景海峡的水面/船运行检查通过，脚本错误、失败请求和错误响应均0；start_scene.bat内容已核对，未执行Windows双击启动。完整解压后可运行start_scene.bat，或在根目录python serve.py 8792（需Python）。证据为glb_verify/scene_restore_20261029/zip_checks.json；脚本_ac_scene_zip_verify.py。生成器只做编译和overview_html入口核对，没有重写鱼页。_ac_resource_scan.py实扫通过：816模型、17页、16新版动作页、9特效鱼80发射器、202脚本，缺失0，鱼GLB/catalog/17列CSV/booster完整性断言通过；场景装配73/对应船72/源发射器131/动画67已入资源核验。用户补充不记得星球所在层或入口；不再依赖该线索，Black_Holl以已证原名和包位置记录。


## 2026-10-29：场景昼夜、直射光与粒子修正

- 用户指出M_8100_07闪帧。已证零形状缩放被网页或1错误替换、单粒子容量调度边界；保留零值并按出生时刻处理容量。三阶段各10个单粒子金字塔连续帧核验无消失帧、X/Z无随机跳变，保留源Y运动。
- 当前装配73场景/72对应船/132源发射器/67动画。源核验1349节点误差0、855网格部分、486内嵌图、73水面UV、67动画；10代表场景/3连续阶段/日黄昏夜状态/完整10秒过渡/窄屏/暂停及既有8场景回归通过，页面及控制台错误0。不等于逐场景实机一致。
- 现版DayNightCycle时段边界1200/1210/2400/2410/3590/3600，过渡10秒；主光旋转33度、三颜色与强度1.7/4/7按MapEnvData池及元数据数组，Gamma=0有APK证据。移植WC_Sky插值、RGB_A_VertexLit岸景染色、VT Renderer覆盖、日夜显隐、源5水面网格及月亮逻辑。水面只移植已证直射项，未给环境SH填自拟常量。普通地图时钟上下文和独立入场历史边界另明示。
- 蜃景原InitForMirageStrait固定黄昏；鱼神InitForGodFishMode入夜。深海裂缝入场时段链未证，默认明示保留装配检查初态，不套普通时钟冒充。7 Noise/3 Trail/2 billboard XY旋转/1拉伸边界、环境SH/探针/HDR后处理及完整天气/闪电仍未完成，不以随机抖动/直线尾带/自拟Bloom代替。
- 场景粒子补节点动画绑定、Local/World、源形状/力/硬限速/Hermite运动、采样/ST与5份网格。15个Standard Unlit定义改用真实pass2（0为GrabPass、1为ShadowCaster），解析材质混合属性；VT覆写由原生泛型Renderer证据确认。鱼神灯平面源法向有NaN、原无光照程序不读法向：JSON省略并记状态，原二进制未动，未补假法向。
- BoatObject0x42db550的3.5–6.5秒原Play周期已接入；hash切场监听修正。场景独立particle-renderer.js，不改鱼库shared depth/booster/model-viewer、816鱼GLB/catalog/17列CSV。
- 新文档docs/acefishing_场景昼夜与粒子修正_20261029.md；证据assembled/evidence/atmosphere；日志D:/GameRip/acefishing/logs/scene_atmosphere_20261029/；QA glb_verify/scene_atmosphere_20261029/。只读取得原APK libunity.so研究副本，尚未确认完整Noise仿真入口，未改另一代码分析项目。
- 完整ZIP已重新打包并逐项CRC检查，SHA256 `112c5be06bfbf795bb569ddf02c833fe9a1d58decc9893a4d4451c935e426cd3`；独立ZIP运行检查以更新后的zip_checks.json为准。

- 最终独立ZIP运行核验通过：仅从ZIP的2570个条目提供文件，核对2564项文件清单及5项根目录支持文件；M_0014_01、M_8100_07运行通过，pageErrors/badResponses/failedRequests均空。报告glb_verify/scene_restore_20261029/zip_checks.json已绑定上述当前SHA256，包为502166339字节。start_scene.bat已检查内容，未冒称执行过Windows双击启动。总览生成器场景入口检查通过；完整资源实扫结果见归档资源核验_2026-10-29.json。


## 2026-10-29：13-3云雾查证与透明叠层方向修正

用户更正编号为M_0013_03。原feb_Cloud_Dark云烟组有紫色及橙红色光晕；20份ParticleSystem定义与原始树逐项相同，启用父链已查。不是网页新增红雾，但此前观感不能当原样：网页sortingFudge方向相反，Glow(1)原偏移3被压到前景，现修正方向。未修改贴图、色键、透明度、尺寸或发射量。关于圆筒残留Z被拉长10倍的中途判断已排除，原实现本已正确，不算修复成果。

同场景白昼/同仿真4秒的隔离前后检查和正式绘制器实像素测试通过：红负偏移时RGB(102,0,51)，交换偏移后(51,0,102)，脚本错误0。现版10场景/3组连续重生及8场景/三组景物回归重跑通过。完整原生透明排序键和逐像素实机一致性仍未验收。

裂缝天空入口新增代码证据：0x3f5be08的协程读取DeepSeaOnlineManager当次词条列表，取DeepSeaFieldAffixData的skyID并在0x3f5c160调用InitSkyTexture(string)；无适用词条时0x3f5c314用tex_day_000。回调0x42e2adc绑定两张天空槽并初始化水面/状态。未捕获某次服务器选定词条，默认仍明确为检查状态，未套普通昼夜规则。

预览scenes/assembled/index.html?v=20261029d#M_0013_03；新doc acefishing_13-3云雾查证_20261029.md；QA glb_verify/scene_redfog_20261029；portable evidence在assembled/evidence/redfog，含源树依据、GPU规则、前后图、像素测试和裂缝代码摘录。完整ZIP SHA256 `a195b45434e032660b59852043800e865bb95cbace3b60e0a38e90a095341314`，独立ZIP加载报告及全资源实扫以当前hash报告为准。7 Noise/3 Trail/2 billboard XY/1拉伸、环境SH/后处理等仍待证。816鱼、catalog/17列CSV、shared booster/depth未改。


### 13-3修正包最终独立运行核验

当前完整ZIP为503335855字节（480.0 MiB），SHA256=a195b45434e032660b59852043800e865bb95cbace3b60e0a38e90a095341314。2574项场景文件清单、2580个ZIP条目、5项根目录支持文件核对通过；仅从ZIP提供文件的M_0014_01、M_8100_07、M_0013_03三场景运行通过，13-3在ZIP内实查透明叠层方向正确，页面错误/错误响应/失败请求均0。start_scene.bat仍只检查内容，未声称执行双击启动。10场景、三组连续重生、8场景回归及新增源树/实像素排序测试全部通过。总览生成器13-3入口通过；必需全资源实扫及当前文件校验以资源核验_2026-10-29.json为准。完整Unity排序键与实机视觉一致性仍待验收。


## 2026-10-29：原机位可调水平视角

用户明确要求可调水平视角。本次只加原机位的手动朝向控制，滑杆/角度读数/鼠标与触屏横拖/归中；切场景及游戏初始视角归中，暂停仍能调角，自由查看/低头看船保留。位置(0,4,0)、初始俯角30、FOV60保持原值，不绕场景中心移动；没有添加虚构鱼或声称自动追鱼已移植。

现版MainCamObject.ChaseHorizontal0x3f93960读取源停止角5.00740909576416与355.01971435546875，并结合鱼X门槛0.6555780172348022和-1.1794209480285645；PostFishChase0x3f95228通过虚拟目标LookAt，反馈函数0x4017290。网页手动范围参考角度换算为[-4.98028564453125,5.00740909576416]，不是游戏全状态硬夹取；拖动灵敏度是网页操作映射。数据在camera.json，输入SHA与此前atmosphere证据一致。

5代表场景真实相机矩阵/位置/方向/FOV/无滚转、键盘、鼠标与真实触屏、暂停、模式切换、切场景归中、390px布局通过，页面/控制台错误0。原10场景/三组连续重生、8场景、13-3源色与像素排序回归也已重跑；不代替实机自动追鱼全流程验收。

入口scenes/assembled/index.html?v=20261029e#M_0012_02；模块camera.js，profile camera.json，源摘录/报告/截图在assembled/evidence/camera；文档acefishing_场景水平视角_20261029.md；脚本ac_scene_camera.py、_ac_scene_camera_verify.py、_ac_scene_camera_delivery.py。完整ZIP SHA256 `04de49131de19092955c75588e3ea1b56c1c6ad9ff4e44556f4d9e682bdd9309`，当前ZIP独立运行及必需资源实扫以对应当前hash报告为准。816鱼及原场景GLB/catalog/17列CSV/shared booster/depth未改，原Noise/Trail、环境SH/完整后处理等边界继续保留。


### 水平视角版最终独立加载核验

当前ZIP为504920727字节（481.5 MiB），SHA256=04de49131de19092955c75588e3ea1b56c1c6ad9ff4e44556f4d9e682bdd9309。2595项场景文件清单、2601项ZIP条目、5项根目录支持文件核对通过；仅从ZIP提供文件的14-1、8100-07、13-3、12-2四场景运行通过，12-2实查滑杆到右端时机位仍(0,4,0)/FOV60且归中为0。最终页面错误/错误响应/失败请求均0。初轮ZIP切场曾有一条ERR_ABORTED，失败日志zip_navigation_aborted.log保留；在切场及关闭前等待网络空闲后重验通过，没有豁免失败请求。初轮并行回归的两次60秒超时也保留，串行5场景与8场景回归通过，超时门槛未提高。手机竖滑实测65像素且水平角不变。总览生成器可调相机入口检查通过；必需资源实扫见资源核验_2026-10-29.json。Windows双击启动器仍只检查内容，未冒称执行过。


## 2026-10-31：阶段整理与项目 README

- 用户确认阶段性收尾，要求整理文件夹并制作介绍README。顶层新增README和调用既有启动器的启动图鉴.bat；README包含当前鱼库/场景成果、启动/下载、目录地图、来源边界和待办。实际启动器默认8800；旧8791为此前显式服务端口，场景入口改用8800。没有修改站内文件或运行参数。
- 四份2026-10-28/29核验JSON集中移入核验记录/，逐文件移动前后SHA256一致；原包、模型站、场景ZIP和已交付名单路径均未移动。移动清单在核验记录/整理移动清单_2026-10-31.json和logs/organization_20261031/moved_files.json。
- 原资源清单、00交接总览、07待办及场景入口先原样备份到交接包/历史版本/2026-10-31整理前/。当前清单/00/07改成现状入口，避免“仅25%/后期地图缺/jump未处理/现版代码未取得”等旧判断继续误导；历史技术文档加时间背景提示，原技术正文保留。
- 实扫脚本改为支持--date YYYY-MM-DD，并在核验记录/生成当次资源核验和模型SHA256；保留10-28比对基线与10-29历史结果。其原模型、目录、粒子、场景/ZIP来源校验断言仍保留。最新数量以核验记录/资源核验_2026-10-31.json为准；既有浏览器报告属于此前回归，本次整理不冒称重新做了全部视觉检查。
- 阶段成果可用不等于完整实机复刻。黑皮肤、完整外语名字、高级评级/纪录、现代鱼水花、完整粒子/环境光/天气/后处理/自动追鱼及实机一致性仍待证。现版代码已有可读产物，场景装配/昼夜/原机位/水平查看已有成果，不回退成完全未取得或未处理。
- 整理日志：D:/GameRip/acefishing/logs/organization_20261031/；介绍入口：04_钓鱼发烧友/README.md。


## 2026-11-15 动作共用调查与自制左右转样片

- 已取得的 10.3.1 FishAni 静态构造使用五个共通名称。原包 Animation 组件直接引用各自的 AnimationClip，对照 tex_0309_0310 中 ZebraDanio 与 ClownLoach，ani_swim 名相同但 pathID 不同。同一模型的两份组件可指向同一对象。在 816 模型的 2723 个导出动作中，815 个模型含 ani_swim。归一鱼根名字后得到 648 种精确导出签名，258 个模型位于 91 个重复组。签名相同只证明这份导出轨道相同。
- 已取得库按名字未发现专用左右转。现版 FishObject.UpdateStruggling 的 0x3ebc0f4 调 Transform.LookAt，UpdateFishRotation 的 0x3ebe5c0 调 Transform.Rotate。以上为已核实的状态路径，不扩大到游戏所有版本和状态。原包对象引用、全库签名与反汇编存于 D:/GameRip/acefishing/logs/turn_20261115/。
- 用户允许自主制作，斑马鱼样片沿用原版游动一轮 1.333333 秒及原骨架/蒙皮/贴图，新增头部预转、躯干分段弯身、尾部延迟、轻微侧倾和沿切线游进，左右均90°。曲线路径和动作幅度属于自制设计。两个片段仅适配本次斑马鱼骨架，其他鱼适配待核。
- 独立入口 packs/acefishing/turn-sample/index.html，图鉴本地服务默认8800。可下载GLB、切原版游动、播放/重播左右转、拖时轴、切固定/近看视角。浏览器发现单次结束后滑条回跳，修复后左右两侧回到0.67秒、右侧播完、左侧重播、切原版均通过，控制台错误0。验收在 glb_verify/turn_20261115/。
- 专题 docs/acefishing_动作共用与左右转样片_20261115.md，脚本 ac_turn_sample.py，顶层 README 有入口。实际源 816 GLB 逐文件一致性与新样片完整性由 _ac_resource_scan.py --date 2026-11-15 复查。


## 2026-11-15 转身样片自然感修订

- 用户指出首版匀速平移加转向有滑动感。参考成年斑马鱼自发转向实验的 S 形预弯、尾部回扫和出弯滑行表现。改用本体四段脊椎定位鱼身、以前段实际朝向驱动位移，尾端回扫速度参与推进，先慢后快再滑行。原动作首姿进入，原模型中性姿态收尾。两个自制片段各 90°、1.333 秒。实测研究只用来参考动作顺序，不把动画参数标作游戏值或实测量。
- 两版 GLB 各逐段采样 481 个时刻。左右的最大前段朝向与行进方向偏差从 9.67°/6.64° 降到 3.96°/3.68°，最终收尾速度约为峰值的 67%。验收按 GLB 回读的骨骼位置与速度计算。原库斑马鱼、贴图和已有三个动作内容齐全。
- 同一预览入口，新增半速、固定点阵、实时脊椎线。中间版浏览器左右转/原版/重播/半速/进度条通过。正式 bake 重新加载及左转蓄力、拨尾截图成功，后续浏览器连接超时，最终右转仍有完整 GLB 数值复核。保留既有阶段报告与本轮截图于 glb_verify/turn_20261115/v2/。旧样片与同日整理前资源核验留在 D:/GameRip/acefishing/logs/turn_20261115/v1/。
- 专题 docs/acefishing_动作共用与左右转样片_20261115.md，重算脚本 _ac_turn_kinematics_audit.py。资源清单及新样片 SHA256 用 _ac_resource_scan.py 复扫。


## 2026-11-15 斑马鱼宽弧转向修订

- 用户反馈第二版扭曲感反而更重。改为按原局部关键帧和时间拼接两轮原版 ani_swim，整体每侧约2.667秒、90°、2.81个体长。以真实前身朝向和原尾摆调出行进与转向节奏，取消自制各骨的额外扭转与整体侧倾。
- 161时刻最终GLB蒙皮去掉整体变换后与原游动最大残差约2.06e-7个体长。8条局部轨道逐项匹配源数据。481时刻复算，实际前段最大角速度左87.2/右88.8度每秒，最大朝向与路径偏差约1.79/1.68度。前版局部扭转和当前原轨道的定量对照保留；视觉观感仍以播放意见为准。
- 页面沿用turn-sample/index.html和半速视角，已回读服务返回的HTML/JS/JSON/GLB。交互浏览器连接超时，使用最终GLB和原贴图离线渲染固定机位双转GIF。数值报告及渲染存 glb_verify/turn_20261115/v3/。旧第二版文件、生成脚本和核验快照保存在 D:/GameRip/acefishing/logs/turn_20261115/v2_final/。

## 2026-11-15 宽弧转向批量适配

- 用户认可斑马鱼宽弧样片后要求扩大适配，并把各项工作写入日志。检查 816 个模型，新增 626 个可选择和下载的样片，另有 1 个斑马鱼样片及 189 个暂缓模型。独立页面 http://127.0.0.1:8800/turn-sample/index.html，支持搜索和原游动对照。
- 每只通过的模型沿用自己的两个原游动周期，按前身朝向与尾摆驱动自制宽弧。以真实骨架和原动作检查循环、姿态、方向、位移。海马、鳐、黑色蝾螈、长体物种和特效挂点走独立评估；大白鲨、黄鳍金枪鱼等需先处理各自原游动接缝。
- 导出脚本为 `_game_assets/scripts/ac_turn_library.py`，证据索引为 `_game_assets/docs/acefishing_宽弧转向批量适配_20261115.md`。试跑、全量筛选与导出、回读、网页检查、资源实扫及旧核验备份落在 `D:/GameRip/acefishing/logs/turn_20261115/library/`。


## 2026-11-15 多角度与鲸豚转向设计复核

- 用户希望转向角度更多，鲸豚的转向需要贴合其原游动。用 241 时刻对照 8 个原 GLB 的 `ani_swim`。斑马鱼末段相对前段水平/俯仰幅度约 37°/18°，宽吻海豚 21°/39°，白鲸和虎鲸约 20°/38°。长江海豚约 0°/55°。当前生成器以水平尾摆驱动转向节奏，鲸豚需评估独立机制。
- 设计待验。通用路径按目标航向连续规划曲率和前进距离，首批可对照两侧 30°、60°、90°。鲸豚沿用上下尾拍相位，以宽吻海豚和虎鲸试平游缓转与可选轻侧倾，胸鳍协同须先查骨链与原动作。角度是图鉴自制样片档位。
- 测量脚本、逐模型数值、设计与论文引用见 `D:/GameRip/acefishing/logs/turn_20261115/design/`。


## 2026-11-15 多角度与鲸豚首批成品

- 完成四个模型共 20 段左右转。斑马鱼和蝴蝶鱼用 30°、60°、90°，宽吻海豚和虎鲸用 30°、60°。入口 http://127.0.0.1:8800/turn-sample/index.html?pilot=1，可切原游动、旧宽弧、固定视角和近看，也可下载独立 GLB。
- 保留各模型原游动局部关键帧。普通鱼 90° 延长游程，鲸豚用原上下尾拍相位参与推进，30° 水平缓转和 60° 轻内倾分开可看。两类动作参数均为图鉴自制。
- 全部导出段落逐条回读。样片、固定机位 GIF 与复跑入口见 `_game_assets/docs/acefishing_多角度与鲸豚转向样片_20261115.md`。日志 `D:/GameRip/acefishing/logs/turn_20261115/maneuvers/`。浏览器桥接超时，网页实际 WebGL 播放待看。


## 2026-11-15 轻侧弯快转方案

- 用户提出带轻微侧弯的快弯。复核现有左转 60° 全片时长，斑马鱼约 2.67 秒、宽吻海豚约 4.00 秒，鲸豚 60° 的动作幅度包含外层轻内倾。建议以同转角做短游程对照。先打磨斑马鱼的短时浅侧弯，鲸豚保留上下尾拍并核查轻内倾下可用的活动幅度。方案、对照范围与实拍依据已记入 `D:/GameRip/acefishing/logs/turn_20261115/design/轻侧弯快转_方案记录.md`。


## 2026-11-15 灰鲭鲨轻侧弯快转样板

- 用户指定灰鲭鲨 0286。原模型 MSH_01_MakoShark 的四段编号脊椎及约 1.333 秒 ani_swim 通过回查。已发布同角度 60° 左右宽弧和左右快弯；快弯只给胸后 02、03 两节叠加浅侧弯，原尾拍节奏沿用一轮。
- 快弯约 1.33 秒、1.19 个体长，宽弧约 2.67 秒。两组支持在同页切换并下载。入口 http://127.0.0.1:8800/turn-sample/index.html?pilot=1&fish=feb_fi_0286_01&turn=quick。
- GLB 逐段回读、固定机位动图、页面回调和本地 HTTP 核验通过。浏览器桥接连接超时，实际 WebGL 播放待核。说明 `_game_assets/docs/acefishing_灰鲭鲨轻侧弯快转_20261115.md`，源证据、构建、回读与交付日志 `D:/GameRip/acefishing/logs/turn_20261115/mako_quick/`。


## 2026-11-15 全鱼库转向适配

- 用户要求把灰鲭鲨快转扩到整套图鉴。已复核 816 个原模型，发布 644 个、5,028 段。610 个支持快弯，34 个仅宽弧，172 个暂未进入新版，其中 2 个可用旧宽弧。整库入口 http://127.0.0.1:8800/turn-sample/index.html?fleet=1。
- 按原尾摆与骨链适配两段浅侧弯。12 个鲸豚走上下尾拍和内倾专用路线，包含长江海豚；10 个长体、3 个翼鳍、3 个比目鱼通过保留原姿宽弧。逐型号暂缓理由可查。
- 自制片段回读与帧间抽样通过。赫卡忒的特殊采样对齐原关键帧后通过。网页控制与本地资源检查通过，浏览器桥接实播超时。逐模型审计、构建、修正备份及验收日志见 `D:/GameRip/acefishing/logs/turn_20261115/fleet/`。


## 2026-11-15 转向续修与独立标定

- 用户要求继续旧 172 个暂缓和 34 个仅宽弧，先完成普适适配，再按各自原动作和骨架做特殊鱼。179 个模型续修通过，34 个全补快弯，172 个中恢复 145 个。整库入口 http://127.0.0.1:8800/turn-sample/index.html?fleet=1，共 789 个模型、6,124 段，均带快弯。
- 大白鲨、黄鳍金枪鱼的自制片段使用由原动作计算的短接缝过渡。七个比目鱼按原游动首帧，若干鳐、短骨链与错拼骨名模型按各自源数据定位。北极孔鳐、尖刺大西洋魟鱼、绿河豚、海龙鱼保留单轮原游动关键帧并提供宽弧和快弯。原版片段可独立对照。
- 尚有 27 个逐型号留档，其中 8 个目录物件、9 个需带原特效验证。其余涉及竖直体轴、肢体、异形骨、缺原游动。续修的证据、试跑、回读、渲染、备份、剩余清单和资源实扫保存在 `D:/GameRip/acefishing/logs/turn_20261115/fleet_completion/`。

## 2026-11-28 鱼类动作与游戏实现调研

- 回读现有 GLB。816 个原模型中有 815 个 `ani_swim`、816 个 `ani_scamper`、815 个 `ani_jump`、275 个 `ani_splash`。789 个转向样片含 6,124 段自制转向，另有 27 个型号暂缓。
- 已收录锦鲤摆尾滑行、蓝鳃太阳鱼制动、13 种鱼悬停、斑马鱼幼体急逃及捕猎的论文、实拍与数据入口。对照 Koi Farm 源码、Ocean Rift 与 ABZÛ 开发者说明、Fishing Planet 开发公告及 PolyFish 和 Nagomi 的网页实现。
- 建议先做斑马鱼的连续巡游，再对有独立鳍骨的鱼做刹停、停位及起步。特殊鱼按原骨架和游姿另选样本。外部材料用于动作参照，以上为图鉴自制提案。
- 证据与设计见 [鱼类动作与游戏实现调研](acefishing_鱼类动作与游戏实现调研_20261128.md)。


## 2026-11-28 连续游动三条样片

- 已在独立入口发布斑马鱼巡游、银色滑冰鞋展鳍刹停、宽吻海豚上下尾拍与升潜。每条沿用自己的原模型、骨架和游动循环，独立导出自制八秒样片及原版对照。入口 http://127.0.0.1:8800/turn-sample/cruise/index.html
- 银色滑冰鞋原骨架的右鳍 01 在体轴右侧、左鳍 01 在左侧。已按实际鳍射线验证两侧向外展开。GLB 481 时刻回读、姿态及路径检查通过。
- 资料、二进制备份、导出数据与验证日志在 `D:/GameRip/acefishing/logs/motion_pilot_20261128/`。说明见 `_game_assets/docs/acefishing_连续游动样片_20261128.md`。本轮样片使用图鉴自制参数，后续扩鱼按原游姿和骨架校对。

## 2026-11-28 三维自由游动

- 三条已标定模型支持随时改变三维目标方向，包含竖直上浮、下潜和掉头。使用各自源 GLB 的原游姿，逐帧叠加中后段脊骨转弯。海豚独立标定上下尾拍与升潜。选择新方向时相机保持原观察朝向。
- 每鱼 93 个方向的控制器测试、30/60/120 帧一致性与每鱼 520 次真实骨链叠加/恢复已通过。鱼的速度与转弯取自已有图鉴样片，叠加和回正参数属于自制设计。说明见 `_game_assets/docs/acefishing_三维自由游动_20261128.md`，验收归档在 `D:/GameRip/acefishing/logs/direction_20261128/`。
- 入口 http://127.0.0.1:8800/turn-sample/cruise/direction.html 。在连续游动页可携当前鱼种进入。
- 已修正模型原点偏离躯干造成的侧滑。逐帧以脊骨加权中心贴合轨迹，每鱼 1,620 帧复核。三条样片的前段骨朝向与实际躯干位移夹角最大值分别从 54.77°、67.35°、36.96° 降至 4.05°、4.46°、4.34°，与原游姿直游对照相近。前后数据见 `rig/heading_qa_unanchored.json` 和 `rig/heading_qa.json`。
- 已联动转弯半径、速度和尾拍。三鱼采用各自 60° 快弯样片的躯干轨迹标定。固定输入的 180° 掉头实测，到距目标 5° 时，行程依次为 2.14、2.10、4.80 个体长。浏览器可在运行中连续改向，镜头保持已选方位。

## 2026-11-28 三维自由游动推广

已核对目录全部 816 个型号，三维游动页已接入 676 个。其中 674 个采用侧摆型通用转向，宽吻海豚、银色滑冰鞋沿用各自的专门适配。其余 132 个游动模型单列待做，另有 8 个其他目录对象。

617 个型号直接播放自身 ani_swim；59 个播放同型号已修复循环接缝的游姿，播放时去掉样片的转向根节点运动，由实时游向控制位移。

在 Edge 的实际页面逐个切换并播放，676/676 通过，运行错误 0。特殊项和未知编号的直达链接、空搜索、快速连续换鱼也已复测。修复了奇梦鱼首节是未蒙皮定位节点引起的加载失败。

真实骨架测试每个型号跑 540 个转向帧，总计 365,040 帧。以鱼身前中段为基准点，其实际前进方向与控制器航向的最大夹角为 0.024°。逐鱼对照原游姿，前段骨最大偏角的增量均低于 0.019°。逐帧与逐页检查验证播放及轨迹，逐鱼自然感仍待目视精修。

逐鱼清单见 `_game_assets/docs/acefishing_三维自由游动通用鱼_20261128.md`，标定和测试记录见 `D:/GameRip/acefishing/logs/direction_fleet_20261128/`。

## 2026-11-28 斜向游动、独立侧身与纵轴滚转

用户指出鱼会斜上游也需要独立侧身。旧版只接受目标方位和仰角，竖直之外还会自动扶正。新版让鱼沿原来游向保持侧倾，或连续绕头尾轴滚过一整圈。立体巡游用 Three.js 向心 Catmull–Rom 空间曲线给出连续目标切线。网页根据当前姿态分配脊柱弯曲，并用模型自己的快弯与速度标定生成自动侧倾。原游姿来源、自制控制、刚体六自由度与本体坐标系分别说明在 `_game_assets/docs/acefishing_三维游向与本体姿态_20261128.md`。

红色心灵（feb_Fi_0662_01）在 Edge 实播时保持约 45° 方位、30° 仰角，侧倾约 90°，再向右滚一周。斜游、巡游、复位、手机宽度与桌面宽度均已复核。676 个已开放型号各做 540 个含滚转的骨架转向帧，全部通过。6 个代表型号在 30、60、120 帧下比较带与不带滚转的行程，并测试正上、正下时完整绕轴旋转。滚转能力属网页设计，逐鱼日常习性的判断仍需各自证据。测试与实播画面见 `D:/GameRip/acefishing/logs/direction_attitude_20261128/`。


## 2026-12-02 自主游动

用户要求把公开算法用于网页。自主游动已接入 676 个既有型号。局部复用 Yuka 的 ArriveBehavior 与基础类，按目标距离调速，结合自制的水域目标选择和原模型转弯限制。斑马鱼、红色心灵另做摆尾发力与收尾滑行，滑行保留进入时的航向；红色心灵还按原来左右各两根带权鳍骨收小弯内侧摆程。原关键帧提供姿态，节奏和行为是网页设计。曾逐条核原库，161 个型号符合本轮双侧带权鳍骨及原游姿角度变化筛选条件。

Calovi 等公开数据已下载、核对 MD5，复算半径 250 毫米单鱼水槽 2,555 对离壁相邻事件，选择新目标时借用其水平转角分布。真实骨架自主游动回归 676/676 通过；Edge 实播检查红色心灵等六个代表型号、暂停、手动接管、巡游和复位，320/1024 像素宽的 axe 检查通过。资料、可复算脚本、实播 WebP 与验收见 `D:/GameRip/acefishing/logs/swim_research_20261202/`，来源说明见 `_game_assets/docs/acefishing_自主游动与算法来源_20261202.md`。


## 2026-12-02 Fishing Blitz! 三维游动参考

按用户要求从本机原包 3.03.00.769646 开始。主包和 arm64 分包展开 3,118 个文件，缓存另有 174 个去重 Unity 容器。匹配同版本 IL2CPP 后定位 FishBehaviour，确认游动状态、方向时限、搏鱼范围及深度限制、限角速度四元数转向。鱼动画共用状态机，鲟鱼和大型鲈鱼的原包覆写分别引用八字游、左向上绕片段。场景实配数值、每帧世界轨迹及各玩法实际触发仍待实播。独立研究档案在 `D:/GameRip/fishingblitz/20261202/Fishing_Blitz_资源与游动分析.md`。


### 逐动作曲线复核

本地 307 个动画对象逐项解析，涉及 247 个独立片段名。151 个鱼体及其他上钩生物动作对象按 107 个名称索引。常见鱼骨架的锚点骨控制局部路线，COG 骨独立写姿态，脊椎、左右胸鳍和尾部再各自动作。原包左右螺旋上游的 COG 局部 Y 分别累计约 +720° 和 −720°。缓存魟鱼滚转局部 X 累计 −360°，查到在相应控制器两个待机槽引用。按 serialized file/PathID 解析 1,549 条覆写引用，15 条界面引用缺解析目标。范围限原包和本地缓存，世界轨迹与实际触发时机待实播。证据在 `D:/GameRip/fishingblitz/20261202/Fishing_Blitz_动作曲线详查.md` 与 `Fishing_Blitz_动作逐项索引.md`。


## 2026-12-02 平静巡游、追击和逃逸

用户认可现有方向控制，希望大部分时间平稳，只在适当动作中加强侧倾。三维页加入三种自主行为。追击时根据移动目标的位置和速度预判截追；逃逸时避开接近的威胁点，脱离后减速并回到平静巡游。按实际横向负荷触发侧倾，轻微修正保留平直姿态，手动滚转独立。

固定种子下，中华匙吻鲟的 60 秒平静巡游约 92.5% 的时间侧倾绝对值低于 5°；追击峰值约 32.7°，一次逃逸峰值约 36.8°。属于图鉴自制行为与测量。方法见 `_game_assets/docs/acefishing_巡游追击与逃逸_20261202.md`；回归结果、页面检查、归档和示例在 `D:/GameRip/acefishing/logs/swim_modes_20261202/`。


### Fishing Blitz! 本地展示页

建成独立本地鱼库与动作图谱。18 个钓场 414 条渔获项目读取本机既有简中译稿，另有 107 个动作可看局部轨迹。Album 收藏界面已定位构建场景 72、收藏相机和列表；独立水底布景来源未核准，原版画面在游戏查看。制作与验收在 D:/GameRip/fishingblitz/20261202/Blitz_展示页制作记录.md。

### Fishing Blitz! 原版 Album 水下加载链

沿 3.03.00 原包选鱼回调确认 setEnvironment → LoadLocation → LoadLocationScenes → loadBelowWaterScene。水底随钓场切换。安特湖实际水下是 level14，地面、远景、岩石和植被网格在 sharedassets14.assets，水面网格在 sharedassets13.assets。五个其他钓场在本地缓存中定位到原版水下场景。模拟器的 3.02.04 原包停在联网图标，实际渲染待核实。网页增加本地 GLB 查看器，支持转动、缩放、播放内嵌动作，测试用独立几何验证。完整证据见 D:/GameRip/fishingblitz/20261202/Album_原版场景加载追踪.md。
