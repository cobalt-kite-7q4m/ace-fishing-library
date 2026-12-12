"""Record and package the source-based scene assembly after successful checks."""
from pathlib import Path
import json,re,shutil,sys
from ac_scene_inventory import BASE,OUT,write_json,digest
from ac_scene_delivery import append_once,main as package_collection

sys.stdout.reconfigure(encoding='utf-8')
ARCH=Path('C:/Users/LOCAL_USER/Desktop/ai大学习/钓鱼游戏资源收集/04_钓鱼发烧友')
LOG=Path('D:/GameRip/acefishing/logs/scene_restore_20261029')
DEST=OUT/'assembled'


def main():
    if (DEST/'atmosphere.json').exists():
        from ac_scene_atmosphere_delivery import main as current_delivery
        return current_delivery()
    m=json.loads((DEST/'manifest.json').read_text('utf-8'))
    qa=json.loads((BASE/'glb_verify/scene_restore_20261029/assembly_checks.json').read_text('utf-8'))
    browser=json.loads((BASE/'glb_verify/scene_restore_20261029/browser_checks.json').read_text('utf-8'))
    assert qa['status']==browser['status']=='passed' and not browser['pageErrors']
    assert len(m['entries'])==73 and len(browser['models'])==8
    interpretation='MapData.m7 is m_strFileName in the acquired 10.3.1 code; InGameProc.LoadingWaterReq uses it to load the scene. Special-mode environment overrides remain under audit.'
    catalog=json.loads((OUT/'catalog.json').read_text('utf-8'));catalog['mappingInterpretation']=interpretation
    catalog['sceneSelectionEvidence']={'version':'acquired 10.3.1 native code','constructorRva':'0x338b5bc',
        'jsonField':'m7','fieldOffset':'0x20','field':'__strFileName','loadingGetterCallRva':'0x13202c0'}
    write_json(OUT/'catalog.json',catalog)
    evidence_dir=DEST/'evidence';evidence_dir.mkdir(parents=True,exist_ok=True)
    native=json.loads((LOG/'native/scene_methods.json').read_text('utf-8'))
    selected=[r for r in native if r['name'] in ['LoadingWaterReq','<LoadingWaterReq>b__106_0','SetSky','SetBoat','<SetBoat>b__139_0',
        'InitCamera','.cctor','RemapSpriteUV','AnimateSpriteTexture','SetPyramidEffect','<LoadingWaterReq>b__108_0'] or r['start']=='0x338b5bc']
    selected=[json.loads(json.dumps(r)) for r in selected]
    for r in selected:
        p=Path(r['disassembly']);shutil.copy2(p,evidence_dir/p.name);r['disassembly']=p.name
    write_json(evidence_dir/'current_native_methods.json',{'source':'Acquired 10.3.1 native image and decoded metadata; no game modification',
        'imageSha256':m['nativeEvidence']['imageSha256'],'methods':selected})
    counts={'scenes':len(m['entries']),'withBoat':sum(bool(r['boat']) for r in m['entries']),
        'sourceEmitters':sum(r['emitters'] for r in m['entries']),'animations':qa['checks']['animations']}
    doc='''# 钓鱼发烧友 · 场景装配还原（2026-10-29）

本轮把原始岸景、天空、水面和船装入同一场景，新增 `scenes/assembled/index.html`。原始资源检查页与191个静态GLB继续保留；两种用途分开标明。

## 已实现

- 73个表内场景完成装配，其中72个有可证同名或原代码规则指定的船；67个原生动画已导出并接入播放，保留原位移与旋转。未给 `M_0014_05` 虚构船。
- 水面接入原 `tex_wave001…004` 序列：各类型的纹理张数、格数、帧率、尺寸比均取自现版加载回调。使用原始网格及UV，按原SpriteTexObject的方向逐格播放。不是新画水纹。
- 天空绑定原Sky包贴图。下拉用于检查原素材，尚不代表完整昼夜玩法切换。
- 相机采用现版 MainCamObject.InitCamera 的初始化值：位置(0,4,0)、Unity欧拉角(30,0,0)、FOV60。原包PlayerSettings默认窗口为640×960，因此网页采用该默认竖屏比例；原包同时指定设备原生分辨率，不能把640×960称为所有实机固定分辨率。
- 清除网页自动取景包装层的偏移，同时同步目标矩阵；没有通过挪动模型补画面。另有“自由检查”和“低头检查船”，后者从原船几何包围盒计算观察方向，是检查功能，不冒充游戏的另一相机常量。
- 14-1的倒悬金字塔在原 `tex_sky_014_01_002_RGB/Alpha` 岸景图集中，已正确显示；草编船 `Bo_0014_01`、水面和环境粒子同场。
- 原名 `Black_Holl` 的带亮环黑洞位于 `M_8100` 蜃景海峡包，已与悬浮金字塔、石柱一起接入。`MirageStraitGameProc.SetPyramidEffect` 的原生代码按阶段≤20、21–40、≥41只启用三组原节点中的一组，网页按相同边界切换，未把三组同时叠上去。该素材是否就是用户提到的另一个星球仍可继续核对，没有将它改称土星。
- 装配清单中共131个来源发射器定义（含互斥阶段组），支持的基础billboard粒子按源寿命、发射率、尺寸、颜色、旋转及混合/深度状态绘制。发射器总数不等于同一时刻全部开启数。

## 现版证据

原生代码已经取得，读取的是本线10.3.1已有恢复产物；未修改另一条代码分析线。`assembled/evidence/`保存与本轮相关的带元数据标注汇编，清单记源镜像SHA256；完整研究日志在 `D:/GameRip/acefishing/logs/scene_restore_20261029/`。

- MapData构造函数0x338b5bc把m7经BCache.Get写到对象+0x20，即声明中的__strFileName；InGameProc.LoadingWaterReq在0x13202c0调用get_m_strFileName。这次将首轮“仅名称匹配、现代语义待查”更新为该加载字段已证。
- 水面加载回调0x1327950、SpriteTexObject.RemapSpriteUV 0x1be10d4与AnimateSpriteTexture 0x1be0e68，给出帧序列设置和UV/偏移方向。四套设置分别为3张4×4/30fps、1张5×5/30fps、4张4×4/33fps、1张5×5/30fps；5×5使用408/2048或204/1024的原始比值，不擅自改成精确1/5。
- 天空SetSky 0x132123c指定msh_all_sky001与Custom/WC_Sky；MainCamObject.InitCamera 0x3f928dc和MapEnvData静态构造0x478d184给出初始化相机。
- MirageStraitGameProc的加载回调0x19ef198按名查找feb_pyramid_01/02/03；SetPyramidEffect 0x19ee230的比较值为20和41，并逐组SmartActive。

## 仍需区分的边界

水面与天空当前以未打光原图核对动态赋图，船仍使用网页材质预览。现版VertexLit/WC_Sky完整光照、Gamma、后处理没有逐指令迁移，不能把网页显示材质的无光照系数当游戏采用值。

基础粒子使用源参数；完整形状方向、随机序列、仿真空间与缩放边界、Noise、Trail、碰撞、部分UV动画及非billboard渲染模式尚未逐项还原。未用自定随机噪声冒充这些模块。引擎形状语义核对参考[Unity官方Shape说明](https://learn.unity.com/tutorial/particle-system-shape-2019-3)，它只解释引擎语义，不提供本游戏参数。

完整昼夜光照/可见性过渡、水面网格形变及天气流程仍待接入。天空原图选择不是完成这些流程的声明。网页随机序列不对应某次实机的autoRandomSeed结果。

## 验证与文件

73场景、1349节点、810个网格部分、475份内嵌图、73组水面UV和67个动画经源数据核验；节点世界矩阵最大误差0。8个代表场景通过浏览器检查，包括水面推进、船、暂停/继续、天空换图、原始相机、自由/低头检查、三组互斥景物及窄屏。页面脚本错误0。

这些是原始数据与网页运行检查，尚非逐场景实机画面对照验收。

- 入口：`packs/acefishing/scenes/assembled/index.html`；首选 `#M_0014_01` 和 `#M_8100_07`。
- GLB、场景参数、证据：`assembled/glb/`、`assembled/data/`、`assembled/evidence/`、`assembled/manifest.json`。
- GLB含已绑定的首帧纹理与原生动画；水面序列及环境粒子由同目录runtime.js驱动，不能称单个GLB已经包含全部运行时效果。
- 完整场景ZIP含原包、导出物、网页和运行依赖；不改816个鱼GLB、catalog、17列CSV或booster.js。
- 独立使用：完整解压ZIP，保留根目录的 `scenes/` 与 `_lib/` 结构，双击 `start_scene.bat`。也可在解压根目录运行 `python serve.py 8792`，浏览 `http://127.0.0.1:8792/`。需本机Python；网页通过HTTP加载，不能直接双击HTML代替服务。
- 脚本：ac_scene_assemble.py、ac_scene_assembly_verify.py、_ac_scene_assembly_browser_verify.py、ac_scene_restore_delivery.py。报告和截图在 `glb_verify/scene_restore_20261029/`。
'''
    assert counts=={'scenes':73,'withBoat':72,'sourceEmitters':131,'animations':67},counts
    (DEST/'README.md').write_text(doc,'utf-8');document=BASE/'docs/acefishing_场景装配还原_20261029.md';document.write_text(doc,'utf-8')
    old=(OUT/'README.md').read_text('utf-8')
    old=old.replace('单独解压后的原包/模型/图片可直接使用；网页需放回既有 `acefishing/scenes/` 目录或从图鉴服务打开。',
        '完整解压ZIP后运行根目录 `start_scene.bat`，或在根目录运行 `python serve.py 8792` 后浏览 `http://127.0.0.1:8792/`。需本机Python；保留 `scenes/` 与 `_lib/` 的相对结构。原包/模型/图片也可单独使用。')
    old=old.replace('这只是名称匹配，**现代运行时选图逻辑尚未证实**。','首轮只记名称匹配；本轮现版代码已证m7为场景文件名，见下节场景装配。特殊玩法环境覆盖仍分别核对。')
    if '## 继续：场景装配' not in old:old+='\n\n## 继续：场景装配\n\n73个场景现有水面序列、天空、对应船与基础环境粒子的装配预览。14-1倒悬金字塔及蜃景海峡三组亮环黑洞/金字塔已接入。入口 `assembled/index.html`，完整证据和限制见 `assembled/README.md`。原始检查页仍保留静态预置体，不与装配还原混同。\n'
    (OUT/'README.md').write_text(old,'utf-8')
    panel='''<div class="stampbox" id="sceneCollection">
  <h2><a href="scenes/assembled/index.html#M_0014_01">场景装配：水面、天空与船 →</a></h2>
  <p>73 个场景装配 · 14-1 倒悬金字塔 · 蜃景海峡亮环黑洞。<a href="scenes/index.html">原始资源检查与完整下载</a>；光照、部分粒子模块及完整实机对照仍待核实。</p>
</div>'''
    home=BASE/'packs/acefishing/index.html';text=home.read_text('utf-8');backup=LOG/'backup/index.html';backup.parent.mkdir(parents=True,exist_ok=True)
    if not backup.exists():shutil.copy2(home,backup)
    text,n=re.subn(r'<div class="stampbox" id="sceneCollection">[\s\S]*?</div>',lambda _:panel,text,count=1);assert n==1;home.write_text(text,'utf-8')
    gen=BASE/'scripts/ac_split_pages.py';text=gen.read_text('utf-8');backup=LOG/'backup/ac_split_pages.py'
    if not backup.exists():shutil.copy2(gen,backup)
    start=text.index('SCENEBOX = ');end=text.index('\n\nSTAMPBOX',start);text=text[:start]+'SCENEBOX = '+repr(panel)+text[end:];gen.write_text(text,'utf-8')
    heading='## 2026-10-29：现版场景装配、水面天空船与蜃景阶段景物'
    entry='''- 已取得本线现版原生代码，直接读既有恢复产物，未修改另一代码分析线。MapData.m7→对象+0x20(__strFileName)，LoadingWaterReq调用get_m_strFileName已证；更新首轮仅同名匹配的待查结论。
- assembled/新增73场景装配，72个匹配原船、67个原生动画、131个源发射器定义（含互斥组）。水面使用源tex_wave001…004、源格数/帧率/尺寸比；天空绑定源Sky图；相机位置(0,4,0)、Unity旋转(30,0,0)、FOV60均来自现版代码，竖屏比例参考PlayerSettings默认640×960，不当固定实机分辨率。
- 14-1倒悬金字塔在原tex_sky_014_01_002岸景图集，已与草编船Bo_0014_01、动态水面及基础粒子同场。修正网页自动居中包装层的残余矩阵偏移，未挪模型凑图。
- 带亮环黑洞原名Black_Holl，在M_8100蜃景海峡；现版SetPyramidEffect按≤20、21–40、≥41互斥启用feb_pyramid_01/02/03，已按源规则接入三组黑洞/悬浮金字塔/石柱。是否另有用户所说的星球景物仍可继续核对，未将黑洞冒称土星或混用装备ring特效。
- 源数值/像素/动画核验：73场景、1349节点（世界矩阵误差0）、810网格部分、475内嵌图、73水面UV、67动画。8代表场景的浏览器水面/船/暂停/天空/相机/三组互斥景物/窄屏检查通过，脚本错误0；不等于逐场景实机视觉一致。
- 水面天空显示的是无光照原图绑定，网页显示材质系数不当游戏采用值；VertexLit/WC_Sky完整光照、Gamma/后处理、昼夜可见性、天气、水面网格形变、完整粒子形状/空间/Noise/Trail/碰撞等仍待核实。M_0014_05无可证对应船，未虚构替船。原始191静态GLB与816鱼GLB/catalog/17列CSV/booster未改。
- 成品入口scenes/assembled/index.html，数据与当前代码摘录在assembled/data、evidence；完整ZIP更新并附运行依赖。详见docs/acefishing_场景装配还原_20261029.md；日志D:/GameRip/acefishing/logs/scene_restore_20261029/；截图和报告glb_verify/scene_restore_20261029/。'''
    append_once(BASE/'docs/acefishing_进展.md',heading,entry)
    for p in [ARCH/'memory/2026-10-29.md',ARCH/'memory/ACEFISHING_线索总览.md',ARCH/'MEMORY.md',ARCH/'资源清单.md',ARCH/'交接包/02_资源全索引.md']:
        append_once(p,heading,entry)
    (LOG/'本轮记录.md').write_text(doc,'utf-8')
    write_json(LOG/'restoration_counts.json',counts)
    package_collection()
    (ARCH/'场景资源_入口.md').write_text('# 钓鱼发烧友 · 场景资源\n\n'
        '[14-1：倒悬金字塔、水面与草编船](http://127.0.0.1:8791/scenes/assembled/index.html#M_0014_01)\n\n'
        '[蜃景海峡：亮环黑洞与三组阶段景物](http://127.0.0.1:8791/scenes/assembled/index.html#M_8100_07)\n\n'
        '[原始资源检查](http://127.0.0.1:8791/scenes/index.html)\n\n'
        '[完整场景ZIP](<'+str(OUT/'acefishing-scenes.zip').replace('\\','/')+'>)\n\n'
        '[当前证据与未核实项](<'+str(document).replace('\\','/')+'>)\n','utf-8')
    print(json.dumps(counts,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
