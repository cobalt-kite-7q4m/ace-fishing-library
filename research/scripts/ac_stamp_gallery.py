"""Collect original landing stamps, preserve source UVs, and build a small gallery.

No generated/repainted stamp art. Crop pixels directly from the acquired APK atlas.
"""
import hashlib, json, sys, zipfile
from pathlib import Path
import UnityPy
from PIL import Image
sys.stdout.reconfigure(encoding='utf-8')
BASE=Path(__file__).resolve().parents[1]
PACK=BASE/'packs/acefishing'
ROOT=Path('D:/GameRip/acefishing')
ATLAS=ROOT/'build/apk_analysis/textures/003_InGameLang01Material_022db725.png'
STORAGE=ROOT/'src/phone/patch_asset_2021357_1/patch_asset_2021357_1/AtlasDataStorage.unity3d'
ITEMS=[
 ('special','specialfish','SPECIAL FISH','四星及以上','按鱼的星级显示，可与身份章并存。'),
 ('boss','boss','BOSS','Boss','图鉴保留钓点 Boss 与裂缝 Boss 的身份标记。'),
 ('hidden','hidden','HIDDEN','隐藏鱼','隐藏鱼身份标记。'),
 ('wild','Wild3','WILD','野生鱼','野生鱼身份标记。'),
 ('worldfish','worldboss','WORLD FISH','世界鱼','源精灵名为 worldboss；图鉴用于世界鱼。'),
 ('secret','secret','SECRET','秘密钓场','图鉴用于狂暴鱼。'),
 ('bigfish','bigfish','BIG FISH','大鱼','取决于本次捕获的长度，不是固定鱼种身份。'),
 ('newfish','newfish','NEW FISH','首次捕获','取决于玩家的捕获记录。'),
 ('newrecord','newrecord','NEW RECORD','刷新纪录','捕获结算标记；不能据此当作世界纪录。'),
 ('clear','clear','CLEAR','好友连钓挑战成功','旧版好友连钓每次钓获成功时显示；现版是否沿用，待新版代码核对。'),
 ('complete','@popup2_stamp_complete','COMPLETE','完成','收集原图；具体触发条件待核实。'),
 ('complete_base','@popup2_base_stamp_complete','COMPLETE · 底图','完成底图','与完成章分开保存的原始精灵。'),
]

