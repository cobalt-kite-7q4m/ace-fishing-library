"""Curate the archive entrance while leaving the served resource tree intact."""
from pathlib import Path
import hashlib,json,re,shutil,sys
sys.stdout.reconfigure(encoding='utf-8')
BASE=Path(__file__).resolve().parents[1]
ARCH=Path('C:/Users/LOCAL_USER/Desktop/ai大学习/钓鱼游戏资源收集/04_钓鱼发烧友')
PACK=BASE/'packs/acefishing';LOG=Path('D:/GameRip/acefishing/logs/organization_20261031')
OTHER=BASE.parent/'.workbuddy/memory'
assert 'set PORT=8800' in (PACK/'启动图鉴.bat').read_text('utf-8')
assert (ARCH/'交接包/历史版本/2026-10-31整理前/资源清单.md').is_file()
source_moves=json.loads((LOG/'moved_files.json').read_text('utf-8-sig'))
for r in source_moves:
    target=Path(r['target']).resolve()
    assert target.is_relative_to(ARCH.resolve()) and not Path(r['source']).exists()
    assert hashlib.sha256(target.read_bytes()).hexdigest().upper()==r['sha256']
shutil.copy2(LOG/'moved_files.json',ARCH/'核验记录/整理移动清单_2026-10-31.json')
launcher='@echo off\r\nchcp 65001 >nul\r\nrem Reuse the existing project server and browser launcher.\r\ncall "'+str(PACK/'启动图鉴.bat')+'"\r\n'
(ARCH/'启动图鉴.bat').write_bytes(launcher.encode('utf-8'))
summary='''# 钓鱼发烧友 · 当前资源清单

整理日期：2026-10-31。项目介绍与启动方法见 [README](README.md)。原来混有多轮进展的长版清单原样保存在 [整理前历史版本](交接包/历史版本/2026-10-31整理前/资源清单.md)，本页只列当前入口与成果。

<!-- SCAN-SUMMARY:BEGIN -->
待交付前实扫更新。
<!-- SCAN-SUMMARY:END -->

## 使用与下载

- 本目录双击 `启动图鉴.bat`；当前启动器默认 [8800 图鉴总览](http://127.0.0.1:8800/index.html)，需 Python 3。
- [场景预览及独立包入口](场景资源_入口.md)。完整场景 ZIP 保留原相对结构，含运行依赖；默认启动端口 8792。
- [去重中英韩名字核对稿](钓鱼发烧友_鱼名清单_中英韩.md)：803 中文名、687 项韩文；英文尚缺，韩文缺 116 项。
- 图鉴目录内 `鱼类清单.csv` 为 816 行、17 列；目录 JSON 与模型保持对应，没有为整理新增表格列。

## 实际位置

- 成品：`C:/Users/LOCAL_USER/Desktop/ai大学习/blender一号基地！/_game_assets/packs/acefishing/`。
- 鱼模型：成品内 `fish/`；目录与剧情：`pages/`、`catalog.json`、`story.json`、`npc/`；运行依赖：`_lib/`。
- 场景：成品内 `scenes/`（106 场景/85 船静态 GLB、606 PNG、51 相关原包、8 音频、来源清单与完整 ZIP）；动态装配在 `scenes/assembled/`。
- 权威进展与专题：工作区 `docs/acefishing_进展.md` 及同前缀专题文档。
- 原始抽取稿：工作区 `research/`；脚本：`scripts/ac_*.py` 与 `_ac_*.py`；验收报告/截图：`glb_verify/`。
- 原包、真机快照、代码研究与日志：`D:/GameRip/acefishing/`。

## 核实边界

已取得资源的入库完整性，不等于当前线上资源完整；文件与网页回归通过，不等于逐条实机视觉一致。

黑蝾螈正确皮肤、完整英韩原文、高级长度评级与世界纪录、现代鱼跳跃水花、完整 Noise/Trail/环境光与后处理等继续保留待核实。场景水面/昼夜/原机位及手动水平查看已有成果，不再记为完全未处理。详细待办见 [07](交接包/07_未解决与后续路线.md)。

核验记录集中于 [核验记录/](核验记录/README.md)，历史文档中的旧顶层文件名也在该目录查找。`packs/acefishing/` 内部结构未移动。
'''
(ARCH/'资源清单.md').write_text(summary,'utf-8')
overview='''# 00 · 当前交接总览

更新：2026-10-31。目标是可追溯的游戏资源档案与浏览站；阶段成果可用，完整实机还原仍未完成。

先读 [项目 README](../README.md) 与 [当前资源清单](../资源清单.md)，最新实扫在 [核验记录](../核验记录/README.md)。最新研究结论以工作区 `docs/acefishing_进展.md` 和对应源证据为准。旧版接手说明已完整备份到 [历史版本](历史版本/2026-10-31整理前/00_交接总览.md)。

## 现在有什么

- 816 鱼模型、816 条资源清单、16 模型分册及 1 剧情页，9 鱼/80 发射器的粒子预览，12 枚可下载原图印章。
- 106 场景和 85 船的静态导出；73 场景装配、72 个匹配船、67 项原生动画；已接入已证水面、昼夜、直射光、部分粒子和原机位手动水平查看。
- 完整场景 ZIP 有独立 HTTP 加载核验；图鉴与场景仍保留运行/实机对照边界。
- 去重名单为 803 中文原文名、687 项韩文；英文尚缺，韩文还缺 116 项，三语未全。

## 打开与目录

本项目顶层 `启动图鉴.bat` 调用成品中的现有启动器，默认服务 `http://127.0.0.1:8800/`，需 Python 3；模型通过 HTTP 加载。

成品路径：`C:/Users/LOCAL_USER/Desktop/ai大学习/blender一号基地！/_game_assets/packs/acefishing/`。不要移动内部 fish/pages/_lib/scenes 的相对结构。源材料与日志在 `D:/GameRip/acefishing/`。大体积资源未因本次整理迁入交接目录。

## 接手顺序

1. 读 `AGENTS.md`、`06_踩坑与禁忌.md` 和权威进展的最新记录。
2. 通过 `02_资源全索引.md` 找文件，通过 `07_未解决与后续路线.md` 选择待办。
3. 技术手册、脚本索引和历史日志保留其原时间背景；旧“仅25%”“后期地图全缺”“新版代码完全未取得”等判断已被后续进展取代，不再作为当前结论。
4. 以源表、typetree、字表与已解读代码为依据，区分游戏原值、网页查看策略和未核实推断。不得拿其他钓鱼游戏的参数替代本线。
5. 交付后用现有 `_ac_resource_scan.py --date YYYY-MM-DD` 更新核验记录和文件清单。历史 JSON 保留，不能以新结果覆盖旧日期。
'''
(ARCH/'交接包/00_交接总览.md').write_text(overview,'utf-8')
pending='''# 07 · 当前未完成项与后续路线

更新：2026-10-31。已被后续工作解决的旧判断不再列作当前缺口。整理前文档原样保存在 [历史版本](历史版本/2026-10-31整理前/07_未解决与后续路线.md)，完整过程在权威进展。

## 仍需取得的材料

- **黑色蝾螈正确皮肤**：已证源包正式材质错引鲨鱼图，网页与源图一致；已取得范围内仍未确认正确图，现代运行时是否换材质/另下资源未证。不能用染色、自绘或借粉色皮肤充作修复。
- **英文与完整韩文名字**：名单已有 803 中文原文名、687 项韩文，英文 0、韩文缺 116。已定位 font2/font3 文件及校验线索，完整文件尚缺；不能拿网格英文名或自行翻译补齐。
- **高级长度评级及世界纪录**：D–SSS 目前为旧版代码映射参考；更高级区间、SSSR 启用及现版完整规则仍待证。世界纪录需可信服务器/赛季/查询时点，个人纪录不能替代。用户已表示暂不能连接手机、先保留待核实。

## 仍需还原或对照的行为

- 鱼原始 XYZ 位移及全局动画切换已有修复；现代入水/出水水花的触发与覆盖规则仍待核实，不能拿旧 Mono 常量直接充当前游戏采用值。
- 鱼特效：0757 有效 Noise、0778 Trail 等边界仍未完整还原。0787 两组有效强度为 0 的 Noise 不应制造随机运动。
- 场景：水面、昼夜、直射光、原机位、手动水平查看及已证粒子行为已有成果；7 Noise、3 Trail、2 组 billboard XY 旋转和 1 组拉伸边界仍待证。
- 环境 SH/探针、完整天气、HDR/后处理和部分状态控制器尚未齐全。裂缝天空选择已追到当次词条 skyID 调用，具体某次服务器选择未取得。
- 自动追鱼全流程、动态俯仰/缩放/震动及逐场景/逐鱼实机视觉对照仍未验收。网页手动视角不冒充自动钓鱼流程。

## 下一阶段的证据入口

先读 `docs/acefishing_进展.md` 最新记录，再按专题进入黑蝾螈、名字核对、长度评级或场景文档；原始材料/失败记录/备份在 `D:/GameRip/acefishing/logs/`。另一个代码解读工作线的既有产物可以只读核对，不凭未解码内容推定事实。

“只覆盖25%”“后期地图尚无资源”“jump完全未处理”“场景打光完全未做”“现代代码完全未取得”均不是当前状态。当前是阶段成果可用且保留以上具体缺口，不能改写为所有资源、所有行为已经完整还原。
'''
(ARCH/'交接包/07_未解决与后续路线.md').write_text(pending,'utf-8')
p=ARCH/'场景资源_入口.md';t=p.read_text('utf-8').replace('127.0.0.1:8791','127.0.0.1:8800')
t=t.replace('# 钓鱼发烧友 · 当前场景资源','# 钓鱼发烧友 · 当前场景资源\n\n先在本目录双击 `启动图鉴.bat`（默认8800，需Python）。[返回项目介绍](README.md)。')
p.write_text(t,'utf-8')
# Keep historical notes intact while making their time scope clear at entry.
for name in ['03_技术成果手册.md','04_脚本工具索引.md','05_表格与配置表索引.md','08_尾焰特效专章.md']:
    p=ARCH/'交接包'/name;t=p.read_text('utf-8')
    marker='> 阅读提示（2026-10-31）'
    if marker not in t:
        first,rest=t.split('\n',1)
        p.write_text(first+'\n\n'+marker+'：本篇保留编写时的技术背景；当前成果、数量和缺口先看 [README](../README.md)、[当前待办](07_未解决与后续路线.md) 和权威进展。旧结论不覆盖后续实证记录。\n'+rest,'utf-8')
