import * as E from '../../_lib/model-viewer.min.js';

// Scene-only renderer: keep fish depth.js and its verified output unchanged.
export function particleRenderer(scene){const batches=new Map(),factors={0:200,1:201,2:208,3:202,4:209,5:204,6:203,7:206,8:207,9:210,10:205},depths={1:0,2:2,3:4,4:3,5:6,6:7,7:5,8:1};
 function create(item){const t=new E.CanvasTexture(item.sprite);t.colorSpace='';const sampler=item.sampler;if(sampler){t.wrapS=({0:1000,1:1001,2:1002})[sampler.wrapU];t.wrapT=({0:1000,1:1001,2:1002})[sampler.wrapV];t.magFilter=sampler.filter===0?1003:1006;t.minFilter=sampler.filter===0?1003:sampler.filter===2?1008:1007;}const p=item.pass,u={sourceMap:{value:t},sourceColor:{value:[1,1,1]},materialTint:{value:item.materialTint||[1,1,1,1]}};
  // The recovered mobile particle programs output texture * clamped COLOR.
  // WC_AlphaVertexLit instead multiplies texture RGB by _Color and preserves A.
  const material=new E.FXShaderMaterial({uniforms:u,
   vertexShader:`attribute vec4 particleColor;varying vec4 sColor;varying vec2 sUV;void main(){sColor=clamp(particleColor,0.0,1.0);sUV=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0);}`,
   fragmentShader:`uniform sampler2D sourceMap;uniform vec3 sourceColor;uniform vec4 materialTint;varying vec4 sColor;varying vec2 sUV;void main(){vec4 c=texture2D(sourceMap,sUV);${item.shader==='Custom/WC_AlphaVertexLit'?'c.rgb*=sourceColor;':'c*=sColor;'}${item.shader==='Particles/Standard Unlit'?'c*=materialTint;':''}${String(item.materialKeywords).includes('_ALPHAPREMULTIPLY_ON')?'c.rgb*=c.a;':''}${item.materialFloats?._Mode===1?'if(c.a<'+Number(item.materialFloats._Cutoff??.5).toFixed(8)+')discard;':''}gl_FragColor=c;}`,
   transparent:true,blending:5,side:({0:2,1:1,2:0})[p.cull],blendSrc:factors[p.src],blendDst:factors[p.dst],blendEquation:100+p.op,depthFunc:depths[p.zTest]??3,depthTest:p.zTest!==0,depthWrite:!!p.zWrite,toneMapped:false});
  const mesh=new E.FXMesh(new E.FXBufferGeometry(),material);mesh.name='acefishing_scene_particle_'+item.emitterId;mesh.frustumCulled=false;mesh.userData.acefishingSceneParticle=true;scene.add(mesh);const b={mesh,texture:t,material,capacity:0};batches.set(item.emitterId,b);return b;
 }
 function allocate(b,count){b.mesh.geometry.dispose();const g=new E.FXBufferGeometry();b.position=new Float32Array(count*3);b.uv=new Float32Array(count*2);b.color=new Float32Array(count*4);g.setAttribute('position',new E.FXBufferAttribute(b.position,3).setUsage(35048));g.setAttribute('uv',new E.FXBufferAttribute(b.uv,2).setUsage(35048));g.setAttribute('particleColor',new E.FXBufferAttribute(b.color,4).setUsage(35048));b.mesh.geometry=g;b.capacity=count;}
 function update(items){const groups=new Map();for(const item of items){if(!groups.has(item.emitterId))groups.set(item.emitterId,[]);groups.get(item.emitterId).push(item);}for(const b of batches.values())b.mesh.visible=false;
  for(const [key,group] of groups){const first=group[0],b=batches.get(key)||create(first),vertices=group.reduce((n,it)=>n+(it.vertices?it.vertices.length:6),0);if(vertices>b.capacity)allocate(b,Math.max(vertices,b.capacity*2,384));let pi=0,ui=0,ci=0;
   const centers=group.map(it=>it.world),center=[0,1,2].map(axis=>(Math.min(...centers.map(v=>v[axis]))+Math.max(...centers.map(v=>v[axis])))/2);b.mesh.position.set(...center);
   for(const it of group){const [nx,ny]=it.sheet||[1,1],col=it.frame%nx,row=Math.floor(it.frame/nx),st=it.textureTransform||{scale:[1,1],offset:[0,0]};
    const corners=it.vertices||[[-1,-1],[1,-1],[1,1],[-1,1]].map(([x,y])=>it.world.map((v,i)=>v+x*it.axisX[i]+y*it.axisY[i]));
    const uv=it.uv||[[col/nx,1-(row+1)/ny],[(col+1)/nx,1-(row+1)/ny],[(col+1)/nx,1-row/ny],[col/nx,1-row/ny]];
    const indices=it.vertices?it.vertices.map((_,i)=>i):[0,1,2,0,2,3];
    for(const index of indices){b.position.set(corners[index].map((v,i)=>v-center[i]),pi);pi+=3;b.uv.set(uv[index].map((v,i)=>v*st.scale[i]+st.offset[i]),ui);ui+=2;b.color.set(it.color,ci);ci+=4;}
   }
   b.material.uniforms.sourceColor.value=first.sourceColor||[1,1,1];b.mesh.geometry.setDrawRange(0,vertices);for(const a of Object.values(b.mesh.geometry.attributes))a.needsUpdate=true;b.mesh.visible=true;
   // Unity sortingFudge: lower (negative) values bring a system to the front.
   // Three.js draws a larger renderOrder later, so the source bias is subtracted.
   const view=scene.camera.worldToLocal(b.mesh.position.clone());b.mesh.renderOrder=(first.renderQueue||3000)*10000+view.z-(first.sortingFudge||0);
  }scene.queueRender();
 }
 return{update,dispose(){for(const b of batches.values()){scene.remove(b.mesh);b.mesh.geometry.dispose();b.material.dispose();b.texture.dispose();}batches.clear();}};
}
