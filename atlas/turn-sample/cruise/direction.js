import * as THREE from 'three';
import { GLTFLoader } from './vendor/examples/jsm/loaders/GLTFLoader.js';
import { createSwimmer } from './steering.js?v=behaviors1';
import {createSwimBehavior, createGaitEnvelope} from './natural-swim.js?v=behaviors1';
import { createSteeringRig } from './steering-rig.js?v=fleet2';

const byId = id => document.getElementById(id);
const canvas = byId('canvas');
const model = byId('model');
const search = byId('search');
const matches = byId('matches');
const controls = byId('controls');
const yaw = byId('yaw');
const pitch = byId('pitch');
const roll = byId('roll');
const cruise = byId('cruise');
const behaviorMode = byId('behaviorMode');
const explanation = byId('explain');
const manualHelp = explanation.textContent;
const modeHelp = {
  natural:'平静巡游时，鱼会自己选方向，接近目标时减速。',
  pursuit:'金色光点是移动目标。鱼会朝它即将经过的位置追，贴近后放慢。',
  escape:'红色光点是靠近的威胁。鱼会转身加速逃离，脱离后恢复平静巡游。',
};
const physics = byId('physics');
const play = byId('play');
const status = byId('status');
const radians = Math.PI / 180;
const worldUp = new THREE.Vector3(0, 1, 0);
const heading = new THREE.Vector3();
const target = new THREE.Vector3();
const reference = new THREE.Vector3();
const right = new THREE.Vector3();
const pathPosition = new THREE.Vector3();
const away = new THREE.Vector3();
const focus = new THREE.Vector3();
const clipMatrix = new THREE.Matrix4();
const frustum = new THREE.Frustum();
const viewpoints = {
  oblique: new THREE.Vector3(.97, .34, .49).normalize(),
  side: new THREE.Vector3(1, 0, 0),
  top: new THREE.Vector3(0, 1, .0001).normalize(),
};
// A gallery course in body lengths. Local X is right, Y is up and Z is
// forward. Only its tangent is requested; propulsion determines displacement.
const course = new THREE.CatmullRomCurve3([
  [0,0,0], [1.3,1.5,2.4], [3,.9,3.1], [4,-.3,1.7], [2.6,-1.3,.1],
  [0,-.1,0], [-1.6,1,-2.5], [-3.4,.3,-3.3], [-4.3,-.8,-1.6], [-2.4,-.7,-.2],
].map(p => new THREE.Vector3(...p)), true, 'centripetal');
const courseLength = course.getLength(), tangent = new THREE.Vector3(), ahead = new THREE.Vector3();
let cruising = false, courseDistance = 0, courseBearing = 0;
let autonomous = false;
let requestedMode = new URL(location.href).searchParams.get('mode');
if (!Object.hasOwn(modeHelp,requestedMode)) requestedMode=null;

function setAutonomous(enabled) {
  autonomous = enabled;
  byId('natural').setAttribute('aria-pressed',String(enabled));
  cueMarker.visible=false;
  explanation.textContent=enabled ? modeHelp[behaviorMode.value] : manualHelp;
  if (enabled) {
    current.behavior.reset(current.swimmer.state,current.mixer.time,behaviorMode.value);
    current.activity=behaviorMode.selectedOptions[0].textContent;
  }
  const page = new URL(location.href);
  if (enabled) page.searchParams.set('mode',behaviorMode.value);
  else if (Object.hasOwn(modeHelp,page.searchParams.get('mode'))) page.searchParams.delete('mode');
  if (page.href !== location.href) history.replaceState(null,'',page);
}
const scene = new THREE.Scene();
const cueMarker = new THREE.Mesh(new THREE.SphereGeometry(1,12,8),
  new THREE.MeshBasicMaterial({color:0xffd373}));
cueMarker.visible=false;
scene.add(cueMarker);
scene.fog = new THREE.FogExp2(0x213e49, .055);
const camera = new THREE.PerspectiveCamera(36, 1, .01, 100);
scene.add(new THREE.HemisphereLight(0xfff8ec, 0x9dbfc5, 1.65));
const keyLight = new THREE.DirectionalLight(0xfff2d2, 2.1);
keyLight.position.set(2.5, 4, 1.8);
scene.add(keyLight);
const edgeLight = new THREE.DirectionalLight(0xb0d8ff, 1.15);
edgeLight.position.set(-3, 2, -2);
scene.add(edgeLight);

