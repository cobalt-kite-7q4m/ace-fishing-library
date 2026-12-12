"""Verify extracted scenes against original bundle transforms, meshes and pixels."""
from pathlib import Path
import collections
import hashlib
import io
import json
import sys

import numpy as np
from PIL import Image
from pygltflib import GLTF2
import UnityPy

import ac_export_fish as E
from ac_scene_export import mesh_arrays
from ac_scene_inventory import OUT,LOG,SOURCE,write_json,digest

sys.stdout.reconfigure(encoding='utf-8')


def accessor(g,blob,ai):
    a=g.accessors[ai];v=g.bufferViews[a.bufferView]
    dt={5126:'<f4',5125:'<u4',5123:'<u2',5121:'u1'}[a.componentType]
    width={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4,'MAT4':16}[a.type]
    assert not v.byteStride
    return np.frombuffer(blob,dtype=dt,count=a.count*width,
        offset=(v.byteOffset or 0)+(a.byteOffset or 0)).reshape(a.count,width)


def embedded(g,blob,ti):
    im=g.images[g.textures[ti].source];v=g.bufferViews[im.bufferView]
    return Image.open(io.BytesIO(blob[v.byteOffset:v.byteOffset+v.byteLength])).convert('RGBA')


def main():
    catalog=json.loads((OUT/'catalog.json').read_text('utf-8'))
    qa=Path(__file__).resolve().parents[1]/'glb_verify/scenes_20261029';qa.mkdir(parents=True,exist_ok=True)
    checks=collections.Counter();cross=[];max_matrix=0.;reports=[]
    for bundle in catalog['bundles']:
        assert digest((SOURCE/bundle['bundle']).read_bytes())==bundle['sha256']
        assert digest((OUT/bundle['sourceCopy']).read_bytes())==bundle['sha256'];checks['sourceBundles']+=1
        for t in bundle['textures']:
            data=(OUT/t['png']).read_bytes();assert digest(data)==t['sha256']
            im=Image.open(io.BytesIO(data)).convert('RGBA')
            assert im.size==(t['width'],t['height']) and digest(im.tobytes())==t['rgbaSha256'];checks['texturePixels']+=1
        for a in bundle['audio']:
            assert digest((OUT/a['file']).read_bytes())==a['sha256'];checks['audioFiles']+=1
        if bundle['kind']!='fishing_scene':continue
        env=UnityPy.load(str(SOURCE/bundle['bundle']))
        for dep in catalog['apkDependencies']:
            assert digest((OUT/dep['copy']).read_bytes())==dep['sha256'];env.load_file(str(OUT/dep['copy']))
        by=E.collect_transforms(env);by_object={o.path_id:o for o in env.objects}
        mesh_cache={};textures={t['id']:t for t in bundle['textures']}
        for entry in [e for e in catalog['exports'] if e['bundle']==bundle['bundle']]:
            path=OUT/entry['glb'];assert digest(path.read_bytes())==entry['sha256']
            g=GLTF2().load(str(path));blob=g.binary_blob()
            assert g.scene==0 and len(g.nodes)==entry['nodes']
            checks['glbFiles']+=1
            parent={c:i for i,n in enumerate(g.nodes) for c in (n.children or [])}
            def world(i):
                n=g.nodes[i];m=E.trs_matrix(n.translation,n.rotation,n.scale)
                return world(parent[i])@m if i in parent else m
            for i,node in enumerate(g.nodes):
                t=int(node.extras['unityTransformPathId']);r=by[t]
                assert node.name==r['name']
                assert np.allclose(node.translation,E.flip_v(r['t']),atol=1e-7)
                assert np.allclose(node.rotation,E.flip_q(r['r']),atol=1e-7)
                assert np.allclose(node.scale,r['s'],atol=1e-7)
                err=float(np.max(np.abs(world(i)-E.flip_np(E.unity_world(by,t)))))
                assert err<1e-4,(entry['name'],node.name,err);max_matrix=max(max_matrix,err);checks['nodeTransforms']+=1
                if node.mesh is None:continue
                gid=int(node.extras['unityGameObjectPathId']);go=by_object[gid].read()
                components=[c.component.read() for c in go.m_Component]
                mf=next(c for c in components if c.object_reader.type.name=='MeshFilter')
                renderer=next(c for c in components if c.object_reader.type.name=='MeshRenderer')
                mesh=mf.m_Mesh.read();mid=mf.m_Mesh.path_id
                if mid not in mesh_cache:
                    arr=mesh_arrays(mesh);mesh_cache[mid]=arr
                    # ChannelInfo.dimension stores flags in its high nibble for
                    # boat12_5 (52 == 0x34). UnityPy's source decoder masks with
                    # 0xF. Normalize only this in-memory cross-check input, never
                    # source bundles or the existing fish exporter.
                    channels=mesh.m_VertexData.m_Channels
                    original_dimensions=[c.dimension for c in channels]
                    for c in channels:c.dimension=int(c.dimension)&15
                    try:p,_,uv=E.decode_vertices(mesh)
                    finally:
                        for c,dimension in zip(channels,original_dimensions):c.dimension=dimension
                    pos_error=float(np.max(np.abs(p-arr[0]))) if p.shape==arr[0].shape else float('inf')
                    uv_error=float(np.max(np.abs(uv-arr[2]))) if uv is not None and arr[2] is not None and uv.shape==arr[2].shape else None
                    cross.append({'bundle':bundle['bundle'],'mesh':mesh.m_Name,'positionMaxError':pos_error,'uvMaxError':uv_error,
                        'packedChannelDimensionFlags':[v for v in original_dimensions if v>15]})
                    assert pos_error<1e-4,(bundle['bundle'],mesh.m_Name,'decoder disagreement',pos_error)
                    if uv_error is not None:assert uv_error<1e-4,(bundle['bundle'],mesh.m_Name,'UV decoder disagreement',uv_error)
                pos,normal,uv,colors,tri=mesh_cache[mid]
                expected=pos.copy();expected[:,2]*=-1
                prims=g.meshes[node.mesh].primitives
                assert len(prims)==sum(bool(len(a)) for a in tri)
                for p,indices in zip(prims,[a for a in tri if len(a)]):
                    assert np.array_equal(accessor(g,blob,p.attributes.POSITION),expected)
                    assert np.array_equal(accessor(g,blob,p.indices).reshape(-1,3),indices[:,[0,2,1]])
                    checks['geometryPrimitives']+=1
                    if uv is not None:
                        expected_uv=uv.copy();uvt=g.materials[p.material].extras.get('uvTransform') if p.material is not None else None
                        if uvt:expected_uv=(expected_uv*np.array(uvt['scale'])+np.array(uvt['offset'])).astype(np.float32)
                        expected_uv[:,1]=1-expected_uv[:,1]
                        assert np.allclose(accessor(g,blob,p.attributes.TEXCOORD_0),expected_uv,atol=1e-6)
                        checks['uvPrimitives']+=1
            for m in g.materials:
                tid=int(m.extras['unityMaterialPathId']);source=by_object[tid].read();props=dict(E._texenv_items(source.m_SavedProperties))
                main=props.get('_MainTex');info=m.pbrMetallicRoughness.baseColorTexture
                if info is None:continue
                trow=textures.get(str(main.m_Texture.path_id))
                expected=Image.open(OUT/trow['png']).convert('RGBA') if trow else main.m_Texture.read().image.convert('RGBA')
                if m.extras['unityShader']=='Custom/RGB_A':
                    alpha=props.get('_AlphaTex')
                    if alpha and alpha.m_Texture.path_id:
                        at=textures[str(alpha.m_Texture.path_id)]
                        expected.putalpha(Image.open(OUT/at['png']).convert('RGBA').getchannel('A'))
                        checks['rgbAlphaPacking']+=1
                actual=embedded(g,blob,info.index)
                assert expected.size==actual.size and expected.tobytes()==actual.tobytes(),(entry['name'],m.name)
                checks['embeddedTextures']+=1
            reports.append({'name':entry['name'],'file':entry['glb'],'status':'passed'})
        print(bundle['bundle'],'verified',flush=True)
    assert checks['glbFiles']==191 and len(catalog['maps'])==80
    assert all(m['status']=='prefab_name_match' and (OUT/m['glb']).is_file() for m in catalog['maps'])
    # Source GPU code, not a guessed grayscale channel, supports this packing rule.
    shader=next(o for o in json.loads((OUT/'raw/M_0001.json').read_text('utf-8'))['objects'] if o['type']=='Shader' and o['name']=='Custom/RGB_A')
    glsl=(OUT/next(p['glsl'] for p in shader['gpuPrograms'] if p['platform']==5)).read_text('utf-8')
    assert 'texture2D(_MainTex, vs_TEXCOORD0.xy).xyz' in glsl
    assert 'texture2D(_AlphaTex, vs_TEXCOORD0.xy).w' in glsl
    report={'status':'passed','checks':dict(checks),'maxWorldMatrixError':max_matrix,
        'crossDecoderMeshes':len(cross),'crossDecoderResults':cross,'files':reports,
        'scope':'Source/GLB numeric and pixel verification only; not real-device visual equivalence.'}
    write_json(qa/'source_checks.json',report);write_json(LOG/'source_checks.json',report)
    print(json.dumps({'status':'passed','checks':dict(checks),'crossDecoderMeshes':len(cross),'maxWorldMatrixError':max_matrix},indent=2))


if __name__=='__main__':main()
