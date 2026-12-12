"""Search texture content across acquired bundles, not just axolotl-like names.

Similarity only ranks inspection candidates; it never authorizes a replacement.
"""
import concurrent.futures,hashlib,json,re,sys
from pathlib import Path
import numpy as np
from PIL import Image
import UnityPy
sys.stdout.reconfigure(encoding='utf-8')
ROOT=Path('D:/GameRip/acefishing');LOG=ROOT/'logs/trilingual_order_20261029/texture_search';LOG.mkdir(parents=True,exist_ok=True)
BD=ROOT/'src/phone/files_all/files/patch_asset_2021357_1'
ref=Image.open(ROOT/'logs/fx_jump_20261028/black_axolotl/tex_0423.unity3d_Tex_0423.png').convert('RGBA').resize((64,64))
def descriptor(im):
    a=np.asarray(im.convert('RGBA').resize((64,64)),dtype=np.float32)/255
    mask=(a[:,:,:3].max(2)>.04)&(a[:,:,3]>.05)
    gray=a[:,:,:3].mean(2);edge=np.abs(np.diff(gray,axis=0,prepend=gray[:1]))+np.abs(np.diff(gray,axis=1,prepend=gray[:,:1]))
    edge=edge.ravel();edge/=max(float(np.linalg.norm(edge)),1e-8)
    return mask,edge
refmask,refedge=descriptor(ref)
def scan(p):
    try:
        env=UnityPy.load(str(p));texs={};rows=[];mats=[]
        for o in env.objects:
            if o.type.name!='Texture2D':continue
            d=o.read();im=d.image.convert('RGBA');mask,edge=descriptor(im)
            union=np.logical_or(mask,refmask).sum();iou=float(np.logical_and(mask,refmask).sum()/max(1,union))
            cosine=float(edge@refedge);score=(iou+cosine)/2
            row={'bundle':p.name,'id':o.path_id,'texture':d.m_Name,'size':list(im.size),
                 'rgbaSha256':hashlib.sha256(im.tobytes()).hexdigest(),'maskIoU':round(iou,6),'edgeSimilarity':round(cosine,6),'score':round(score,6)}
            rows.append(row);texs[o.path_id]=d.m_Name
        match=re.fullmatch(r'tex_(\d{4})\.unity3d',p.name,re.I)
        if match:
            for o in env.objects:
                if o.type.name!='Material':continue
                d=o.read()
                if not re.fullmatch('mtr_'+match[1],d.m_Name,re.I):continue
                for key,v in d.m_SavedProperties.m_TexEnvs:
                    if key!='_MainTex':continue
                    name=texs.get(v.m_Texture.m_PathID)
                    if name and match[1] not in name:mats.append({'bundle':p.name,'material':d.m_Name,'mainTexture':name})
        return {'bundle':p.name,'textures':rows,'crossIdMaterials':mats}
    except Exception as e:return {'bundle':p.name,'error':str(e)[:250]}
files=sorted(BD.glob('*.unity3d'));records=[]
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
    for i,r in enumerate(pool.map(scan,files)):
        records.append(r)
        if i%100==0:print('scanned',i,'/',len(files),flush=True)
alltex=[r for b in records for r in b.get('textures',[])]
unique={}
for r in sorted(alltex,key=lambda x:-x['score']):unique.setdefault(r['rgbaSha256'],r)
ranked=sorted(unique.values(),key=lambda x:-x['score'])
candidates=ranked[:35]
for i,r in enumerate(candidates):
    env=UnityPy.load(str(BD/r['bundle']));obj=next(o for o in env.objects if o.type.name=='Texture2D' and o.path_id==r['id'])
    path=LOG/(str(i).zfill(2)+'_'+re.sub(r'[^\w.-]','_',r['texture'])+'.png');obj.read().image.save(path);r['png']=str(path)
report={'bundles':len(records),'textures':len(alltex),'uniqueRGBA':len(unique),'errors':[r for r in records if 'error' in r],
        'crossIdMaterials':[r for b in records for r in b.get('crossIdMaterials',[])],
        'candidates':candidates,'reference':'original pink axolotl texture; content similarity is a lead only','records':records}
(LOG/'content_inventory.json').write_text(json.dumps(report,ensure_ascii=False,indent=1),'utf-8')
thumbs=Image.new('RGB',(700,140*7),(22,27,34))
from PIL import ImageDraw
draw=ImageDraw.Draw(thumbs)
for i,r in enumerate(candidates):
    x=(i%5)*140;y=(i//5)*140;im=Image.open(r['png']).convert('RGBA');im.thumbnail((124,110));thumbs.paste(im,(x+8,y+5),im)
    draw.text((x+5,y+116),str(i)+' '+r['texture'][:17],fill='white')
thumbs.save(LOG/'ranked_candidates.jpg')
print(json.dumps({k:report[k] for k in ('bundles','textures','uniqueRGBA','errors','crossIdMaterials')},ensure_ascii=False),flush=True)
