"""Deliver the checked scene lighting/day-night and particle corrections."""
from pathlib import Path
import collections,json,re,shutil,sys
from ac_scene_inventory import BASE,OUT,write_json,digest
from ac_scene_delivery import append_once,main as package_collection

sys.stdout.reconfigure(encoding='utf-8')
ARCH=Path('C:/Users/LOCAL_USER/Desktop/ai大学习/钓鱼游戏资源收集/04_钓鱼发烧友')
LOG=Path('D:/GameRip/acefishing/logs/scene_atmosphere_20261029')
DEST=OUT/'assembled'


def main():
    qa=json.loads((LOG/'checks.json').read_text('utf-8'))
    source=json.loads((BASE/'glb_verify/scene_restore_20261029/assembly_checks.json').read_text('utf-8'))
    browser=json.loads((BASE/'glb_verify/scene_restore_20261029/browser_checks.json').read_text('utf-8'))
    assert qa['status']==source['status']==browser['status']=='passed'
    assert len(qa['models'])==10 and len(qa['continuousVariants'])==3 and not qa['pageErrors']
    assert qa['transition']['end']['phase']['state']==5
    for name,expected in qa['codeHashes'].items():assert digest((DEST/name).read_bytes())==expected,name
    manifest=json.loads((DEST/'manifest.json').read_text('utf-8'))
    inventory=json.loads((LOG/'particle_inventory_final.json').read_text('utf-8'))
    pending=collections.Counter(k for row in inventory for k in row['pending'])
    assert len(manifest['entries'])==73 and sum(r['emitters'] for r in manifest['entries'])==132
    doc='''# 钓鱼发烧友：昼夜、直射光与场景粒子修正（2026-10-29）

本轮继续使用已取得的10.3.1原生代码、2021.3.57f2资源和APK着色器。修复M_8100_07闪帧与一批共用粒子问题，接入已核实的昼夜状态和着色器项。**仍不是全部效果或逐场景实机一致性验收。**

## 已接入的昼夜和材质

普通钓场按现版DayNightCycle的时段边界1200、1210、2400、2410、3590、3600秒检查一小时循环；三段过渡均为原代码10秒。地图页偏移的原式为((nSelMapPage % MapMax)×15 %60)×60秒；网页普通钓场使用与显示资源对应的常规地图页上下文。未捕获某次玩家切场的历史状态及异步加载时序，不能据此声称所有入场边界逐帧相同。天空从原有可选贴图中按代码规则选择；9章与13-3的指定白昼图规则保留。

主方向光旋转(33,0,0)，三个时段颜色和强度直接取MapEnvData静态构造及其元数据初始化数组。强度为1.7000000476837158、4、7；没有用网页滑杆拟定参数。水面移植已证太阳直射项，岸景按原代码切换RGB_A_VertexLit并乘原灯光颜色。**原水面着色器的环境SH项尚未取得运行时值，当前未填自定环境光系数。**

天空按WC_Sky的_MainTex、_Texture2、_Blend在Gamma空间插值；PlayerSettings.m_ActiveColorSpace=0已证。相关显示材质绕过预览器环境贴图和色调映射；原Unlit/Texture、Custom/Texture、RGB_A使用相应原图方程。Mobile/Diffuse接入原直射光项，完整光照探针/环境项仍列待查。

DayNightMapObject原控制的feb_dayobj、feb_nightobj及两类_vt节点按原状态边界显隐；原本关闭但由该脚本管理的几何保留为运行时可控。VT直接子节点的Renderer会改用WC_AlphaVertexLit，包含ParticleSystemRenderer；泛型元数据的类型参数已核实为Renderer。allday中材质名以Blend开头者采用代码捕获的startColor.maxColor作颜色乘数，未把每颗粒子的随机色当该常量。

水面接入APK ResourceManager的msh_wave000…004，按原12状态索引切换。UV首格仍是原SpriteTexObject重映射后的ratio×(1-v)，然后逐帧偏移；修正了本轮检查中发现的重复V偏移，未改成整数1/5。月亮位置的随机范围、移动速率、Z=14与淡入淡出累计逻辑也取自DayNightMapObject相关方法；网页随机结果不对应某次设备自动随机种子。

蜃景海峡InitForMirageStrait固定黄昏，鱼神InitForGodFishMode进入夜间，已按现版入口设置。深海裂缝InitForDeepSea的玩法入场时段链仍未核实：默认明确保留装配检查初态，手动昼夜选项只检查已经核实的状态，不把普通钓场时钟套成裂缝采用规则。

## 粒子修正及原始依据

- M_8100_07的多组金字塔原发射形状缩放为(0,0,0)。旧网页把零通过“或1”变成1，使重生位置乱跳；现保留零值。发射调度按源速率积分并在每个出生时刻处理容量，修正单粒子上限在寿命交界的空帧。
- 发射器绑定到实际动画节点；区分Local=0和World=1仿真。补源Box/Sphere/Cone的基础形状、源形状旋转、世界/本地方向、力、源重力乘积、此批资源中dampen=1且drag=0的硬限速、速度/角速度Hermite积分、ColorBySpeed及表内UV动画。未将这些数值当作可任意修改的采用值。力与限速的网页积分属于数值实现，不能据此认定Unity内部每一步完全相同。
- 源零缩放平面不能求逆TRS来换算方向；修正为使用原层级四元数方向，避免0×奇异逆矩阵产生NaN。完整层级/缩放边界仍需引擎级核对。
- 补出5份原网格粒子引用：13-3的圆筒和鱼神场景4份灯光平面，使用原位置、UV和索引。鱼神灯光源法向缓冲含非有限值；该无光照程序不读取法向，JSON明确省略这份无用法向并记录状态，原二进制未改，未生成一份假法向。
- 原材质纹理采样与ST取回源数据。Particles/Standard Unlit共有15个装配发射器：源pass0为GrabPass、pass1为ShadowCaster，实际绘制pass2才含_SrcBlend/_DstBlend等属性；现选该通道并按实际材质值解析，避免覆盖块及错误深度。Mobile粒子固定通道不误套材质中已经无效的旧_Mode/_SrcBlend残留。
- 场景单独使用原Gamma乘法和逐发射器透明排序，不改鱼库共享depth.js/booster.js。原材质染色、预乘关键字及源混合/深度/剔除值保留；未加自拟Bloom。
- BoatObject.Update已证：首个符合_ef名称条件的直接子节点粒子，按3.5–6.5秒原范围再次Play；已接入，保留尚存粒子的年龄。此前仅按一次性预置体启动会漏掉后续船边水花。
- URL仅改hash时原页不换场景的问题同步修正，列表选择和链接切换均能等待当前场景。

## 仍未完成

7个有效Noise模块、3个Trail模块仍未照引擎算法完整移植；未以自定Curl/随机抖动或直线尾带替代。2个billboard的XY三维旋转、1个拉伸渲染边界也保留待核实。源Collision配置为平面模式且所有平面引用为零的26份定义没有被擅自补成Y=0碰撞。

环境SH/探针、HDR/后处理、完整天气/闪电及部分控制器流程尚未完成。基本光照和采样方程已接入，不代表原引擎所有变体、mip链、边界与仿真空间逐像素等同。水面切换是原网格切换，没有编造网格形变。

同时只读取得APK的libunity.so研究副本（未修改另一个代码分析项目），确认有粒子模块绑定、无可直接使用的Noise导出符号；仅取得参数与二进制还不能冒称已经核实其完整仿真函数。

## 核验与使用

73场景、72个可证对应船、132份源发射器定义、67个动画。装配源核验通过：1349节点世界矩阵误差0、855个网格部分、486份内嵌图、73份水面UV与67动画。

新增10个代表场景的运行检查、三时段参数与实际水面着色器uniform、完整10秒过渡终态、5类水面网格、网格粒子、暂停及窄屏检查通过，页面/控制台错误0。M_8100_07三组各连续检查跨多次重生，10个单粒子金字塔各始终存活1颗，X/Z未发生随机跳变；源Y运动未删。另保留并重跑既有8场景/三组景物通用回归。这些检查不代替实机画面对照。

入口：`scenes/assembled/index.html#M_8100_07`、`#M_0014_01`。新增昼夜选择和原图检查；“游戏昼夜”遵从已证普通/特殊模式分支，待查模式在页面明示。

完整解压`acefishing-scenes.zip`后，保留scenes/与_lib/相对结构，运行根目录start_scene.bat（需Python），或运行`python serve.py 8792`并打开`http://127.0.0.1:8792/`。GLB保存几何/首帧纹理与动画，动态水面、昼夜和粒子由同目录JS驱动。

数据与来源：assembled/atmosphere.json、water-meshes.json、data/及evidence/atmosphere/。新检查在glb_verify/scene_atmosphere_20261029/checks.json，原检查在glb_verify/scene_restore_20261029/。脚本为ac_scene_atmosphere.py、ac_scene_atmosphere_delivery.py和_ac_scene_atmosphere_verify.py。

参数来自本线原包/现版代码；引擎语义辅助参考[Unity 2021.3官方C#参考](https://github.com/Unity-Technologies/UnityCsReference/blob/2021.3/Modules/ParticleSystem/Managed/ParticleSystemStructs.cs)与[官方Shape说明](https://learn.unity.com/tutorial/particle-system-shape-2019-3)。它们不充作本游戏参数。
'''
    redfog_doc=BASE/'docs/acefishing_13-3云雾查证_20261029.md'
    if redfog_doc.exists():
        redfog_qa=json.loads((BASE/'glb_verify/scene_redfog_20261029/checks.json').read_text('utf-8'))
        assert redfog_qa['status']=='passed' and not redfog_qa['pageErrors']
        for name,expected in redfog_qa['codeHashes'].items():assert digest((DEST/name).read_bytes())==expected,name
        extra=redfog_doc.read_text('utf-8').replace('# 13-3 云雾查证与透明叠层修正（2026-10-29）','## 13-3 云雾查证与透明叠层修正',1)
        extra=extra.replace('\n## ','\n### ')
        doc+='\n'+extra
        evidence=DEST/'evidence/redfog';evidence.mkdir(parents=True,exist_ok=True)
        (evidence/'README.md').write_text(redfog_doc.read_text('utf-8'),'utf-8')
        for name in ['M_0013_03_before.png','M_0013_03_after.png','bias_red_front.png','bias_blue_front.png']:
            shutil.copy2(BASE/'glb_verify/scene_redfog_20261029'/name,evidence/name)
        native=Path('D:/GameRip/acefishing/logs/scene_restore_20261029/native')
        for name in ['_LoadWeatherObject_d__152__MoveNext__3f5be08.asm.txt',
                     '__c__DisplayClass110_0___InitSkyTexture_b__0__42e2adc.asm.txt',
                     'DeepSeaFieldAffixData__get_m_strSkyID__4385f00.asm.txt']:
            shutil.copy2(native/name,evidence/name)
    camera_doc=BASE/'docs/acefishing_场景水平视角_20261029.md'
    if camera_doc.exists():
        camera_qa=json.loads((BASE/'glb_verify/scene_camera_20261029/checks.json').read_text('utf-8'))
        assert camera_qa['status']=='passed' and len(camera_qa['models'])==5 and not camera_qa['pageErrors']
        for name,expected in camera_qa['codeHashes'].items():assert digest((DEST/name).read_bytes())==expected,name
        extra=camera_doc.read_text('utf-8').replace('# 场景原机位水平视角（2026-10-29）','## 场景原机位水平视角',1)
        doc+='\n'+extra.replace('\n## ','\n### ')
        evidence=DEST/'evidence/camera';evidence.mkdir(parents=True,exist_ok=True)
        (evidence/'README.md').write_text(camera_doc.read_text('utf-8'),'utf-8')
        for name in ['checks.json','left.png','center.png','right.png','mobile.png']:
            shutil.copy2(BASE/'glb_verify/scene_camera_20261029'/name,evidence/name)
    document=BASE/'docs/acefishing_场景昼夜与粒子修正_20261029.md'
    document.write_text(doc,'utf-8');(DEST/'README.md').write_text(doc,'utf-8');(LOG/'本轮记录.md').write_text(doc,'utf-8')
    evidence=DEST/'evidence/atmosphere/qa';evidence.mkdir(parents=True,exist_ok=True)
    for p in [LOG/'checks.json',BASE/'glb_verify/scene_restore_20261029/assembly_checks.json',BASE/'glb_verify/scene_restore_20261029/browser_checks.json']:shutil.copy2(p,evidence/p.name)
    shutil.copy2(LOG/'engine/input.json',DEST/'evidence/atmosphere/engine_input.json')
    append_once(OUT/'README.md','## 继续：昼夜、直射光与粒子修正',
        '当前装配已接入已核实的昼夜/直射光/材质方程及粒子修正，M_8100_07闪帧修复。132份源发射器定义；7 Noise/3 Trail、部分朝向/拉伸、环境SH/后处理与裂缝入场时段仍待核实。见 `assembled/README.md`。')
    panel='''<div class="stampbox" id="sceneCollection">
  <h2><a href="scenes/assembled/index.html#M_8100_07">场景装配：昼夜、光照与粒子 →</a></h2>
  <p>73 个场景 · <a href="scenes/assembled/index.html?v=20261029e#M_0013_03">13-3 云雾叠层修正</a> · 14-1 倒悬金字塔 · 蜃景海峡亮环黑洞。<a href="scenes/index.html">原始资源与完整下载</a>；环境光、Noise/Trail、后处理和实机对照仍待核实。</p>
</div>'''
    if camera_doc.exists():panel=panel.replace('73 个场景 · ','73 个场景 · <a href="scenes/assembled/index.html?v=20261029e#M_0012_02">原机位左右转头</a> · ',1)
    home=BASE/'packs/acefishing/index.html';text=home.read_text('utf-8');text,n=re.subn(r'<div class="stampbox" id="sceneCollection">[\s\S]*?</div>',lambda _:panel,text,count=1);assert n==1;home.write_text(text,'utf-8')
    gen=BASE/'scripts/ac_split_pages.py';text=gen.read_text('utf-8');start=text.index('SCENEBOX = ');end=text.index('\n\nSTAMPBOX',start);gen.write_text(text[:start]+'SCENEBOX = '+repr(panel)+text[end:],'utf-8')
    package_collection()
    sha=(OUT/'package.sha256').read_text('utf-8').split()[0]
    heading='## 2026-10-29：场景昼夜、直射光与粒子修正'
    entry=f'''- 用户指出M_8100_07闪帧。已证零形状缩放被网页或1错误替换、单粒子容量调度边界；保留零值并按出生时刻处理容量。三阶段各10个单粒子金字塔连续帧核验无消失帧、X/Z无随机跳变，保留源Y运动。
- 当前装配73场景/72对应船/132源发射器/67动画。源核验1349节点误差0、855网格部分、486内嵌图、73水面UV、67动画；10代表场景/3连续阶段/日黄昏夜状态/完整10秒过渡/窄屏/暂停及既有8场景回归通过，页面及控制台错误0。不等于逐场景实机一致。
- 现版DayNightCycle时段边界1200/1210/2400/2410/3590/3600，过渡10秒；主光旋转33度、三颜色与强度1.7/4/7按MapEnvData池及元数据数组，Gamma=0有APK证据。移植WC_Sky插值、RGB_A_VertexLit岸景染色、VT Renderer覆盖、日夜显隐、源5水面网格及月亮逻辑。水面只移植已证直射项，未给环境SH填自拟常量。普通地图时钟上下文和独立入场历史边界另明示。
- 蜃景原InitForMirageStrait固定黄昏；鱼神InitForGodFishMode入夜。深海裂缝入场时段链未证，默认明示保留装配检查初态，不套普通时钟冒充。7 Noise/3 Trail/2 billboard XY旋转/1拉伸边界、环境SH/探针/HDR后处理及完整天气/闪电仍未完成，不以随机抖动/直线尾带/自拟Bloom代替。
- 场景粒子补节点动画绑定、Local/World、源形状/力/硬限速/Hermite运动、采样/ST与5份网格。15个Standard Unlit定义改用真实pass2（0为GrabPass、1为ShadowCaster），解析材质混合属性；VT覆写由原生泛型Renderer证据确认。鱼神灯平面源法向有NaN、原无光照程序不读法向：JSON省略并记状态，原二进制未动，未补假法向。
- BoatObject0x42db550的3.5–6.5秒原Play周期已接入；hash切场监听修正。场景独立particle-renderer.js，不改鱼库shared depth/booster/model-viewer、816鱼GLB/catalog/17列CSV。
- 新文档docs/acefishing_场景昼夜与粒子修正_20261029.md；证据assembled/evidence/atmosphere；日志D:/GameRip/acefishing/logs/scene_atmosphere_20261029/；QA glb_verify/scene_atmosphere_20261029/。只读取得原APK libunity.so研究副本，尚未确认完整Noise仿真入口，未改另一代码分析项目。
- 完整ZIP已重新打包并逐项CRC检查，SHA256 `{sha}`；独立ZIP运行检查以更新后的zip_checks.json为准。'''
    paths=[BASE/'docs/acefishing_进展.md',ARCH/'memory/2026-10-29.md',ARCH/'memory/ACEFISHING_线索总览.md',ARCH/'MEMORY.md',ARCH/'资源清单.md',ARCH/'交接包/02_资源全索引.md']
    for path in paths:append_once(path,heading,entry)
    (ARCH/'场景资源_入口.md').write_text('# 钓鱼发烧友 · 当前场景资源\n\n'
        '[可调水平视角：原机位左右看、拖动与归中](http://127.0.0.1:8791/scenes/assembled/index.html?v=20261029e#M_0012_02)\n\n'
        '[13-3：原包云雾与叠层排序修正](http://127.0.0.1:8791/scenes/assembled/index.html?v=20261029e#M_0013_03)\n\n'
        '[蜃景海峡：修正闪帧、原黄昏与亮环黑洞](http://127.0.0.1:8791/scenes/assembled/index.html#M_8100_07)\n\n'
        '[14-1：倒悬金字塔、水面与船](http://127.0.0.1:8791/scenes/assembled/index.html#M_0014_01)\n\n'
        '[完整场景ZIP](<'+str(OUT/'acefishing-scenes.zip').replace('\\','/')+'>)\n\n'
        '[已证内容与尚未完成项](<'+str(document).replace('\\','/')+'>)\n','utf-8')
    write_json(LOG/'delivery.json',{'scenes':73,'withBoat':72,'emitters':132,'animations':67,'pending':dict(pending),'packageSha256':sha,'packageBytes':(OUT/'acefishing-scenes.zip').stat().st_size})
    print(json.dumps({'packageSha256':sha,'packageMiB':round((OUT/'acefishing-scenes.zip').stat().st_size/1024**2,1),'pending':dict(pending)},ensure_ascii=False,indent=1))


if __name__=='__main__':main()
