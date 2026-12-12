"""Record this round's verified changes and unresolved issues in both handoff sets."""
from pathlib import Path
BASE=Path(__file__).resolve().parents[1]
ARCH=Path('C:/Users/LOCAL_USER/Desktop/ai大学习/钓鱼游戏资源收集/04_钓鱼发烧友')
LOG=Path('D:/GameRip/acefishing/logs/stamps_20261029')
block='''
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
'''
progress=BASE/'docs/acefishing_进展.md'
if '## 2026-10-29：印章勘误' not in progress.read_text('utf-8'):
    with progress.open('a',encoding='utf-8') as f:f.write('\n'+block)
(BASE/'docs/acefishing_印章与遗留核对_20261029.md').write_text('# 印章与遗留核对\n'+block+'''

引擎语义来源：[Unity Noise module](https://docs.unity3d.com/2021.3/Documentation/Manual/PartSysNoiseModule.html)、[Unity Trails module](https://docs.unity3d.com/2021.3/Documentation/Manual/PartSysTrailsModule.html)。Noise官方说明为基于Curl/Perlin的场；Trail World Space/Lifetime/Size Affects Width有各自语义，不能按名称臆造。
''','utf-8')
(LOG/'修复记录.md').write_text('# 2026-10-29 修复记录\n'+block,'utf-8')
memory_roots=[ARCH/'memory',BASE.parent/'.workbuddy/memory']
for root in memory_roots:
    root.mkdir(parents=True,exist_ok=True)
    for p in [root/'2026-10-29.md',root/'ACEFISHING_线索总览.md']:
        old=p.read_text('utf-8') if p.exists() else '# 2026-10-29\n'
        if '## 2026-10-29：印章勘误' not in old:p.write_text(old+'\n'+block,'utf-8')
for p in [ARCH/'MEMORY.md',BASE.parent/'.workbuddy/memory/MEMORY.md']:
    old=p.read_text('utf-8') if p.exists() else ''
    if '## 2026-10-29：印章勘误' not in old:p.write_text(old+'\n'+block,'utf-8')
pitfall=ARCH/'交接包/06_踩坑与禁忌.md';old=pitfall.read_text('utf-8')
note='''
## 2026-10-29 优先勘误

- SPECIAL FISH结算章按星级>3；不是深海裂缝分类，也不是同名GameData.IsSpecialFish类型判定。允许与身份章并存；不要把BIG FISH/NEW RECORD挂成固定鱼种分类。
- 0787两组Noise有效强度为0，不要取minScalar或关闭的Y/Z残留制造抖动。0757有效Noise、0778 Trail仍待核实，不得写成全部粒子已还原。
- 0428棕色FBX默认材质不是正式prefab材质；仍没有正确黑皮肤。网页明确待核实，不得拿默认棕色/粉色/自绘图充修复。
'''
if '## 2026-10-29 优先勘误' not in old:pitfall.write_text(old+note,'utf-8')
print('progress, source log, two memory sets, and handoff pitfalls updated')
