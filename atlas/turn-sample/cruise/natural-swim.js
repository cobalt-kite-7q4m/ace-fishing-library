import {ArriveBehavior} from './vendor/yuka/src/steering/behaviors/ArriveBehavior.js';
import {Vector3, Quaternion, PropertyBinding} from 'three';

const intermittentModels = new Set(['feb_fi_0309_01','feb_fi_0662_01']);

// Absolute heading changes in the single-fish R250 data of Calovi et al.
// (doi:10.6084/m9.figshare.5687083). Use the shape for two gallery previews;
// sign and depth are chosen separately. Cap the most extreme one percent.
const turnQuantiles = [[0,0],[.10,2.92],[.25,7.51],[.50,17.19],
                       [.75,27.75],[.90,39.25],[.97,56.64],[.99,73.99]];
function sampleTurn(random) {
  const p=Math.min(.99,random());
  const upper=turnQuantiles.findIndex(([q])=>q>=p);
  if(upper<=0) return 0;
  const [lo,a]=turnQuantiles[upper-1], [hi,b]=turnQuantiles[upper];
  return (random()<.5 ? -1 : 1)*(a+(b-a)*(p-lo)/(hi-lo))*Math.PI/180;
}

// Positions here are in body lengths, independent of each asset's units.
export function createForager(profile, random = Math.random) {
  const center = new Vector3(), goal = new Vector3(), desired = new Vector3();
  const yawAxis = new Vector3(), forward = new Vector3(), home = new Vector3();
  const glideHeading = new Vector3();
  const vehicle = {position: new Vector3(), velocity: new Vector3(), maxSpeed: profile.motion.turnSpeed};
  const arrive = new ArriveBehavior(goal, 1.65, 0);
  const intermittent = intermittentModels.has(profile.id.toLowerCase());
  const period = profile.period;
  let age, lastHalf, beatsLeft, gliding, gain, destinations;
  const command = {direction: [0,0,0], pace: 1, cadence: 1, amplitude: 1, phase: '', destinations: 0};
  function choose(state) {
    forward.fromArray(state.forward);
    const flat = Math.hypot(forward.x,forward.z);
    if (flat < .001) yawAxis.fromArray(profile.forward);
    else yawAxis.set(forward.x/flat,0,forward.z/flat);
    const yaw = Math.atan2(yawAxis.x,yawAxis.z) + (intermittent ? sampleTurn(random) : (random()-.5)*2.4);
    const pitch = (random()-.5)*1.13;
    forward.set(Math.sin(yaw)*Math.cos(pitch),Math.sin(pitch),Math.cos(yaw)*Math.cos(pitch));
    const distanceHome = home.subVectors(center,vehicle.position).length();
    if (distanceHome > 3.3) forward.addScaledVector(home.normalize(),Math.min(2.3,(distanceHome-3.3)*.85)).normalize();
    goal.copy(vehicle.position).addScaledVector(forward,1.65 + random()*2.35);
    goal.y = Math.max(center.y-2.1,Math.min(center.y+2.1,goal.y));
    age=0; destinations++;
  }
  function reset(state, clipTime) {
    center.fromArray(state.position).divideScalar(profile.bodyLength);
    vehicle.position.copy(center);
    lastHalf=Math.floor(2*clipTime/period);
    beatsLeft=2; gliding=false; gain=1; destinations=0;
    choose(state);
  }
  function update(dt, state, clipTime) {
    vehicle.position.fromArray(state.position).divideScalar(profile.bodyLength);
    vehicle.velocity.fromArray(state.forward).multiplyScalar(state.speed/profile.bodyLength);
    const distance=vehicle.position.distanceTo(goal);
    age+=dt;
    if (distance < Math.max(.32,profile.motion.radius*.5) || age>8/profile.motion.cruise) choose(state);
    arrive.calculate(vehicle,desired,dt);
    desired.add(vehicle.velocity);
    const arrival = Math.min(1,desired.length()/vehicle.maxSpeed);
    if (desired.lengthSq()>1e-10) desired.normalize().toArray(command.direction);
    else command.direction.splice(0,3,...state.forward);
    const half=Math.floor(2*clipTime/period);
    if (intermittent && half!==lastHalf) {
      beatsLeft-=Math.max(0,half-lastHalf);
      if (beatsLeft<=0) {
        gliding=!gliding;
        if(gliding) glideHeading.fromArray(state.forward);
        beatsLeft=gliding ? 1+Math.floor(random()*2) : 2+Math.floor(random()*4);
      }
    }
    lastHalf=half;
    if(gliding) glideHeading.toArray(command.direction);
    const active=gliding ? .24 : 1;
    gain+=(active-gain)*-Math.expm1(-dt/Math.max(.12,period*.18));
    command.amplitude=gain;
    command.cadence=intermittent ? .53+.60*gain : .85+.15*arrival;
    command.pace=(.50+.50*arrival)*(intermittent ? .37+.84*gain : 1);
    command.phase=gliding ? '滑行' : arrival<.55 ? '靠近目标' : intermittent ? '摆尾推进' : '巡游';
    command.destinations=destinations;
    return command;
  }
  return {reset,update};
}

