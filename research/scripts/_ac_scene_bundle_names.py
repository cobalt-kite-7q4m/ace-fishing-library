"""Index original names across all acquired phone bundles for missing scenery."""
import concurrent.futures
import json
from pathlib import Path
import re
import sys
import UnityPy

sys.stdout.reconfigure(encoding='utf-8')
SOURCE=Path('D:/GameRip/acefishing/src/phone/files_all/files/patch_asset_2021357_1')
OUT=Path('D:/GameRip/acefishing/logs/scene_restore_20261029')
pattern=re.compile('planet|earth|satu|cosm|space|star|ring|crack|universe|galaxy|sky|pyramid',re.I)
def scan(p):
    try:
        env=UnityPy.load(str(p));objects=[]
        for o in env.objects:
            if o.type.name not in ('Texture2D','Mesh','GameObject','Material'):continue
            name=getattr(o.read(),'m_Name','')
            if pattern.search(name):objects.append({'id':str(o.path_id),'type':o.type.name,'name':name})
        return {'bundle':p.name,'hits':objects}
    except Exception as e:return {'bundle':p.name,'error':str(e)}
rows=[]
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
    for i,row in enumerate(pool.map(scan,sorted(SOURCE.glob('*.unity3d')))):
        rows.append(row)
        if i%300==0:print(i,flush=True)
(OUT/'bundle_celestial_names.json').write_text(json.dumps(rows,ensure_ascii=False,indent=1),'utf-8')
for r in rows:
    if r.get('hits'):print(r['bundle'],[(x['type'],x['name']) for x in r['hits'] if x['type']=='Texture2D'],flush=True)
