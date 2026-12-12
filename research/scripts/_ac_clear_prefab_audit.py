"""Read original serialized UI bindings, beyond the BattleClear field's name."""
import json,re,sys,zipfile
from pathlib import Path
import UnityPy
sys.stdout.reconfigure(encoding='utf-8')
ROOT=Path('D:/GameRip/acefishing');LOG=ROOT/'logs/black_clear_20261029';out=[]
NEEDLES=[b'popup2_landing_stamp_clear',b'm_imgStampBattleClear']
def hits(x,path=''):
    found=[]
    if isinstance(x,dict):
        for k,v in x.items():
            q=path+'/'+str(k)
            if 'StampBattleClear' in str(k):found.append({'path':q,'value':v})
            found.extend(hits(v,q))
    elif isinstance(x,(list,tuple)):
        for i,v in enumerate(x):found.extend(hits(v,path+'/'+str(i)))
    elif isinstance(x,str) and len(x)<200 and 'popup2_landing_stamp_clear' in x:
        found.append({'path':path,'value':x})
    return found
for p in [ROOT/'src/apk/application_2014.apk',ROOT/'src/apk/acefishing_v10.3.1.apk']:
    with zipfile.ZipFile(p) as z:
        for name in z.namelist():
            if not name.startswith('assets/bin/Data/') or name.endswith(('.resS','.dll','.dat','.resource')):continue
            b=z.read(name)
            if not any(n in b for n in NEEDLES):continue
            record={'apk':p.name,'file':name,'objects':[],'parseErrors':0};out.append(record)
            env=UnityPy.load(b)
            for o in env.objects:
                if o.type.name!='MonoBehaviour':continue
                try:t=o.read_typetree()
                except Exception:record['parseErrors']+=1;continue
                found=hits(t)
                if not found:continue
                go=t.get('m_GameObject',{}).get('m_PathID',0)
                try:go_name=o.assets_file.objects[go].read().m_Name
                except Exception:go_name=None
                row={'id':o.path_id,'gameObject':go_name,'hits':found,'bindings':[]};record['objects'].append(row)
                for h in found:
                    v=h['value']
                    if not isinstance(v,dict) or not v.get('m_PathID'):continue
                    target=o.assets_file.objects.get(v['m_PathID'])
                    if target:
                        try:
                            tree=target.read_typetree()
                            row['bindings'].append({'id':target.path_id,'type':target.type.name,'tree':tree})
                        except Exception as e:row['bindings'].append({'error':str(e)})
            print(json.dumps({'apk':p.name,'file':name,'matchedObjects':len(record['objects']),'parseErrors':record['parseErrors']},ensure_ascii=False),flush=True)
            (LOG/'clear_prefab_bindings.json').write_text(json.dumps(out,ensure_ascii=False,indent=1,default=str),'utf-8')
print('COMPLETE',len(out),flush=True)
