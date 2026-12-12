"""Trace all original material assignments for the black axolotl, read-only."""
import hashlib,json,struct,sys
from pathlib import Path
import UnityPy
sys.stdout.reconfigure(encoding='utf-8')
ROOT=Path('D:/GameRip/acefishing')
LOG=ROOT/'logs/particle_followup_20261029/black_axolotl'
LOG.mkdir(parents=True,exist_ok=True)
p=ROOT/'src/phone/files_all/files/patch_asset_2021357_1/tex_0428.unity3d'
env=UnityPy.load(str(p)); rows=[]
trees={o.path_id:o.read_typetree() for o in env.objects if o.type.name in ('Transform','GameObject')}
transforms={k:v for k,v in trees.items() if 'm_Father' in v}
by_go={t['m_GameObject']['m_PathID']:t for t in transforms.values()}
def go_path(go_id):
    parts=[];seen=set()
    while go_id and go_id not in seen:
        seen.add(go_id);parts.append(trees[go_id]['m_Name'])
        parent=transforms.get(by_go.get(go_id,{}).get('m_Father',{}).get('m_PathID'))
        go_id=parent['m_GameObject']['m_PathID'] if parent else 0
    return '/'.join(reversed(parts))
for o in env.objects:
    if o.type.name in ('Material','SkinnedMeshRenderer','MeshRenderer','GameObject','AssetBundle','Mesh','Texture2D'):
        t=o.read_typetree();row={'type':o.type.name,'id':o.path_id,'tree':t}
        if o.type.name=='Texture2D':
            d=o.read();im=d.image;im.save(LOG/(d.m_Name+'.png'))
            row['pixels_sha256']=hashlib.sha256(im.tobytes()).hexdigest()
            # Raw bytes are deliberately not printed.
            for k in ('image data','m_StreamData'):t.pop(k,None)
        if o.type.name=='Mesh':
            row['tree']={k:v for k,v in t.items() if k in ('m_Name','m_SubMeshes','m_LocalAABB')}
        if 'Renderer' in o.type.name:row['hierarchy']=go_path(t['m_GameObject']['m_PathID'])
        rows.append(row)
(LOG/'assignments.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2,default=str),'utf-8')
for r in rows:
    t=r['tree']
    if r['type'] in ('Material','Texture2D'):print(r['type'],r['id'],t.get('m_Name'),t.get('m_Shader'),t.get('m_SavedProperties',{}).get('m_TexEnvs'))
    elif 'Renderer' in r['type']:print(r['type'],r.get('hierarchy'),t.get('m_Materials'),t.get('m_Enabled'))
    elif r['type']=='AssetBundle':print('AssetBundle',t.get('m_Container'))
for p in [ROOT/'archives/fish_glb_all/MSH_00_SouthAmericanLungfish.glb',ROOT/'build/fish_glb_v8/feb_fi_0428_01.glb']:
    b=p.read_bytes();n=struct.unpack_from('<I',b,12)[0];j=json.loads(b[20:20+n])
    print(str(p),json.dumps({'materials':j.get('materials'),'images':j.get('images'),'meshes':[(m.get('name'),[pr.get('material') for pr in m['primitives']]) for m in j.get('meshes',[])]},ensure_ascii=False))