def main():
    env=UnityPy.load(str(STORAGE))
    data=next(json.loads(o.read().m_Script) for o in env.objects if o.type.name=='TextAsset' and len(o.read().m_Script)>1000)
    a=next(a for a in data['m_lstAtlasData'] if a['m_MaterialName']=='InGameLang01Material')
    by_name={t['m_imgName']:t for t in a['m_lstTexData']}
    im=Image.open(ATLAS).convert('RGBA');w,h=im.size
    records=[]
    out=PACK/'_lib/stamp';out.mkdir(exist_ok=True)
    for key,suffix,title,cn,note in ITEMS:
        name=suffix[1:] if suffix.startswith('@') else 'popup2_landing_stamp_'+suffix
        t=by_name[name];u=t['m_uv']
        box=[round(u['x']*w),round((1-u['y']-u['height'])*h),round((u['x']+u['width'])*w),round((1-u['y'])*h)]
        crop=im.crop(box);p=out/(key+'.png');crop.save(p)
        # Also keep the original sprite names in the project's raw-art collection.
        crop.save(BASE/'stamps'/(name+'.png'))
        with Image.open(p) as check:assert check.convert('RGBA').tobytes()==crop.tobytes()
        records.append({'key':key,'title':title,'cn':cn,'note':note,'sprite':name,'atlas':a['m_MaterialName'],
                        'uv':u,'crop':box,'size':list(crop.size),'file':'_lib/stamp/'+p.name,
                        'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
    manifest={'sourceAtlas':str(ATLAS),'atlasSha256':hashlib.sha256(ATLAS.read_bytes()).hexdigest(),
              'sourceStorage':str(STORAGE),'storageSha256':hashlib.sha256(STORAGE.read_bytes()).hexdigest(),
              'specialRule':'FishObject.cs:587 star > 3; FishData.cs:960 m8 (legacy code, also confirmed by user)',
              'clearRule':{'scope':'acquired legacy Mono client; current client use unverified',
                           'condition':'successful landing with InGameInfo._088F == BattleInfo._089E == BattleInfo._08CB',
                           'mode':'friend relay fishing challenge',
                           'evidence':['PopupFishingBattleDetailCamera.cs:514-520','InGameInfo.cs:65','BattleInfo.cs:124',
                                       'PopupLandingSuccessCamera.cs:1807-1814,1854-1864,2202-2207','FishObject.cs:2135-2142'],
                           'labels':['#BattleCountInLanding','#BattleInfoCount','#BattleInfoFishNameTitle','#BattleTreeDesc']},
              'items':records}
    manifest['clearRule']['prefabBinding']={'apk':'application_2014.apk','serializedFile':'assets/bin/Data/1d7920209514e42bab7f9d31e79a05dc',
        'cameraComponentId':768,'field':'m_imgStampBattleClear','spriteComponentId':775,
        'spriteGameObject':'IMG_STAMP_BATTLE_CLEAR','spriteName':'popup2_landing_stamp_clear',
        'evidenceFile':'D:/GameRip/acefishing/logs/black_clear_20261029/clear_legacy_binding.json'}
    (PACK/'stamps.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=1)+'\n','utf-8')
    with zipfile.ZipFile(out/'acefishing-stamps.zip','w',zipfile.ZIP_DEFLATED) as z:
        for r in records:z.write(PACK/r['file'],r['sprite']+'.png')
        z.write(PACK/'stamps.json','来源清单.json')
    with zipfile.ZipFile(out/'acefishing-stamps.zip') as z:assert z.testzip() is None and len(z.namelist())==13
    cards=[]
    for r in records:
        cards.append('<article><div class="art"><img src="'+r['file']+'" alt="'+r['title']+'"></div><h2>'+r['title']+'</h2><b>'+r['cn']+'</b><p>'+r['note']+'</p><details><summary>原图信息</summary><p>'+r['sprite']+'<br>'+str(r['size'][0])+' × '+str(r['size'][1])+' 像素 · '+r['atlas']+'</p></details><a download href="'+r['file']+'">保存原图 PNG ↓</a></article>')
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>游戏印章收藏 · Ace Fishing</title>
<style>:root{color-scheme:dark}*{box-sizing:border-box}body{margin:0;background:#0d1420;color:#e7edf6;font:15px/1.65 "Microsoft Yahei",sans-serif}main{max-width:1160px;margin:auto;padding:30px 24px 60px}a{color:#7ed2ff;text-decoration:none}h1{font-size:28px;margin:20px 0 5px}header p{color:#9faec2;margin:8px 0}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(235px,1fr));gap:16px;margin-top:28px}article{padding:22px;border:1px solid #2a374a;border-radius:16px;background:#151f2e;display:flex;flex-direction:column;align-items:flex-start}.art{height:150px;display:flex;align-items:center;justify-content:center;align-self:stretch;background:radial-gradient(ellipse,#24304400,#10182588);border-radius:10px}.art img{max-width:175px;max-height:140px;object-fit:contain}h2{font-size:17px;letter-spacing:.6px;margin:18px 0 0}b{font-size:13px;color:#8ccdf4}article p{font-size:13px;color:#aab8ca;margin:10px 0 16px}article>a{margin-top:auto;padding-top:10px;font-size:13px}details{font-size:12px;color:#94a5bd;margin-bottom:10px;overflow-wrap:anywhere}summary{cursor:pointer}footer{color:#8190a6;font-size:12px;margin-top:24px}@media(max-width:600px){main{padding:20px 16px}.grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}article{padding:13px}.art{height:120px}.art img{max-width:100%;max-height:115px}h2{font-size:14px}}</style>
<main><header><a href="index.html">← 返回鱼类图鉴</a><h1>游戏印章收藏</h1><p>12 枚游戏原图 · 可逐张保存透明 PNG · <a download href="_lib/stamp/acefishing-stamps.zip">打包保存全部 ↓</a></p><p>SPECIAL FISH 对应四星及以上，可与 Boss 等身份章并存。BIG FISH、NEW FISH、NEW RECORD 随本次捕获结果出现。</p></header><div class="grid">'''+''.join(cards)+'''</div><footer>原图来自游戏 InGameLang01Material 图集，按原始精灵位置裁切。图鉴展示鱼种标记；捕获结果章在这里收集展示。<a href="stamps.json">查看来源清单</a></footer></main></html>'''
    (PACK/'stamps.html').write_text(page,'utf-8')
    print(json.dumps({'sprites':len(records),'page':str(PACK/'stamps.html'),'sizes':{r['key']:r['size'] for r in records}},ensure_ascii=False))

if __name__=='__main__':main()
