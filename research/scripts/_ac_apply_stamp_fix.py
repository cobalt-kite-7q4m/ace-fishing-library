"""Targeted stamp-only migration; preserve all other accepted catalog/page data."""
import collections, hashlib, importlib.util, json, re, shutil, sys
from pathlib import Path
sys.stdout.reconfigure(encoding='utf-8')
BASE=Path(__file__).resolve().parents[1];PACK=BASE/'packs/acefishing'
LOG=Path('D:/GameRip/acefishing/logs/stamps_20261029');BACK=LOG/'before'
BACK.mkdir(parents=True,exist_ok=True)
paths=[PACK/'catalog.json',PACK/'index.html',*sorted((PACK/'pages').glob('*.html')),
       *sorted((PACK/'_lib/stamp').glob('*.png')),BASE/'scripts/ac_split_pages.py']
for p in paths:
    b=BACK/p.relative_to(BASE);b.parent.mkdir(parents=True,exist_ok=True)
    if not b.exists():shutil.copy2(p,b)
catalog=json.loads((PACK/'catalog.json').read_text('utf-8'))
changes=[]
identity={'隐藏鱼':'hidden','野生鱼':'wild','世界鱼':'worldfish','狂暴':'secret','裂缝Boss':'boss'}
for r in catalog:
    stamp='boss' if r['boss'] else identity.get(r['kind'],'') or ('special' if r['star']>=4 else '')
    if stamp!=r['stamp']:changes.append({'name':r['name'],'cn':r['cn'],'star':r['star'],'before':r['stamp'],'after':stamp})
    r['stamp']=stamp
    assert r['kind']!='裂缝Boss' or stamp=='boss'
by_name={r['name']:r for r in catalog}
(PACK/'catalog.json').write_text(json.dumps(catalog,ensure_ascii=False,indent=1),'utf-8')

old_list='''  const stamp = r.stamp ? '<img class="stamp" src="../_lib/stamp/' + r.stamp + '.png" alt="">' : '';'''
new_list='''  const stamp = '<span class="stamp-group">' + stampImages(r) + '</span>';'''
old_hud='''  if (hs){
    if (r.stamp){ hs.src = '../_lib/stamp/' + r.stamp + '.png'; hs.hidden = false; }
    else { hs.hidden = true; hs.removeAttribute('src'); }
  }'''
new_hud='''  if (hs){
    hs.innerHTML = stampImages(r);
    hs.hidden = !hs.childElementCount;
  }'''
helper='''function stampImages(r){
  // Source landing flag: star > 3, independently of the main identity stamp.
  const keys = r.stamp ? [r.stamp] : [];
  if (r.star >= 4 && !keys.includes('special')) keys.push('special');
  const labels = {boss:'BOSS', hidden:'HIDDEN', wild:'WILD', worldfish:'WORLD FISH', secret:'SECRET', special:'SPECIAL FISH · 四星及以上'};
  return keys.map(key => '<img class="stamp" src="../_lib/stamp/' + key + '.png" alt="' + labels[key] + '" title="' + labels[key] + '">').join('');
}

'''
css='''
.stamp-group{display:flex;align-items:center;gap:3px;flex-shrink:0}
.item .stamp-group{flex-direction:column}
.item .stamp-group:empty{display:none}
.item .stamp-group .stamp{width:29px;height:29px}
.hud .stamp-group .stamp{width:58px;height:58px;margin:0}
#hStamp[hidden]{display:none}
@media(max-width:640px){.hud .stamp-group .stamp{width:43px;height:43px}}
'''
def patch_ui(t):
    for old,new in [(old_list,new_list),(old_hud,new_hud),
                    ('<img class="stamp" id="hStamp" alt="" hidden>','<div class="stamp-group" id="hStamp" hidden></div>')]:
        assert t.count(old)==1,old[:70]
        t=t.replace(old,new)
    assert t.count('function select(r){')==1
    t=t.replace('function select(r){',helper+'function select(r){')
    anchor='.hud .stamp[hidden]{display:none}'
    assert t.count(anchor)==1
    return t.replace(anchor,anchor+css)