const pivot = new THREE.Group();
scene.add(pivot);
const arrow = new THREE.ArrowHelper(new THREE.Vector3(0,0,-1), new THREE.Vector3(), 1, 0xf5ce84);
scene.add(arrow);

const trailCount = 180;
const trailPoints = new Float32Array(trailCount * 3);
const trailGeometry = new THREE.BufferGeometry();
const trailAttribute = new THREE.BufferAttribute(trailPoints, 3).setUsage(THREE.DynamicDrawUsage);
trailGeometry.setAttribute('position', trailAttribute);
trailGeometry.setDrawRange(0, 0);
const trail = new THREE.Line(trailGeometry, new THREE.LineBasicMaterial({color: 0x92d9cf, transparent: true, opacity: .74}));
trail.frustumCulled = false;
scene.add(trail);
let trailUsed = 0;

const particles = [];
// A repeating three-dimensional lattice gives the eye a fixed reference for travel.
for (let x = -8; x <= 8; x += 1) {
  for (let y = -8; y <= 8; y += 1) {
    for (let z = -8; z <= 8; z += 1) {
      particles.push(x + .23 * Math.sin(y * Math.PI / 2), y + .19 * Math.cos(z * Math.PI / 2), z + .12 * Math.cos(x * Math.PI / 2));
    }
  }
}
const particleGeometry = new THREE.BufferGeometry();
particleGeometry.setAttribute('position', new THREE.Float32BufferAttribute(particles, 3));
const particlesCloud = new THREE.Points(particleGeometry, new THREE.PointsMaterial({color: 0x85b0bc, size: .012, transparent: true, opacity: .36, depthWrite: false}));
scene.add(particlesCloud);

let renderer, current, request = 0, running = false, previousTime, lastReadout = 0;
let collection, unavailable, pending, selectedId, loadingId;
const pilots = new Set(['feb_fi_0309_01', 'feb_Fi_0651_01', 'feb_fi_0298_01']);
const loader = new GLTFLoader();

function disposeAsset(asset) {
  const geometries = new Set(), materials = new Set(), textures = new Set(), skeletons = new Set();
  asset.traverse(object => {
    if (object.geometry) geometries.add(object.geometry);
    if (object.skeleton) skeletons.add(object.skeleton);
    if (object.material) {
      for (const mat of [].concat(object.material)) {
        materials.add(mat);
        for (const value of Object.values(mat)) if (value?.isTexture) textures.add(value);
      }
    }
  });
  for (const value of [...geometries, ...materials, ...textures, ...skeletons]) value.dispose();
  for (const texture of textures) texture.source?.data?.close?.();
}

function stop() {
  running = false;
  play.textContent = '开始游动';
}

function setCruise(enabled) {
  cruising = enabled;
  if (enabled) setAutonomous(false);
  cruise.setAttribute('aria-pressed', String(enabled));
}

function start() {
  running = true;
  previousTime = undefined;
  play.textContent = '暂停';
  updateReadout();
}

function resize() {
  if (!renderer) return;
  const width = canvas.clientWidth, height = canvas.clientHeight;
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(width, height, false);
  camera.aspect = width / Math.max(height, 1);
  camera.updateProjectionMatrix();
  draw(0);
}

function selectTarget(redraw = true, azimuth = Number(yaw.value), elevation = Number(pitch.value)) {
  if (!current) return;
  const h = azimuth * radians, v = elevation * radians;
  target.copy(reference).multiplyScalar(Math.cos(h) * Math.cos(v))
    .addScaledVector(right, Math.sin(h) * Math.cos(v)).addScaledVector(worldUp, Math.sin(v)).normalize();
  current.swimmer.setDirection(target.toArray());
  byId('yawValue').value = yaw.value + '°';
  byId('pitchValue').value = pitch.value + '°';
  yaw.setAttribute('aria-valuetext', yaw.value + ' 度');
  pitch.setAttribute('aria-valuetext', pitch.value + ' 度');
  if (redraw) { updateReadout(); draw(0); }
}

