import '../../_lib/model-viewer.min.js';

const get = id => document.getElementById(id);
const fish = get('fish');
const modelPicker = get('model');
const clipPicker = get('clip');
const controls = get('controls');
const play = get('play');
const seek = get('seek');
const status = get('status');
const phase = get('phase');
const time = get('time');
const download = get('download');
const viewButtons = ['side', 'top', 'near'].map(get);
const slow = get('slow');
const views = {side: [90, 85], top: [90, 6], near: [64, 58]};
const sampleUrl = id => new URL(encodeURIComponent(id) + '.glb?v=20261128d', location.href);
let list, model, data;
let action = 'custom';
let view = 'side';
let rate = 1;
let ready = false;
let ended = false;
let selection = 0;

function setTime(seconds) {
  fish.timeScale = 1;
  fish.currentTime = seconds;
  fish.timeScale = rate;
}

function fit() {
  if (!model) return Promise.resolve();
  const box = action === 'native' ? model.nativeBounds : model.bounds;
  const longX = box.max[0] - box.min[0] > box.max[2] - box.min[2];
  const [azimuth, inclination] = views[view];
  const theta = (azimuth + (longX ? 90 : 0)) * Math.PI / 180;
  const phi = inclination * Math.PI / 180;
  const vertical = 33 * Math.PI / 360;
  const horizontal = Math.atan(Math.tan(vertical) * fish.clientWidth / Math.max(1, fish.clientHeight));
  const toward = [Math.sin(phi) * Math.sin(theta), Math.cos(phi), Math.sin(phi) * Math.cos(theta)];
  const right = [Math.cos(theta), 0, -Math.sin(theta)];
  const up = [-Math.cos(phi) * Math.sin(theta), Math.sin(phi), -Math.cos(phi) * Math.cos(theta)];
  const dot = (a, b) => a.reduce((sum, value, i) => sum + value * b[i], 0);
  let radius = 0;
  for (const x of [box.min[0], box.max[0]]) {
    for (const y of [box.min[1], box.max[1]]) {
      for (const z of [box.min[2], box.max[2]]) {
        const offset = [x, y, z].map((value, i) => value - box.center[i]);
        radius = Math.max(radius, dot(toward, offset) + Math.max(
          Math.abs(dot(right, offset)) / Math.tan(horizontal),
          Math.abs(dot(up, offset)) / Math.tan(vertical),
        ));
      }
    }
  }
  radius *= 1.17;
  fish.cameraTarget = box.center.map(value => value + 'm').join(' ');
  fish.minCameraOrbit = 'auto auto ' + radius * .35 + 'm';
  fish.maxCameraOrbit = 'auto auto ' + radius * 5 + 'm';
  fish.cameraOrbit = theta + 'rad ' + phi + 'rad ' + radius + 'm';
  return fish.updateComplete.then(() => fish.jumpCameraToGoal());
}

function drawTime() {
  if (!ready) return;
  const duration = fish.duration || model.duration;
  const elapsed = ended ? duration : Math.max(0, Math.min(duration, fish.currentTime));
  const percent = elapsed / duration;
  seek.value = Math.round(percent * Number(seek.max));
  const label = elapsed.toFixed(2) + ' 秒';
  time.textContent = label;
  seek.setAttribute('aria-valuetext', label);
  const title = action === 'native' ? '原版游动' : model.phases.findLast(([start]) => start <= percent)[1];
  if (phase.textContent !== title) phase.textContent = title;
}

function syncPlay() {
  play.textContent = fish.paused ? '播放' : '暂停';
}

function start(restart = false) {
  if (!ready) return;
  const reset = ended || restart || fish.currentTime >= fish.duration - .002;
  fish.play({repetitions: action === 'native' ? Infinity : 1});
  if (reset) setTime(0);
  ended = false;
  syncPlay();
  drawTime();
}

async function chooseClip() {
  const request = ++selection;
  ready = false;
  controls.disabled = true;
  fish.pause();
  ended = false;
  action = clipPicker.value;
  const name = action === 'native' ? 'ani_swim' : data.animation;
  if (!fish.availableAnimations.includes(name)) {
    status.textContent = '无法找到所选动作。请重选模型。';
    return;
  }
  fish.animationName = name;
  await fish.updateComplete;
  if (request !== selection) return;
  setTime(0);
  await fit();
  if (request !== selection) return;
  setTime(0);
  ready = true;
  controls.disabled = false;
  status.textContent = model.name + ' · ' + (action === 'native' ? '原版游动' : model.title);
  drawTime();
  syncPlay();
}

function chooseModel() {
  if (ready && model?.id === modelPicker.value) return;
  ++selection;
  ready = false;
  fish.pause();
  controls.disabled = true;
  clipPicker.disabled = true;
  download.hidden = true;
  model = list.get(modelPicker.value);
  get('directionLink').href = 'direction.html?fish=' + encodeURIComponent(model.id);
  const url = sampleUrl(model.id);
  status.textContent = '正在加载' + model.name + '…';
  phase.textContent = '等待加载';
  fish.alt = model.name + '的鱼类骨骼动画';
  fish.src = url.href;
  const page = new URL(location.href);
  page.searchParams.set('fish', model.id);
  history.replaceState(null, '', page);
}

fish.addEventListener('load', async event => {
  if (!model || (event.detail?.url && event.detail.url !== sampleUrl(model.id).href)) return;
  clipPicker.disabled = false;
  download.href = sampleUrl(model.id).href;
  download.download = model.name + '_连续游动样片.glb';
  download.hidden = false;
  await chooseClip();
});

fish.addEventListener('error', () => {
  ready = false;
  controls.disabled = true;
  status.textContent = '模型加载失败。请选择其他模型，或刷新页面重试。';
});
fish.addEventListener('finished', () => {
  if (!ready) return;
  ended = true;
  syncPlay();
  drawTime();
});
fish.addEventListener('play', syncPlay);
fish.addEventListener('pause', syncPlay);
play.addEventListener('click', () => {
  if (fish.paused) start();
  else {
    fish.pause();
    syncPlay();
  }
});
get('restart').addEventListener('click', () => start(true));
slow.addEventListener('click', () => {
  rate = rate === 1 ? .5 : 1;
  fish.timeScale = rate;
  slow.setAttribute('aria-pressed', String(rate === .5));
});
viewButtons.forEach(button => button.addEventListener('click', () => {
  view = button.id;
  viewButtons.forEach(item => item.setAttribute('aria-pressed', String(item === button)));
  fit();
}));
seek.addEventListener('input', () => {
  if (!ready) return;
  ended = false;
  setTime(Number(seek.value) / Number(seek.max) * fish.duration);
  drawTime();
});
modelPicker.addEventListener('change', chooseModel);
clipPicker.addEventListener('change', chooseClip);
new ResizeObserver(() => { if (ready) fit(); }).observe(fish);
function frame() {
  if (!fish.paused) drawTime();
  requestAnimationFrame(frame);
}

try {
  const response = await fetch('index.json?v=20261128d');
  if (!response.ok) throw Error('Manifest ' + response.status);
  data = await response.json();
  list = new Map(data.models.map(row => [row.id, row]));
  modelPicker.replaceChildren(...data.models.map(row => new Option(row.name, row.id)));
  const id = new URL(location.href).searchParams.get('fish');
  modelPicker.value = list.has(id) ? id : data.models[0].id;
  await customElements.whenDefined('model-viewer');
  modelPicker.disabled = false;
  chooseModel();
  requestAnimationFrame(frame);
} catch (error) {
  status.textContent = '样片目录无法加载。请刷新页面重试。';
  console.error(error);
}

