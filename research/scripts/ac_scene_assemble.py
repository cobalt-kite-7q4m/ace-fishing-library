"""Assemble current-source scenery, native water atlas settings and the player's boat.

Keeps the first-pass static files intact. Parameters are recovered input values;
unsupported runtime effects are explicitly listed, never substituted artwork.
"""
from pathlib import Path
import copy
import json
import math
import struct
import sys
import numpy as np
import UnityPy
from pygltflib import Animation,AnimationSampler,AnimationChannel,AnimationChannelTarget,TextureInfo
import ac_export_fish as E
from ac_scene_export import Exporter,ptr_id,transform_of,mesh_arrays
from ac_scene_inventory import OUT,SOURCE,write_json,digest

sys.stdout.reconfigure(encoding='utf-8')
LOG=Path('D:/GameRip/acefishing/logs/scene_restore_20261029')
DEST=OUT/'assembled'
NATIVE=Path('D:/钓鱼发烧友脚本/artifacts/acefishing-source-review/latest-10.3.1/emulated-game-library/libil2cpp.virtual-memory.bin')

# Exact switch and constant-pool values at InGameProc.<LoadingWaterReq>b__106_0.
WATER={1:{'sheets':3,'rows':4,'columns':4,'fps':30,'total':2048,'unit':512},
       2:{'sheets':1,'rows':5,'columns':5,'fps':30,'total':2048,'unit':408},
       3:{'sheets':4,'rows':4,'columns':4,'fps':33,'total':2048,'unit':512},
       4:{'sheets':1,'rows':5,'columns':5,'fps':30,'total':1024,'unit':204}}


