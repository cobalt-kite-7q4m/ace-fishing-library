"""Acquire Ace Fishing scene assets from the phone snapshot, without editing sources.

Raw bundles, their manifest hashes, decoded textures, exact typetrees and shader
GPU blobs are the evidence. No runtime/rendering equivalence is implied.
"""
from pathlib import Path
import collections
import hashlib
import json
import re
import shutil
import sys

import UnityPy
from UnityPy.helpers import CompressionHelper

sys.stdout.reconfigure(encoding='utf-8')
BASE = Path(__file__).resolve().parents[1]
ROOT = Path('D:/GameRip/acefishing')
SOURCE = ROOT/'src/phone/files_all/files/patch_asset_2021357_1'
OUT = BASE/'packs/acefishing/scenes'
LOG = ROOT/'logs/scenes_20261029'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def safe(name):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name).strip().rstrip('.') or 'unnamed'


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1,
        default=lambda x: {'bytesHex': bytes(x).hex()} if isinstance(x,(bytes,bytearray)) else str(x)), 'utf-8')


def extract_one(path, kind, manifest):
    data = path.read_bytes()
    md5 = hashlib.md5(data).hexdigest().upper()
    expected = manifest.get(path.name)
    assert expected and expected == (md5,len(data)), (path.name,expected,md5,len(data))
    source_copy = OUT/'source'/path.name
    source_copy.parent.mkdir(parents=True,exist_ok=True)
    if not source_copy.exists(): shutil.copy2(path,source_copy)
    assert source_copy.read_bytes() == data
    env = UnityPy.load(str(path))
    objects = list(env.objects)
    row = {'bundle':path.name,'kind':kind,'bytes':len(data),'sha256':digest(data),
        'md5':md5,'manifestMatches':True,'source':str(path),
        'sourceCopy':str(source_copy.relative_to(OUT)).replace('\\','/'),
        'unityVersions':sorted({'.'.join(map(str,f.unity_version)) if isinstance(f.unity_version,tuple) else str(f.unity_version) for f in env.assets}),
        'counts':dict(collections.Counter(o.type.name for o in objects)),
        'container':[{'path':k,'pathId':str(ptr.path_id),'fileId':ptr.file_id} for k,ptr in env.container.items()],
        'externals':[{'file':f.name,'paths':[e.path for e in f.externals]} for f in env.assets],
        'textures':[],'prefabs':[],'audio':[],'errors':[]}
    raw = []
    for o in objects:
        objrow = {'id':str(o.path_id),'type':o.type.name,'serializedBytes':o.byte_size}
        try:
            if o.type.name == 'Texture2D':
                t=o.read(); im=t.image.convert('RGBA')
                dest=OUT/'textures'/path.stem/(safe(t.m_Name)+'__'+str(o.path_id)+'.png')
                dest.parent.mkdir(parents=True,exist_ok=True); im.save(dest)
                row['textures'].append({'id':str(o.path_id),'name':t.m_Name,
                    'width':im.width,'height':im.height,'unityFormat':int(t.m_TextureFormat),
                    'png':str(dest.relative_to(OUT)).replace('\\','/'),
                    'sha256':digest(dest.read_bytes()),'rgbaSha256':digest(im.tobytes())})
                objrow.update(name=t.m_Name,width=im.width,height=im.height,format=int(t.m_TextureFormat))
            elif o.type.name == 'Mesh':
                m=o.read(); objrow.update(name=m.m_Name,vertices=m.m_VertexData.m_VertexCount,
                    submeshes=[{'firstByte':s.firstByte,'indexCount':s.indexCount,'baseVertex':s.baseVertex,'topology':int(s.topology)} for s in m.m_SubMeshes])
            elif o.type.name == 'Shader':
                s=o.read(); tree=o.read_typetree(); tree.pop('compressedBlob',None)
                name=tree.get('m_ParsedForm',{}).get('m_Name') or s.m_Name
                objrow.update(name=name,tree=tree,gpuPrograms=[])
                if s.compressedBlob:
                    for i,platform in enumerate(s.platforms):
                        def first(a): return a[i][0] if isinstance(a[i],list) else a[i]
                        off,n,un=first(s.offsets),first(s.compressedLengths),first(s.decompressedLengths)
                        gpu=CompressionHelper.decompress_lz4(bytes(s.compressedBlob)[off:off+n],un)
                        dest=OUT/'shaders'/path.stem/(safe(name)+'__'+str(o.path_id)+'__'+str(platform))
                        dest.parent.mkdir(parents=True,exist_ok=True); dest.with_suffix('.bin').write_bytes(gpu)
                        start=gpu.find(b'#ifdef VERTEX')
                        glsl=None
                        if start>=0:
                            end=gpu.find(b'\x00',start)
                            glsl=gpu[start:end if end>=0 else len(gpu)].decode('utf-8')
                            dest.with_suffix('.glsl.txt').write_text(glsl,'utf-8')
                        objrow['gpuPrograms'].append({'platform':int(platform),'sha256':digest(gpu),
                            'binary':str(dest.with_suffix('.bin').relative_to(OUT)).replace('\\','/'),
                            'glsl':str(dest.with_suffix('.glsl.txt').relative_to(OUT)).replace('\\','/') if glsl else None})
            elif o.type.name == 'AudioClip':
                a=o.read();objrow.update(name=a.m_Name)
                for fn,aud in a.samples.items():
                    dest=OUT/'audio'/path.stem/safe(fn);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(aud)
                    row['audio'].append({'name':a.m_Name,'file':str(dest.relative_to(OUT)).replace('\\','/'),'sha256':digest(aud)})
            elif o.type.name != 'AssetBundle':
                objrow['tree']=o.read_typetree()
            if o.type.name == 'GameObject':
                name=objrow['tree'].get('m_Name','')
                paths=[c['path'] for c in row['container'] if c['pathId']==str(o.path_id) and c['path'].endswith('.prefab')]
                if paths: row['prefabs'].append({'id':str(o.path_id),'name':name,'containerPaths':paths})
        except Exception as exc:
            objrow['error']=str(exc);row['errors'].append({'id':str(o.path_id),'type':o.type.name,'error':str(exc)})
        raw.append(objrow)
    dest=OUT/'raw'/(path.stem+'.json');write_json(dest,{'bundle':path.name,'objects':raw})
    row['raw']=str(dest.relative_to(OUT)).replace('\\','/')
    print(path.name,kind,row['counts'].get('Mesh',0),'meshes',len(row['textures']),'textures',len(row['prefabs']),'prefabs','errors',len(row['errors']),flush=True)
    return row


