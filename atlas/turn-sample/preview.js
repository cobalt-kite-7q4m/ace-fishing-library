import '../_lib/model-viewer.min.js';

const fish = document.querySelector('#fish');
const status = document.querySelector('#status');
const seek = document.querySelector('#seek');
const play = document.querySelector('#play');
const replay = document.querySelector('#replay');
const slow = document.querySelector('#slow');
const timer = document.querySelector('#timer');
const canvas = document.querySelector('#path');
const context = canvas.getContext('2d');
const inset = document.querySelector('#trajectory');
const actions = [...document.querySelectorAll('[data-action]')];
const views = [...document.querySelectorAll('[data-view]')];
const viewsByName = {angled: [25, 47], top: [0, 1], close: [25, 47]};
const descriptions = {
  ani_swim: '原版：ani_swim',
  custom_turn_left: '自制宽弧左转 90°',
  custom_turn_right: '自制宽弧右转 90°'
};
const reference = {id: 'feb_fi_0309_01', name: '斑马鱼'};
const modelPicker = document.querySelector('#modelPicker');
const modelFilter = document.querySelector('#modelFilter');
const modelDownload = document.querySelector('#modelDownload');
const anglePicker = document.querySelector('#anglePicker');
const turnPicker = document.querySelector('#turnPicker');
const pageUrl = new URL(location.href);
const fleet = pageUrl.searchParams.get('fleet') === '1';
const pilot = fleet || pageUrl.searchParams.get('pilot') === '1';
let sample;
let activeModel = reference;
let startAngle = 0;
let angle = 90;
let turn = 'wide';
let quickAngles = [];
const quickNames = {
  spine: '轻侧弯快转',
  bank: '内倾快转',
  fins: '原鳍节奏快转',
  long_tail: '长体摆尾快转',
  native_tail: '原尾摆快转',
  bottom: '原体轴快转',
  native: '原游姿快转'
};
let action = 'custom_turn_left';
let view = 'angled';
let ready = false;
let selection = 0;
let finished = false;
let playbackRate = 1;

function showButtons() {
  for (const button of [...actions, ...views, play, replay, slow, seek]) button.disabled = !ready;
  anglePicker.disabled = !ready || action === 'ani_swim';
  turnPicker.disabled = !ready || action === 'ani_swim';
  for (const button of actions) {
    const name = button.dataset.action;
    button.setAttribute('aria-pressed', String(name === action));
    if (name !== 'ani_swim') {
      const direction = name.endsWith('_left') ? '左转' : '右转';
      button.textContent = (turn === 'quick' ? '快弯' : '宽弧') + direction;
    }
  }
  for (const button of views) button.setAttribute('aria-pressed', String(button.dataset.view === view));
  play.textContent = fish.paused ? '播放' : '暂停';
}

function animationName(name, degrees = angle) {
  if (name === 'ani_swim') return sample.sourceClip;
  if (!pilot) return name;
  const base = name + '_' + degrees;
  return turn === 'quick' && sample.clips[base + '_quick'] ? base + '_quick' : base;
}

function quickLabel() {
  const treatment = sample.quickTreatment || (activeModel.style === 'cetacean' ? 'bank' : 'spine');
  return quickNames[treatment];
}

function clip(name) {
  return sample.clips[animationName(name)];
}

function fit() {
  const box = clip(view === 'close' ? 'ani_swim' : action).bounds;
  const vertical = 32 * Math.PI / 180;
  const horizontal = 2 * Math.atan(Math.tan(vertical / 2) * fish.clientWidth / fish.clientHeight);
  const [azimuth, phi] = viewsByName[view].map(degrees => degrees * Math.PI / 180);
  const theta = azimuth + startAngle;
  const forward = [Math.sin(phi) * Math.sin(theta), Math.cos(phi), Math.sin(phi) * Math.cos(theta)];
  const right = [Math.cos(theta), 0, -Math.sin(theta)];
  const up = [-Math.cos(phi) * Math.sin(theta), Math.sin(phi), -Math.cos(phi) * Math.cos(theta)];
  const dot = (a, b) => a.reduce((sum, value, i) => sum + value * b[i], 0);
  let radius = 0;
  for (const x of [box.min[0], box.max[0]]) {
    for (const y of [box.min[1], box.max[1]]) {
      for (const z of [box.min[2], box.max[2]]) {
        const offset = [x, y, z].map((value, i) => value - box.center[i]);
        radius = Math.max(radius, dot(forward, offset) +
          Math.max(Math.abs(dot(right, offset)) / Math.tan(horizontal / 2),
                   Math.abs(dot(up, offset)) / Math.tan(vertical / 2)));
      }
    }
  }
  if (view === 'close') radius = 1.40 * box.radius / Math.sin(Math.min(vertical, horizontal) / 2);
  else radius *= 1.08;
  setTarget(box.center);
  fish.minCameraOrbit = 'auto auto ' + radius * .33 + 'm';
  fish.maxCameraOrbit = 'auto auto ' + radius * 5 + 'm';
  fish.cameraOrbit = theta + 'rad ' + phi + 'rad ' + radius + 'm';
  updateTimeline();
  return fish.updateComplete.then(() => fish.jumpCameraToGoal());
}