class Assembler(Exporter):
    def __init__(self,env,bundle,catalog,water_id,sky):
        super().__init__(env,bundle,catalog)
        self.output_root=DEST/'glb';self.water_id=water_id;self.water=WATER[water_id]
        self.water_env=UnityPy.load(str(SOURCE/('tex_wave%03d.unity3d'%water_id)))
        self.water_textures=sorted([o for o in self.water_env.objects if o.type.name=='Texture2D'],key=lambda o:o.read().m_Name)
        self.sky=sky;self.roles={};self.animation_rows=[]

    def configure(self,scene,boat):
        self.scene=scene;self.boat=boat
        rt=next(t for t,(gid,go) in self.game.items() if str(gid)==scene['id'])
        # Current-version map-load callback explicitly resets the scene root.
        self.by[rt]['t']=(0.,0.,0.)
        if boat:
            bt=next(t for t,(gid,go) in self.game.items() if str(gid)==boat['id'])
            self.by[bt]['father']=rt;self.children[rt].append(bt)
        self.variant_roots={}
        self.daynight_roots={}
        for t,(_,go) in self.game.items():
            if go.m_Name in ('feb_dayobj','feb_nightobj','feb_dayobj_vt','feb_nightobj_vt','feb_alldayobj_vt'):
                self.daynight_roots[t]=bool(go.m_IsActive)
                go.m_IsActive=True # Native DayNightMapObject.Init controls these groups.
        if scene['name']=='M_8100_07':
            # Current MirageStraitGameProc.SetPyramidEffect enables exactly one
            # of these original groups, depending on the entering stage.
            for t,(_,go) in self.game.items():
                if go.m_Name in ('feb_pyramid_01','feb_pyramid_02','feb_pyramid_03'):
                    self.variant_roots[t]=bool(go.m_IsActive);go.m_IsActive=True

    def material(self,ptr):
        if ptr.path_id in self.material_cache:return self.material_cache[ptr.path_id]
        material=ptr.read();name=material.m_Name
        idx=super().material(ptr);gmat=self.b.g.materials[idx]
        if name in ('mtr_wave001','tex_s03_wave003test256'):
            ti,_=self.texture(self.water_textures[0])
            gmat.pbrMetallicRoughness.baseColorTexture=TextureInfo(index=ti)
            gmat.pbrMetallicRoughness.baseColorFactor=[1,1,1,1]
            gmat.alphaMode='OPAQUE';gmat.extras.update(runtimeRole='water',uvTransform=None,waterId=self.water_id)
            self.roles[str(ptr.path_id)]='water'
        elif name=='mtr_skyblue001':
            ti,_=self.texture(self.sky)
            gmat.pbrMetallicRoughness.baseColorTexture=TextureInfo(index=ti)
            gmat.pbrMetallicRoughness.baseColorFactor=[1,1,1,1]
            gmat.alphaMode='OPAQUE';gmat.extras.update(runtimeRole='sky',uvTransform=None)
            self.roles[str(ptr.path_id)]='sky'
        else:return idx
        gmat.doubleSided=True;gmat.extensions={'KHR_materials_unlit':{}}
        if 'KHR_materials_unlit' not in self.b.g.extensionsUsed:self.b.g.extensionsUsed.append('KHR_materials_unlit')
        self.warnings=[w for w in self.warnings if w.get('material')!=name]
        return idx

    def add_mesh(self,mesh,arrays,renderer):
        if mesh.m_Name=='msh_wave000' and arrays[2] is not None:
            arrays=list(arrays);uv=arrays[2].copy();ratio=self.water['unit']/self.water['total']
            uv[:,0]*=ratio;uv[:,1]=uv[:,1]*ratio+1-ratio;arrays[2]=uv
        return super().add_mesh(mesh,arrays,renderer)

    def before_save(self,ids,node_index,prefab):
        g=self.b.g;g.animations=[];clips={o.path_id:o.read() for o in self.env.objects if o.type.name=='AnimationClip'}
        for t,ni in node_index.items():g.nodes[ni].extras['unityLayer']=self.game[t][1].m_Layer
        for t,active in self.variant_roots.items():
            if t in node_index:g.nodes[node_index[t]].extras.update(unityActiveSelf=active,runtimeConditionalGroup=True)
        for t,active in self.daynight_roots.items():
            if t in node_index:g.nodes[node_index[t]].extras.update(unityActiveSelf=active,runtimeDayNightGroup=True)
        for root,clipids in E.map_anim_clips(self.env).items():
            if root not in node_index:continue
            prefix=E.full_path(self.by,root)
            lookup={E.full_path(self.by,t)[len(prefix):].strip('/'):node_index[t] for t in ids if E.full_path(self.by,t).startswith(prefix+'/') or t==root}
            for cid in clipids:
                clip=clips.get(cid)
                if not clip:continue
                channels=[]
                for key,pathkind in [('m_PositionCurves','translation'),('m_RotationCurves','rotation'),('m_ScaleCurves','scale')]:
                    for c in getattr(clip,key,None) or []:
                        if c.path in lookup:channels.append((c,lookup[c.path],pathkind))
                if not channels:continue
                duration=max(float(k.time) for c,_,_ in channels for k in c.curve.m_Curve)
                rate=float(clip.m_SampleRate or 30);times=np.unique(np.r_[np.arange(0,duration,1/rate),duration]).astype(np.float32)
                ta=self.b.add(times,5126,'SCALAR',None,True);anim=Animation(name=clip.m_Name,samplers=[],channels=[])
                for c,ni,kind in channels:
                    values=E.sample_curve(c.curve,times)
                    if values is None:continue
                    if kind=='translation':values[:,2]*=-1
                    elif kind=='rotation':values[:,0:2]*=-1
                    va=self.b.add(values,5126,'VEC4' if kind=='rotation' else 'VEC3')
                    anim.samplers.append(AnimationSampler(input=ta,output=va,interpolation='LINEAR'))
                    anim.channels.append(AnimationChannel(sampler=len(anim.samplers)-1,target=AnimationChannelTarget(node=ni,path=kind)))
                if anim.channels:g.animations.append(anim);self.animation_rows.append({'clip':clip.m_Name,'duration':duration,'rate':rate})

    def particles(self,entry):
        selected=set(int(n['transform']) for n in entry['geometryAudit'])
        rt=next(t for t,(gid,_) in self.game.items() if str(gid)==self.scene['id'])
        ids=[]
        def visit(t):
            ids.append(t)
            for c in self.children[t]:visit(c)
        visit(rt)
        objects=list(self.env.objects);ps={o.read().m_GameObject.path_id:o for o in objects if o.type.name=='ParticleSystem'}
        emitters=[]
        for o in objects:
            if o.type.name!='ParticleSystemRenderer':continue
            renderer=o.read();gid=renderer.m_GameObject.path_id;go=renderer.m_GameObject.read();t=ptr_id(transform_of(go))
            if t not in ids or not renderer.m_Enabled or gid not in ps:continue
            active=True;cur=t
            while cur in self.by:
                if cur!=rt and not self.game[cur][1].m_IsActive:active=False
                if cur==rt:break
                cur=self.by[cur]['father']
            if not active:continue
            if not renderer.m_Materials:continue
            material=renderer.m_Materials[0].read();props=dict(E._texenv_items(material.m_SavedProperties));tex=props.get('_MainTex')
            if not tex or not tex.m_Texture.path_id:continue
            trow=self.texture_rows.get(str(tex.m_Texture.path_id))
            if not trow:continue
            shader=material.m_Shader.read_typetree().get('m_ParsedForm',{})
            passes=shader.get('m_SubShaders',[{}])[0].get('m_Passes',[{}])
            draw_passes=[p for p in passes if p.get('m_Type',0)==0 and dict(p.get('m_State',{}).get('m_Tags',{}).get('tags',[])).get('LIGHTMODE','').upper()!='SHADOWCASTER']
            chosen=draw_passes[0] if draw_passes else passes[0]
            state=chosen.get('m_State',{});blend=state.get('rtBlend0',{})
            floats=dict(material.m_SavedProperties.m_Floats or [])
            def val(obj,key,default=0):
                item=obj.get(key,{})
                return floats.get(item.get('name'),item.get('val',default))
            colors=dict(material.m_SavedProperties.m_Colors or []);color=colors.get('_TintColor') or colors.get('_Color')
            tint=[getattr(color,k) for k in 'rgba'] if color else [1,1,1,1]
            tree=ps[gid].read_typetree();pending=[k for k in ['NoiseModule','ExternalForcesModule','TrailModule'] if tree.get(k,{}).get('enabled')]
            collision=tree.get('CollisionModule',{})
            if collision.get('enabled') and (collision.get('type')!=0 or any(p['m_PathID'] for p in collision.get('m_Planes',[]))):pending.append('CollisionModule')
            fullpath=E.full_path(self.by,t)
            variant=next((self.by[v]['name'] for v in self.variant_roots if self.by[v]['name'] in fullpath.split('/')),None)
            meshdata=None
            if renderer.m_RenderMode==4 and renderer.m_Mesh.path_id:
                mp,mn,mu,mc,mi=mesh_arrays(renderer.m_Mesh.read())
                meshdata={'name':renderer.m_Mesh.read().m_Name,'position':mp.tolist(),'normal':mn.tolist() if mn is not None and np.isfinite(mn).all() else None,'uv':mu.tolist() if mu is not None else None,'triangles':[a.tolist() for a in mi]}
                if mn is not None and not np.isfinite(mn).all():meshdata['normalStatus']='Source normal buffer contains non-finite values; omitted from JSON. Original bytes retained, unlit particle shader does not read normals.'
                assert np.isfinite(mp).all() and (mu is None or np.isfinite(mu).all())
            emitters.append({'name':go.m_Name,'path':fullpath,'variant':variant,'nodeTransformId':str(t),
                'matrix':E.m4_to_list(E.flip_np(E.unity_world(self.by,t))),
                'localScale':list(self.by[t]['s']),'texture':'../'+trow['png'],'tint':tint,
                'textureTransform':{'scale':[tex.m_Scale.x,tex.m_Scale.y],'offset':[tex.m_Offset.x,tex.m_Offset.y]},
                'mesh':meshdata,'dayNightGroup':next((self.by[v]['name'] for v in self.daynight_roots if self.by[v]['name'] in fullpath.split('/')),None),
                'sampler':{'filter':tex.m_Texture.read().m_TextureSettings.m_FilterMode,'wrapU':tex.m_Texture.read().m_TextureSettings.m_WrapU,'wrapV':tex.m_Texture.read().m_TextureSettings.m_WrapV},
                'materialKeywords':material.m_ShaderKeywords,
                'pass':{'src':val(blend,'srcBlend',5),'dst':val(blend,'destBlend',10),'op':val(blend,'blendOp'),
                    'zTest':val(state,'zTest',4),'zWrite':val(state,'zWrite'),'cull':val(state,'culling')},
                'renderer':o.read_typetree(),'particle':tree,'shader':shader.get('m_Name'),'material':material.m_Name,'pending':pending})
            emitters[-1]['materialFloats']=floats
            emitters[-1]['shaderPassIndex']=passes.index(chosen)
            emitters[-1]['renderQueue']=material.m_CustomRenderQueue if material.m_CustomRenderQueue>=0 else 3000
        return emitters


