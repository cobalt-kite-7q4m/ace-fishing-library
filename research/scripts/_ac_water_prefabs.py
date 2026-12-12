"""Save current APK's original splash assets and references; never invent triggers."""
import json,sys
from pathlib import Path
import UnityPy
sys.stdout.reconfigure(encoding='utf-8')
ROOT=Path('D:/GameRip/acefishing/build/apk_10_3_1_Data')
OUT=Path('D:/GameRip/acefishing/logs/fx_jump_20261028/source_water_texture')
rows=[]
targets=[('jump','dcc3034a5d1b9454a9b1de43e6b82bd0'),('splash','edfb5080d27dd4a29a5d63bac9e9cb48'),
         ('line','948c553d23e134964a44284c58bd457a'),('water_surface','4785eeae49206e34181962176651d66b')]
for role,fn in targets:
    env=UnityPy.load(str(ROOT/fn));row={'role':role,'file':fn,'objects':[],'textures':[]}
    for o in list(env.objects):
        if o.type.name in ('GameObject','Transform','ParticleSystem','ParticleSystemRenderer','MeshRenderer','MeshFilter','Material'):
            row['objects'].append({'id':o.path_id,'type':o.type.name,'tree':o.read_typetree()})
        if o.type.name not in ('ParticleSystemRenderer','MeshRenderer'):continue
        for ptr in o.read().m_Materials:
            if not ptr.path_id:continue
            m=ptr.read();row['objects'].append({'type':'ResolvedMaterial','name':m.m_Name,'tree':ptr.read_typetree()})
            row['objects'].append({'type':'ResolvedShader','tree':m.m_Shader.read_typetree()})
            for slot,v in m.m_SavedProperties.m_TexEnvs:
                if not v.m_Texture.path_id:continue
                t=v.m_Texture.read();dest=OUT/(role+'_'+slot+'_'+t.m_Name+'.png')
                t.image.save(dest);row['textures'].append({'slot':slot,'name':t.m_Name,'path':str(dest)})
    rows.append(row)
(OUT/'water_original_prefabs.json').write_text(json.dumps(rows,ensure_ascii=False,default=str,indent=1),encoding='utf-8')
for row in rows:print(row['role'],len(row['objects']),row['textures'])
