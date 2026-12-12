"""Extract APK data without modifying source; inventory resources and native links."""
import json,re,sys,zipfile
from pathlib import Path
import UnityPy
sys.stdout.reconfigure(encoding='utf-8')
ROOT=Path('D:/GameRip/acefishing');OUT=ROOT/'build/apk_10_3_1_Data'
LOG=ROOT/'logs/fx_jump_20261028/source_water_texture'
OUT.mkdir(parents=True,exist_ok=True)
with zipfile.ZipFile(ROOT/'src/apk/acefishing_v10.3.1.apk') as z:
    for i in z.infolist():
        if not i.filename.startswith('assets/bin/Data/') or i.is_dir():continue
        rel=Path(i.filename[len('assets/bin/Data/'):]);p=(OUT/rel).resolve()
        assert p.is_relative_to(OUT.resolve())
        if not p.exists():p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(z.read(i))
print('extracted',OUT,flush=True)
rows=[]
for p in [OUT/'globalgamemanagers',OUT/'globalgamemanagers.assets',OUT/'resources.assets',OUT/'level4',OUT/'level17']:
 if not p.exists():continue
 env=UnityPy.load(str(p));result={'source':p.name,'objects':[]}
 for o in env.objects:
  if o.type.name not in ('ResourceManager','GameObject','MonoScript','MonoBehaviour'):continue
  row={'id':o.path_id,'type':o.type.name}
  try:row['tree']=o.read_typetree()
  except Exception as e:row['error']=str(e)
  if o.type.name=='MonoBehaviour':
   try:row['script']=o.read().m_Script.read().m_Name
   except Exception:pass
  result['objects'].append(row)
 rows.append(result)
(LOG/'modern_resource_scene_links.json').write_text(json.dumps(rows,ensure_ascii=False,default=str),encoding='utf-8')
for r in rows:
 print(r['source'],len(r['objects']))
 for o in r['objects']:
  if o['type']=='ResourceManager':
   (LOG/(r['source']+'.resources.json')).write_text(json.dumps(o,ensure_ascii=False,indent=2),encoding='utf-8')
  if re.search(r'InGameProc|FishObject|Water|LineWave',o.get('script','')):print(o['id'],o.get('script'),list(o.get('tree',{})))