guide=ARCH/'AGENTS.md';t=guide.read_text('utf-8')
t=t.replace('每次交付 → 重跑 `资源核验_*.json` 里的实扫脚本，更新文件清单','每次交付 → 重跑 `核验记录/资源核验_*.json` 里的实扫脚本，更新文件清单；按交付日期另存，历史记录保留')
guide.write_text(t,'utf-8')
entry='''

## 2026-10-31：阶段整理与项目 README

- 用户确认阶段性收尾，要求整理文件夹并制作介绍README。顶层新增README和调用既有启动器的启动图鉴.bat；README包含当前鱼库/场景成果、启动/下载、目录地图、来源边界和待办。实际启动器默认8800；旧8791为此前显式服务端口，场景入口改用8800。没有修改站内文件或运行参数。
- 四份2026-10-28/29核验JSON集中移入核验记录/，逐文件移动前后SHA256一致；原包、模型站、场景ZIP和已交付名单路径均未移动。移动清单在核验记录/整理移动清单_2026-10-31.json和logs/organization_20261031/moved_files.json。
- 原资源清单、00交接总览、07待办及场景入口先原样备份到交接包/历史版本/2026-10-31整理前/。当前清单/00/07改成现状入口，避免“仅25%/后期地图缺/jump未处理/现版代码未取得”等旧判断继续误导；历史技术文档加时间背景提示，原技术正文保留。
- 实扫脚本改为支持--date YYYY-MM-DD，并在核验记录/生成当次资源核验和模型SHA256；保留10-28比对基线与10-29历史结果。其原模型、目录、粒子、场景/ZIP来源校验断言仍保留。最新数量以核验记录/资源核验_2026-10-31.json为准；既有浏览器报告属于此前回归，本次整理不冒称重新做了全部视觉检查。
- 阶段成果可用不等于完整实机复刻。黑皮肤、完整外语名字、高级评级/纪录、现代鱼水花、完整粒子/环境光/天气/后处理/自动追鱼及实机一致性仍待证。现版代码已有可读产物，场景装配/昼夜/原机位/水平查看已有成果，不回退成完全未取得或未处理。
- 整理日志：D:/GameRip/acefishing/logs/organization_20261031/；介绍入口：04_钓鱼发烧友/README.md。
'''
authority=BASE/'docs/acefishing_进展.md'
def append(p):
    t=p.read_text('utf-8') if p.exists() else '# 2026-10-31 · 钓鱼发烧友\n'
    if '## 2026-10-31：阶段整理与项目 README' not in t:p.write_text(t+entry,'utf-8')
append(authority)
for folder in [ARCH/'memory',OTHER]:
    for name in ['2026-10-31.md','ACEFISHING_线索总览.md']:append(folder/name)
for p in [ARCH/'MEMORY.md',OTHER/'MEMORY.md']:append(p)
(LOG/'整理记录.md').write_text(entry,'utf-8')
print(json.dumps({'movedHistoricalRecords':len(source_moves),'README':str(ARCH/'README.md'),'siteTreeMoved':False},ensure_ascii=False))
