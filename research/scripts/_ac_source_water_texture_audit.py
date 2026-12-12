"""Read-only source inventory for the axolotl texture and native water effects."""
import collections, concurrent.futures, hashlib, json, re, sys, zipfile
from pathlib import Path
import UnityPy
sys.stdout.reconfigure(encoding='utf-8')
ROOT=Path('D:/GameRip/acefishing')
LOG=ROOT/'logs/fx_jump_20261028/source_water_texture'
LOG.mkdir(parents=True,exist_ok=True)
PAT=re.compile(r'0428|salamand|axolotl|water|splash|ripple|fishjump|fishdive|wave|spray',re.I)
def scan(data,label):
    env=UnityPy.load(data)
    counts=collections.Counter(o.type.name for o in env.objects)
    hits=[]
    for o in env.objects:
        typ=o.type.name
        if typ not in ('GameObject','Texture2D','Material','Mesh','MonoScript','ParticleSystem','Shader'):continue
        if typ=='ParticleSystem':
            tree=o.read_typetree();name=o.read().m_GameObject.read().m_Name
        else:
            obj=o.read();name=getattr(obj,'m_Name','')
            tree=None
        if PAT.search(name) or typ=='ParticleSystem':
            row={'id':o.path_id,'type':typ,'name':name}
            if typ in ('ParticleSystem','Material'):row['tree']=tree or o.read_typetree()
            if typ=='Texture2D':
                row.update(width=obj.m_Width,height=obj.m_Height)
                if re.search(r'0428|salamand|axolotl',name,re.I):
                    out=LOG/(re.sub(r'[^\w.-]','_',label+'_'+name)+'.png')
                    obj.image.save(out);row['png']=str(out)
            hits.append(row)
    return {'source':label,'counts':dict(counts),'hits':hits}
def bundle(p):
    try:return scan(str(p),p.name)
    except Exception as e:return {'source':p.name,'error':str(e)}
if sys.argv[1]=='bundles':
    files=sorted((ROOT/'src/phone/files_all/files/patch_asset_2021357_1').glob('*.unity3d'))
    rows=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for i,r in enumerate(pool.map(bundle,files)):
            rows.append(r)
            if i%100==0:print(i,len(files),r['source'],flush=True)
    (LOG/'bundle_inventory.json').write_text(json.dumps(rows,ensure_ascii=False,default=str),encoding='utf-8')
else:
    rows=[]
    with zipfile.ZipFile(ROOT/'src/apk/acefishing_v10.3.1.apk') as z:
        for n in z.namelist():
            b=n.rsplit('/',1)[-1]
            if not n.startswith('assets/bin/Data/') or not (re.fullmatch(r'(?:sharedassets\d+\.assets|level\d+|globalgamemanagers\.assets|resources\.assets|unity_builtin_extra|[0-9a-f]{32})',b)):continue
            try:r=scan(z.read(n),n)
            except Exception as e:r={'source':n,'error':str(e)}
            rows.append(r)
            print(n,len(r.get('hits',[])),flush=True)
    (LOG/'apk_inventory.json').write_text(json.dumps(rows,ensure_ascii=False,default=str),encoding='utf-8')
print('saved',len(rows),flush=True)
