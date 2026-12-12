"""Export only acquired original fish strings, with explicit locale gaps.

The Markdown has three name columns. Source IDs and provenance stay in the
sidecar audit, so the requested list does not become a resource spreadsheet.
"""
import collections,hashlib,json,re,struct,sys
from pathlib import Path
import ac_display_order as order
sys.stdout.reconfigure(encoding='utf-8')
BASE=Path(__file__).resolve().parents[1];PACK=BASE/'packs/acefishing'
ROOT=Path('D:/GameRip/acefishing');LOG=ROOT/'logs/trilingual_order_20261029'
ARCH=Path('C:/Users/LOCAL_USER/Desktop/ai大学习/钓鱼游戏资源收集/04_钓鱼发烧友')
catalog=json.loads((PACK/'catalog.json').read_text('utf-8'))
font_path=ROOT/'src/phone/patch_font/patch_font/font5.txt'
font={r['k']:r['v'] for r in json.loads(font_path.read_text('utf-8-sig'))}
cards=json.loads((ROOT/'src/phone/data3_plain.txt').read_text('utf-8-sig'))['FishCardData']
ko=collections.defaultdict(dict)
for row in cards:
    match=re.fullmatch(r'(.*?)\s+[A-Za-z]+\s*카드',str(row.get('m2','')))
    if match and row.get('m5'):ko[row['m5']].setdefault(match[1].strip(),row['m1'])
# Explicit non-animal objects in the viewer are not fish names.
objects={'罐头','洋酒瓶','玩具熊','旅行箱','水壶','球'}
groups=collections.OrderedDict();excluded=[];clip_audit=[]
for r in sorted(catalog,key=order.sort_key):
    source_ids=[a[0] for a in r['app'] if a[0] in font]
    # Prefer an exact original string matching the catalog, then the original
    # first appearance. Do not silently apply the user's web-only 0505 rename.
    fid=next((fid for fid in source_ids if font[fid]==r['cn']),source_ids[0])
    cn=font[fid]
    if cn in objects:excluded.append({'name':cn,'model':r['name'],'source':fid});continue
    related=[a[0] for a in r['app'] if font.get(a[0])==cn]
    names=collections.OrderedDict()
    for f in related:
        for name,card in ko.get(f,{}).items():names.setdefault(name,{'fish':f,'card':card})
    g=groups.setdefault(cn,{'zh':cn,'en':None,'ko':{},'models':[],'sourceIds':[],'koEvidence':{}})
    g['models'].append(r['name']);g['sourceIds'].extend(related)
    for name,evidence in names.items():g['ko'][name]=True;g['koEvidence'].setdefault(name,evidence)
for g in groups.values():
    g['sourceIds']=list(dict.fromkeys(g['sourceIds']));g['ko']=list(g['ko'])
names=list(groups.values())
assert len(names)==len({r['zh'] for r in names})
assert all(font[f]==r['zh'] for r in names for f in r['sourceIds'])
for r in catalog:
    data=(PACK/'fish'/(r['name']+'.glb')).read_bytes();size=struct.unpack_from('<I',data,12)[0]
    doc=json.loads(data[20:20+size]);actual=[a.get('name','') for a in doc.get('animations',[])]
    assert len(actual)==len(set(actual)),(r['name'],'duplicate clip names',actual)
    assert actual==r['cliptags'],(r['name'],actual,r['cliptags'])
    clip_audit.append({'model':r['name'],'clips':actual})
def cell(s):return s.replace('|','\\|').replace('\n',' ')
lines=['# 钓鱼发烧友鱼名清单（原文核对稿）','',
       '仅列去重名字。— 表示尚未取得该语言原文；英文完整字表未取得，韩文仅采用原鱼卡名称，未自行翻译。','',
       '| 中文 | English | 한국어 |','| --- | --- | --- |']
lines.extend('| '+cell(r['zh'])+' | — | '+cell(' / '.join(r['ko']) or '—')+' |' for r in names)
text='\n'.join(lines)+'\n'
output=ARCH/'钓鱼发烧友_鱼名清单_中英韩.md';output.write_text(text,'utf-8')
(BASE/'docs'/output.name).write_text(text,'utf-8')
report={'status':'partial: English full locale absent; Korean partial','rows':len(names),
        'zhNames':len(names),'enNames':0,'koRows':sum(bool(r['ko']) for r in names),
        'missingKoreanRows':sum(not r['ko'] for r in names),'excludedNonAnimalObjects':excluded,
        'raw0505':'北方塞鲸; user-authorized web display correction 冰岛鱼神 is not represented as an original string',
        'font5':{'source':str(font_path),'md5':hashlib.md5(font_path.read_bytes()).hexdigest()},
        'localeManifest':'font2.txt KO / font3.txt EN f6161 entries and hashes found, full files not acquired',
        'output':str(output),'outputSha256':hashlib.sha256(output.read_bytes()).hexdigest(),'names':names,
        'animationCatalogAudit':{'models':len(clip_audit),'clipNamesMatch':True,'duplicateClipNames':0}}
(LOG/'fish_names_audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=1),'utf-8')
(LOG/'clip_catalog_audit.json').write_text(json.dumps(clip_audit,ensure_ascii=False,indent=1),'utf-8')
print(json.dumps({k:v for k,v in report.items() if k not in {'names','excludedNonAnimalObjects'}},ensure_ascii=False,indent=1))
