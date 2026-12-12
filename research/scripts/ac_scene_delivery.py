"""Package the scene collection and synchronize verified progress/inventory notes."""
from pathlib import Path
import hashlib
import json
import shutil
import zipfile

from ac_scene_inventory import BASE,OUT,LOG,write_json,digest

ARCH=Path('C:/Users/LOCAL_USER/Desktop/ai大学习/钓鱼游戏资源收集/04_钓鱼发烧友')
LEGACY=Path('D:/钓鱼发烧友脚本/artifacts/acefishing-source-review/legacy-csharp-existing')


def append_once(path,heading,content):
    old=path.read_text('utf-8') if path.exists() else ''
    if heading not in old:path.write_text(old+'\n\n'+heading+'\n\n'+content.strip()+'\n','utf-8')


def main():
    catalog=json.loads((OUT/'catalog.json').read_text('utf-8'))
    qa=BASE/'glb_verify/scenes_20261029'
    checks=json.loads((qa/'source_checks.json').read_text('utf-8'))
    assert checks['status']=='passed' and checks['checks']['glbFiles']==191
    evidence=[]
    for name in ['MapData.cs','MapInfo.cs','MapLoader.cs','MapEnvData.cs','InGameProc.cs','DayNightMapObject.cs','WeatherObject.cs','BoatObject.cs']:
        path=LEGACY/name
        if not path.exists():continue
        dest=LOG/'legacy_reference'/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,dest)
        evidence.append({'file':name,'source':str(path),'sha256':digest(path.read_bytes()),'scope':'legacy reference only'})
    write_json(LOG/'legacy_reference/provenance.json',evidence)
    # Keep the original collection and its generator in agreement.
    panel='''<div class="stampbox" id="sceneCollection">
  <h2><a href="scenes/index.html">场景资源 →</a></h2>
  <p>106 个场景 · 85 个船 · 606 份原始贴图 · 8 个音频。可查看、下载 GLB 与原包；静态检查预览，运行时昼夜、水面和光照仍待还原。</p>
</div>'''
    home=BASE/'packs/acefishing/index.html';old=home.read_text('utf-8')
    if 'id="sceneCollection"' not in old:
        backup=LOG/'backup/index.html';backup.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(home,backup)
        anchor='<div class="wrap"><div class="stampbox">'
        assert anchor in old
        home.write_text(old.replace(anchor,'<div class="wrap">'+panel+'<div class="stampbox">',1),'utf-8')
    gen=BASE/'scripts/ac_split_pages.py';old=gen.read_text('utf-8')
    if 'SCENEBOX = ' not in old:
        shutil.copy2(gen,LOG/'backup/ac_split_pages.py')
        assert 'STAMPBOX = """' in old and 'stampbox=STAMPBOX)' in old
        old=old.replace('STAMPBOX = """','SCENEBOX = '+repr(panel)+'\n\nSTAMPBOX = """',1)
        old=old.replace('stampbox=STAMPBOX)','stampbox=SCENEBOX+STAMPBOX)',1)
        gen.write_text(old,'utf-8')
    browser_path=qa/'browser_checks.json'
    browser_qa=json.loads(browser_path.read_text('utf-8')) if browser_path.exists() else None
    if browser_qa:
        assert browser_qa['status']=='passed' and not browser_qa['pageErrors']
        append_once(OUT/'README.md','## 浏览器检查',
            '已检查8个代表场景/船模型加载（含原关闭根与特殊顶点通道的船）、606项贴图列表、Sky包11张图片筛选、名称搜索、音频元数据、51项原包列表、390px窄屏布局、8个下载/依赖链接及no-store响应。页面脚本错误0。报告为 `glb_verify/scenes_20261029/browser_checks.json`；这仍不是实机画面验收。')
    # The ZIP is independently runnable, while preserving the existing relative
    # scenes/ and _lib/ relationship. The support copies are themselves scanned.
    support=OUT/'_standalone';(support/'_lib/fx').mkdir(parents=True,exist_ok=True)
    for rel in ['_lib/model-viewer.min.js','_lib/fx/depth.js','serve.py']:
        shutil.copy2(BASE/'packs/acefishing'/rel,support/rel)
    landing='scenes/assembled/index.html' if (OUT/'assembled/manifest.json').exists() else 'scenes/index.html'
    (support/'index.html').write_text('<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url='+landing+'"><a href="'+landing+'">Open scene collection</a>','utf-8')
    command="import runpy,sys,threading,webbrowser;sys.argv=['serve.py','8792'];threading.Timer(1.0,lambda:webbrowser.open('http://127.0.0.1:8792/')).start();runpy.run_path('serve.py',run_name='__main__')"
    launcher='@echo off\r\ncd /d "%~dp0"\r\nset "AC_SCENE_PY=%USERPROFILE%\\.workbuddy\\binaries\\python\\envs\\default\\Scripts\\python.exe"\r\nif exist "%AC_SCENE_PY%" (\r\n  "%AC_SCENE_PY%" -c "'+command+'"\r\n) else (\r\n  py -3 -c "'+command+'"\r\n)\r\npause\r\n'
    (support/'start_scene.bat').write_bytes(launcher.encode('ascii'))
    support_files={str(p.relative_to(support)).replace('\\','/'):str(p.relative_to(OUT)).replace('\\','/') for p in support.rglob('*') if p.is_file()}
    write_json(OUT/'package_support.json',{'zipRootEntries':support_files,'launch':'start_scene.bat','url':'http://127.0.0.1:8792/'})
    manifest={str(p.relative_to(OUT)).replace('\\','/'):{'bytes':p.stat().st_size,'sha256':digest(p.read_bytes())}
        for p in sorted(OUT.rglob('*')) if p.is_file() and p.name not in ('file_manifest.json','acefishing-scenes.zip','package.sha256')}
    write_json(OUT/'file_manifest.json',manifest)
    package=OUT/'acefishing-scenes.zip';temporary=OUT/'acefishing-scenes.tmp.zip'
    with zipfile.ZipFile(temporary,'w',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
        for rel in [*manifest,'file_manifest.json']:
            z.write(OUT/rel,'scenes/'+rel)
        for name,rel in support_files.items():z.write(OUT/rel,name)
    with zipfile.ZipFile(temporary) as z:
        assert z.testzip() is None
        assert len(z.namelist())==len(manifest)+1+len(support_files)
    new_hash=digest(temporary.read_bytes())
    if package.exists() and digest(package.read_bytes())!=new_hash:
        old_hash=digest(package.read_bytes())
        backup=LOG/('backup/acefishing-scenes_'+old_hash[:16]+'.zip')
        if not backup.exists():shutil.copy2(package,backup)
        assert digest(backup.read_bytes())==old_hash
    temporary.replace(package);assert digest(package.read_bytes())==new_hash
    (OUT/'package.sha256').write_text(new_hash+'  acefishing-scenes.zip\n','utf-8')
    write_json(LOG/'delivery.json',{'files':len(manifest),'packageBytes':package.stat().st_size,'packageSha256':new_hash,'summary':catalog['summary']})
    readme=(OUT/'README.md').read_text('utf-8')
    doc=BASE/'docs/acefishing_场景资源提取_20261029.md'
    doc.write_text(readme+'\n原始来源：`'+catalog['sourceSnapshot']+'`。\n\n完整包 SHA256：`'+new_hash+'`。\n','utf-8')
    heading='## 2026-10-29：场景资源获取与静态检查'
    entry='''- 本对话转向场景资源，沿现有鱼库证据链获取本线资源。51个相关原包均匹配随包hash清单；23个主包含106场景和85船预置体，全部导出191 GLB；606份PNG按RGBA去重355份，另8音频。2个内置依赖逐字节对已取得的10.3.1 APK校验。不是当前线上完整性声明。
- MapData80行的m7可匹配73个不同预置体名；只记同名匹配，现代运行时是否按它选图未证。M_0001_01等后缀包实为鱼卡UI，真正场景在M_0001等主包；不能按文件名猜。场景含分层岸景/天空面片与三维船，非自绘地形。
- Custom/RGB_A原GPU已读出MainTex.xyz+AlphaTex.w，按源通道合成，未用灰度猜遮罩。boat12_5通道dimension=52含高位标志；使用正确MeshHandler并将交叉检查输入的分量数取低四位，306包内网格经两种读取比较；没有改鱼类导出器或鱼模型。
- 源检查通过：51原包、606PNG像素、191GLB、1967节点（世界矩阵误差0）、1176网格部分/UV、472内嵌图、190次RGB/Alpha合成、8音频。网页仅静态资源检查，不等于实机视觉还原。原预置体未绑定贴图的天空/水面会呈白色，未借图填充；个别关闭根仅为检查显式显示并标注，运行时启用条件未证。
- 现代运行时相机/根位移/赋图/昼夜天气/动态水面/粒子/船动画/后处理仍待核实。旧Mono代码只作为加载、根位移、水面和环境设置的历史证据，没有套用旧参数充现代采用值。
- 成品在packs/acefishing/scenes/：入口index.html、原包source/、glb/、textures/、raw/、shaders/、audio/、catalog.json、逐文件file_manifest.json及完整ZIP；总览和ac_split_pages.py均有场景入口。原鱼catalog/CSV/GLB/booster未改。
- 详见docs/acefishing_场景资源提取_20261029.md；脚本ac_scene_inventory/export/verify/delivery.py；日志D:/GameRip/acefishing/logs/scenes_20261029/；报告与截图glb_verify/scenes_20261029/。'''
    # Authority first, then memory and handoff.
    append_once(BASE/'docs/acefishing_进展.md',heading,entry)
    (LOG/'本轮记录.md').write_text(doc.read_text('utf-8'),'utf-8')
    for path in [ARCH/'memory/2026-10-29.md',ARCH/'memory/ACEFISHING_线索总览.md',ARCH/'MEMORY.md']:
        append_once(path,heading,entry)
    for path in [ARCH/'资源清单.md',ARCH/'交接包/02_资源全索引.md']:
        append_once(path,heading,entry)
    if browser_qa:
        final_heading='### 2026-10-29 场景浏览与交付核验'
        final_entry='8个代表场景/船的浏览器加载、图片/音频/搜索/筛选、390px窄屏及8个下载链接检查通过，页面脚本错误0。修正了预览库尚未注册时赋src的加载竞态。完整ZIP经逐项CRC检查；源数值和像素核验通过，实机动态场景仍未验收。最终总资源清单按_ac_resource_scan.py复扫。'
        for path in [BASE/'docs/acefishing_进展.md',ARCH/'memory/2026-10-29.md',ARCH/'memory/ACEFISHING_线索总览.md',ARCH/'MEMORY.md',ARCH/'资源清单.md',ARCH/'交接包/02_资源全索引.md']:
            append_once(path,final_heading,final_entry)
    write_json(LOG/'final_catalog.json',catalog)
    entry_path=ARCH/'场景资源_入口.md'
    entry_path.write_text('# 钓鱼发烧友 · 场景资源\n\n'
        '已获取106个场景、85个船、606份贴图和8个音频。3D为静态资源检查；运行时天空、水面、昼夜及光照仍待还原。\n\n'
        '[打开场景资源页](http://127.0.0.1:8791/scenes/index.html)\n\n'
        '[完整场景包 ZIP](<'+str(package).replace('\\','/')+'>)\n\n'
        '[提取与核验说明](<'+str(doc).replace('\\','/')+'>)\n\n'
        '若页面打不开，从既有图鉴目录运行 `serve.py 8791`。\n','utf-8')
    print(json.dumps({'package':str(package),'packageMB':round(package.stat().st_size/1024**2,1),
        'sha256':new_hash,'files':len(manifest),'entry':str(entry_path)},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