function setTarget(target) {
  fish.cameraTarget = target.map(value => value + 'm').join(' ');
}

function pathPoint(path, progress) {
  const sampleIndex = progress * (path.length - 1);
  const index = Math.floor(sampleIndex);
  const next = path[Math.min(index + 1, path.length - 1)];
  return path[index].map((value, i) => value + (next[i] - value) * (sampleIndex - index));
}

function pathDrawing(progress) {
  const motion = clip(action);
  const path = motion.pathXZ;
  inset.hidden = !path;
  if (!path) return;
  const motionBounds = motion.midlineXZ ? [...path, ...motion.midlineXZ.flat()] : path;
  const xs = motionBounds.map(p => p[0]);
  const zs = motionBounds.map(p => p[1]);
  const low = [Math.min(...xs), Math.min(...zs)];
  const high = [Math.max(...xs), Math.max(...zs)];
  const w = canvas.width, h = canvas.height;
  const scale = Math.min((w - 30) / (high[0] - low[0]), (h - 30) / (high[1] - low[1]));
  const point = ([x, z]) => [w / 2 + (x - (low[0] + high[0]) / 2) * scale,
                             h / 2 + (z - (low[1] + high[1]) / 2) * scale];
  context.clearRect(0, 0, w, h);
  context.strokeStyle = '#7ba399';
  context.lineWidth = 3;
  context.beginPath();
  path.forEach((p, i) => {
    const [x, y] = point(p);
    if (i) context.lineTo(x, y);
    else context.moveTo(x, y);
  });
  context.stroke();
  if (motion.midlineXZ) {
    const pose = motion.midlineXZ[Math.round(progress * (motion.midlineXZ.length - 1))];
    context.beginPath();
    pose.forEach((p, index) => {
      if (index) context.lineTo(...point(p));
      else context.moveTo(...point(p));
    });
    context.strokeStyle = '#f6d39a';
    context.lineWidth = 5;
    context.stroke();
  }
  context.beginPath();
  context.arc(...point(pathPoint(path, progress)), 7, 0, 2 * Math.PI);
  context.fillStyle = '#83f2da';
  context.fill();
}

function updateTimeline() {
  const time = fish.currentTime || 0;
  const duration = fish.duration || clip(action).duration || sample.duration || 1;
  const progress = Math.max(0, Math.min(1, time / duration));
  seek.value = Math.round(progress * Number(seek.max));
  timer.value = time.toFixed(2) + ' 秒';
  pathDrawing(progress);
  const motion = clip(action);
  if (view === 'close' && motion.pathXZ) {
    const [x, z] = pathPoint(motion.pathXZ, progress);
    setTarget([x, motion.startWorld[1], z]);
  }
}

function start(restart = false) {
  const fromStart = restart || finished || fish.currentTime >= fish.duration - .002;
  fish.play({repetitions: action === 'ani_swim' ? Infinity : 1});
  if (fromStart) setTime(0);
  finished = false;
  showButtons();
}

function setTime(seconds) {
  // AnimationMixer applies the time scale while evaluating a manual seek.
  fish.timeScale = 1;
  fish.currentTime = seconds;
  fish.timeScale = playbackRate;
}

async function select(name, autoplay) {
  const request = ++selection;
  ready = false;
  fish.pause();
  finished = false;
  action = name;
  showButtons();
  fish.animationName = animationName(name);
  await fish.updateComplete;
  if (request !== selection) return;
  setTime(0);
  await fit();
  if (request !== selection) return;
  setTime(0);
  ready = true;
  let description = descriptions[action].replace('90°', angle + '°');
  if (turn === 'quick') {
    description = description.replace('宽弧', quickLabel() + ' · ');
  }
  status.textContent = activeModel.name + ' · ' + description;
  updateTimeline();
  if (autoplay) start();
  else showButtons();
}