def main():
    OUT.mkdir(parents=True,exist_ok=True);LOG.mkdir(parents=True,exist_ok=True)
    manifest={}
    for line in (SOURCE/'hash.txt').read_text('utf-8-sig').splitlines():
        bits=line.split()
        if len(bits)==3:manifest[bits[0]]=(bits[1].upper(),int(bits[2]))
    main_paths=sorted(p for p in SOURCE.glob('M_*.unity3d') if re.fullmatch(r'M_\d{4}',p.stem))
    support=['Sky','Ingame','WaterRipple','bg_01','SecretSpot','WorldBoss','FantasyAquarium','aquarium_water']
    support += ['tex_wave'+str(i).zfill(3) for i in range(5)]
    world=['WorldMapGroup'+str(i).zfill(2) for i in range(1,8)]+['MapLargeImage']
    audio=['amb_lake','amb_river','amb_sea_01','amb_sea_vacation_spot','BGM_Main','BGM_Fish','BGM_Boss']
    selected=[(p,'fishing_scene') for p in main_paths]
    for kind,stems in [('environment_support',support),('world_map',world),('ambient_audio',audio)]:
        selected.extend((SOURCE/(s+'.unity3d'),kind) for s in stems)
    rows=[extract_one(p,kind,manifest) for p,kind in selected]
    data_path=ROOT/'src/phone/data_plain.txt'
    font_path=ROOT/'src/phone/files_all/files/patch_font/font5.txt'
    data=json.loads(data_path.read_text('utf-8-sig'));font={r['k']:r['v'] for r in json.loads(font_path.read_text('utf-8-sig'))}
    prefabs={p['name'].lower():{'bundle':r['bundle'],**p} for r in rows if r['kind']=='fishing_scene' for p in r['prefabs']}
    maps=[]
    for i,m in enumerate(data['MapData']):
        target=m['m7'];found=prefabs.get(target.lower())
        maps.append({'id':m['m2'],'name':font.get(m['m2']+'_Name'),
            'sourceOrder':i,'sourceRow':m,'resourceNameFromM7':target,
            'nameMatchedPrefab':found,'status':'prefab_name_match' if found else 'missing'})
    summary={'bundles':len(rows),'sceneBundles':len(main_paths),
        'scenePrefabs':sum(p['name'].lower().startswith('m_') for r in rows if r['kind']=='fishing_scene' for p in r['prefabs']),
        'boatPrefabs':sum(p['name'].lower().startswith('bo_') for r in rows if r['kind']=='fishing_scene' for p in r['prefabs']),
        'textureOccurrences':sum(len(r['textures']) for r in rows),
        'uniqueTextureRGBA':len({t['rgbaSha256'] for r in rows for t in r['textures']}),
        'mapRows':len(maps),'mapRowsNameMatched':sum(m['status']=='prefab_name_match' for m in maps),
        'audioFiles':sum(len(r['audio']) for r in rows),'errors':sum(len(r['errors']) for r in rows)}
    catalog={'schema':1,'sourceSnapshot':str(SOURCE),'unityPyVersion':UnityPy.__version__,
        'dataSha256':digest(data_path.read_bytes()),'fontSha256':digest(font_path.read_bytes()),
        'scope':'Acquired local phone snapshot only; no current-online completeness claim.',
        'summary':summary,'bundles':rows,'maps':maps,
        'mappingInterpretation':'MapData.m7 is m_strFileName in the acquired 10.3.1 code; InGameProc.LoadingWaterReq uses it to load the scene. Special-mode environment overrides remain under audit.',
        'pending':['Modern runtime camera, scene repositioning and day/night/weather selection',
            'Dynamic water shader, reflection/refraction and splash triggering',
            'Particle simulation and animated boat behavior in previews',
            'Runtime behavior cannot be inferred from prefab presence alone']}
    write_json(OUT/'catalog.json',catalog);write_json(LOG/'acquisition.json',catalog)
    write_json(OUT/'raw/MapData.json',data['MapData'])
    print(json.dumps(summary,ensure_ascii=False,indent=2),flush=True)


if __name__=='__main__':main()
