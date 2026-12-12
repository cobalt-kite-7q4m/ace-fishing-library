/* booster.js — 用游戏原版参数在 model-viewer 上还原鱼身特效
 *
 * 数据来自 scripts/_export_fx.py 从 AssetBundle 扒出的 fx.json（含渲染器字段）。
 *
 * 2026-10-27 定稿语义（全部来自 typetree 实测，勿凭感觉改）：
 *   · 0661 的 01/01(1)/03 startSpeed=0（scalar 真值，minScalar=5 是残留），
 *     在本地空间靠 SizeModule + ColorModule alpha 形成喷口处的火苗/柔光。
 *     02 火星真实速度为 1~2，需保留；不能给前三个发射器人为补速度。
 *   · m_RenderMode 4=Mesh（内置 Quad 10210，XY 平面、法线 +Z）；
 *     m_RenderAlignment 0=View(朝相机) 2=Local(贴发射器局部 XY)。
 *   · 发射器局部 Y 朝鱼尾、局部 Z 是侧向；Flash_01 火苗朝贴图 +Y。
 *   · m_Pivot 以「面片全尺寸」为单位偏移中心：pv=(0,0.5,0) 表示面片从锚点
 *     沿局部 +Y 长出去（火焰根部钉在喷口）。
 *   · UVModule sheet 帧随生命推进：frame = floor(t × tiles × cycles) % tiles。
 *   · sz3=false 时忽略 sizeY；sz3=true 的 sizeY 是独立尺寸，不能再乘 sizeX。
 *   · simSpace=0 在发射器局部空间模拟，scalingMode=0 保留完整层级缩放。
 *   · 网页额外模糊不是已核实的游戏后处理；只供 ?fxbloom=1 对比，默认关闭。
 */
