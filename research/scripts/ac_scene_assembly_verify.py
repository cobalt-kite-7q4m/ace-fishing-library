"""Check assembled files against source meshes and the documented native overrides."""
from pathlib import Path
import io,json,sys
import numpy as np
from PIL import Image
import UnityPy
from pygltflib import GLTF2
import ac_export_fish as E
from ac_scene_export import mesh_arrays,transform_of
from ac_scene_verify import accessor,embedded
from ac_scene_inventory import OUT,SOURCE,write_json,digest,BASE

sys.stdout.reconfigure(encoding='utf-8')
LOG=Path('D:/GameRip/acefishing/logs/scene_restore_20261029')
DEST=OUT/'assembled'


def main():
    cat=json.loads((OUT/'catalog.json').read_text('utf-8'));manifest=json.loads((DEST/'manifest.json').read_text('utf-8'))
    counts={'scenes':0,'nodes':0,'primitives':0,'materialImages':0,'waterUVs':0,'animations':0};maxerr=0.;reports=[]
    for bundle in cat['bundles']:
        entries=[r for r in manifest['entries'] if r['bundle']==bundle['bundle']]
        if not entries:continue
        env=UnityPy.load(str(SOURCE/bundle['bundle']))
        for dep in cat['apkDependencies']:env.load_file(str(OUT/dep['copy']))
        byobjects={o.path_id:o for o in env.objects};original=E.collect_transforms(env)
        for r in entries:
            data=json.loads((DEST/r['data']).read_text('utf-8'));path=(DEST/r['glb']).resolve();assert digest(path.read_bytes())==r['sha256']
            g=GLTF2().load(str(path));blob=g.binary_blob();by={k:dict(v) for k,v in original.items()}
            root=int(g.nodes[0].extras['unityTransformPathId']);by[root]['t']=(0.,0.,0.)
            if r['boat']:
                boat=next(k for k,v in by.items() if v['name']==r['boat'] and v['father']==0);by[boat]['father']=root
                assert any(n.name==r['boat'] for n in g.nodes)
            parent={c:i for i,n in enumerate(g.nodes) for c in (n.children or [])}
            def world(i):
                n=g.nodes[i];m=E.trs_matrix(n.translation,n.rotation,n.scale)
                return world(parent[i])@m if i in parent else m
            for i,node in enumerate(g.nodes):
                t=int(node.extras['unityTransformPathId']);error=float(np.max(np.abs(world(i)-E.flip_np(E.unity_world(by,t)))))
                assert error<1e-4,(r['name'],node.name,error);maxerr=max(maxerr,error);counts['nodes']+=1
                if node.mesh is None:continue
                go=byobjects[int(node.extras['unityGameObjectPathId'])].read()
                mf=next(c.component.read() for c in go.m_Component if c.component.type.name=='MeshFilter')
                source=mf.m_Mesh.read();pos,norm,uv,color,tri=mesh_arrays(source);expected=pos.copy();expected[:,2]*=-1
                for prim,indices in zip(g.meshes[node.mesh].primitives,[a for a in tri if len(a)]):
                    assert np.array_equal(accessor(g,blob,prim.attributes.POSITION),expected)
                    assert np.array_equal(accessor(g,blob,prim.indices).reshape(-1,3),indices[:,[0,2,1]])
                    expected_uv=uv.copy();material=g.materials[prim.material]
                    if source.m_Name=='msh_wave000':
                        ratio=data['water']['unit']/data['water']['total'];expected_uv[:,0]*=ratio;expected_uv[:,1]=expected_uv[:,1]*ratio+1-ratio;counts['waterUVs']+=1
                    else:
                        uvt=material.extras.get('uvTransform')
                        if uvt:expected_uv=expected_uv*np.array(uvt['scale'])+np.array(uvt['offset'])
                    expected_uv[:,1]=1-expected_uv[:,1]
                    assert np.allclose(accessor(g,blob,prim.attributes.TEXCOORD_0),expected_uv,atol=1e-6),(r['name'],source.m_Name)
                    counts['primitives']+=1
            for m in g.materials:
                info=m.pbrMetallicRoughness.baseColorTexture
                if info is None:continue
                role=m.extras.get('runtimeRole')
                if role=='water':png=manifest['textures']['tex_wave%03d.unity3d'%data['waterId']][0]['file']
                elif role=='sky':png=next(t['file'] for t in manifest['textures']['Sky.unity3d'] if t['name']=='tex_day_000')
                else:
                    source=byobjects[int(m.extras['unityMaterialPathId'])].read();texenv=dict(E._texenv_items(source.m_SavedProperties));main=texenv.get('_MainTex')
                    if not main or not main.m_Texture.path_id:continue
                    expected=main.m_Texture.read().image.convert('RGBA')
                    if m.extras['unityShader']=='Custom/RGB_A' and texenv.get('_AlphaTex') and texenv['_AlphaTex'].m_Texture.path_id:
                        expected.putalpha(texenv['_AlphaTex'].m_Texture.read().image.convert('RGBA').getchannel('A'))
                    png=None
                if role in ('sky','water'):expected=Image.open(DEST/png).convert('RGBA')
                actual=embedded(g,blob,info.index);assert expected.size==actual.size and expected.tobytes()==actual.tobytes(),(r['name'],m.name)
                counts['materialImages']+=1
            source_clips={o.read().m_Name:o.read() for o in env.objects if o.type.name=='AnimationClip'}
            for animation in g.animations or []:
                assert animation.name in source_clips
                clip=source_clips[animation.name]
                for channel in animation.channels:
                    sampler=animation.samplers[channel.sampler];times=accessor(g,blob,sampler.input).ravel();values=accessor(g,blob,sampler.output)
                    key={'translation':'m_PositionCurves','rotation':'m_RotationCurves','scale':'m_ScaleCurves'}[channel.target.path]
                    curves=getattr(clip,key) or []
                    # All selected boat clips bind paths relative to their original Animation owner.
                    assert len(curves)>=1
                    matching=[]
                    for curve in curves:
                        expected=E.sample_curve(curve.curve,times)
                        if expected is None:continue
                        if channel.target.path=='translation':expected[:,2]*=-1
                        elif channel.target.path=='rotation':expected[:,:2]*=-1
                        if expected.shape==values.shape and np.allclose(expected,values,atol=1e-6):matching.append(curve.path)
                    assert matching,(r['name'],animation.name,channel.target.path)
                counts['animations']+=1
            assert data['nativeCamera']=={'position':[0,4,0],'eulerUnity':[30,0,0],'fov':60}
            for e in data['emitters']:
                assert (DEST/e['texture']).is_file()
                t=int(e['nodeTransformId']);assert np.allclose(e['matrix'],E.m4_to_list(E.flip_np(E.unity_world(by,t))),atol=1e-6)
            if r['name']=='M_8100_07':
                assert {e['variant'] for e in data['emitters'] if e['variant']}=={'feb_pyramid_01','feb_pyramid_02','feb_pyramid_03'}
                assert len(data['emitters'])==54
            counts['scenes']+=1;reports.append({'name':r['name'],'boat':r['boat'],'status':'passed'})
        print(bundle['bundle'],'passed',flush=True)
    assert counts['scenes']==73
    report={'status':'passed','checks':counts,'maxWorldMatrixError':maxerr,'scenes':reports,
        'scope':'Source numeric/pixel agreement plus documented native assembly. Lighting/unsupported particles and real-device appearance remain unverified.'}
    write_json(BASE/'glb_verify/scene_restore_20261029/assembly_checks.json',report);write_json(LOG/'assembly_checks.json',report)
    print(json.dumps(counts,indent=2),flush=True)


if __name__=='__main__':main()
