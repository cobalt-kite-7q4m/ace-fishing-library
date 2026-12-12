"""Save the verified asset/code chain and sync the investigation to both memories."""
import hashlib,json,shutil
from pathlib import Path
BASE=Path(__file__).resolve().parents[1];PACK=BASE/'packs/acefishing'
ARCH=Path('C:/Users/LOCAL_USER/Desktop/ai大学习/钓鱼游戏资源收集/04_钓鱼发烧友')
LOG=Path('D:/GameRip/acefishing/logs/black_clear_20261029')
legacy=Path('D:/钓鱼发烧友脚本/artifacts/acefishing-source-review/legacy-csharp-existing')
for name in ['FishData.cs','FishLoader.cs','FishObject.cs','InGameInfo.cs','BattleInfo.cs','PopupFishingBattleDetailCamera.cs','PopupLandingSuccessCamera.cs']:
    shutil.copy2(legacy/name,LOG/name)
prov_path=LOG/'provenance.json';prov=json.loads(prov_path.read_text('utf-8'))
for r in prov['sourceCopies']:
    r['manifestEntry']=[s for s in r['manifestEntry'] if isinstance(s,str) and s.split()[0]=='tex_0428.unity3d']
    assert len(r['manifestEntry'])==1
    fn,md5,size=r['manifestEntry'][0].split()
    assert r['md5'].upper()==md5 and r['bytes']==int(size)
assert all(r['rgbaSha256']==prov['sourceTextureRGBA'] for r in prov['webEmbeddedImages'])
prov_path.write_text(json.dumps(prov,ensure_ascii=False,indent=1),'utf-8')
binding=json.loads((LOG/'clear_legacy_binding.json').read_text('utf-8'))['verifiedDirectBinding']
assert binding['spriteComponentId']==775 and binding['cameraId']==768
old='黑色蝾螈的原资源引用了其他鱼的贴图，正确贴图仍待核实。'
new='源包将黑色蝾螈指向了鲨鱼贴图；网页与源图一致，正确皮肤尚未取得。'
for p in [BASE/'scripts/ac_split_pages.py',*sorted((PACK/'pages').glob('*.html'))]:
    t=p.read_text('utf-8')
    if old in t:p.write_text(t.replace(old,new),'utf-8')
block='''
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
'''
progress=BASE/'docs/acefishing_进展.md'
if '## 2026-10-29 续查：黑色蝾螈根因' not in progress.read_text('utf-8'):
    with progress.open('a',encoding='utf-8') as f:f.write('\n'+block)
doc=BASE/'docs/acefishing_黑色蝾螈与CLEAR_20261029.md'
doc.write_text('# 黑色蝾螈与CLEAR核查\n'+block,'utf-8')
(LOG/'核查结论.md').write_text('# 核查结论\n'+block,'utf-8')
for root in [ARCH/'memory',BASE.parent/'.workbuddy/memory']:
    for name in ['2026-10-29.md','ACEFISHING_线索总览.md']:
        p=root/name;t=p.read_text('utf-8') if p.exists() else ''
        if '## 2026-10-29 续查：黑色蝾螈根因' not in t:p.write_text(t+'\n'+block,'utf-8')
for p in [ARCH/'MEMORY.md',BASE.parent/'.workbuddy/memory/MEMORY.md']:
    t=p.read_text('utf-8')
    if '## 2026-10-29 续查：黑色蝾螈根因' not in t:p.write_text(t+'\n'+block,'utf-8')
pitfall=ARCH/'交接包/06_踩坑与禁忌.md';t=pitfall.read_text('utf-8')
note='''
- 10-29续查：CLEAR已通过旧APK序列化绑定确认是好友连钓成功章，不能泛写“通关”；是否在现代模式沿用仍待证。目录Boss只显示BOSS是用户展示偏好，不推翻四星以上资格规则。
- 黑蝾螈网页图与原包RGBA像素一致、两份原包匹配hash清单；源mtr_0428白色Mobile/Diffuse直接指向鲨鱼图。m60是旧版剪影引用，不可改当身体贴图。
'''
if '10-29续查：CLEAR已通过' not in t:pitfall.write_text(t+note,'utf-8')
print('source proof, authoritative progress, two memory sets, and viewer status updated')