(function () {
  'use strict';

  const SELF = (document.currentScript && document.currentScript.src) || location.href;
  const ROOT = SELF.replace(/_lib\/fx\/booster\.js.*$/, '');
  const FX_URL = ROOT + 'fx.json?v=20261028f';

  const Q = (k) => {
    try { return new URLSearchParams(location.search).get(k); } catch (e) { return null; }
  };
  const RAW = Q('fxraw') === '1';       // 1 = 连「常驻柔光封顶」也关掉

  // 常驻柔光封顶（Unity 靠深度排序把大柔光压在鱼身后，2D 叠层没有深度，只能屏幕空间封顶）
  const AURA_LIFE = 2.5;
  const AURA_SIZE = 0.45;
  const QCAP_AURA = 0.30;
  const QCAP_FIRE = 0.60;
  const AURA_ALPHA = 0.30;

  // ---------- 矩阵 ----------
  const I4 = () => [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1];

  function mmul(a, b) {
    const o = new Array(16);
    for (let c = 0; c < 4; c++)
      for (let r = 0; r < 4; r++)
        o[c * 4 + r] =
          a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] +
          a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3];
    return o;
  }

  function trs(t, q, s) {
    const [x, y, z, w] = q;
    const x2 = x + x, y2 = y + y, z2 = z + z;
    const xx = x * x2, xy = x * y2, xz = x * z2;
    const yy = y * y2, yz = y * z2, zz = z * z2;
    const wx = w * x2, wy = w * y2, wz = w * z2;
    const sx = s[0], sy = s[1], sz = s[2];
    return [
      (1 - (yy + zz)) * sx, (xy + wz) * sx, (xz - wy) * sx, 0,
      (xy - wz) * sy, (1 - (xx + zz)) * sy, (yz + wx) * sy, 0,
      (xz + wy) * sz, (yz - wx) * sz, (1 - (xx + yy)) * sz, 0,
      t[0], t[1], t[2], 1,
    ];
  }

  const norm3 = (v) => {
    const l = Math.hypot(v[0], v[1], v[2]) || 1;
    return [v[0] / l, v[1] / l, v[2] / l];
  };

  // ---------- model-viewer 内部场景 ----------
  function sceneOf(mv) {
    if (mv.__fxScene) return mv.__fxScene;
    const sym = Object.getOwnPropertySymbols(mv).find((s) => s.description === 'scene');
    if (!sym) return null;
    const sg = mv[sym];
    if (sg && sg.isScene) { mv.__fxScene = sg; return sg; }
    return null;
  }

  function viewProj(sg) {
    const cam = sg.camera, root = sg.model;
    if (!cam || !root) return null;
    cam.updateMatrixWorld();
    const P = cam.projectionMatrix.elements;
    const V = cam.matrixWorldInverse.elements;
    const C = cam.matrixWorld ? cam.matrixWorld.elements : null;
    return {
      clip: mmul(Array.from(P), Array.from(V)),
      tanHalf: 1 / P[5],
      root: root,
      pos: C ? [C[12], C[13], C[14]] : [0, 0, 5],
      right: [V[0], V[4], V[8]],
      up: [V[1], V[5], V[9]],
      fwd: [V[2], V[6], V[10]],
    };
  }

  function project(clip, p) {
    const x = clip[0]*p[0] + clip[4]*p[1] + clip[8]*p[2] + clip[12];
    const y = clip[1]*p[0] + clip[5]*p[1] + clip[9]*p[2] + clip[13];
    const z = clip[2]*p[0] + clip[6]*p[1] + clip[10]*p[2] + clip[14];
    const w = clip[3]*p[0] + clip[7]*p[1] + clip[11]*p[2] + clip[15];
    if (w <= 1e-6) return null;
    return [x / w, y / w, w];
  }

  // ---------- 贴图 ----------
  const imgCache = {};
  function loadImg(p) {
    if (!imgCache[p]) {
      imgCache[p] = new Promise((res) => {
        const im = new Image();
        im.crossOrigin = 'anonymous';
        im.onload = () => res(im);
        im.onerror = () => res(null);
        im.src = p;
      });
    }
    return imgCache[p];
  }

  const tintCache = {};
  function tinted(img, rgb, blend = 'add') {
    const key = img.src + '|' + rgb.join(',') + '|' + blend;
    if (tintCache[key]) return tintCache[key];
    const c = document.createElement('canvas');
    c.width = img.width; c.height = img.height;
    const g = c.getContext('2d');
    g.drawImage(img, 0, 0);
    // Store an additive contribution as premultiplied RGBA without squaring brightness.
    // C = texture.rgb * tint * texture.a; black becomes transparent, C stays unchanged.
    // Previously lowering alpha while retaining RGB multiplied dark texels twice.
    try {
      const d = g.getImageData(0, 0, c.width, c.height);
      const px = d.data;
      for (let i = 0; i < px.length; i += 4) {
        const r = px[i] * rgb[0], gg = px[i + 1] * rgb[1], b = px[i + 2] * rgb[2];
        const m = Math.max(r, gg, b);
        const a = px[i + 3];
        if (blend === 'alpha') {
          // Alpha-blended smoke must keep black RGB and its original opacity.
          px[i] = Math.round(r); px[i+1] = Math.round(gg); px[i+2] = Math.round(b);
          continue;
        }
        px[i] = m ? Math.round(r * 255 / m) : 0;
        px[i + 1] = m ? Math.round(gg * 255 / m) : 0;
        px[i + 2] = m ? Math.round(b * 255 / m) : 0;
        px[i + 3] = Math.round(a * m / 255);
      }
      g.putImageData(d, 0, 0);
    } catch (e) {}
    tintCache[key] = c;
    return c;
  }

  // ---------- 曲线 ----------
  function pick(r, t=0) {
    if (r && !Array.isArray(r)) return lifeValue(r,t,Math.random());
    if (!r || !r.length) return 1;
    if (typeof r[0] === 'number') return r[0] + Math.random() * (r[1] - r[0]);
    return sampleCurve(r,t);
  }
  function sampleCurve(pts, t) {
    if (!pts || !pts.length) return 1;
    if (typeof pts[0] === 'number') return pts[0] + (pts[1] - pts[0]) * t;
    if (t <= pts[0][0]) return pts[0][1];
    for (let i = 1; i < pts.length; i++) {
      if (t <= pts[i][0]) {
        const a = pts[i - 1], b = pts[i];
        const k = (t - a[0]) / Math.max(1e-6, b[0] - a[0]);
        if (a.length >= 4 && b.length >= 4) {
          const k2 = k*k, k3 = k2*k, dt = b[0] - a[0];
          return (2*k3 - 3*k2 + 1)*a[1] + (k3 - 2*k2 + k)*dt*a[3] +
                 (-2*k3 + 3*k2)*b[1] + (k3 - k2)*dt*b[2];
        }
        return a[1] + (b[1] - a[1]) * k;
      }
    }
    return pts[pts.length - 1][1];
  }
  function sampleStops(stops, t) {   // colorLife.alpha: [[t, v], ...]
    if (!stops || !stops.length) return 1;
    if (t <= stops[0][0]) return stops[0][1];
    for (let i = 1; i < stops.length; i++) {
      if (t <= stops[i][0]) {
        const a = stops[i - 1], b = stops[i];
        const k = (t - a[0]) / Math.max(1e-6, b[0] - a[0]);
        return a[1] + (b[1] - a[1]) * k;
      }
    }
    return stops[stops.length - 1][1];
  }
  function lifeValue(curve, t, seed) {
    if (!curve) return 0;
    if (!Array.isArray(curve)) {
      const a=sampleCurve(curve.min,t),b=sampleCurve(curve.max,t);
      return a+(b-a)*seed;
    }
    return typeof curve[0] === 'number' ? curve[0] + (curve[1]-curve[0])*seed : sampleCurve(curve,t);
  }
  function lifeColor(stops,t) {
    if (!stops || !stops.length) return [1,1,1];
    return [1,2,3].map(k=>sampleStops(stops.map(s=>[s[0],s[k]]),t));
  }
  const hiOf = (r) => {
    if(r && !Array.isArray(r) && r.max) return Math.max(hiOf(r.min),hiOf(r.max));
    if (Array.isArray(r) && r.length) {
      if (typeof r[0] === 'number') return Math.max(r[0], r[1] === undefined ? r[0] : r[1]);
      return r[r.length - 1][1];
    }
    return typeof r === 'number' ? r : 0;
  };

  // ---------- 数据 ----------
  let DATA = null, DATA_P = null;
  function loadData() {
    if (!DATA_P) {
      DATA_P = fetch(FX_URL, { cache: 'no-cache' })
        .then((r) => (r.ok ? r.json() : {}))
        .then((j) => { DATA = j || {}; return DATA; })
        .catch(() => { DATA = {}; return DATA; });
    }
    return DATA_P;
  }

  function findChild(node, name) {
    const want = name.replace(/[\s_]+/g, '').toLowerCase();
    for (const c of node.children || []) {
      const n = (c.name || '').replace(/[\s_]+/g, '').toLowerCase();
      if (n === want) return c;
    }
    return null;
  }

  const bindingCache = new WeakMap();
  function resolveBinding(model, chain) {
    let cache = bindingCache.get(model);
    if (!cache) { cache = new WeakMap(); bindingCache.set(model, cache); }
    if (cache.has(chain)) return cache.get(chain);
    let node = model, i = 0;
    // glTFLoader/model-viewer adds a Scene wrapper above the exported prefab.
    // Find the exact prefab root once; only then follow direct descendants.
    // Without this step every chain silently fell back to its static source TRS.
    if (chain.length) {
      const want = chain[0].name.replace(/[\s_]+/g, '').toLowerCase();
      model.traverse((o) => {
        if (i || o.isMesh) return;
        const have = (o.name || '').replace(/[\s_]+/g, '').toLowerCase();
        if (have === want || (want.startsWith(have + '.') && /^febfi\d{4}/.test(have))) {
          node = o; i = 1;
        }
      });
    }
    while (i < chain.length) {
      const c = findChild(node, chain[i].name);
      if (!c) break;
      node = c;
      i++;
    }
    const binding = { node, matched: i };
    cache.set(chain, binding);
    return binding;
  }

  function resolveMatrix(model, chain) {
    const binding = resolveBinding(model, chain);
    const node = binding.node;
    let i = binding.matched;
    let m = I4();
    if (node.updateWorldMatrix) {
      node.updateWorldMatrix(true, false);
      const e = node.matrixWorld.elements;
      m = [e[0],e[1],e[2],e[3], e[4],e[5],e[6],e[7], e[8],e[9],e[10],e[11], e[12],e[13],e[14],e[15]];
    }
    for (; i < chain.length; i++) {
      const n = chain[i];
      m = mmul(m, trs(n.t, n.r, n.s));
    }
    return m;
  }

  const S = {
    mv: null, canvas: null, ctx: null, dpr: 1,
    fish: null, emitters: [], last: 0, raf: 0,
    center: null, size: 1, drawn: 0,
    gpu: null,
  };

  function boundsOf(root) {
    let mn = [1e9, 1e9, 1e9], mx = [-1e9, -1e9, -1e9];
    root.updateWorldMatrix(true, true);
    root.traverse((o) => {
      if (!o.isMesh || !o.geometry) return;
      o.geometry.computeBoundingBox();
      const b = o.geometry.boundingBox;
      if (!b) return;
      const e = o.matrixWorld.elements;
      for (const x of [b.min.x, b.max.x])
        for (const y of [b.min.y, b.max.y])
          for (const z of [b.min.z, b.max.z]) {
            const wx = e[0]*x + e[4]*y + e[8]*z + e[12];
            const wy = e[1]*x + e[5]*y + e[9]*z + e[13];
            const wz = e[2]*x + e[6]*y + e[10]*z + e[14];
            mn = [Math.min(mn[0], wx), Math.min(mn[1], wy), Math.min(mn[2], wz)];
            mx = [Math.max(mx[0], wx), Math.max(mx[1], wy), Math.max(mx[2], wz)];
          }
    });
    return {
      center: [(mn[0]+mx[0])/2, (mn[1]+mx[1])/2, (mn[2]+mx[2])/2],
      size: Math.hypot(mx[0]-mn[0], mx[1]-mn[1], mx[2]-mn[2]) || 1,
    };
  }

  function ensureCanvas(mv) {
    const host = mv.parentElement || mv;
    if (getComputedStyle(host).position === 'static') host.style.position = 'relative';
    // 尾焰在鱼身后面：canvas 放到 model-viewer 下层，让不透明鱼体自然遮挡。
    const under = Q('fxunder') !== '0';
    let c = host.querySelector('canvas.fxcv');
    if (!c) {
      c = document.createElement('canvas');
      c.className = 'fxcv';
      c.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;' +
        'pointer-events:none;mix-blend-mode:plus-lighter;' +
        (under ? 'z-index:0;' : 'z-index:1;');
      if (under) {
        host.insertBefore(c, mv);
        if (getComputedStyle(mv).position === 'static') mv.style.position = 'relative';
        // Same stacking level as the later UI controls. z-index:1 covered every button.
        mv.style.zIndex = '0';
      } else if (mv.nextSibling) {
        host.insertBefore(c, mv.nextSibling);
      } else {
        host.appendChild(c);
      }
    }
    return c;
  }

  const TINT_BUCKETS = 5;   // startColor 两色随机：预染 5 档，出生取一档
  let attachSerial = 0;

  async function attach(mv, src) {
    if (!mv.loaded) return; // Do not cache a static binding before the GLB tree exists.
    const serial = ++attachSerial;
    const name = decodeURIComponent((src || '').split('/').pop().split('?')[0]).replace(/\.glb$/i, '');
    await loadData();
    if (serial !== attachSerial) return;
    if (S.gpu) { S.gpu.dispose(); S.gpu = null; }
    mv.style.removeProperty('z-index');
    const def = DATA && DATA[name];
    S.mv = mv;
    S.fish = def ? name : null;
    S.center = null;
    S.emitters = [];
    delete mv.dataset.fxError;
    mv.dataset.fxDrawn='0';
    if (!def) {
      mv.dataset.fxBackend='none';
      if (S.canvas) S.ctx.clearRect(0, 0, S.canvas.width, S.canvas.height);
      return;
    }
      const ONLY = Q('fxonly');     // 调试：只渲染某个发射器（按 GameObject 名，逗号分隔）
      const onlyList = ONLY ? ONLY.split(',').map((s) => s.trim()) : null;
      const built = [];
    for (const e of def.emitters) {
      if (!e.tex) continue;
      if (onlyList && !onlyList.includes(String(e.go))) continue;
      const img = await loadImg(ROOT + String(e.tex).replace(/^\.\//, ''));
      if (!img) continue;
      const rate = Math.max(0, pick(e.rate));
      const cmax = e.color || [1, 1, 1, 1];
      const cmin = e.colorMin || cmax;
      const tints = [];
      const tintAlphas = [];
      for (let b = 0; b < TINT_BUCKETS; b++) {
        const k = TINT_BUCKETS === 1 ? 1 : b / (TINT_BUCKETS - 1);
        const rgb=e.colorMode===1?lifeColor(e.gradient.color,k):[
          cmin[0] + (cmax[0] - cmin[0]) * k,
          cmin[1] + (cmax[1] - cmin[1]) * k,
          cmin[2] + (cmax[2] - cmin[2]) * k,
        ];
        tints.push(tinted(img,rgb,e.blend));
        tintAlphas.push(e.colorMode===1?sampleStops(e.gradient.alpha,k):cmin[3]+(cmax[3]-cmin[3])*k);
      }
      built.push({
        def: e,
        tints: tints,
        tintAlphas,
        rate: rate,
        elapsed:0,
        rateSeed:Math.random(),
        acc: 0,
        alpha0: cmax[3] === undefined ? 1 : cmax[3],
        parts: [],
        aura: hiOf(e.life) >= AURA_LIFE && hiOf(e.size) >= AURA_SIZE,
      });
    }
    if (serial !== attachSerial) return;
    S.emitters = built;
    // Every enabled pass has now been audited from its own bundle, including black alpha smoke.
    if (def.emitters.every(e=>e.renderPass) && Q('fxbackend') !== 'canvas') {
      const sg = sceneOf(mv);
      bindingCache.delete(sg.model);
      const module = await import(new URL('depth.js?v=20261028f', SELF).href);
      if (serial !== attachSerial) return;
      S.gpu = await module.createDepthRenderer(sg);
      if (S.canvas) { S.ctx.clearRect(0, 0, S.canvas.width, S.canvas.height); S.canvas.style.display = 'none'; }
      mv.dataset.fxBackend = 'webgl-depth';
    } else {
    S.canvas = ensureCanvas(mv);
    S.canvas.style.display = '';
    S.ctx = S.canvas.getContext('2d');
      mv.dataset.fxBackend = 'canvas';
    }
    resize();
    if (!S.raf) { S.last = performance.now(); S.raf = requestAnimationFrame(tick); }
  }

  function resize() {
    const c = S.canvas;
    if (!c) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const w = c.clientWidth || 1, h = c.clientHeight || 1;
    if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) {
      c.width = Math.round(w * dpr);
      c.height = Math.round(h * dpr);
    }
    S.dpr = dpr;
  }

  function tick(now) {
    S.raf = requestAnimationFrame(tick);
    const dt = Math.min(0.05, (now - S.last) / 1000);
    S.last = now;
    const mv = S.mv, ctx = S.ctx;
    if (!ctx && !S.gpu) return;
    resize();
    const W = S.gpu ? mv.clientWidth : S.canvas.clientWidth;
    const H = S.gpu ? mv.clientHeight : S.canvas.clientHeight;
    if (!W || !H) { if (S.gpu) S.gpu.update([]); return; }
    if (!S.gpu) {
    ctx.setTransform(S.dpr, 0, 0, S.dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    }
    if (!S.emitters.length) return;
    const sg = sceneOf(mv);
    if (!sg) return;
    const cam = viewProj(sg);
    if (!cam) return;
    const model = cam.root;
    if (!S.center) {
      const b = boundsOf(model);
      S.center = b.center; S.size = b.size;
    }
    const cProj = project(cam.clip, S.center);
    const cDepth = cProj ? cProj[2] : 1;
    const pxPerUnitC = (H / 2) / (cam.tanHalf * Math.max(1e-4, cDepth));
    const diagPx = S.size * pxPerUnitC;
    const qCapAura = diagPx * QCAP_AURA;
    const qCapFire = diagPx * QCAP_FIRE;

    const toScreen = (p) => [
      (p[0] * 0.5 + 0.5) * W,
      (1 - (p[1] * 0.5 + 0.5)) * H,
    ];

    const items = [];

    for (const em of S.emitters) {
      const e = em.def;
      const M = resolveMatrix(model, e.chain);
      const origin = [M[12], M[13], M[14]];

      const lx = norm3([M[0], M[1], M[2]]);
      const ly = norm3([M[4], M[5], M[6]]);
      const lz = norm3([M[8], M[9], M[10]]);
      const localSim = e.simSpace === 0;
      const worldScale = [Math.hypot(M[0], M[1], M[2]),
                          Math.hypot(M[4], M[5], M[6]), Math.hypot(M[8], M[9], M[10])];
      const scale = e.scalingMode === 2 ? [1, 1, 1] :
        e.scalingMode === 1 ? (e.chain[e.chain.length - 1].s || [1, 1, 1]) : worldScale;

      // 面片基向量：严格按 m_RenderMode / m_RenderAlignment
      const isMesh = (e.rm === 4);
      const align = e.al === undefined ? 0 : e.al;
      let fixedBasis;
      if (isMesh && align === 2) fixedBasis = [lx, ly];            // Local：贴发射器局部 XY
      else if (isMesh && align === 1) fixedBasis = [[1,0,0],[0,1,0]]; // World
      else fixedBasis = [cam.right, cam.up];                        // View / 公告板

      const pv = e.pv || [0, 0, 0];
      const size3D = !!e.sz3;
      const sh = e.shape;
      const aStops = e.colorLife && e.colorLife.alpha;
      const tiles = e.sheet ? e.sheet[0] * e.sheet[1] : 0;
      const cyc = e.sheetCycles || 1;

      const list = em.parts;
      const previousTime=em.elapsed;
      em.elapsed+=dt;
      const systemTime=e.duration>0?(em.elapsed%e.duration)/e.duration:0;
      const travel=em.previousOrigin?Math.hypot(...origin.map((v,i)=>v-em.previousOrigin[i])):0;
      em.previousOrigin=origin.slice();
      const n = Math.max(0,lifeValue(e.rate,systemTime,em.rateSeed)) * dt +
                Math.max(0,lifeValue(e.rateDistance,systemTime,em.rateSeed))*travel + em.acc;
      let k = Math.floor(n);
      em.acc = n - k;
      for(const burst of e.bursts||[]){
        const duration=e.duration||1;
        const firstLoop=e.loop?Math.floor(previousTime/duration):0;
        const lastLoop=e.loop?Math.floor(em.elapsed/duration):0;
        for(let loop=firstLoop;loop<=lastLoop;loop++)for(let cycle=0;cycle<burst.cycles;cycle++){
          const at=loop*duration+burst.time+cycle*burst.interval;
          if(at>=previousTime && at<em.elapsed && Math.random()<burst.probability)
            k+=Math.max(0,Math.floor(pick(burst.count,systemTime)));
        }
      }
      for (let i = 0; i < k; i++) {
        if (list.length >= e.maxNum) break;
        const speed = pick(e.speed,systemTime);
        // 出生点：shape 关闭 = 发射器原点；锥 = 底面圆盘(⊥局部Z)；球/盒按半径/尺寸
        let ox = 0, oy = 0, oz = 0;
        if (sh) {
          if (sh.type === 4) {                 // Cone：底面圆盘
            const r = (sh.radius || 0) * Math.sqrt(Math.random());
            const th = Math.random() * Math.PI * 2;
            ox = Math.cos(th) * r; oy = Math.sin(th) * r;
          } else if (sh.type === 0) {          // Sphere
            let vx, vy, vz;
            do {
              vx = Math.random() * 2 - 1; vy = Math.random() * 2 - 1; vz = Math.random() * 2 - 1;
            } while (vx*vx + vy*vy + vz*vz > 1);
            const rr = (sh.radius || 0);
            ox = vx * rr; oy = vy * rr; oz = vz * rr;
          } else if (sh.type === 5) {          // Box
            const sc3 = sh.scale || [1, 1, 1];
            ox = (Math.random() - 0.5) * sc3[0];
            oy = (Math.random() - 0.5) * sc3[1];
            oz = (Math.random() - 0.5) * sc3[2];
          }
        }
        if(sh && sh.type!==5){
          const ss=sh.scale||[1,1,1];ox*=ss[0];oy*=ss[1];oz*=ss[2];
        }
        // Unity local +Z becomes glTF local -Z under the same Z mirror used by the exporter.
        oz = -oz;
        let dx = 0, dy = 0, dz = -1;
        if(sh && sh.type===0) [dx,dy,dz]=norm3([ox,oy,oz]);
        if (sh && sh.type === 4 && sh.angle) {
          const tilt = (sh.angle * Math.PI / 180) * Math.sqrt(Math.random());
          const th = Math.random() * Math.PI * 2;
          const s = Math.sin(tilt), c = Math.cos(tilt);
          dx = Math.cos(th)*s; dy = Math.sin(th)*s; dz = -c;
        }
        const shapeScale=e.scalingMode===2?worldScale:scale;
        const spawn=[ox*shapeScale[0],oy*shapeScale[1],oz*shapeScale[2]];
        const position = localSim ? spawn.map((v,i)=>v/Math.max(1e-12,Math.abs(scale[i]))) : [
          origin[0] + lx[0]*spawn[0] + ly[0]*spawn[1] + lz[0]*spawn[2],
          origin[1] + lx[1]*spawn[0] + ly[1]*spawn[1] + lz[1]*spawn[2],
          origin[2] + lx[2]*spawn[0] + ly[2]*spawn[1] + lz[2]*spawn[2],
        ];
        const velocity = localSim ? [dx*speed, dy*speed, dz*speed] : [
          (lx[0]*dx*scale[0] + ly[0]*dy*scale[1] + lz[0]*dz*scale[2])*speed,
          (lx[1]*dx*scale[0] + ly[1]*dy*scale[1] + lz[1]*dz*scale[2])*speed,
          (lx[2]*dx*scale[0] + ly[2]*dy*scale[1] + lz[2]*dz*scale[2])*speed,
        ];
        const size = pick(e.size,systemTime);
        const tint=Math.min(em.tints.length-1,Math.floor((e.colorMode===1?systemTime:Math.random())*em.tints.length));
        list.push({
          age: 0,
          life: Math.max(1e-6, pick(e.life,systemTime)),
          p: position,
          v: velocity,
          size: size,
          // startSizeY is an independent dimension, not a multiplier of startSizeX.
          sizeY: size3D && e.sizeY ? pick(e.sizeY,systemTime) : size,
          tint, colorSeed:Math.random(),
          angle: pick(e.rotZ || [0,0],systemTime), rotationSeed: Math.random(),
          velocitySeed: [Math.random(),Math.random(),Math.random()],
        });
      }

      const gw=e.gravityAcceleration||[0,0,0];
      const ga=localSim?[
        (lx[0]*gw[0]+lx[1]*gw[1]+lx[2]*gw[2])/scale[0],
        (ly[0]*gw[0]+ly[1]*gw[1]+ly[2]*gw[2])/scale[1],
        (lz[0]*gw[0]+lz[1]*gw[1]+lz[2]*gw[2])/scale[2]]:gw;
      for (let i = list.length - 1; i >= 0; i--) {
        const p = list[i];
        p.age += dt;
        if (p.age >= p.life) { list.splice(i, 1); continue; }
        const t = p.age / p.life;
        let vx=0,vy=0,vz=0;
        if(e.velocityLife){
          const vm=e.velocityLife;
          const v=[lifeValue(vm.x,t,p.velocitySeed[0]),lifeValue(vm.y,t,p.velocitySeed[1]),-lifeValue(vm.z,t,p.velocitySeed[2])];
          if(localSim===!vm.world){[vx,vy,vz]=v;}
          else if(!localSim){vx=lx[0]*v[0]+ly[0]*v[1]+lz[0]*v[2];vy=lx[1]*v[0]+ly[1]*v[1]+lz[1]*v[2];vz=lx[2]*v[0]+ly[2]*v[1]+lz[2]*v[2];}
          else{vx=(lx[0]*v[0]+lx[1]*v[1]+lx[2]*v[2])/scale[0];vy=(ly[0]*v[0]+ly[1]*v[1]+ly[2]*v[2])/scale[1];vz=(lz[0]*v[0]+lz[1]*v[1]+lz[2]*v[2])/scale[2];}
        }
        for(let axis=0;axis<3;axis++){
          p.p[axis]+=(p.v[axis]+[vx,vy,vz][axis])*dt+.5*ga[axis]*dt*dt;
          p.v[axis]+=ga[axis]*dt;
        }
        if(e.rotationLife) p.angle += lifeValue(e.rotationLife,t,p.rotationSeed)*dt;
        const sc = e.sizeCurve ? lifeValue(e.sizeCurve, t,p.rotationSeed) : 1;
        let w = p.size * sc * Math.abs(scale[0]);
        let h = p.sizeY * sc * Math.abs(scale[1]);
        let stretchBasis=null;
        if(e.rm===1 && e.stretch){
          const v=[p.v[0]+vx,p.v[1]+vy,p.v[2]+vz];
          const vw=localSim?[0,1,2].map(i=>lx[i]*scale[0]*v[0]+ly[i]*scale[1]*v[1]+lz[i]*scale[2]*v[2]):v;
          const sx=vw.reduce((s,x,i)=>s+x*cam.right[i],0),sy=vw.reduce((s,x,i)=>s+x*cam.up[i],0);
          const length=Math.hypot(sx,sy);
          if(length>1e-12){
            stretchBasis=[cam.right.map((x,i)=>(x*sy-cam.up[i]*sx)/length),
                          cam.right.map((x,i)=>(x*sx+cam.up[i]*sy)/length)];
          }
          h=h*e.stretch.length+Math.hypot(...vw)*e.stretch.velocity;
        }
        let hw = w * 0.5, hh = h * 0.5;
        // Unity's billboard size limit is a fraction of viewport height; it is
        // unrelated to the old model-relative aura cap. Mesh particles are excluded.
        if(S.gpu && !isMesh && e.mps>0){
          const limit=H*e.mps/pxPerUnitC, ratio=Math.min(1,limit/Math.max(w,h));
          w*=ratio;h*=ratio;hw*=ratio;hh*=ratio;
        }

        // 生命期 alpha 渐变（游戏原版 0→1@0.1→0）
        let lifeA = aStops ? sampleStops(aStops, t) : 1;
        let rgb=lifeColor(e.colorLife&&e.colorLife.color,t);
        if(e.colorLifeMin){
          const minAlpha=sampleStops(e.colorLifeMin.alpha,t),minRGB=lifeColor(e.colorLifeMin.color,t);
          lifeA=minAlpha+(lifeA-minAlpha)*p.colorSeed;
          rgb=rgb.map((v,i)=>minRGB[i]+(v-minRGB[i])*p.colorSeed);
        }

        // 常驻柔光封顶（只压 aura）
        let aK = 1;
        if (!S.gpu && !RAW) {
          const wpx0 = w * pxPerUnitC;
          const capPx = em.aura ? qCapAura : qCapFire;
          if (capPx > 0 && wpx0 > capPx) { const r2 = capPx / wpx0; hw *= r2; hh *= r2; w *= r2; h *= r2; }
          if (em.aura) aK = AURA_ALPHA;
        }
        if (hw <= 0 || hh <= 0) continue;

        let basis = stretchBasis || fixedBasis;
        if(p.angle){
          const c=Math.cos(p.angle),s=Math.sin(p.angle),x=basis[0],y=basis[1];
          basis=[x.map((v,i)=>v*c+y[i]*s),y.map((v,i)=>v*c-x[i]*s)];
        }
        // 面片中心 = 粒子位置 + pivot 偏移（pivot 以全尺寸为单位）
        let ox = basis[0][0] * pv[0] * w + basis[1][0] * pv[1] * h;
        let oy = basis[0][1] * pv[0] * w + basis[1][1] * pv[1] * h;
        let oz = basis[0][2] * pv[0] * w + basis[1][2] * pv[1] * h;
        // Local particles stay in emitter coordinates for their entire lifetime.
        // In particular speed-zero flames must follow the animated nozzle, not its birth position.
        const pw = localSim ? [
          origin[0] + lx[0]*scale[0]*p.p[0] + ly[0]*scale[1]*p.p[1] + lz[0]*scale[2]*p.p[2],
          origin[1] + lx[1]*scale[0]*p.p[0] + ly[1]*scale[1]*p.p[1] + lz[1]*scale[2]*p.p[2],
          origin[2] + lx[2]*scale[0]*p.p[0] + ly[2]*scale[1]*p.p[1] + lz[2]*scale[2]*p.p[2],
        ] : p.p;
        p.world = pw;
        // RenderMode=None suppresses the particle quad. Its source TrailModule
        // remains explicitly pending rather than substituting a billboard.
        if(e.rm===5)continue;
        const cxw = pw[0] + ox, cyw = pw[1] + oy, czw = pw[2] + oz;

        if (S.gpu) {
          items.push({world:[cxw,cyw,czw],axisX:basis[0].map(v=>v*hw),
            axisY:basis[1].map(v=>v*hh),sprite:em.tints[p.tint],sheet:e.sheet,
            frame:tiles ? Math.floor(t*tiles*cyc)%tiles : 0,
            pass:e.renderPass,color:rgb,
            alpha:Math.max(0,Math.min(1,em.tintAlphas[p.tint]*lifeA))});
          continue;
        }

        let C0 = project(cam.clip, [cxw, cyw, czw]);
        if (!C0) continue;
        let ex = basis[0], ey = basis[1];
        let Ax = project(cam.clip, [cxw + ex[0]*hw, cyw + ex[1]*hw, czw + ex[2]*hw]);
        let Ay = project(cam.clip, [cxw + ey[0]*hh, cyw + ey[1]*hh, czw + ey[2]*hh]);
        if (!Ax || !Ay) continue;
        let C = toScreen(C0), A = toScreen(Ax), B = toScreen(Ay);
        let gx = [A[0] - C[0], A[1] - C[1]];
        let gy = [B[0] - C[0], B[1] - C[1]];
        let lenG = Math.hypot(gx[0], gx[1]), lenH = Math.hypot(gy[0], gy[1]);
        // Local 对齐（rm=4 & al=2）的面片侧对镜头时会自然变窄、甚至看不见——
        // 这保留原包 Local 对齐的几何行为；实机全部间歇变化的成因仍需运行时核实。
        // 只有「非 Local 面片」才在退化时兜底朝相机，避免整团凭空消失。
        const localQuad = isMesh && align === 2;
        if (!localQuad && (lenG < 0.6 || lenH < 0.6)) {
          const wpx = hw * 2 * pxPerUnitC, hpx = hh * 2 * pxPerUnitC;
          gx = [wpx * 0.5, 0];
          gy = [0, -hpx * 0.5];
          lenG = wpx * 0.5; lenH = hpx * 0.5;
          C = toScreen(C0);
        }
        if (lenG < 0.5 || lenH < 0.5) continue;
        if (Math.abs(gx[0] * gy[1] - gx[1] * gy[0]) < 1e-3) continue;

        items.push({
          depth: C0[2], c: C, gx, gy,
          sprite: em.tints[p.tint], sheet: e.sheet,
          frame: tiles ? Math.floor(t * tiles * cyc) % tiles : 0,
          alpha: Math.max(0, Math.min(1, em.alpha0 * lifeA * aK)),
        });
      }
    }

    S.drawn = items.length;
    mv.dataset.fxDrawn = String(items.length);
    if (S.gpu) { S.gpu.update(items); return; }
    // 深度排序（远 → 近）
    items.sort((a, b) => b.depth - a.depth);

    const dpr = S.dpr;
    const drawAll = (c2) => {
      c2.globalCompositeOperation = 'lighter';
      for (const it of items) {
        c2.globalAlpha = it.alpha;
        // Explicitly reverse the image Y basis. Negative drawImage height only moves
        // the destination rectangle; per HTML spec it does NOT flip source pixels.
        c2.setTransform(dpr * it.gx[0], dpr * it.gx[1], -dpr * it.gy[0], -dpr * it.gy[1],
                       dpr * it.c[0], dpr * it.c[1]);
        if (it.sheet) {
          const nx = it.sheet[0], ny = it.sheet[1];
          const sw = it.sprite.width / nx, sh2 = it.sprite.height / ny;
          const sx = (it.frame % nx) * sw, sy = Math.floor(it.frame / nx) * sh2;
          // gx/gy 是半边向量 → 目标矩形 -1..1（跨度 2）。
          c2.drawImage(it.sprite, sx, sy, sw, sh2, -1, -1, 2, 2);
        } else {
          c2.drawImage(it.sprite, -1, -1, 2, 2);
        }
      }
      c2.globalAlpha = 1;
      c2.globalCompositeOperation = 'source-over';
      c2.setTransform(1, 0, 0, 1, 0, 0);
    };

    S.drawn = items.length;

    // Optional web preview blur. This has NOT been traced to this game's scene code.
    // The default path adds only the exported texture/particle contribution.
    const bloomOn = Q('fxbloom') === '1';
    if (!bloomOn) {
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      drawAll(ctx);
      return;
    }
    let off = S.off;
    if (!off) off = S.off = document.createElement('canvas');
    if (off.width !== S.canvas.width || off.height !== S.canvas.height) {
      off.width = S.canvas.width; off.height = S.canvas.height;
    }
    const oc = off.getContext('2d');
    oc.setTransform(1, 0, 0, 1, 0, 0);
    oc.clearRect(0, 0, off.width, off.height);
    drawAll(oc);

    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalCompositeOperation = 'source-over';
    ctx.globalAlpha = 1;
    ctx.drawImage(off, 0, 0);
    ctx.globalCompositeOperation = 'lighter';
    try {
      ctx.filter = 'blur(' + (5 * dpr).toFixed(1) + 'px)';
      ctx.globalAlpha = 0.45;
      ctx.drawImage(off, 0, 0);
      ctx.filter = 'blur(' + (14 * dpr).toFixed(1) + 'px)';
      ctx.globalAlpha = 0.25;
      ctx.drawImage(off, 0, 0);
      ctx.filter = 'none';
    } catch (e) {
      ctx.drawImage(off, 0, 0);
    }
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = 'source-over';
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  // ---------- 挂载 ----------
  function hook() {
    // Lazy grid thumbnails must not take over the main viewer's particle state.
    const main = document.querySelector('model-viewer#mv');
    (main ? [main] : document.querySelectorAll('model-viewer')).forEach((mv) => {
      if (mv.__fxHooked) return;
      mv.__fxHooked = true;
      const attachCurrent = () => attach(mv, mv.getAttribute('src')).catch((error) => {
        mv.dataset.fxError = String(error.message || error);
        console.error('Ace Fishing FX:', error);
      });
      mv.addEventListener('load', attachCurrent);
      if (mv.getAttribute('src')) attachCurrent();
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', hook);
  else hook();

  const obs = new MutationObserver(() => hook());
  document.addEventListener('DOMContentLoaded', () => {
    obs.observe(document.body, { childList: true, subtree: true });
  });

  window.__FX = { attach, reload: () => { DATA_P = null; }, S, resolve: resolveMatrix,
                 binding: resolveBinding, tint: tinted, curve: sampleCurve };
  Object.defineProperty(window, '__FXS', { get: () => S });
  Object.defineProperty(window, '__FXD', { get: () => DATA });
})();