def main():
    catalog=json.loads((OUT/'catalog.json').read_text('utf-8'));data=json.loads(Path('D:/GameRip/acefishing/src/phone/data3_plain.txt').read_text('utf-8'))
    skyenv=UnityPy.load(str(SOURCE/'Sky.unity3d'));skies={o.read().m_Name:o for o in skyenv.objects if o.type.name=='Texture2D'}
    byresource={}
    for r in catalog['maps']:byresource.setdefault(r['resourceNameFromM7'],r['sourceRow'])
    floor={r['m2']:r for r in data['DeepSeaFloorData']}
    texture_manifest={b['bundle']:[{'name':t['name'],'file':'../'+t['png']} for t in sorted(b['textures'],key=lambda t:t['name'])] for b in catalog['bundles'] if b['bundle'].startswith('tex_wave') or b['bundle']=='Sky.unity3d'}
    particles_only='--particles-only' in sys.argv
    selected=set(a for a in sys.argv[1:] if a!='--particles-only');records=[]
    if selected and (DEST/'manifest.json').exists():
        records=[r for r in json.loads((DEST/'manifest.json').read_text('utf-8'))['entries'] if r['name'] not in selected]
    for bundle in catalog['bundles']:
        if bundle['kind']!='fishing_scene':continue
        env=UnityPy.load(str(SOURCE/bundle['bundle']))
        for dep in catalog['apkDependencies']:env.load_file(str(OUT/dep['copy']))
        for scene in sorted(bundle['prefabs'],key=lambda r:r['name']):
            if not scene['name'].startswith('M_'):continue
            name=scene['name'];row=byresource.get(name)
            if selected and name not in selected:continue
            if not row and name not in floor:continue # unreferenced variants remain in the source inspector
            waterid=int(row['m28']) if row else int(floor[name]['m4']);waterid=waterid if waterid in WATER else 1
            boatname=floor[name]['m3'] if name in floor else name.replace('M_','Bo_',1)
            if name.endswith('_04'):boatname=boatname[:-3]+'_01'
            boat=next((r for r in bundle['prefabs'] if r['name']==boatname),None)
            assembler=Assembler(env,bundle,catalog,waterid,skies['tex_day_000']);assembler.configure(scene,boat)
            if particles_only:
                oldrecord=json.loads((DEST/'data'/(name+'.json')).read_text('utf-8'))
                emitters=assembler.particles({'geometryAudit':[]});oldrecord['emitters']=emitters
                write_json(DEST/'data'/(name+'.json'),oldrecord)
                oldrow=next(r for r in json.loads((DEST/'manifest.json').read_text('utf-8'))['entries'] if r['name']==name)
                oldrow['emitters']=len(emitters);records.append(oldrow)
                print(name,'particle definitions',len(emitters),flush=True)
                continue
            entry=assembler.export(scene);emitters=assembler.particles(entry)
            record={'name':name,'bundle':bundle['bundle'],'boat':boat['name'] if boat else None,
                'mapContexts':[{'id':r['id'],'row':r['sourceRow']} for r in catalog['maps'] if r['resourceNameFromM7']==name],
                'glb':'../'+entry['glb'],'sha256':entry['sha256'],'waterId':waterid,'water':WATER[waterid],
                'animations':assembler.animation_rows,'roles':assembler.roles,'emitters':emitters,
                'variants':([{'name':'feb_pyramid_01','label':'阶段 1–20'},
                    {'name':'feb_pyramid_02','label':'阶段 21–40'},
                    {'name':'feb_pyramid_03','label':'阶段 41 以后'}] if name=='M_8100_07' else []),
                'nativeCamera':{'position':[0,4,0],'eulerUnity':[30,0,0],'fov':60},
                'pending':['Exact scene lighting/color management and full weather transitions',
                    'Particle Noise/Trail and unsupported renderer modes',
                    *([] if boat else ['No boat prefab was matched; no replacement boat inserted'])]}
            write_json(DEST/'data'/(name+'.json'),record)
            records.append({k:v for k,v in record.items() if k not in ['roles','emitters']})
            records[-1]['data']='data/'+name+'.json';records[-1]['emitters']=len(emitters)
            print(name,'boat',record['boat'],'emitters',len(emitters),'animations',len(assembler.animation_rows),flush=True)
    image=NATIVE.read_bytes()
    assert struct.unpack_from('<2f',image,0x4dcdfa8)==(30.,0.)
    assert struct.unpack_from('<2f',image,0x4e2d818)==(0.,4.)
    records.sort(key=lambda r:r['name'])
    manifest={'schema':1,'entries':records,'textures':texture_manifest,
        'nativeEvidence':{'imageSha256':digest(image),'mainCameraInit':'0x3f928dc','cameraDefaults':'0x478d184',
            'waterCallback':'0x1327950','skySetup':'0x132123c','spriteUVRemap':'0x1be10d4','spriteAnimation':'0x1be0e68',
            'sceneResourceGetterCall':'0x13202c0'},
        'scope':'Composition from acquired current-version source. Unsupported effects remain listed per scene.'}
    write_json(DEST/'manifest.json',manifest);write_json(LOG/'assembly_manifest.json',manifest)
    print('ASSEMBLED',len(records),'emitters',sum(r['emitters'] for r in records),flush=True)


if __name__=='__main__':main()