function followCourse(dt) {
  courseDistance = (courseDistance + dt * current.swimmer.state.speed / current.length) % courseLength;
  course.getTangentAt(courseDistance / courseLength,tangent);
  const bearing = courseBearing + Math.atan2(tangent.x,tangent.z) / radians;
  const elevation = Math.asin(THREE.MathUtils.clamp(tangent.y,-1,1)) / radians;
  yaw.value = Math.round(((bearing + 540) % 360) - 180);
  pitch.value = Math.round(elevation);
  selectTarget(false,bearing,elevation);
  // Curvature is a change of tangent per body length. Enter tight bends
  // at the fish's measured quick-turn pace, then ease back to its cruise.
  const lookDistance = .75 * current.radius;
  course.getTangentAt(((courseDistance + lookDistance) % courseLength) / courseLength,ahead);
  return THREE.MathUtils.clamp(tangent.angleTo(ahead) * current.radius / lookDistance,0,1);
}

function angles(vector) {
  const horizontal = Math.hypot(vector.x, vector.z);
  return [
    horizontal < .00001 ? Number(yaw.value) : Math.atan2(vector.dot(right), vector.dot(reference)) / radians,
    Math.atan2(vector.y, horizontal) / radians,
  ];
}

function updateReadout() {
  if (!current) return;
  const {state} = current.swimmer;
  const [azimuth, elevation] = angles(heading.fromArray(state.forward));
  const label = Math.abs(elevation) > 89.95 ? '竖直' : Math.round(azimuth) + '°';
  const bank = state.bank / radians;
  const wrappedBank = Math.atan2(Math.sin(state.bank),Math.cos(state.bank)) / radians;
  const activity = autonomous && current.activity ? current.activity + '　' : '';
  physics.textContent = activity + '当前方位 ' + label + '　仰角 ' + Math.round(elevation) + '°　侧倾 ' + Math.round(wrappedBank) + '°　相对高度 ' +
    (state.position[1] / current.length).toFixed(1) + ' 个体长';
  Object.assign(physics.dataset, {
    yaw: azimuth, pitch: elevation, bank, targetYaw: yaw.value, targetPitch: pitch.value,
    x: state.position[0], y: state.position[1], z: state.position[2], speed: state.speed, playing: running,
    behavior: autonomous ? current.activity : '', gaitAmplitude: current.gain,
  });
}

function addTrailPoint(point, length, force = false) {
  if (trailUsed && !force) {
    const last = (trailUsed - 1) * 3;
    const distance = Math.hypot(point.x - trailPoints[last], point.y - trailPoints[last+1], point.z - trailPoints[last+2]);
    if (distance < .024 * length) return;
  }
  if (trailUsed === trailCount) {
    trailPoints.copyWithin(0, 3);
    trailUsed -= 1;
  }
  point.toArray(trailPoints, trailUsed * 3);
  trailUsed += 1;
  trailAttribute.needsUpdate = true;
  trailGeometry.setDrawRange(0, trailUsed);
}

function draw(dt) {
  if (!current || !renderer) return;
  const {swimmer, length} = current;
  pathPosition.fromArray(swimmer.state.position);
  // The camera only catches up beyond a free-swimming radius. Its compass bearing stays fixed.
  away.subVectors(pathPosition, focus);
  const gap = away.length(), slack = .43 * length;
  if (gap > slack && dt > 0) focus.addScaledVector(away, (1 - slack / gap) * -Math.expm1(-dt * 4.5));
  const cell = .85 * length;
  particlesCloud.scale.setScalar(cell);
  particlesCloud.position.set(...focus.toArray().map(value => Math.round(value / (4 * cell)) * 4 * cell));
  const range = 2.7 * length / Math.min(camera.aspect, 1);
  const far = range + 32 * length;
  if (camera.far !== far) {
    camera.near = .005 * length;
    camera.far = far;
    camera.updateProjectionMatrix();
  }
  camera.position.copy(focus).addScaledVector(viewpoints[byId('view').value], range);
  camera.lookAt(focus);
  camera.updateMatrixWorld();
  frustum.setFromProjectionMatrix(clipMatrix.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse));
  let tip = .92 * length;
  for (const plane of frustum.planes) {
    const approach = -plane.normal.dot(target);
    if (approach > 1e-5) tip = Math.min(tip, .90 * plane.distanceToPoint(pathPosition) / approach);
  }
  trail.visible = !autonomous;
  arrow.visible = !autonomous && tip > 0;
  if (arrow.visible) {
    arrow.position.copy(pathPosition).addScaledVector(target, .58 * tip);
    arrow.setDirection(target);
    arrow.setLength(.42 * tip, .11 * tip, .07 * tip);
  }
  renderer.render(scene, camera);
}