actions.forEach(b => b.addEventListener('click', () => select(b.dataset.action, true)));
anglePicker.addEventListener('change', () => {
  angle = Number(anglePicker.value);
  pageUrl.searchParams.set('angle', angle);
  history.replaceState(null, '', pageUrl);
  return select(action, !fish.paused);
});

function syncAnglePicker(requested) {
  const choices = turn === 'quick' ? quickAngles : sample.angles;
  angle = choices.includes(requested) ? requested : choices[0];
  anglePicker.replaceChildren(...choices.map(degrees => new Option(degrees + '°', degrees)));
  anglePicker.value = String(angle);
  document.querySelector('#angleLabel').hidden = choices.length === 1;
}

turnPicker.addEventListener('change', () => {
  turn = turnPicker.value;
  syncAnglePicker(angle);
  pageUrl.searchParams.set('turn', turn);
  pageUrl.searchParams.set('angle', angle);
  history.replaceState(null, '', pageUrl);
  return select(action, !fish.paused);
});
views.forEach(b => b.addEventListener('click', async () => {
  view = b.dataset.view;
  await fit();
  showButtons();
}));
play.addEventListener('click', () => {
  if (fish.paused) start();
  else fish.pause();
  showButtons();
});
replay.addEventListener('click', () => start(true));
slow.addEventListener('click', () => {
  playbackRate = playbackRate === 1 ? .5 : 1;
  fish.timeScale = playbackRate;
  slow.setAttribute('aria-pressed', String(playbackRate === .5));
});
seek.addEventListener('input', () => {
  const time = fish.duration * (Number(seek.value) / Number(seek.max));
  // A completed one-shot leaves the underlying action clamped and paused.
  // Re-arm it before seeking, then pause the viewer in the same event.
  if (finished) fish.play({repetitions: 1});
  fish.pause();
  finished = false;
  setTime(time);
  updateTimeline();
  if (view === 'close') fish.jumpCameraToGoal();
  showButtons();
});
fish.addEventListener('finished', () => {
  finished = true;
  updateTimeline();
  showButtons();
});
new ResizeObserver(() => { if (ready) fit(); }).observe(fish);

function matches(row, query) {
  return (row.name + ' ' + row.id).toLowerCase().includes(query.trim().toLowerCase());
}

function showPending(library) {
  const details = document.querySelector('#pending');
  const filter = document.querySelector('#pendingFilter');
  const listing = document.querySelector('#pendingList');
  const count = document.querySelector('#pendingMatches');
  function render() {
    const results = library.pending.filter(row => matches(row, filter.value));
    count.textContent = '找到 ' + results.length + ' 个模型';
    listing.replaceChildren(...results.map(row => {
      const item = document.createElement('li');
      const name = document.createElement('strong');
      name.textContent = row.name + '（' + row.id + '）';
      item.append(name, ' · ' + library.guide[row.reason]);
      return item;
    }));
  }
  document.querySelector('#pendingSummary').textContent =
    '待单独评估的模型（' + library.pending.length + '）';
  details.hidden = library.pending.length === 0;
  filter.addEventListener('input', render);
  details.addEventListener('toggle', () => { if (details.open) render(); });
}

async function selectModel() {
  const requested = pageUrl.searchParams.get('fish');
  let library;
  try {
    const file = fleet ? 'fleet/index.json' : pilot ? 'maneuvers/index.json' : 'library/index.json';
    const response = await fetch(new URL(file, import.meta.url), {cache: 'no-cache'});
    if (!response.ok) throw new Error('读取模型清单失败');
    library = await response.json();
  } catch (error) {
    if (pilot || (requested && requested !== reference.id)) throw error;
    return reference;
  }
  const models = pilot ? library.models : [reference, ...library.models];
  const firstModel = (fleet && models.find(row => row.id === 'feb_fi_0286_01')) || models[0];
  const model = requested ? models.find(row => row.id === requested) : firstModel;
  function renderPicker() {
    const results = models.filter(row => row === model || matches(row, modelFilter.value));
    const placeholder = new Option('选择一个模型', '');
    placeholder.disabled = true;
    modelPicker.replaceChildren(placeholder, ...results.map(row =>
      new Option(row.name + '（' + row.id + '）', row.id)));
    modelPicker.value = model?.id || '';
  }
  renderPicker();
  modelPicker.disabled = false;
  modelFilter.disabled = false;
  modelFilter.addEventListener('input', renderPicker);
  modelPicker.addEventListener('change', () => {
    if (modelPicker.value === firstModel.id) pageUrl.searchParams.delete('fish');
    else pageUrl.searchParams.set('fish', modelPicker.value);
    pageUrl.searchParams.delete('turn');
    location.assign(pageUrl);
  });
  if (fleet || !pilot) showPending(library);
  if (fleet) {
    const count = document.querySelector('#libraryStatus');
    count.textContent = '已复核 ' + library.checked + ' 个模型。' + models.length + ' 个可预览，' +
      models.filter(row => row.quickAngles.length).length + ' 个带快弯。';
    count.hidden = false;
  }
  if (!model) throw new Error('这个编号暂无宽弧样片，可在模型清单里另选');
  return model;
}