figs=[('boss','BOSS','钓点 / 裂缝 Boss'),('hidden','HIDDEN','隐藏鱼'),('wild','WILD','野生鱼'),
      ('worldfish','WORLD FISH','世界鱼'),('secret','SECRET','秘密钓场'),('special','SPECIAL FISH','四星及以上'),
      ('bigfish','BIG FISH','本次捕获的大鱼'),('newfish','NEW FISH','首次捕获'),('newrecord','NEW RECORD','刷新纪录')]
stampbox='''<div class="stampbox">
  <h2>游戏内的「印章」 <a href="stamps.html">查看全部 12 枚原图 →</a></h2>
  <p>SPECIAL FISH 对应四星及以上，可与 Boss、隐藏鱼等身份章并存。BIG FISH、NEW FISH、NEW RECORD 随本次捕获结果出现，收藏页可逐张保存原图。</p>
  <div class="slist">'''+''.join('<figure><img src="_lib/stamp/'+k+'.png" alt="'+title+'"><figcaption><b>'+title+'</b>'+cn+'</figcaption></figure>' for k,title,cn in figs)+'''</div>
</div>'''
generator=BASE/'scripts/ac_split_pages.py'
t=patch_ui(generator.read_text('utf-8'))
t,n=re.subn(r'STAMPBOX = """[\s\S]*?"""',lambda _:'STAMPBOX = """'+stampbox+'"""',t)
assert n==1
generator.write_text(t,'utf-8')
pages=[]
for p in sorted((PACK/'pages').glob('*.html')):
    t=p.read_text('utf-8')
    if 'id="rows"' not in t:continue
    t=patch_ui(t)
    def patch_rows(m):
        rows=json.loads(m[2])
        for r in rows:r['stamp']=by_name[r['name']]['stamp']
        return m[1]+json.dumps(rows,ensure_ascii=False,separators=(',',':'))+m[3]
    t,n=re.subn(r'(<script[^>]*id="rows"[^>]*>)([\s\S]*?)(</script>)',patch_rows,t)
    assert n==1
    p.write_text(t,'utf-8');pages.append(p.name)
assert len(pages)==16
index=PACK/'index.html';t=index.read_text('utf-8')
t,n=re.subn(r'<div class="stampbox">[\s\S]*?(?=<div class="mgrid">)',lambda _:stampbox,t)
assert n==1;index.write_text(t,'utf-8')
# Verify the generator can still produce the same new behaviors without rebuilding the site.
spec=importlib.util.spec_from_file_location('acsplit',generator);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
for i,(slug,title,areas,rows,_k) in enumerate(mod.PAGES):
    generated=mod.page_html(slug,title,areas,rows,i,len(mod.PAGES),None,None)
    assert 'stampImages(r)' in generated and 'size-ranks.js?v=20261028c' in generated
    assert 'booster.js?v=20261028f' in generated and 'motion.js?v=20261028f' in generated
before=json.loads((BACK/'packs/acefishing/catalog.json').read_text('utf-8'))
assert len(before)==len(catalog)==816
for a,b in zip(before,catalog):assert {k:v for k,v in a.items() if k!='stamp'}=={k:v for k,v in b.items() if k!='stamp'}
report={'changed_primary_stamps':len(changes),'changes':changes,'four_or_more_stars':sum(r['star']>=4 for r in catalog),
        'identity_and_special':sum(r['star']>=4 and r['stamp']!='special' for r in catalog),'pages':pages,
        'csv_sha256_unchanged':hashlib.sha256((PACK/'鱼类清单.csv').read_bytes()).hexdigest()}
(LOG/'migration.json').write_text(json.dumps(report,ensure_ascii=False,indent=1),'utf-8')
print(json.dumps({k:v for k,v in report.items() if k!='changes'},ensure_ascii=False,indent=1))
