"""Find original celestial scenery and cameras in the acquired APK data."""
import json
from pathlib import Path
import re
import sys
import UnityPy

sys.stdout.reconfigure(encoding='utf-8')
ROOT=Path('D:/GameRip/acefishing/build/apk_10_3_1_Data')
OUT=Path('D:/GameRip/acefishing/logs/scene_restore_20261029')
pattern=re.compile(r'planet|earth|jupiter|saturn|solar|star|pyramid|galaxy|space|universe|nebula|ring|ingamecamera|maincamera',re.I)
hits=[];errors=[]
for i,p in enumerate(sorted(ROOT.rglob('*'))):
    if not p.is_file() or p.suffix.lower() in ('.ress','.resource','.dat','.dll','.xml','.so','.json','.split1'):continue
    if not (re.fullmatch(r'[a-f0-9]{32}',p.name) or p.name in ('globalgamemanagers','globalgamemanagers.assets','resources.assets') or p.name.startswith('level')):continue
    try:
        env=UnityPy.load(str(p))
        for o in env.objects:
            if o.type.name not in ('GameObject','Texture2D','Material','Mesh','MonoScript','Camera'):continue
            d=o.read();name=getattr(d,'m_Name','')
            if o.type.name=='Camera':
                try:name=d.m_GameObject.read().m_Name
                except Exception:pass
            if pattern.search(name):
                row={'file':str(p.relative_to(ROOT)),'id':str(o.path_id),'type':o.type.name,'name':name}
                if o.type.name in ('GameObject','Camera'):row['tree']=o.read_typetree()
                hits.append(row)
    except Exception as ex:errors.append({'file':p.name,'error':str(ex)})
    if i%300==0:print(i,'files',len(hits),'hits',flush=True)
(OUT/'apk_celestial_hits.json').write_text(json.dumps({'hits':hits,'errors':errors},ensure_ascii=False,indent=1),'utf-8')
print('DONE',len(hits),'hits',len(errors),'errors',flush=True)
for r in hits:print(r['file'],r['id'],r['type'],r['name'])