function reset() {
  if (!current) return;
  stop();
  current.rig.reset();
  current.envelope.restore();
  current.gain = 1;
  setAutonomous(false);
  current.swimmer.reset();
  current.mixer.setTime(0);
  current.lastTail.copy(current.tail.quaternion);
  pivot.position.set(0,0,0);
  pivot.quaternion.identity();
  current.rig.anchor(pivot, current.swimmer.state.position);
  focus.set(0,0,0);
  trailUsed = 0;
  addTrailPoint(focus, current.length, true);
  yaw.value = '0';
  pitch.value = '0';
  roll.value = '0';
  byId('rollValue').value = '0°';
  roll.setAttribute('aria-valuetext','0 度');
  setCruise(false);
  selectTarget();
}

function tailSpeed(track) {
  let maximum = 0;
  for (let i = 1; i < track.times.length; i++) {
    const q1 = new THREE.Quaternion().fromArray(track.values, (i-1)*4);
    const q2 = new THREE.Quaternion().fromArray(track.values, i*4);
    const duration = track.times[i] - track.times[i-1];
    if (duration > 0) maximum = Math.max(maximum, q1.angleTo(q2) / duration);
  }
  return Math.max(.001, maximum);
}

function clearFish() {
  setAutonomous(false);
  ++request;
  pending?.abort();
  pending = undefined;
  loadingId = undefined;
  stop();
  setCruise(false);
  controls.disabled = true;
  physics.textContent = '等待模型就绪';
  for (const key of Object.keys(physics.dataset)) delete physics.dataset[key];
  if (current) {
    current.mixer.stopAllAction();
    current.mixer.uncacheRoot(current.asset);
    pivot.remove(current.asset);
    disposeAsset(current.asset);
    current = undefined;
  }
  trailGeometry.setDrawRange(0,0);
  renderer.clear();
}

function filterModels(preferred, prompt = '') {
  const tokens = search.value.trim().toLowerCase().split(/\s+/u);
  const rows = [...collection.values()].filter(row =>
    tokens.every(term => (row.name + ' ' + row.id).toLowerCase().includes(term)));
  matches.textContent = search.value.trim()
    ? '匹配 ' + rows.length + ' / ' + collection.size + ' 个模型'
    : '可游动模型 ' + collection.size + ' 个';
  model.replaceChildren(...rows.map(row => new Option(row.name + '　' + row.id, row.id)));
  model.disabled = rows.length === 0;
  if (prompt || rows.length === 0) {
    clearFish();
    model.prepend(new Option(rows.length ? '请选择已适配模型' : '无匹配模型', '', true, true));
    model.value = '';
    canvas.setAttribute('aria-label', '鱼类三维游动预览');
    status.textContent = prompt || '没有匹配的模型。请修改鱼名或编号。';
    return;
  }
  model.value = rows.some(row => row.id === preferred) ? preferred : rows[0].id;
  if (current?.id !== model.value && loadingId !== model.value) loadFish();
}

