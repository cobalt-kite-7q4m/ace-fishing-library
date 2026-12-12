import {curve,integral,color,vector,shapeSample,rotateUnity,sourceFrame} from './particle-math.js';
import {particleRenderer} from './particle-renderer.js';

export async function attachParticles(scene,data,images){const V=scene.camera.position.constructor,M=scene.camera.matrix.constructor,backend=particleRenderer(scene),nodes=new Map();
 scene.model.traverse(n=>{if(n.userData.unityTransformPathId)nodes.set(String(n.userData.unityTransformPathId),n);});
 let seed=0x69f21;const rng=()=>{seed^=seed<<13;seed^=seed>>>17;seed^=seed<<5;return(seed>>>0)/4294967296;};
 const emitters=data.emitters.map((e,i)=>({e,i,image:images[i],node:nodes.get(e.nodeTransformId),fallback:new M().fromArray(e.matrix),particles:[],wasActive:false,epoch:0,next:0,burstKeys:new Set(),spawned:0,boatControlled:e.path.split('/').at(-2)===data.boat&&e.name.indexOf('_ef')>=1,nextBoatPlay:0}));
 const sourceGravity=data.sourceGravity||[0,-9.8100004196167,0];let diagnostics={};
 const flip=a=>[a[0],a[1],-a[2]];
 const makeV=a=>new V(...a);
 function motionMatrix(o){const world=(o.node?.matrixWorld||scene.model.matrixWorld.clone().multiply(o.fallback)).clone(),q=scene.camera.quaternion.clone().identity(),chain=[];for(let n=o.node;n;n=n.parent)chain.unshift(n);for(const n of chain)q.multiply(n.quaternion);
  if(o.e.particle.scalingMode!==0){const s=o.e.particle.scalingMode===1?o.e.localScale:[1,1,1],a=world.elements;world.compose(new V(a[12],a[13],a[14]),q,new V(...s));}world.sourceRotation=q;return world;}
 function clear(o,time){o.particles=[];o.epoch=time;o.next=0;o.burstKeys.clear();o.spawned=0;if(o.boatControlled){const [a,b]=data.boatEffectReplay.seconds;o.nextBoatPlay=time+a+rng()*(b-a);}}
 function spawn(o,born,systemTime,matrix){const ps=o.e.particle,ini=ps.InitialModule,r=rng(),normalized=(systemTime%ps.lengthInSec)/ps.lengthInSec,life=curve(ini.startLifetime,normalized,r);if(life<=0)return;const shape=shapeSample(ps.ShapeModule,rng),raw=makeV(flip(shape.point)),dir=makeV(flip(shape.direction)).multiplyScalar(curve(ini.startSpeed,normalized,rng()));
  if(ps.scalingMode===2){const full=o.node?.matrixWorld||o.fallback;raw.applyMatrix4(full).applyMatrix4(matrix.clone().invert());}
  const world=ps.moveWithTransform===1;if(world){raw.applyMatrix4(matrix);const origin=new V().applyMatrix4(matrix);dir.applyMatrix4(matrix).sub(origin);}
  const rotSign=rng()<(ini.randomizeRotationDirection||0)?-1:1;
  o.particles.push({born,life,r,pos:raw,velocity:dir,simulated:0,world,size:[curve(ini.startSize,normalized,rng()),curve(ini.startSizeY,normalized,rng()),curve(ini.startSizeZ,normalized,rng())],rotation:[ini.rotation3D?curve(ini.startRotationX,normalized,rng()):0,ini.rotation3D?curve(ini.startRotationY,normalized,rng()):0,curve(ini.startRotation,normalized,rng())].map(v=>v*rotSign),initialColor:color(ini.startColor,normalized,rng())});o.spawned++;
 }
 function rateEvents(o,from,to,matrix){const ps=o.e.particle,em=ps.EmissionModule;if(!em.enabled||to<0)return;const duration=ps.lengthInSec,start=Math.max(0,Math.floor(from/duration)),end=ps.looping?Math.floor(to/duration):0;
  for(let cycle=start;cycle<=end;cycle++){const offset=cycle*duration,a=Math.max(0,from-offset),b=Math.min(duration,to-offset);if(b<a)continue;const rate=em.rateOverTime;
   // Integrate the actual source rate curve; invert integer birth thresholds.
   const A=integral(rate,a/duration)*duration,B=integral(rate,b/duration)*duration;
   for(let k=Math.floor(A+1e-8)+1;k<=Math.floor(B+1e-8);k++){let lo=a,hi=b;for(let n=0;n<36;n++){const mid=(lo+hi)/2;if(integral(rate,mid/duration)*duration<k)lo=mid;else hi=mid;}const born=offset+(lo+hi)/2;o.particles=o.particles.filter(p=>born-p.born<p.life-1e-8);if(o.particles.length<ps.InitialModule.maxNumParticles)spawn(o,born,born,matrix);}
   for(let bi=0;bi<(em.m_Bursts||[]).length;bi++){const burst=em.m_Bursts[bi],cycles=burst.cycleCount??1,interval=burst.repeatInterval??0;for(let rep=0;rep<cycles;rep++){const t=offset+(burst.time??0)+rep*interval,key=cycle+':'+bi+':'+rep;if(t>to||t<Math.max(0,from)-1e-8||o.burstKeys.has(key))continue;o.burstKeys.add(key);if(rng()>(burst.probability??1))continue;o.particles=o.particles.filter(p=>t-p.born<p.life-1e-8);const count=Math.floor(curve(burst.countCurve||burst.count,0,rng()));for(let j=0;j<count&&o.particles.length<ps.InitialModule.maxNumParticles;j++)spawn(o,t,t,matrix);}}
  }
 }
 function velocityIntegral(vm,p,a,b){return new V(integral(vm.x,b,p.r)-integral(vm.x,a,p.r),integral(vm.y,b,p.r)-integral(vm.y,a,p.r),-(integral(vm.z,b,p.r)-integral(vm.z,a,p.r))).multiplyScalar(p.life);}
 function convertSpace(v,worldInput,p,matrix){if(worldInput===p.world||v.lengthSq()===0)return v;const rotation=matrix.sourceRotation.clone();if(worldInput)rotation.invert();return v.applyQuaternion(rotation);}
 function advance(o,p,age,matrix){const ps=o.e.particle,ini=ps.InitialModule,force=ps.ForceModule,vel=ps.VelocityModule,clamp=ps.ClampVelocityModule;
  // Frame integration is a numerical implementation, not a new game parameter.
  // Smaller substeps only bound numerical error for force + a hard speed cap.
  while(p.simulated<age-1e-10){const dt=Math.min(age-p.simulated,1/120),a=p.simulated/p.life,b=(p.simulated+dt)/p.life,u=(a+b)/2;
   const acceleration=convertSpace(makeV(sourceGravity).multiplyScalar(curve(ini.gravityModifier,0,p.r)),true,p,matrix);
   if(force?.enabled){const r=force.randomizePerFrame?rng():p.r;acceleration.add(convertSpace(new V(curve(force.x,u,r),curve(force.y,u,r),-curve(force.z,u,r)),!!force.inWorldSpace,p,matrix));}
   const previous=p.velocity.clone();p.velocity.addScaledVector(acceleration,dt);
   if(clamp?.enabled&&clamp.dampen===1&&!clamp.separateAxis){const cap=curve(clamp.magnitude,u,p.r);if(p.velocity.length()>cap)p.velocity.setLength(Math.max(0,cap));}
   p.pos.addScaledVector(previous.add(p.velocity).multiplyScalar(.5),dt);
   if(vel?.enabled){let step=velocityIntegral(vel,p,a,b);step=convertSpace(step,!!vel.inWorldSpace,p,matrix);p.pos.add(step);}
   p.simulated+=dt;
  }
 }
 function update(time,variant,lighting){const items=[],stats=[];
  for(const o of emitters){const ps=o.e.particle,rd=o.e.renderer,e=o.e,group=e.dayNightGroup,phase=lighting.phase,enabled=(!e.variant||e.variant===variant)&&(!group||group==='feb_alldayobj_vt'||(group.startsWith('feb_day')?phase.state<=3:phase.state>=6&&phase.state<=11));
   if(!enabled){if(o.wasActive)clear(o,time);o.wasActive=false;continue;}if(!o.wasActive){clear(o,time);o.wasActive=true;}
   const matrix=motionMatrix(o),delay=curve(ps.startDelay,0,.5),prewarm=ps.looping&&ps.prewarm?ps.lengthInSec:0;let pt=(time-o.epoch)*(ps.simulationSpeed??1)+prewarm-delay;
   if(o.boatControlled&&time>o.nextBoatPlay){const [a,b]=data.boatEffectReplay.seconds;o.nextBoatPlay=time+a+rng()*(b-a);if(!ps.looping&&pt>ps.lengthInSec){for(const p of o.particles)p.born-=pt;o.epoch=time;o.next=0;o.burstKeys.clear();pt=prewarm-delay;}}
   if(pt<0)continue;rateEvents(o,o.next,pt,matrix);o.next=pt;o.particles=o.particles.filter(p=>pt-p.born<p.life-1e-8);
   const scales=ps.scalingMode===2?[1,1,1]:[0,1,2].map(i=>Math.hypot(...matrix.elements.slice(i*4,i*4+3))),camera=scene.camera.matrixWorld.elements,me=matrix.elements;
   const draw=[];
   for(const p of o.particles){const age=pt-p.born;if(age<0)continue;advance(o,p,age,matrix);const u=age/p.life,position=p.world?p.pos.clone():p.pos.clone().applyMatrix4(matrix),size=ps.SizeModule;
    const mult=size?.enabled?curve(size.curve,u,p.r):1,sy=size?.enabled&&size.separateAxes?curve(size.y,u,p.r):mult,sz=size?.enabled&&size.separateAxes?curve(size.z,u,p.r):mult;
    const dimensions=[p.size[0]*mult,(ps.InitialModule.size3D?p.size[1]:p.size[0])*sy,(ps.InitialModule.size3D?p.size[2]:p.size[0])*sz];
    const tint=p.initialColor.slice();if(ps.ColorModule?.enabled){const m=color(ps.ColorModule.gradient,u,p.r);for(let k=0;k<4;k++)tint[k]*=m[k];}
    const bySpeed=ps.ColorBySpeedModule;if(bySpeed?.enabled){const range=bySpeed.range,normal=Math.max(0,Math.min(1,(p.velocity.length()-range.x)/(range.y-range.x))),m=color(bySpeed.gradient,normal,p.r);for(let k=0;k<4;k++)tint[k]*=m[k];}
    const rot=ps.RotationModule,angles=p.rotation.map((v,i)=>v+(rot?.enabled&&(i===2||rot.separateAxes)?integral(rot[['x','y','z'][i]],u,p.r)*p.life:0));
    let ax,ay;if(rd.m_RenderAlignment===2){ax=new V(...me.slice(0,3)).normalize();ay=new V(...me.slice(4,7)).normalize();}else{ax=new V(...camera.slice(0,3));ay=new V(...camera.slice(4,7));}
    const angle=-angles[2],x=ax.clone().multiplyScalar(Math.cos(angle)).addScaledVector(ay,Math.sin(angle)).multiplyScalar(dimensions[0]*scales[0]/2),y=ay.clone().multiplyScalar(Math.cos(angle)).addScaledVector(ax,-Math.sin(angle)).multiplyScalar(dimensions[1]*scales[1]/2);
    const pivot=rd.m_Pivot||{};position.addScaledVector(x,-2*(pivot.x||0)).addScaledVector(y,-2*(pivot.y||0));
    const vtOverride=group?.endsWith('_vt')&&e.path.split('/').at(-2)===group,effectiveShader=vtOverride?'Custom/WC_AlphaVertexLit':e.shader;
    const sourceColor=vtOverride?lighting.light.color.slice(0,3):e.tint.slice(0,3);if(vtOverride&&group==='feb_alldayobj_vt'&&e.material?.startsWith('Blend'))for(let j=0;j<3;j++)sourceColor[j]*=ps.InitialModule.startColor.maxColor[['r','g','b'][j]];
    const item={emitterId:o.i,world:position.toArray(),axisX:x.toArray(),axisY:y.toArray(),sprite:o.image,color:tint,sourceColor,materialTint:e.tint,shader:effectiveShader,pass:vtOverride?data.runtimeShaderPasses[effectiveShader]:e.pass,materialFloats:e.materialFloats,materialKeywords:vtOverride?'':e.materialKeywords,sampler:e.sampler,renderQueue:e.renderQueue,sortingFudge:rd.m_SortingFudge,textureTransform:e.textureTransform,...sourceFrame(ps.UVModule,age,p.life,p.r)};
    if(rd.m_RenderMode===4&&e.mesh){
     // Apply a linear transform, retaining mesh vertex magnitude.
     const origin=new V().applyMatrix4(matrix);const verts=e.mesh.position.map(v=>{const q=rotateUnity(v.map((c,i)=>c*dimensions[i]),angles.map(r=>r*180/Math.PI));return new V(...flip(q)).applyMatrix4(matrix).sub(origin).add(position).toArray();});
     const indices=e.mesh.triangles.flatMap(t=>t.flatMap(([a,b,c])=>[a,c,b]));item.vertices=indices.map(i=>verts[i]);item.uv=indices.map(i=>e.mesh.uv?.[i]||[0,0]);
    }else if(rd.m_RenderMode===1){const velocity=p.world?p.velocity.clone():p.velocity.clone().transformDirection(matrix),up=velocity.clone().normalize();const forward=new V(...camera.slice(8,11)),right=up.clone().cross(forward).normalize(),length=dimensions[1]*(rd.m_LengthScale??1)+velocity.length()*(rd.m_VelocityScale??0);item.axisX=right.multiplyScalar(dimensions[0]*scales[0]/2).toArray();item.axisY=up.multiplyScalar(length*scales[1]/2).toArray();}
    else if(rd.m_RenderMode!==0)continue;
    if(![...item.world,...item.axisX,...item.axisY,...item.color].every(Number.isFinite))throw Error('Non-finite particle state: '+e.path+' '+JSON.stringify({position:item.world,axisX:item.axisX,axisY:item.axisY,color:item.color,size:p.size,angles,dimensions,age,life:p.life}));
    draw.push({item,born:p.born,dist:position.distanceToSquared(scene.camera.position)});
   }
   if(rd.m_SortMode===1)draw.sort((a,b)=>b.dist-a.dist);else if(rd.m_SortMode===2)draw.sort((a,b)=>b.born-a.born);else if(rd.m_SortMode===3)draw.sort((a,b)=>a.born-b.born);
   items.push(...draw.map(v=>v.item));stats.push({name:e.name,path:e.path,alive:o.particles.length,rendered:draw.length,spawned:o.spawned,zeroShapeScale:ps.ShapeModule.enabled&&vector(ps.ShapeModule.m_Scale).every(v=>v===0),centers:draw.length<=1?draw.map(v=>v.item.world):undefined,pending:e.pending});
  }
  backend.update(items);diagnostics={activeParticles:items.length,emitters:stats};return diagnostics;
 }
 return{update,get diagnostics(){return diagnostics;},reset(time){for(const o of emitters){clear(o,time);o.wasActive=false;}},dispose(){backend.dispose();}};
}
