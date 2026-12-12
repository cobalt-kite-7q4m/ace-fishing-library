/* Web preview state, independent of original animation data.
 * Source clips/XYZ stay untouched. Each model and play request owns its state;
 * travel clips use fixed whole-clip bounds, and swim restores normal framing.
 */
(function(){
  'use strict';
  const root=new URL('../',document.currentScript.src);
  const boundsData=fetch(new URL('motion.json?v=20261028f',root),{cache:'no-cache'}).then(r=>{
    if(!r.ok)throw new Error('Animation framing data could not be loaded');return r.json();
  });
  const states=new WeakMap();
  const selectionIds=new WeakMap();
  const normalize=s=>s?new URL(String(s),document.baseURI).href:'';
  const currentSource=mv=>normalize(mv.getAttribute('src'));
  const fishName=source=>decodeURIComponent(source.split('/').pop().split('?')[0]).replace(/\.glb$/i,'');
  const updated=async mv=>{await mv.updateComplete;};
  function publish(mv,s){
    mv.dataset.motionFish=fishName(s.source||'');
    mv.dataset.motionClip=s.clip||'';
    mv.dataset.motionStatus=s.status;
    mv.dataset.motionReady=String(s.ready);
    mv.dispatchEvent(new CustomEvent('ac-motion-change'));
  }
  function fixedFrame(mv,b){
    const aspect=Math.max(.01,mv.clientWidth/Math.max(1,mv.clientHeight));
    const vfov=mv.getFieldOfView()*Math.PI/180;
    const hfov=2*Math.atan(Math.tan(vfov/2)*aspect);
    const orbit=mv.getCameraOrbit(),th=orbit.theta,ph=orbit.phi;
    const forward=[Math.sin(ph)*Math.sin(th),Math.cos(ph),Math.sin(ph)*Math.cos(th)];
    const right=[Math.cos(th),0,-Math.sin(th)];
    const up=[-Math.cos(ph)*Math.sin(th),Math.sin(ph),-Math.cos(ph)*Math.cos(th)];
    const dot=(a,v)=>a.reduce((n,x,i)=>n+x*v[i],0);
    let distance=0;
    for(const x of [b.min[0],b.max[0]])for(const y of [b.min[1],b.max[1]])for(const z of [b.min[2],b.max[2]]){
      const q=[x-b.center[0],y-b.center[1],z-b.center[2]];
      distance=Math.max(distance,dot(forward,q)+Math.abs(dot(right,q))/Math.tan(hfov/2),
                                dot(forward,q)+Math.abs(dot(up,q))/Math.tan(vfov/2));
    }
    if(!Number.isFinite(distance)||distance<=0)throw new Error('Invalid animation bounds');
    mv.cameraTarget=b.center.map(x=>x+'m').join(' ');
    mv.cameraOrbit=th+'rad '+ph+'rad '+distance+'m';
    mv.setAttribute('max-camera-orbit','auto auto '+distance*9+'m');
    mv.dataset.motionTarget='whole-clip-fixed';
    mv.dataset.motionRadius=String(distance);
  }
  function normalFrame(mv,s,preserveAngles){
    let orbit=s.normalOrbit;
    if(preserveAngles){
      const o=mv.getCameraOrbit();orbit=o.theta+'rad '+o.phi+'rad '+s.normalOrbit.trim().split(/\s+/)[2];
    }
    mv.cameraTarget='auto auto auto';
    mv.cameraOrbit=orbit;
    mv.setAttribute('max-camera-orbit','auto auto 900%');
    mv.dataset.motionTarget='model-auto';
    delete mv.dataset.motionRadius;
  }
  function valid(mv,s,generation,request){
    return states.get(mv)===s&&s.generation===generation&&s.request===request&&currentSource(mv)===s.source&&s.ready&&mv.loaded;
  }
  function fail(mv,s,error){
    s.status='error';s.ready=false;mv.dataset.motionError=String(error.message||error);publish(mv,s);
    console.error('Ace Fishing animation:',error);
  }
  function begin(mv,s,source,options={}){
    ++s.generation;++s.request;
    s.source=normalize(source);s.ready=false;s.clip='';s.once=false;s.desired=options.defaultClip||null;
    s.normalOrbit=options.orbit||'90deg 78deg 100%';s.status='loading';
    delete mv.dataset.motionError;
    mv.pause();mv.removeAttribute('animation-name');mv.currentTime=0;mv.animationCrossfadeDuration=0;
    normalFrame(mv,s,false);mv.style.visibility='hidden';publish(mv,s);
  }
  async function play(mv,clip){
    const s=ensure(mv);s.desired=clip;++s.request;
    if(!s.ready||!mv.loaded){publish(mv,s);return false;}
    const generation=s.generation,request=s.request;
    const all=await boundsData;
    if(!valid(mv,s,generation,request))return false;
    if(!mv.availableAnimations.includes(clip))throw new Error('This model has no animation named '+clip);
    mv.pause();mv.animationCrossfadeDuration=0;mv.animationName=clip;
    await updated(mv);
    if(!valid(mv,s,generation,request)||mv.animationName!==clip)return false;
    mv.currentTime=0;
    const b=all[fishName(s.source)]?.clips?.[clip];
    if(b)fixedFrame(mv,b);else normalFrame(mv,s,true);
    await updated(mv);
    if(!valid(mv,s,generation,request)||mv.animationName!==clip)return false;
    mv.jumpCameraToGoal();mv.currentTime=0;
    s.clip=clip;s.once=!!b;s.status=b?'playing-once':'loop-preview';
    mv.style.visibility='';mv.play({repetitions:b?1:Infinity});publish(mv,s);
    return true;
  }
  async function requestPlay(mv,clip){
    await customElements.whenDefined('model-viewer');
    const s=ensure(mv);return play(mv,clip).catch(error=>{if(s===states.get(mv))fail(mv,s,error);return false;});
  }
  async function loaded(mv,s,eventSource){
    if(normalize(eventSource)!==s.source||currentSource(mv)!==s.source||!mv.loaded)return;
    s.ready=true;s.status='ready';
    normalFrame(mv,s,false);await updated(mv);
    if(currentSource(mv)!==s.source||!s.ready)return;
    const names=mv.availableAnimations;
    const clip=names.includes(s.desired)?s.desired:names.find(c=>/swim/i.test(c))||names.find(c=>/scamper/i.test(c))||names[0];
    if(clip)await requestPlay(mv,clip);
    else {s.clip='';s.status='static';mv.style.visibility='';mv.jumpCameraToGoal();publish(mv,s);}
  }
  function ensure(mv){
    if(states.has(mv))return states.get(mv);
    const s={generation:0,request:0,source:'',normalOrbit:'90deg 78deg 100%',desired:null,clip:'',ready:false,status:'loading',once:false};
    states.set(mv,s);
    new MutationObserver(()=>{
      const source=currentSource(mv);
      if(source&&source!==s.source)begin(mv,s,source);
    }).observe(mv,{attributes:true,attributeFilter:['src']});
    mv.addEventListener('load',event=>{loaded(mv,s,event.detail?.url||currentSource(mv)).catch(error=>fail(mv,s,error));});
    mv.addEventListener('error',()=>{s.ready=false;s.status='error';publish(mv,s);});
    mv.addEventListener('finished',()=>{
      if(s.ready&&s.once&&mv.animationName===s.clip&&mv.currentTime>=mv.duration-.05){s.status='finished';publish(mv,s);}
    });
    if(currentSource(mv)){
      const source=currentSource(mv),wasLoaded=mv.loaded;begin(mv,s,source);
      if(wasLoaded)loaded(mv,s,source).catch(error=>fail(mv,s,error));
    }
    return s;
  }
  async function select(mv,source,options){
    const id=(selectionIds.get(mv)||0)+1;selectionIds.set(mv,id);
    await customElements.whenDefined('model-viewer');
    if(selectionIds.get(mv)!==id)return;
    const s=ensure(mv),same=currentSource(mv)===normalize(source)&&s.ready&&mv.loaded;
    begin(mv,s,source,options);
    if(same)loaded(mv,s,s.source).catch(error=>fail(mv,s,error));
    else mv.setAttribute('src',source);
  }
  async function refit(mv,reset=false){
    const s=ensure(mv);if(!s.ready)return;
    const generation=s.generation,request=s.request,all=await boundsData;
    if(!valid(mv,s,generation,request))return;
    if(reset){mv.fieldOfView='30deg';normalFrame(mv,s,false);await updated(mv);}
    if(!valid(mv,s,generation,request))return;
    const b=all[fishName(s.source)]?.clips?.[s.clip];
    if(b)fixedFrame(mv,b);else normalFrame(mv,s,!reset);
    await updated(mv);
    if(valid(mv,s,generation,request))mv.jumpCameraToGoal();
  }
  window.__ACMotion={select,play:requestPlay,fixedFrame,
    refit:mv=>refit(mv).catch(error=>fail(mv,ensure(mv),error)),
    reset:mv=>refit(mv,true).catch(error=>fail(mv,ensure(mv),error))};
  const hook=()=>{const mv=document.getElementById('mv');if(mv)customElements.whenDefined('model-viewer').then(()=>ensure(mv));};
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',hook);else hook();
})();
