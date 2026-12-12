"""Export source-prefab static scene/boat GLBs; retain original transforms.

GLBs are inspection previews, not recreations of the game's runtime lighting,
water, day/night selection, animation or particle simulation.
"""
from pathlib import Path
import collections
import io
import json
import shutil
import sys
import zipfile

import numpy as np
import UnityPy
from UnityPy.helpers.MeshHelper import MeshHandler
from PIL import Image as PILImage
from pygltflib import Scene,Node,Mesh,Primitive,Attributes,Material,Texture,Image,Sampler,PbrMetallicRoughness,TextureInfo

import ac_export_fish as E
from ac_scene_inventory import OUT,LOG,SOURCE,write_json,safe,digest

sys.stdout.reconfigure(encoding='utf-8')


def ptr_id(p):return int(p.path_id)


def transform_of(go):
    for c in go.m_Component:
        p=c.component
        if p.type.name=='Transform':return p
    raise ValueError('GameObject has no Transform')


def mesh_arrays(mesh):
    h=MeshHandler(mesh);h.process()
    pos=np.asarray(h.m_Vertices,dtype=np.float32)
    assert pos.ndim==2 and pos.shape[1]==3 and len(pos)>0 and np.isfinite(pos).all(),mesh.m_Name
    norm=np.asarray(h.m_Normals,dtype=np.float32) if h.m_Normals else None
    uv=np.asarray(h.m_UV0,dtype=np.float32)[:,:2] if h.m_UV0 else None
    colors=np.asarray(h.m_Colors,dtype=np.float32) if h.m_Colors else None
    triangles=[]
    for s,tri in zip(mesh.m_SubMeshes,h.get_triangles()):
        a=np.asarray(tri,dtype=np.uint32).reshape(-1,3)+int(s.baseVertex or 0)
        assert not len(a) or a.max()<len(pos),(mesh.m_Name,a.max(),len(pos))
        triangles.append(a)
    return pos,norm,uv,colors,triangles


