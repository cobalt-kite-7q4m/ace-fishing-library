// Original camera position/pitch/FOV with a user-controlled horizontal look.
// Bounds come from acquired tracking stop angles, not a claimed native clamp.
export async function attachCamera(scene,mv,data){
 const source=await fetch('camera.json',{cache:'no-store'}).then(r=>{if(!r.ok)throw Error('Camera source load failed');return r.json();});
 const V=scene.camera.position.constructor,limits=source.manualYaw;
 let mode='manual',yaw=0;
 function pose(){if(mode!=='manual')return;
  scene.goalTarget.set(0,0,0);scene.target.position.set(0,0,0);scene.target.updateMatrixWorld(true);
  scene.camera.position.set(...data.nativeCamera.position);
  const p=data.nativeCamera.eulerUnity[0]*Math.PI/360,h=yaw*Math.PI/360;
  // F * (Ry(yaw) Rx(pitch)) * F, where F reflects the Unity Z axis.
  scene.camera.quaternion.set(-Math.sin(p)*Math.cos(h),-Math.cos(p)*Math.sin(h),-Math.sin(p)*Math.sin(h),Math.cos(p)*Math.cos(h));
  scene.camera.fov=data.nativeCamera.fov;scene.camera.updateProjectionMatrix();scene.camera.updateMatrixWorld(true);
 }
 function setYaw(value){const number=Number(value);if(!Number.isFinite(number))return false;
  yaw=Math.max(limits.min,Math.min(limits.max,number));mode='manual';mv.cameraControls=false;pose();scene.queueRender();return true;
 }
 function setNative(value){if(value){setYaw(0);return;}mode='orbit';mv.cameraControls=true;mv.cameraTarget='auto auto auto';mv.cameraOrbit='0deg 75deg auto';mv.jumpCameraToGoal();}
 function lookAtBoat(){const boat=scene.model.getObjectByName(data.boat);if(!boat)return false;
  mode='boat';mv.cameraControls=false;scene.goalTarget.set(0,0,0);scene.target.position.set(0,0,0);scene.target.updateMatrixWorld(true);
  const box=new scene.boundingBox.constructor().setFromObject(boat),center=box.getCenter(new V());
  scene.camera.position.set(...data.nativeCamera.position);scene.camera.fov=data.nativeCamera.fov;scene.camera.lookAt(center);scene.camera.updateProjectionMatrix();scene.camera.updateMatrixWorld(true);scene.queueRender();return true;
 }
 mv.cameraControls=false;pose();
 return{pose,setYaw,setNative,lookAtBoat,get native(){return mode==='manual';},
  get diagnostics(){return{mode,yawDegrees:yaw,limits:{min:limits.min,max:limits.max},pitchDegrees:data.nativeCamera.eulerUnity[0],fov:data.nativeCamera.fov,scope:'manual source-position horizontal look; automatic fish tracking is not simulated'};}};
}
