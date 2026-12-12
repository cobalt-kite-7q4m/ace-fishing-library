import * as E from '../../_lib/model-viewer.min.js';
import {attachLighting} from './lighting.js';
import {attachParticles} from './particles.js';
import {attachCamera} from './camera.js';

async function image(url){const im=new Image();im.src=url;await im.decode();return im;}
export async function attachEnvironment(mv,data,manifest){
 const scene=mv[Object.getOwnPropertySymbols(mv).find(s=>s.description==='scene')];
 let disposed=false,paused=false,time=0,last=performance.now(),variant=data.variants?.[0]?.name||null;const resources=[],textures=new Map();
 async function texture(url){if(textures.has(url))return textures.get(url);const im=await image(url),t=new E.CanvasTexture(im);t.flipY=false;t.colorSpace='';textures.set(url,t);resources.push(t);return t;}
 const waterFiles=manifest.textures[`tex_wave${String(data.waterId).padStart(3,'0')}.unity3d`],waterTex=await Promise.all(waterFiles.map(t=>texture(t.file)));
 const particleImages=await Promise.all(data.emitters.map(e=>image(e.texture))),lighting=await attachLighting(scene,data,manifest,texture);
 data.sourceGravity=[lighting.source.gravity.x,lighting.source.gravity.y,lighting.source.gravity.z];data.boatEffectReplay=lighting.source.boatEffectReplay;data.runtimeShaderPasses=lighting.source.shaderStates;const particles=await attachParticles(scene,data,particleImages);
 const camera=await attachCamera(scene,mv,data);
 let particleDiagnostic={activeParticles:0,emitters:[]},lightState=lighting.update(0);last=performance.now();
 function frame(now){if(disposed)return;const dt=Math.max(0,(now-last)/1000);last=now;if(!paused)time+=dt;camera.pose();scene.model.updateMatrixWorld(true);
  const state=paused?lightState:lighting.update(time);lightState=state;const frameNumber=Math.floor(time*data.water.fps),per=data.water.rows*data.water.columns,si=Math.floor(frameNumber/per)%waterTex.length,index=frameNumber%per,ratio=data.water.unit/data.water.total;
  lighting.setWaterFrame(waterTex[si],[index%data.water.columns*ratio,Math.floor(index/data.water.columns)*ratio]);
  particleDiagnostic=particles.update(time,variant,state);scene.queueRender();requestAnimationFrame(frameTick);
 }
 function frameTick(now){try{frame(now);}catch(error){console.error('Scene runtime stopped',error);}}
 if(data.animations.length){mv.animationName=data.animations[0].clip;mv.animationCrossfadeDuration=0;mv.play();}
 camera.pose();requestAnimationFrame(frameTick);
 return{get diagnostics(){return{...particleDiagnostic,emitterCount:data.emitters.length,variant,nativeCamera:camera.native,camera:camera.diagnostics,time,waterFrame:Math.floor(time*data.water.fps),boat:data.boat,atmosphere:lighting.diagnostics};},
  setVariant(value){if(!data.variants?.some(v=>v.name===value))return;variant=value;particles.reset(time);scene.model.traverse(n=>{if(data.variants.some(v=>v.name===n.name))n.visible=n.name===value;});scene.queueRender();},
  setCycle(value){lighting.setCycle(value);lightState=lighting.update(time);},
  async setSky(name){await lighting.setSky(name);},
  setNative(value){camera.setNative(value);},
  setYaw(value){return camera.setYaw(value);},
  lookAtBoat(){return camera.lookAtBoat();},
  pause(){paused=!paused;if(paused)mv.pause();else if(data.animations.length)mv.play();return paused;},
  dispose(){disposed=true;particles.dispose();lighting.dispose();for(const t of resources)t.dispose();}
 };
}