class Exporter:
    def __init__(self,env,bundle,catalog):
        self.env=env;self.bundle=bundle;self.catalog=catalog
        self.by=E.collect_transforms(env)
        self.children=collections.defaultdict(list)
        for pid,r in self.by.items():self.children[r['father']].append(pid)
        self.game={};self.renderers={};self.filters={};self.arrays={}
        self.texture_rows={t['id']:t for t in bundle['textures']}
        for o in env.objects:
            if o.type.name=='GameObject':
                go=o.read();self.game[ptr_id(transform_of(go))]=(o.path_id,go)
            if o.type.name in ('MeshRenderer','MeshFilter'):
                comp=o.read();t=ptr_id(transform_of(comp.m_GameObject.read()))
                (self.renderers if o.type.name=='MeshRenderer' else self.filters)[t]=comp

    def export(self,prefab):
        self.b=E.GltfBuilder();g=self.b.g
        g.asset.generator='Ace Fishing source-prefab static extraction'
        g.extensionsUsed=[];g.nodes=[];g.meshes=[];g.materials=[];g.textures=[];g.images=[]
        g.samplers=[]
        self.material_cache={};self.tex_cache={};self.mesh_cache={}
        self.warnings=[];self.used_textures=set();self.bounds=[];self.audit=[]
        root=next(t for t,(gid,go) in self.game.items() if str(gid)==prefab['id'])
        ids=[]
        def visit(t):
            ids.append(t)
            for child in self.children[t]:visit(child)
        visit(root);node_index={t:i for i,t in enumerate(ids)}
        active={};mesh_count=0;tri_count=0
        for t in ids:
            r=self.by[t];gid,go=self.game[t]
            # Asset inspection must be able to display a stored-disabled root.
            # Preserve the source flag; this explicit preview override says nothing
            # about whether the game activates the prefab.
            active[t]=(True if t==root else bool(go.m_IsActive)) and active.get(r['father'],True)
            if t==root and not go.m_IsActive:
                self.warnings.append({'prefab':prefab['name'],'reason':'Stored root inactive; root shown for asset inspection only; runtime activation unverified'})
            node=Node(name=r['name'],translation=list(E.flip_v(r['t'])),rotation=list(E.flip_q(r['r'])),scale=list(r['s']),
                children=[node_index[c] for c in self.children[t]],
                extras={'unityGameObjectPathId':str(gid),'unityTransformPathId':str(t),'unityActiveSelf':bool(go.m_IsActive)})
            if t in self.filters and t in self.renderers:
                renderer=self.renderers[t];node.extras['unityRendererEnabled']=bool(renderer.m_Enabled)
                if active[t] and renderer.m_Enabled:
                    meshptr=self.filters[t].m_Mesh
                    if meshptr.path_id:
                        try:
                            mesh=meshptr.read();key=(meshptr.path_id,tuple(p.path_id for p in renderer.m_Materials))
                            if meshptr.path_id not in self.arrays:self.arrays[meshptr.path_id]=mesh_arrays(mesh)
                            arrays=self.arrays[meshptr.path_id]
                            if key not in self.mesh_cache:self.mesh_cache[key]=self.add_mesh(mesh,arrays,renderer)
                            node.mesh=self.mesh_cache[key];mesh_count+=1
                            tri_count+=sum(len(a) for a in arrays[-1])
                            mat=E.flip_np(E.unity_world(self.by,t));positions=arrays[0].copy();positions[:,2]*=-1
                            world=positions@mat[:3,:3].T+mat[:3,3];self.bounds.append(world)
                            self.audit.append({'transform':str(t),'mesh':mesh.m_Name,'vertices':len(positions),
                                'triangles':sum(len(a) for a in arrays[-1]),'worldBounds':[world.min(0).tolist(),world.max(0).tolist()]})
                        except Exception as ex:
                            # A missing mesh is not an acceptable successful export.
                            raise RuntimeError(f'{prefab["name"]}/{r["name"]}: {ex}') from ex
            g.nodes.append(node)
        if not g.meshes:raise ValueError('Prefab contains no active MeshRenderer geometry: '+prefab['name'])
        g.scenes=[Scene(name=prefab['name'],nodes=[0])]
        if hasattr(self,'before_save'):self.before_save(ids,node_index,prefab)
        g.extras={'sourceBundle':self.bundle['bundle'],'sourcePrefab':prefab['name'],
            'previewOnly':True,'limitations':['Source active state and static pose; runtime overrides not applied',
                'No game camera, dynamic water, particles, boat animation or postprocessing'],
            'materialWarnings':self.warnings}
        dest=getattr(self,'output_root',OUT/'glb')/self.bundle['bundle'].removesuffix('.unity3d')/(safe(prefab['name'])+'.glb')
        dest.parent.mkdir(parents=True,exist_ok=True)
        temp=dest.with_suffix('.tmp.glb');self.b.save(str(temp));new_data=temp.read_bytes()
        if dest.exists() and dest.read_bytes()!=new_data:
            old_hash=digest(dest.read_bytes())
            backup=LOG/'backup/glb'/self.bundle['bundle']/(dest.stem+'_'+old_hash[:16]+'.glb')
            backup.parent.mkdir(parents=True,exist_ok=True)
            if not backup.exists():shutil.copy2(dest,backup)
            assert digest(backup.read_bytes())==old_hash
        temp.replace(dest)
        assert dest.read_bytes()==new_data
        bbox=np.concatenate(self.bounds)
        return {'name':prefab['name'],'bundle':self.bundle['bundle'],
            'kind':'scene' if prefab['name'].lower().startswith('m_') else 'boat',
            'sourcePrefabId':prefab['id'],'containerPaths':prefab['containerPaths'],
            'glb':str(dest.relative_to(OUT)).replace('\\','/'),'sha256':digest(dest.read_bytes()),
            'nodes':len(ids),'renderers':mesh_count,'triangles':tri_count,
            'bounds':[bbox.min(0).tolist(),bbox.max(0).tolist()],
            'textures':sorted(self.used_textures),'warnings':self.warnings,'geometryAudit':self.audit}

    def texture(self,main,alpha=None):
        key=(main.path_id,alpha.path_id if alpha else None)
        if key in self.tex_cache:return self.tex_cache[key]
        t=main.read();stored=self.texture_rows.get(str(main.path_id))
        im=PILImage.open(OUT/stored['png']).convert('RGBA') if stored else t.image.convert('RGBA')
        self.used_textures.add(str(main.path_id))
        if alpha:
            stored_alpha=self.texture_rows.get(str(alpha.path_id))
            am=PILImage.open(OUT/stored_alpha['png']).convert('RGBA') if stored_alpha else alpha.read().image.convert('RGBA')
            self.used_textures.add(str(alpha.path_id))
            assert am.size==im.size,('RGB_A source sizes differ',im.size,am.size)
            im.putalpha(am.getchannel('A'))
        buf=io.BytesIO();im.save(buf,format='PNG')
        bview=self.b.add_bytes(buf.getvalue());g=self.b.g
        g.images.append(Image(name=t.m_Name,bufferView=bview,mimeType='image/png'))
        settings=t.m_TextureSettings
        wrap={0:10497,1:33071,2:33648}
        # mipmaps are generated by the viewer; original sampler intent is retained.
        filt=int(settings.m_FilterMode)
        g.samplers.append(Sampler(magFilter=9728 if filt==0 else 9729,
            minFilter=9728 if filt==0 else 9987 if filt==2 else 9985,
            wrapS=wrap.get(int(settings.m_WrapU),10497),wrapT=wrap.get(int(settings.m_WrapV),10497)))
        g.textures.append(Texture(source=len(g.images)-1,sampler=len(g.samplers)-1))
        self.tex_cache[key]=(len(g.textures)-1,im.getextrema()[3][0]<255)
        return self.tex_cache[key]

    def material(self,ptr):
        if ptr.path_id in self.material_cache:return self.material_cache[ptr.path_id]
        m=ptr.read();shader=m.m_Shader.read_typetree().get('m_ParsedForm',{})
        name=shader.get('m_Name','');props=m.m_SavedProperties
        texenv=dict(E._texenv_items(props));floats=dict(props.m_Floats or []);colors=dict(props.m_Colors or [])
        state=(shader.get('m_SubShaders') or [{}])[0].get('m_Passes',[{}])[0].get('m_State',{})
        color=colors.get('_Color');rgba=[float(getattr(color,c)) for c in 'rgba'] if color else [1,1,1,1]
        unlit=name in ('Custom/RGB_A','Custom/Texture','Mobile/Unlit (Supports Lightmap)','Unlit/Texture','Custom/Transparent')
        if name in ('Custom/RGB_A','Custom/Texture'):rgba=[1,1,1,1] # GPU program does not use _Color
        pbr=PbrMetallicRoughness(baseColorFactor=rgba,metallicFactor=0,roughnessFactor=1)
        mode='OPAQUE';texture_alpha=False;uv_transform=None
        main=texenv.get('_MainTex')
        if main and main.m_Texture.path_id:
            alpha=texenv.get('_AlphaTex')
            # Exact source GPU: RGB from MainTex.xyz, alpha from AlphaTex.w.
            packed_alpha=alpha.m_Texture if name=='Custom/RGB_A' and alpha and alpha.m_Texture.path_id else None
            ti,texture_alpha=self.texture(main.m_Texture,packed_alpha)
            pbr.baseColorTexture=TextureInfo(index=ti)
            scale=[float(main.m_Scale.x),float(main.m_Scale.y)]
            offset=[float(main.m_Offset.x),float(main.m_Offset.y)]
            # RGB_A and Custom/Texture pass raw UVs (verified from their GPU programs).
            if name not in ('Custom/RGB_A','Custom/Texture'):
                uv_transform={'scale':scale,'offset':offset}
        else:
            self.warnings.append({'material':m.m_Name,'shader':name,'reason':'No bound _MainTex; runtime texture assignment is unverified'})
        tags=dict(shader.get('m_SubShaders',[{}])[0].get('m_Tags',{}).get('tags',[]))
        tags.update(dict(state.get('m_Tags',{}).get('tags',[])))
        blend=state.get('rtBlend0',{})
        src=blend.get('srcBlend',{}).get('val');dst=blend.get('destBlend',{}).get('val')
        if tags.get('RenderType')=='TransparentCutout' or floats.get('_Mode')==1:mode='MASK'
        elif tags.get('RenderType')=='Transparent' or (src,dst)==(5,10) or floats.get('_Mode') in (2,3):mode='BLEND'
        mat=Material(name=m.m_Name,pbrMetallicRoughness=pbr,alphaMode=mode,
            alphaCutoff=float(floats.get('_Cutoff',.5)) if mode=='MASK' else None,
            doubleSided=state.get('culling',{}).get('val',2)==0,
            extras={'unityMaterialPathId':str(ptr.path_id),'unityShader':name,
                'unityBlend':[src,dst],'previewShading':'unlit' if unlit else 'neutral PBR approximation',
                'uvTransform':uv_transform})
        if unlit:
            mat.extensions={'KHR_materials_unlit':{}}
            if 'KHR_materials_unlit' not in self.b.g.extensionsUsed:self.b.g.extensionsUsed.append('KHR_materials_unlit')
        else:self.warnings.append({'material':m.m_Name,'shader':name,'reason':'Lighting/custom shader shown with neutral PBR; original data preserved in raw/'})
        if (src,dst) not in ((1,0),(5,10),(1,10),(None,None)):
            self.warnings.append({'material':m.m_Name,'shader':name,'reason':f'Custom blend {src}/{dst} is not reproduced by glTF'})
        self.b.g.materials.append(mat);idx=len(self.b.g.materials)-1
        self.material_cache[ptr.path_id]=idx
        return idx

    def add_mesh(self,mesh,arrays,renderer):
        pos,norm,uv,colors,triangles=arrays
        pos=pos.copy();pos[:,2]*=-1
        attrs=Attributes(POSITION=self.b.add(pos,5126,'VEC3',34962,True))
        if norm is not None:
            norm=norm.copy();norm[:,2]*=-1;attrs.NORMAL=self.b.add(norm,5126,'VEC3',34962)
        if uv is not None:
            uv=uv.copy();uv[:,1]=1-uv[:,1];attrs.TEXCOORD_0=self.b.add(uv,5126,'VEC2',34962)
        # Vertex colors are preserved in source evidence; only shaders that consume
        # COLOR should multiply them. No unconditional color multiplication.
        primitives=[]
        for i,tri in enumerate(triangles):
            if not len(tri):continue
            ptr=renderer.m_Materials[min(i,len(renderer.m_Materials)-1)]
            mi=self.material(ptr) if ptr.path_id else None
            use_attrs=Attributes(**{k:v for k,v in vars(attrs).items() if v is not None})
            material=self.b.g.materials[mi] if mi is not None else None
            uvt=material.extras['uvTransform'] if material else None
            if uvt and uv is not None and (uvt['scale']!=[1,1] or uvt['offset']!=[0,0]):
                adjusted=arrays[2].copy();adjusted=adjusted*np.array(uvt['scale'])+np.array(uvt['offset']);adjusted[:,1]=1-adjusted[:,1]
                use_attrs.TEXCOORD_0=self.b.add(adjusted,5126,'VEC2',34962)
            ai=self.b.add(tri[:,[0,2,1]].reshape(-1),5125,'SCALAR',34963)
            primitives.append(Primitive(attributes=use_attrs,indices=ai,material=mi,mode=4))
        self.b.g.meshes.append(Mesh(name=mesh.m_Name,primitives=primitives))
        return len(self.b.g.meshes)-1