// The two moving cues are gallery stimuli. Coordinates and velocities use
// body lengths and seconds, so changing a model's mesh units has no effect.
export function createSwimBehavior(profile, random = Math.random) {
  const calm = createForager(profile,random);
  const {radius,turnSpeed} = profile.motion;
  const span = Math.max(.75,radius*1.4);
  const origin = new Vector3(), front = new Vector3(), side = new Vector3();
  const vertical = new Vector3(0,1,0), pos = new Vector3();
  const cue = new Vector3(), velocity = new Vector3(), aim = new Vector3(), flight = new Vector3();
  const command = {direction:[0,0,0], amplitude:1, cue:[0,0,0]};
  let mode, t, sign, recoveryTime;

  function reset(state,clipTime,nextMode='natural') {
    mode=nextMode;
    t=0;
    recoveryTime=0;
    if (mode==='natural') { calm.reset(state,clipTime); return; }
    origin.fromArray(state.position).divideScalar(profile.bodyLength);
    front.fromArray(state.forward).setY(0);
    if (front.lengthSq()<1e-5) front.fromArray(profile.forward).setY(0);
    front.normalize();
    sign=random()<.5 ? -1 : 1;
    side.crossVectors(front,vertical).multiplyScalar(sign);
    if (mode==='escape') {
      cue.copy(origin).addScaledVector(front,.70*span).addScaledVector(side,.95*span);
      cue.y+=.16*span;
      velocity.subVectors(origin,cue).normalize().multiplyScalar(.52*turnSpeed);
    }
  }

  function update(dt,state,clipTime) {
    if (mode==='natural') {
      const cmd=calm.update(dt,state,clipTime);
      cmd.bankStrength=.38;
      return cmd;
    }
    t+=dt;
    pos.fromArray(state.position).divideScalar(profile.bodyLength);
    if (mode==='pursuit') {
      // The quarry crosses the fish's path in depth. Its analytic velocity
      // makes the lead point independent of render frame rate.
      const omega=.50*turnSpeed/span, u=t*omega;
      cue.copy(origin).addScaledVector(side,span*(.90*Math.cos(u)-.18*Math.sin(2*u)))
        .addScaledVector(front,span*(.45+1.8*Math.sin(u)));
      cue.y+=span*.42*Math.sin(2*u+.4);
      velocity.copy(side).multiplyScalar(span*omega*(-.90*Math.sin(u)-.36*Math.cos(2*u)))
        .addScaledVector(front,span*omega*1.8*Math.cos(u));
      velocity.y=span*omega*.84*Math.cos(2*u+.4);
      const distance=pos.distanceTo(cue);
      const lead=Math.min(distance/(turnSpeed+velocity.length()),.9*span/turnSpeed);
      aim.copy(cue).addScaledVector(velocity,lead).sub(pos);
      const close=Math.max(0,1-distance/(1.45*span));
      command.drive=.90-.42*close;
      command.pace=1-.20*close;
      command.cadence=1.18-.17*close;
      command.phase=close>.52 ? '贴近跟随' : '预判截追';
      command.bankStrength=1;
      command.done=false;
    } else {
      cue.addScaledVector(velocity,dt);
      const distance=pos.distanceTo(cue);
      if (!recoveryTime) {
        // Evade the approaching threat's future position. Keep the escape
        // heading on recovery so the fish does not hook back toward it.
        const lead=Math.min(distance/(turnSpeed+velocity.length()),.55*span/turnSpeed);
        aim.copy(pos).sub(cue).addScaledVector(velocity,-lead);
        if (aim.lengthSq()<1e-9) aim.copy(side).negate();
        flight.copy(aim).normalize();
        if ((t>1.2*span/turnSpeed && distance>2.7*span) || t>8*span/turnSpeed) recoveryTime=dt;
      } else recoveryTime+=dt;
      aim.copy(flight);
      const release=Math.min(1,recoveryTime/1.8);
      command.drive=1-release;
      command.pace=1-.18*release;
      command.cadence=1.25-.35*release;
      command.phase=recoveryTime ? '脱离后减速' : '急转逃逸';
      command.bankStrength=1-.62*release;
      command.done=release>=1;
    }
    if (aim.lengthSq()<1e-9) aim.fromArray(state.forward);
    aim.normalize().toArray(command.direction);
    cue.toArray(command.cue);
    return command;
  }
  return {reset,update};
}

// Preserve the native track and phase. Change only the excursion of the
// posterior spine about its own mean rotation. The four verified fin tracks
// on Red Spirit keep their original beat with a smaller stroke on the inside.
export function createGaitEnvelope(scene, clip, profile) {
  const joints=[];
  if (intermittentModels.has(profile.id.toLowerCase())) {
    const controls = profile.spine.slice(1).map(name=>({name,side:0}));
    if (profile.id.toLowerCase()==='feb_fi_0662_01') {
      for (const pair of ['01','02']) {
        controls.push({name:'Bone_L_fin_'+pair,side:-1},{name:'Bone_R_fin_'+pair,side:1});
      }
    }
    for (const {name,side} of controls) {
      const node=scene.getObjectByName(PropertyBinding.sanitizeNodeName(name));
      const track=clip.tracks.find(t=>t.name===node?.name+'.quaternion');
      if(!track || !node) continue;
      const interpolant=track.createInterpolant();
      const first=new Quaternion().fromArray(interpolant.evaluate(0)), sum=[0,0,0,0];
      for(let i=0;i<64;i++){
        const q=new Quaternion().fromArray(interpolant.evaluate(i*profile.period/64));
        const sign=q.dot(first)<0 ? -1 : 1;
        q.toArray().forEach((value,k)=>sum[k]+=value*sign);
      }
      joints.push({node,side,center:new Quaternion().fromArray(sum).normalize(),native:new Quaternion()});
    }
  }
  let applied=false;
  function restore(){
    if(applied) for(const j of joints) j.node.quaternion.copy(j.native);
    applied=false;
  }
  function apply(weight,turn){
    if(weight>=.9999 && Math.abs(turn)<.001) return;
    for(const j of joints){
      j.native.copy(j.node.quaternion);
      const scale=j.side ? 1-.45*Math.max(0,j.side*turn) : weight;
      j.node.quaternion.slerpQuaternions(j.center,j.native,scale);
    }
    applied=true;
  }
  return {restore,apply};
}
