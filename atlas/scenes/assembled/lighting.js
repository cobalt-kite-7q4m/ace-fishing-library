import * as E from '../../_lib/model-viewer.min.js';

export function cycleAt(second,source){const ends=source.cycle.ends,sec=((second%3600)+3600)%3600;let band=ends.findIndex(v=>sec<v);if(band<0)band=0;const transition=band%2===1,from=Math.floor(band/2),start=band?ends[band-1]:0,t=transition?(sec-start)/source.cycle.transitionSeconds:0;return{state:band*2+1,from,to:(from+1)%3,t,second:sec};}
export function lightingAt(phase,source){const a=source.mainLight.colors[phase.from],b=source.mainLight.colors[phase.to],t=phase.t;return{color:a.map((v,i)=>v+(b[i]-v)*t),intensity:source.mainLight.intensities[phase.from]+(source.mainLight.intensities[phase.to]-source.mainLight.intensities[phase.from])*t};}

// Recovered sky/tint equations and direct-light term. Engine ambient SH is pending.
// Textures and arithmetic remain in APK Gamma space, without viewer tone mapping.
export async function attachLighting(scene,data,manifest,texture){
 const source=await fetch('atmosphere.json',{cache:'no-store'}).then(r=>r.json()),waterData=await fetch(source.waterMeshes,{cache:'no-store'}).then(r=>r.json()),V=scene.camera.position.constructor;
 const pitch=source.mainLight.eulerUnity[0]*Math.PI/180,sun=new V(0,Math.sin(pitch),Math.cos(pitch)),uniforms=[],materials=[],water=[],groups=[],shaderRoles=[];
 let selection='game',selectionTime=0,phase,light,skyOverride=null,elapsed=0,previousTime=0,moonState=null;
 const moon=scene.model.getObjectByName('feb_moon001');
 const skyNames=['tex_day_000','tex_sunset_000','tex_night_000'];
 const map=Number(data.name.slice(2,6)),loc=Number(data.name.slice(-2));
 // Current GetRandSkyIndex_Day has these explicit in-game exceptions.
 skyNames[0]=(map===9||(map===13&&loc===3))?'tex_day_002':(Math.random()<.5?'tex_day_000':'tex_day_001');
 skyNames[1]=Math.random()<.5?'tex_sunset_000':'tex_sunset_001';
 const skies=await Promise.all(skyNames.map(name=>texture(manifest.textures['Sky.unity3d'].find(t=>t.name===name).file)));
 const cloneRaw=t=>{if(!t)return null;const c=t.clone();c.colorSpace='';c.needsUpdate=true;return c;};
 function make(old,kind,controlled){const map=cloneRaw(old.uniforms?.sourceMap?.value||old.map);const u={sourceMap:{value:map},sourceNext:{value:map},sourceBlend:{value:0},sourceColor:{value:[1,1,1]},sourceIntensity:{value:1},sourceSun:{value:sun},sourceAlpha:{value:1},sourceOffset:{value:[0,0]},sourceCameraWorld:{value:scene.camera.matrixWorld}};
  const vertex=`varying vec2 sUV; varying vec3 sNormal; varying vec3 sLight; uniform mat4 sourceCameraWorld; uniform vec3 sourceSun; uniform vec3 sourceColor; uniform float sourceIntensity;
  void main(){sUV=uv; sNormal=normalize(mat3(sourceCameraWorld)*normalMatrix*normal); sLight=max(dot(sNormal,sourceSun),0.0)*sourceColor*sourceIntensity; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0);}`;
  const fragment=`uniform sampler2D sourceMap; uniform sampler2D sourceNext;uniform float sourceBlend;uniform vec3 sourceColor;uniform float sourceIntensity;uniform vec3 sourceSun;uniform float sourceAlpha;uniform vec2 sourceOffset;varying vec2 sUV;varying vec3 sNormal;varying vec3 sLight;
  void main(){vec4 c=texture2D(sourceMap,sUV+sourceOffset);${kind==='sky'?'c=mix(c,texture2D(sourceNext,sUV),sourceBlend);':kind==='far'||kind==='vt'?'c.rgb*=sourceColor;':kind==='water'?'c.rgb*=sLight;c.a=1.0;':kind==='diffuse'?'c.rgb*=max(dot(normalize(sNormal),sourceSun),0.0)*sourceColor*sourceIntensity;c.a=1.0;':kind==='moon'?'c.a*=sourceAlpha;':''}gl_FragColor=c;}`;
  const m=new E.FXShaderMaterial({uniforms:u,vertexShader:vertex,fragmentShader:fragment,transparent:old.transparent,side:old.side,depthTest:old.depthTest,depthWrite:old.depthWrite,toneMapped:false});
  m.name=old.name;m.userData={...old.userData,sceneShaderRole:kind};m.alphaTest=old.alphaTest;materials.push({material:m,texture:map});uniforms.push({u,kind,controlled,fixedColor:old.color?.toArray()||[1,1,1]});return m;
 }
 scene.model.traverse(n=>{if(['feb_dayobj','feb_nightobj','feb_dayobj_vt','feb_nightobj_vt'].includes(n.name))groups.push(n);if(!n.isMesh)return;
  const path=[];for(let p=n;p&&p!==scene.model;p=p.parent)path.unshift(p.name);
  const inFar=path.includes('msh_m001_001')&&n.parent?.name==='msh_m001_001';
  const inVt=path.some(v=>['feb_dayobj_vt','feb_nightobj_vt','feb_alldayobj_vt'].includes(v));
  function convert(old){let kind=old.userData.runtimeRole;if(!kind&&old.name==='mtr_skyblue001')kind='sky';if(!kind&&['mtr_wave001','tex_s03_wave003test256'].includes(old.name))kind='water';
   if(!kind)kind=inFar?'far':inVt?'vt':path.includes('feb_moon001')?'moon':old.userData.unityShader==='Custom/WC_AlphaVertexLit'?'vt':old.userData.unityShader==='Mobile/Diffuse'?'diffuse':['Custom/RGB_A','Custom/Texture','Unlit/Texture'].includes(old.userData.unityShader)?'unlit':null;
   if(!kind)return old;const m=make(old,kind,inFar||inVt||kind==='water'||kind==='diffuse');shaderRoles.push({node:n.name,kind,unityLayer:n.userData.unityLayer});if(kind==='water')water.push({mesh:n,material:m,oldGeometry:n.geometry});return m;
  }
  n.material=Array.isArray(n.material)?n.material.map(convert):convert(n.material);
 });
 const waterGeometry=waterData.map(row=>{const g=new E.FXBufferGeometry(),pos=row.position.map(([x,y,z])=>[x,y,-z]).flat(),normal=row.normal?.map(([x,y,z])=>[x,y,-z]).flat();g.setAttribute('position',new E.FXBufferAttribute(new Float32Array(pos),3));if(normal)g.setAttribute('normal',new E.FXBufferAttribute(new Float32Array(normal),3));const ratio=data.water.unit/data.water.total;g.setAttribute('uv',new E.FXBufferAttribute(new Float32Array(row.uv.map(([x,y])=>[x*ratio,ratio*(1-y)]).flat()),2));g.setIndex(row.triangles.flatMap(tri=>tri.flatMap(([a,b,c])=>[a,c,b])));if(!normal)g.computeVertexNormals();return g;});
 function update(time){elapsed=time;const dt=Math.max(0,time-previousTime);previousTime=time;const now=new Date(),wall=now.getMinutes()*60+now.getSeconds()+now.getMilliseconds()/1000;
  if(selection==='game'){
   if(map===8100)phase={state:5,from:1,to:2,t:0,second:null};
   else if(map===6100)phase={state:9,from:2,to:0,t:0,second:null};
   else if(map===9100)phase={state:1,from:0,to:1,t:0,second:null,unresolved:true};
   else phase=cycleAt(wall-(((map-1)*15)%60)*60,source);
  }else{let state=Number(selection),from=Math.floor(state/4);const transition=[3,7,11].includes(state),progress=transition?(time-selectionTime)/source.cycle.transitionSeconds:0;let t=transition?Math.min(1,progress):0;if(transition&&progress>1){state=(state+2)%12;from=(from+1)%3;t=0;}phase={state,from,to:(from+1)%3,t,second:null};}
  light=phase.unresolved?{color:[1,1,1,1],intensity:1}:lightingAt(phase,source);
  const night=phase.state>=6&&phase.state<=11;
  if(moon&&!phase.unresolved){if(night&&!moonState){const up=Math.floor(Math.random()*source.moon.upChanceDenominator)<source.moon.upChanceNumerator,x=source.moon.startX[0]+Math.random()*(source.moon.startX[1]-source.moon.startX[0]);moonState={start:[x,up?source.moon.startYUp:source.moon.startYDown],end:[0,up?source.moon.endYUp:source.moon.endYDown],t:0,fade:0,alpha:1};}if(!night)moonState=null;
   if(moonState){moonState.t+=dt*source.moon.speedInGame;if(phase.state===7||phase.state===11){moonState.fade+=dt*source.moon.fadeRate;moonState.alpha=phase.state===7?Math.min(1,moonState.fade):Math.max(0,1-moonState.fade);}const pos=map===6100?new V(-.25,2,-14):new V(moonState.start[0]+(moonState.end[0]-moonState.start[0])*moonState.t,moonState.start[1]+(moonState.end[1]-moonState.start[1])*moonState.t,-source.moon.z);moon.position.copy(moon.parent.worldToLocal(pos));moon.updateMatrixWorld(true);}}
  for(const {u,kind,controlled,fixedColor} of uniforms){u.sourceColor.value=controlled?light.color.slice(0,3):fixedColor;u.sourceIntensity.value=light.intensity;if(kind==='moon')u.sourceAlpha.value=moonState?.alpha??0;if(kind==='sky'){u.sourceMap.value=skyOverride||skies[phase.from];u.sourceNext.value=skyOverride||skies[phase.to];u.sourceBlend.value=skyOverride?0:phase.t;}}
  for(const n of groups)n.visible=phase.unresolved?n.userData.unityActiveSelf:n.name.startsWith('feb_day')?phase.state<=3:night;
  const idx=source.cycle.waterIndices[phase.state];for(const w of water)if(w.mesh.geometry!==waterGeometry[idx])w.mesh.geometry=waterGeometry[idx];
  return {phase,light};
 }
 update(0);
 return{source,water,update,get diagnostics(){return{selection,phase,light,shaderRoles,waterMesh:source.cycle.waterIndices[phase.state],colorSpace:'source Gamma',pending:['Exact engine ambient SH globals, light-probe variants and postprocessing have not been captured','Deep-sea initial phase depends on its gameplay setup; ordinary clock inspection remains selectable']};},
  setCycle(value){selection=value;selectionTime=elapsed;skyOverride=null;update(elapsed);scene.queueRender();},
  async setSky(name){const row=manifest.textures['Sky.unity3d'].find(t=>t.name===name);if(row)skyOverride=await texture(row.file);update(elapsed);scene.queueRender();},
  setWaterFrame(t,offset){for(const w of water){w.material.uniforms.sourceMap.value=t;w.material.uniforms.sourceOffset.value=offset;}},
  dispose(){for(const r of materials){r.material.dispose();r.texture?.dispose();}for(const g of waterGeometry)g.dispose();}
 };
}