async function loadFish() {
  const profile = collection.get(model.value);
  if (!profile) return;
  clearFish();
  loadingId = profile.id;
  const serial = request;
  const controller = new AbortController();
  pending = controller;
  status.textContent = '正在加载' + profile.name + '…';
  canvas.setAttribute('aria-label', profile.name + '三维游动预览');
  let asset;
  try {
    const folder = profile.asset === 'fleet' ? '../fleet/' : '../../fish/';
    const url = new URL(folder + encodeURIComponent(profile.id) + '.glb', location.href);
    const res = await fetch(url, {signal: controller.signal});
    if (!res.ok) throw Error('模型 HTTP ' + res.status);
    const bytes = await res.arrayBuffer();
    if (serial !== request) return;
    const gltf = await loader.parseAsync(bytes, new URL('.',url).href);
    asset = gltf.scene;
    if (serial !== request) { disposeAsset(asset); return; }
    const rig = createSteeringRig(THREE, asset, profile.id, profile);
    let swim = gltf.animations.find(clip => clip.name === profile.playClip);
    if (!swim) throw Error('找不到已标定的游动片段');
    if (profile.omitRoot) {
      const baked = new Set([profile.omitRoot + '.position', profile.omitRoot + '.quaternion']);
      const nativeTracks = swim.tracks.filter(track => !baked.has(track.name));
      if (swim.tracks.length - nativeTracks.length !== baked.size) throw Error('外层转弯轨道与标定不符');
      swim = new THREE.AnimationClip('prepared_swim', swim.duration, nativeTracks);
    }
    const tailName = THREE.PropertyBinding.sanitizeNodeName(profile.tailBone);
    const tail = asset.getObjectByName(tailName);
    const tailTrack = swim.tracks.find(track => track.name === tail?.name + '.quaternion');
    if (!tailTrack) throw Error('找不到原尾部旋转轨道');
    const mixer = new THREE.AnimationMixer(asset);
    mixer.clipAction(swim).play();
    const swimmer = createSwimmer({modelId: profile.id, bodyLength: rig.bodyLength, forward: rig.forward, up: rig.up, profile});
    current = {id: profile.id, asset, rig, swimmer, mixer, tail, maxTail: tailSpeed(tailTrack), lastTail: new THREE.Quaternion(), length: rig.bodyLength, radius: profile.motion.radius};
    current.behavior = createSwimBehavior(profile);
    current.envelope = createGaitEnvelope(asset,swim,profile);
    current.gain = 1;
    current.activity = '';
    pivot.add(asset);
    reference.fromArray(rig.forward).setY(0).normalize();
    right.crossVectors(reference, worldUp).normalize();
    selectedId = profile.id;
    loadingId = undefined;
    scene.fog.density = .055 / rig.bodyLength;
    particlesCloud.material.size = .012 * rig.bodyLength;
    controls.disabled = false;
    status.textContent = profile.name + (profile.omitRoot ? ' · 原游动接缝修整与自制三维转向' : ' · 原版游姿与自制三维转向');
    const page = new URL(location.href);
    page.searchParams.set('fish', profile.id);
    history.replaceState(null,'',page);
    byId('back').href = pilots.has(profile.id) ? 'index.html?fish=' + encodeURIComponent(profile.id) : 'index.html';
    reset();
    if (requestedMode) {
      behaviorMode.value=requestedMode;
      requestedMode=null;
      setAutonomous(true);
      draw(0);
      if (!matchMedia('(prefers-reduced-motion: reduce)').matches) start();
    }
  } catch (error) {
    if (serial !== request) return;
    if (asset && current?.asset !== asset) disposeAsset(asset);
    loadingId = undefined;
    status.textContent = '模型加载失败。请选择另一条鱼或刷新重试。';
    console.error(error);
  }
}

function frame(time) {
  const dt = previousTime == null ? 0 : Math.min(.12, (time - previousTime) / 1000);
  previousTime = time;
  if (running && current && dt > 0 && !document.hidden) {
    const {rig, swimmer, mixer, tail, lastTail, maxTail, length} = current;
    const upcomingBend = cruising ? followCourse(dt) : 0;
    const decision = autonomous ? current.behavior.update(dt,swimmer.state,mixer.time) : null;
    if (decision) {
      const [h,v]=angles(target.fromArray(decision.direction));
      yaw.value=Math.round(h);
      pitch.value=Math.round(v);
      selectTarget(false,h,v);
      current.activity=decision.phase;
      cueMarker.visible=Boolean(decision.cue);
      if (cueMarker.visible) {
        cueMarker.position.fromArray(decision.cue).multiplyScalar(length);
        cueMarker.scale.setScalar(.038*length);
        cueMarker.material.color.setHex(behaviorMode.value==='pursuit' ? 0xffd373 : 0xff806c);
      }
    }
    rig.restore();
    current.envelope.restore();
    mixer.update(dt * (swimmer.state.gaitRate ?? 1));
    const effort = Math.min(1, lastTail.angleTo(tail.quaternion) / (dt * maxTail));
    lastTail.copy(tail.quaternion);
    const state = swimmer.step(dt, {tailEffort: effort, upcomingBend:decision?.drive ?? upcomingBend,
      pace:decision?.pace, cadence:decision?.cadence, bankStrength:decision?.bankStrength});
    const desiredGain=decision?.amplitude ?? 1;
    current.gain+=(desiredGain-current.gain)*-Math.expm1(-dt/.12);
    current.envelope.apply(current.gain,autonomous ? state.turn : 0);
    pivot.position.fromArray(state.position);
    pivot.quaternion.fromArray(state.quaternion);
    rig.apply(state,dt);
    rig.anchor(pivot, state.position);
    if (decision?.done) {
      behaviorMode.value='natural';
      setAutonomous(true);
    }
    addTrailPoint(pathPosition.fromArray(state.position), length);
    draw(dt);
    if (time - lastReadout >= 100) { updateReadout(); lastReadout = time; }
  }
  requestAnimationFrame(frame);
}

