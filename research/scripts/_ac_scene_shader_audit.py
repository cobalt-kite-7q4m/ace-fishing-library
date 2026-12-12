"""Read APK shaders, resource bindings and settings for exact scene shader work."""
from pathlib import Path
import hashlib,json,re,sys
import UnityPy
from UnityPy.helpers import CompressionHelper

sys.stdout.reconfigure(encoding='utf-8')
ROOT=Path('D:/GameRip/acefishing/build/apk_10_3_1_Data')
LOG=Path('D:/GameRip/acefishing/logs/scene_atmosphere_20261029')
OUT=LOG/'shaders';OUT.mkdir(parents=True,exist_ok=True)
wanted=['Custom/WC_Sky','Custom/WC_UnlitAlpha','Custom/WC_AlphaVertexLit','Custom/RGB_A_VertexLit','Mobile/VertexLit (Only Directional Lights)','Mobile/Diffuse','Particles/Standard Unlit','Unlit/Texture']
hits=[];settings=[];resources=[];errors=[]
for i,p in enumerate(sorted(ROOT.rglob('*'))):
    if not p.is_file() or not (re.fullmatch('[a-f0-9]{32}',p.name) or p.name in ['globalgamemanagers','globalgamemanagers.assets','resources.assets','unity_builtin_extra','unity default resources']):continue
    try:
        env=UnityPy.load(str(p))
        for o in env.objects:
            if o.type.name in ['PlayerSettings','RenderSettings','PhysicsManager']:
                settings.append({'file':str(p.relative_to(ROOT)),'id':str(o.path_id),'type':o.type.name,'tree':o.read_typetree()})
            elif o.type.name=='ResourceManager':
                tree=o.read_typetree()
                resources.append({'file':str(p.relative_to(ROOT)),'tree':tree})
            elif o.type.name=='Shader':
                s=o.read();tree=o.read_typetree();name=tree.get('m_ParsedForm',{}).get('m_Name') or s.m_Name
                if name not in wanted:continue
                tree.pop('compressedBlob',None)
                row={'file':str(p.relative_to(ROOT)),'fileSha256':hashlib.sha256(p.read_bytes()).hexdigest(),'id':str(o.path_id),'name':name,'tree':tree,'programs':[]}
                for idx,platform in enumerate(s.platforms or []):
                    def at(a):return a[idx][0] if isinstance(a[idx],list) else a[idx]
                    off,size,total=at(s.offsets),at(s.compressedLengths),at(s.decompressedLengths)
                    gpu=CompressionHelper.decompress_lz4(bytes(s.compressedBlob)[off:off+size],total)
                    dest=OUT/(re.sub(r'[^A-Za-z0-9_]','_',name)+'_'+p.name+'_'+str(platform))
                    dest.with_suffix('.bin').write_bytes(gpu)
                    programs=[];start=0
                    while True:
                        start=gpu.find(b'#ifdef VERTEX',start)
                        if start<0:break
                        end=gpu.find(b'\0',start);end=end if end>=0 else len(gpu)
                        text=gpu[start:end].decode('utf-8');q=dest.with_name(dest.name+'_'+str(len(programs))).with_suffix('.glsl.txt');q.write_text(text,'utf-8');programs.append(q.name);start=end
                    row['programs'].append({'platform':int(platform),'sha256':hashlib.sha256(gpu).hexdigest(),'binary':dest.with_suffix('.bin').name,'glsl':programs})
                hits.append(row)
                print(name,p.name,o.path_id,flush=True)
    except Exception as ex:errors.append({'file':str(p),'error':str(ex)})
(LOG/'apk_shaders.json').write_text(json.dumps(hits,ensure_ascii=False,indent=1),'utf-8')
(LOG/'apk_settings.json').write_text(json.dumps(settings,ensure_ascii=False,indent=1),'utf-8')
(LOG/'apk_resource_bindings.json').write_text(json.dumps(resources,ensure_ascii=False,indent=1),'utf-8')
(LOG/'apk_shader_errors.json').write_text(json.dumps(errors,ensure_ascii=False,indent=1),'utf-8')
print('DONE shaders',len(hits),'settings',len(settings),'resource tables',len(resources),'errors',len(errors),flush=True)