async function init() {
  activeModel = await selectModel();
  document.querySelector('#freeSwimLink').href = 'cruise/direction.html?fish=' + encodeURIComponent(activeModel.id);
  const isReference = activeModel === reference;
  const base = (fleet ? 'fleet/' : pilot ? 'maneuvers/' : 'library/') + encodeURIComponent(activeModel.id);
  const version = isReference ? '4' : activeModel.sha256.slice(0, 12);
  const source = new URL((isReference ? '斑马鱼_自制左右转.glb' : base + '.glb') + '?v=' + version, import.meta.url);
  status.textContent = '正在载入' + activeModel.name + '…';
  fish.alt = activeModel.name + '动作预览';
  modelDownload.href = source.href;
  const response = await fetch(new URL((isReference ? 'sample.json' : base + '.json') + '?v=' + version, import.meta.url));
  if (!response.ok) throw new Error('读取动作数据失败');
  sample = await response.json();
  if (pilot) {
    const requestedAngle = Number(pageUrl.searchParams.get('angle'));
    quickAngles = sample.quickAngles || (sample.clips.custom_turn_left_60_quick ? [60] : []);
    document.querySelector('#title').textContent = fleet ? '全鱼库转向' : '多角度与鲸豚转向样片';
    document.querySelector('#caption').textContent = activeModel.style === 'cetacean'
      ? '以原版上下尾拍维持推进，可对照平稳转向与内倾。'
      : '对照原版游姿、不同转角下的航线和出弯。';
    if (quickAngles.length) {
      const requestedTurn = pageUrl.searchParams.get('turn');
      turn = requestedTurn === 'quick' || (!fleet && requestedTurn !== 'wide') ? 'quick' : 'wide';
      turnPicker.value = turn;
      document.querySelector('#turnLabel').hidden = false;
      document.querySelector('#quickOption').textContent = quickLabel();
      if (!fleet) {
        document.querySelector('#title').textContent = '灰鲭鲨轻侧弯快转';
        document.querySelector('#caption').textContent = '灰鲭鲨左右 60°，可切换原游动、宽弧与轻侧弯快转。';
      }
    }
    if (sample.gaitTreatment === 'seam_blend') {
      document.querySelector('#caption').textContent += ' 自制转向使用短接缝过渡。';
    } else if (sample.gaitTreatment === 'source_once') {
      document.querySelector('#caption').textContent += ' 转向按一轮原游动完成。';
    }
    syncAnglePicker(requestedAngle || (quickAngles.length && fleet ? 60 : 0));
    const previous = document.querySelector('#modeLink');
    previous.textContent = fleet ? '查看原宽弧库' : '查看此模型的原宽弧样片';
    previous.href = fleet ? 'index.html' : '?fish=' + encodeURIComponent(activeModel.id);
    if (fleet) {
      const link = document.querySelector('#fleetLink');
      link.href = '?pilot=1';
      link.textContent = '查看代表样片';
    }
  }
  if (!isReference) {
    const [first, second] = clip('custom_turn_left').pathXZ;
    startAngle = Math.atan2(first[0] - second[0], first[1] - second[1]);
  }
  await customElements.whenDefined('model-viewer');
  await new Promise((resolve, reject) => {
    fish.addEventListener('load', resolve, {once: true});
    fish.addEventListener('error', () => reject(new Error('读取模型失败')), {once: true});
    fish.src = source.href;
  });
  if (!Object.keys(sample.clips).every(name => fish.availableAnimations.includes(name))) {
    throw new Error('模型动作缺失');
  }
  await select(action, false);
  function frame() {
    if (ready && !fish.paused) updateTimeline();
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
}
init().catch(error => { status.textContent = error.message + '。请通过图鉴的本地服务打开样片。'; });