function chooseDirection() { setAutonomous(false); setCruise(false); selectTarget(); }
yaw.addEventListener('input', chooseDirection);
pitch.addEventListener('input', chooseDirection);
roll.addEventListener('input', () => {
  current.swimmer.setRoll(Number(roll.value) * radians);
  byId('rollValue').value = roll.value + '°';
  roll.setAttribute('aria-valuetext',roll.value + ' 度');
});
cruise.addEventListener('click', () => {
  setCruise(!cruising);
  if (!cruising) return;
  courseDistance = 0;
  courseBearing = angles(heading.fromArray(current.swimmer.state.forward))[0];
  followCourse(0);
  start();
});
byId('natural').addEventListener('click', () => {
  setCruise(false);
  setAutonomous(!autonomous);
  if (autonomous) start();
});
behaviorMode.addEventListener('change', () => {
  setCruise(false);
  setAutonomous(true);
  start();
});
for (const [id, sign] of [['climb',1],['dive',-1]]) {
  byId(id).addEventListener('click', () => {
    yaw.value = 45 * sign;
    pitch.value = 30 * sign;
    chooseDirection();
    start();
  });
}
for (const [id, sign] of [['rollLeft',-1],['rollRight',1]]) {
  byId(id).addEventListener('click', () => { current.swimmer.rollOnce(sign); start(); });
}
model.addEventListener('change', loadFish);
search.addEventListener('input', event => {
  if (!event.isComposing) filterModels(loadingId || selectedId);
});
search.addEventListener('compositionend', () => filterModels(loadingId || selectedId));
byId('view').addEventListener('change', () => draw(0));
byId('reset').addEventListener('click', reset);
play.addEventListener('click', () => {
  if (running) stop(); else start();
  updateReadout();
});
for (const [id, value] of [['up',90],['down',-90],['level',0]]) {
  byId(id).addEventListener('click', () => { pitch.value = String(value); chooseDirection(); });
}
byId('reverse').addEventListener('click', () => {
  const [azimuth, elevation] = angles(heading.fromArray(current.swimmer.state.forward).negate());
  yaw.value = Math.round(azimuth);
  pitch.value = Math.round(elevation);
  chooseDirection();
});
document.addEventListener('visibilitychange', () => { previousTime = undefined; });

try {
  renderer = new THREE.WebGLRenderer({canvas, alpha: true, antialias: true});
  renderer.setClearColor(0x203f49, 0);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.13;
  new ResizeObserver(resize).observe(canvas);
  resize();
  const response = await fetch('fleet-profiles.json?v=fleet1');
  if (!response.ok) throw Error('目录 HTTP ' + response.status);
  const data = await response.json();
  collection = new Map(data.models.map(row => [row.id, row]));
  unavailable = new Map(data.pending.map(row => [row.id.toLowerCase(), row]));
  search.disabled = false;
  const requested = new URL(location.href).searchParams.get('fish');
  const initial = requested
    ? data.models.find(row => row.id.toLowerCase() === requested.toLowerCase())?.id
    : 'feb_fi_0309_01';
  if (requested && !initial) {
    const item = unavailable.get(requested.toLowerCase());
    filterModels('', item ? item.name + '尚待单独适配。请选择已开放的模型。' : '未找到这个模型编号。请搜索或选择已开放的模型。');
  } else {
    filterModels(initial);
  }
  requestAnimationFrame(frame);
} catch (error) {
  status.textContent = '三维预览未能启动。请检查浏览器的 WebGL 支持并刷新重试。';
  console.error(error);
}
