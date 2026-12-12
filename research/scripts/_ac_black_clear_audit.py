"""Read-only evidence collection for the black axolotl and CLEAR landing stamp."""
import collections,hashlib,io,json,re,struct,sys
from pathlib import Path
from PIL import Image
import UnityPy
sys.stdout.reconfigure(encoding='utf-8')
ROOT=Path('D:/GameRip/acefishing');BASE=Path(__file__).resolve().parents[1]
LOG=ROOT/'logs/black_clear_20261029';LOG.mkdir(exist_ok=True)
legacy=Path('D:/钓鱼发烧友脚本/artifacts/acefishing-source-review/legacy-csharp-existing')
font=json.loads((ROOT/'src/phone/patch_font/patch_font/font5.txt').read_text('utf-8-sig'))
kv={r['k']:r['v'] for r in font}
labels={k:v for k,v in kv.items() if (re.match(r'#(?:BATTLE|Battle|battle)(?:_|[A-Z])',k) and not re.search('Guild|Group',k)) or k.startswith('ie_0428')}
(LOG/'labels.json').write_text(json.dumps(labels,ensure_ascii=False,indent=1),'utf-8')
print('BATTLE LABELS:',json.dumps({k:v for k,v in labels.items() if not k.startswith('ie_')},ensure_ascii=False))
data=json.loads((ROOT/'src/phone/data_plain.txt').read_text('utf-8-sig'))
fish=[r for r in data['FishData'] if '0428' in str(r.get('m59')) or '0428' in str(r.get('m60'))]
(LOG/'fish_0428.json').write_text(json.dumps(fish,ensure_ascii=False,indent=1),'utf-8')
print('FISH',len(fish),json.dumps(fish[:1],ensure_ascii=False))
ids={r['m2'] for r in fish};refs={}
for table,rows in data.items():
    if table=='FishData' or not isinstance(rows,list):continue
    hit=[r for r in rows if isinstance(r,dict) and any(isinstance(v,str) and (v in ids or '0428' in v) for v in r.values())]
    if hit:refs[table]=hit
(LOG/'table_refs_0428.json').write_text(json.dumps(refs,ensure_ascii=False,indent=1),'utf-8')
print('TABLE REFS',json.dumps({k:(len(v),v[:1]) for k,v in refs.items()},ensure_ascii=False))
rows=json.loads((ROOT/'logs/particle_followup_20261029/black_axolotl/assignments.json').read_text('utf-8'))
for r in rows:
    if r['type']=='Material':
        t=r['tree'];print('MATERIAL',t['m_Name'],json.dumps(t['m_SavedProperties'],ensure_ascii=False))
source=json.loads((ROOT/'logs/fx_jump_20261028/black_axolotl/source.json').read_text('utf-8'))
for r in source:
    print('SOURCE PAIR KEYS',list(r))
    for k,v in r.items():
        if isinstance(v,dict):print(k,v.get('m_Name'),list(v)[:8])
glb=BASE/'packs/acefishing/fish/feb_fi_0428_01.glb';b=glb.read_bytes();n=struct.unpack_from('<I',b,12)[0];j=json.loads(b[20:20+n]);binary=b[28+n:]
images=[]
for i,r in enumerate(j.get('images',[])):
    view=j['bufferViews'][r['bufferView']];png=binary[view.get('byteOffset',0):view.get('byteOffset',0)+view['byteLength']]
    image=Image.open(io.BytesIO(png)).convert('RGBA');image.save(LOG/('web_texture_'+str(i)+'.png'))
    images.append({'size':image.size,'rgbaSha256':hashlib.sha256(image.tobytes()).hexdigest()})
print('WEB GLB',json.dumps({'materials':j.get('materials'),'images':images},ensure_ascii=False))
source_png=Image.open(ROOT/'logs/particle_followup_20261029/black_axolotl/Tex_0427.png').convert('RGBA')
print('SOURCE TEX',source_png.size,hashlib.sha256(source_png.tobytes()).hexdigest())
copies=[]
for folder in [ROOT/'src/phone/files_all/files/patch_asset_2021357_1',ROOT/'src/phone/patch_asset_2021357_1/patch_asset_2021357_1']:
    p=folder/'tex_0428.unity3d';md5=hashlib.md5(p.read_bytes()).hexdigest()
    raw_hash=(folder/'hash.txt').read_text('utf-8-sig')
    try:manifest=json.loads(raw_hash)
    except json.JSONDecodeError:manifest=[line for line in raw_hash.splitlines() if line.split() and line.split()[0]=='tex_0428.unity3d']
    if isinstance(manifest,dict):matched={k:v for k,v in manifest.items() if '0428' in k}
    else:matched=[r for r in manifest if '0428' in str(r)]
    copies.append({'file':str(p),'bytes':p.stat().st_size,'md5':md5,'manifestEntry':matched})
report={'sourceCopies':copies,'webEmbeddedImages':images,'sourceTextureRGBA':hashlib.sha256(source_png.tobytes()).hexdigest(),
        'sourceTint':{'r':1,'g':1,'b':1,'a':1},'sourceShader':'Mobile/Diffuse',
        'prefab':'feb_fi_0428_01','gameTableModelField':'m18','sourceBundleField':'m59',
        'tableRows':len(fish),'allIds':[r['m2'] for r in fish],
        'tableReferenceSearch':'literal references only; no direct references in other data_plain tables, not proof of unused runtime content'}
(LOG/'provenance.json').write_text(json.dumps(report,ensure_ascii=False,indent=1),'utf-8')
print('SOURCE HASHES',json.dumps(copies,ensure_ascii=False))
for p in (ROOT/'src/apk').iterdir():
    if p.suffix.lower() in ('.apk','.xapk'):
        with p.open('rb') as f:header=f.read(32)
        print('ARCHIVE HEADER',p.name,p.stat().st_size,header.hex())
print('OLD BATTLE FIELD WRITES:')
for p in legacy.glob('*.cs'):
    for i,line in enumerate(p.read_text('utf-8-sig').splitlines()):
        if ('BattleInfo._08CB' in line or (p.name=='BattleInfo.cs' and '_08CB =' in line)):
            print(p.name,i+1,line.strip())