def main():
    catalog=json.loads((OUT/'catalog.json').read_text('utf-8'))
    dependencies=[]
    apk_root=Path('D:/GameRip/acefishing/build/apk_10_3_1_Data')
    with zipfile.ZipFile('D:/GameRip/acefishing/src/apk/acefishing_v10.3.1.apk') as apk:
        for rel in ['Resources/unity_builtin_extra','unity default resources']:
            path=apk_root/rel;data=path.read_bytes()
            assert data==apk.read('assets/bin/Data/'+rel),rel
            dest=OUT/'source/apk'/rel;dest.parent.mkdir(parents=True,exist_ok=True)
            if not dest.exists():shutil.copy2(path,dest)
            assert dest.read_bytes()==data
            dependencies.append({'apk':'acefishing_v10.3.1.apk','entry':'assets/bin/Data/'+rel,
                'bytes':len(data),'sha256':digest(data),'copy':str(dest.relative_to(OUT)).replace('\\','/')})
    catalog['apkDependencies']=dependencies
    exports=[]
    for bundle in catalog['bundles']:
        if bundle['kind']!='fishing_scene':continue
        env=UnityPy.load(str(SOURCE/bundle['bundle']))
        for dep in dependencies:env.load_file(str(OUT/dep['copy']))
        exporter=Exporter(env,bundle,catalog)
        for p in bundle['prefabs']:
            if not p['name'].lower().startswith(('m_','bo_')):continue
            result=exporter.export(p);exports.append(result)
            print(bundle['bundle'],p['name'],result['renderers'],'renderers',result['triangles'],'triangles',flush=True)
    names={x['name'].lower():x for x in exports if x['kind']=='scene'}
    for row in catalog['maps']:
        entry=names.get(row['resourceNameFromM7'].lower());row['glb']=entry['glb'] if entry else None
    catalog['exports']=exports
    catalog['summary'].update(glbScenes=sum(x['kind']=='scene' for x in exports),glbBoats=sum(x['kind']=='boat' for x in exports))
    write_json(OUT/'catalog.json',catalog);write_json(LOG/'export.json',{'summary':catalog['summary'],'exports':exports})
    print(json.dumps(catalog['summary'],indent=2),flush=True)


if __name__=='__main__':main()
