"""Export verified current scene environment constants, shader evidence and water meshes."""
from pathlib import Path
import hashlib,json,re,shutil,sqlite3,struct,sys
import UnityPy
from ac_scene_inventory import BASE,OUT,write_json,digest
from ac_scene_export import mesh_arrays

sys.stdout.reconfigure(encoding='utf-8')
LOG=Path('D:/GameRip/acefishing/logs/scene_atmosphere_20261029')
APK=Path('D:/GameRip/acefishing/build/apk_10_3_1_Data')
NATIVE=Path('D:/钓鱼发烧友脚本/artifacts/acefishing-source-review/latest-10.3.1')
DEST=OUT/'assembled'


def main():
    image=(NATIVE/'emulated-game-library/libil2cpp.virtual-memory.bin').read_bytes()
    metadata=(NATIVE/'emulated-metadata-loader/global-metadata.decoded.dat').read_bytes()
    db=sqlite3.connect(NATIVE/'current-version-metadata-index/metadata.sqlite')
    def pool(address,count):return list(struct.unpack_from('<'+str(count)+'f',image,address))
    def defaults(name,count):
        fid=db.execute('SELECT id FROM fields WHERE name=?',(name,)).fetchone()[0]
        off,size=struct.unpack_from('<II',metadata,8+8*7);blob=struct.unpack_from('<II',metadata,8+8*8)[0]
        row=next(struct.unpack_from('<3i',metadata,pos) for pos in range(off,off+size,12) if struct.unpack_from('<i',metadata,pos)[0]==fid)
        return {'fieldId':fid,'metadataOffset':hex(blob+row[2]),'values':list(struct.unpack_from('<'+str(count)+'f',metadata,blob+row[2]))}
    intensity=defaults('1CEEB050FA7F66C3D2A9EC67492C20E11F842FB54DBF82D48AFA9E6351872C3F',3)
    data={'nativeImageSha256':digest(image),'metadataSha256':digest(metadata),
        'mainLight':{'position':pool(0x4e2d850+8,2)+[struct.unpack('<f',struct.pack('<I',0xbf6e147b))[0]],
            'eulerUnity':pool(0x4e2d838,2)+[0],
            'colors':[pool(0x4e2d860+i*16,4) for i in range(3)],'intensities':intensity['values'],
            'intensityEvidence':intensity,'cullingMask':0x8001f},
        'cycle':{'period':3600,'ends':[1200,1210,2400,2410,3590,3600],'transitionSeconds':10,
            'lightIndices':list(struct.unpack_from('<12i',image,0x4e19b80)),
            'waterIndices':list(struct.unpack_from('<12i',image,0x4e19bb0))},
        'moon':{'z':14,'upChanceNumerator':7,'upChanceDenominator':10,'startX':[-5,5],
            'startYUp':-1.5,'startYDown':5,'endYUp':5,'endYDown':-1,
            'speedInGame':pool(0x4ded510,1)[0],'fadeRate':pool(0x4d31d40,1)[0],
            'sourceMethods':['0x42e76ac','0x42e79bc','0x42e7be4','0x42e7cb8']},
        'boatEffectReplay':{'seconds':[3.5,6.5],'method':'0x42db550','match':'first direct boat child whose name contains _ef at index >= 1'},
        'sourceMethods':{'constants':'0x478d184','cycleSettings':'0x42dd360','cycleUpdate':'0x42dfdac',
            'skyBlend':'0x42e0c50','colorBlend':'0x42e0ca8','intensityBlend':'0x42e0ddc',
            'farShader':'0x42dfb3c','objectVisibility':'0x42e7040 / 0x42e7134','mapIndex':'0x478e7ac'},
        'shaders':json.loads((LOG/'apk_shaders.json').read_text('utf-8'))}
    assert data['mainLight']['eulerUnity']==[33,0,0] and data['cycle']['lightIndices']==[0]*4+[1]*4+[2]*4
    settings=json.loads((LOG/'apk_settings.json').read_text('utf-8'))
    data['colorSpace']=next(r['tree']['m_ActiveColorSpace'] for r in settings if r['type']=='PlayerSettings')
    data['gravity']=next(r['tree']['m_Gravity'] for r in settings if r['type']=='PhysicsManager')
    assert data['colorSpace']==0
    data['shaderStates']={}
    for shader in data['shaders']:
        state=shader['tree']['m_ParsedForm']['m_SubShaders'][0]['m_Passes'][0]['m_State'];blend=state['rtBlend0']
        data['shaderStates'][shader['name']]={'src':blend['srcBlend']['val'],'dst':blend['destBlend']['val'],'op':blend['blendOp']['val'],'zTest':state['zTest']['val'],'zWrite':state['zWrite']['val'],'cull':state['culling']['val']}
    evidence=DEST/'evidence/atmosphere';evidence.mkdir(parents=True,exist_ok=True)
    for p in (LOG/'native').glob('*.asm.txt'):shutil.copy2(p,evidence/p.name)
    for r in data['shaders']:
        for prog in r['programs']:
            for name in [prog['binary'],*prog['glsl']]:shutil.copy2(LOG/'shaders'/name,evidence/name)
    for name in ['apk_settings.json','render_settings.json','apk_resource_bindings.json','particle_inventory.json']:
        shutil.copy2(LOG/name,evidence/name)
    methods=json.loads((LOG/'native/scene_methods.json').read_text('utf-8'))
    for row in methods:
        row['sourceDisassembly']=row['disassembly'];row['disassembly']=Path(row['disassembly']).name
    write_json(evidence/'current_native_methods.json',methods)
    # ResourceManager external file ids resolve the game's Resources.Load path.
    env=UnityPy.load(str(APK/'globalgamemanagers'))
    rm=next(o for o in env.objects if o.type.name=='ResourceManager')
    container=rm.read().m_Container
    meshes=[]
    for name,ptr in container:
        if not name.startswith('map/watersurface/msh_wave') or ptr.type.name!='GameObject':continue
        go=ptr.read();mf=next(c.component.read() for c in go.m_Component if c.component.type.name=='MeshFilter')
        m=mf.m_Mesh.read();pos,norm,uv,col,tri=mesh_arrays(m)
        meshes.append({'name':name,'meshName':m.m_Name,'position':pos.tolist(),'normal':norm.tolist() if norm is not None else None,'uv':uv.tolist(),'triangles':[a.tolist() for a in tri]})
    assert len(meshes)==5,[r['name'] for r in meshes]
    write_json(DEST/'water-meshes.json',sorted(meshes,key=lambda r:r['name']))
    data['waterMeshes']='water-meshes.json'
    write_json(DEST/'atmosphere.json',data)
    manifest=json.loads((DEST/'manifest.json').read_text('utf-8'))
    inventory=[]
    for row in manifest['entries']:
        path=DEST/row['data'];scene=json.loads(path.read_text('utf-8'))
        pending=['Exact engine ambient SH/light-probe globals and postprocessing are not captured',
            'Full weather/lightning controllers and unsupported particle renderer boundaries remain under audit']
        if row['name'].startswith('M_9100'):pending.append('Deep-sea gameplay-selected entry phase is unresolved; default remains an explicitly marked assembly inspection state')
        if not row['boat']:pending.append('No boat prefab matched; no replacement boat inserted')
        if any(e['pending'] for e in scene['emitters']):pending.append('Active Noise/Trail modules retained as pending; no invented random motion or ribbon substitute')
        for e in scene['emitters']:
            if e['renderer']['m_RenderMode']==1 and 'StretchRendererBoundaries' not in e['pending']:e['pending'].append('StretchRendererBoundaries')
            ini=e['particle']['InitialModule']
            if ini['rotation3D'] and e['renderer']['m_RenderMode']==0:
                axes=[ini['startRotationX'],ini['startRotationY']]
                if any(c['minMaxState']!=0 or c['scalar']!=0 for c in axes):
                    if 'BillboardRotationXY' not in e['pending']:e['pending'].append('BillboardRotationXY')
            inventory.append({'scene':row['name'],'path':e['path'],'shader':e['shader'],'passIndex':e['shaderPassIndex'],
                'mode':e['renderer']['m_RenderMode'],'simulationSpace':e['particle']['moveWithTransform'],'pending':e['pending']})
        scene['pending']=pending;row['pending']=pending;write_json(path,scene)
    manifest['schema']=2;manifest['atmosphere']='atmosphere.json';manifest['entries'].sort(key=lambda r:r['name'])
    manifest['scope']='Current-version source assembly plus verified direct-light/day-night bindings. Ambient SH, postprocessing, active Noise/Trail and listed boundaries remain unverified.'
    write_json(DEST/'manifest.json',manifest)
    write_json(LOG/'particle_inventory_final.json',inventory)
    write_json(evidence/'particle_inventory_final.json',inventory)
    print(json.dumps({'lightColors':data['mainLight']['colors'],'intensities':intensity['values'],'waterMeshes':len(meshes),'shaders':len(data['shaders']),'colorSpace':data['colorSpace']},indent=1))


if __name__=='__main__':main()
