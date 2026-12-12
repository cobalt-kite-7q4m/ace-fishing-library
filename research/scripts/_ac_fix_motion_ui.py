"""Connect all model pages to the request-scoped playback controller."""
from pathlib import Path
import shutil
BASE=Path(__file__).resolve().parents[1];PACK=BASE/'packs/acefishing'
BACK=Path('D:/GameRip/acefishing/logs/trilingual_order_20261029/before')
old_select='''  mv.setAttribute('camera-orbit', '90deg 78deg ' + (r.r ? Math.round(r.r * 100) + '%' : 'auto'));
  // ?v= 是缓存断路器：模型重导后文件名不变，浏览器会拿旧 GLB（黑身唇齿鲿就被坑过一次）
  mv.setAttribute('src', '../fish/' + encodeURIComponent(r.name) + '.glb?v=' + GLBVER);
  mv.removeAttribute('animation-name');'''
new_select='''  const source = '../fish/' + encodeURIComponent(r.name) + '.glb?v=' + GLBVER;
  const orbit = '90deg 78deg ' + (r.r ? Math.round(r.r * 100) + '%' : '100%');
  if (window.__ACMotion) window.__ACMotion.select(mv, source, {orbit});
  else { mv.setAttribute('camera-orbit', orbit); mv.setAttribute('src', source); }
  syncMotionUI();'''
old_click='''    b.onclick = () => {
      mv.setAttribute('animation-name', c);
      if (window.__ACMotion) window.__ACMotion.play(mv, c);
      else { mv.play(); setCamRadius(clipRadius(r, c)); }
      [].forEach.call(clipsEl.children, (x, j) => x.classList.toggle('on', j === i));
    };'''
new_click='''    b.disabled = true; b.dataset.clip = c;
    b.onclick = () => {
      if (cur !== r || b.disabled) return;
      curClip = c;
      if (window.__ACMotion) window.__ACMotion.play(mv, c);
      else { mv.setAttribute('animation-name', c); mv.play(); }
    };'''
old_reset='''  mv.cameraOrbit = '90deg 78deg ' + (cur && cur.r ? Math.round(cur.r * 100) + '%' : 'auto');
  mv.cameraTarget = 'auto';
  mv.fieldOfView = '30deg';
  if (window.__ACMotion) window.__ACMotion.refit(mv);'''
new_reset='''  if (window.__ACMotion) window.__ACMotion.reset(mv);'''
helper='''function syncMotionUI(){
  const ready = mv.dataset.motionReady === 'true' && cur && mv.dataset.motionFish === cur.name;
  for (const b of clipsEl.children){
    b.disabled = !ready || !mv.availableAnimations.includes(b.dataset.clip);
    b.classList.toggle('on', !!ready && b.dataset.clip === mv.dataset.motionClip);
  }
  document.getElementById('bReset').disabled = !ready;
  const notice = document.getElementById('motionStatus');
  if (notice){
    const error = mv.dataset.motionStatus === 'error';
    notice.hidden = !!ready && !error;
    notice.textContent = error ? '模型加载失败，请重新选择' : '模型加载中…';
  }
}
mv.addEventListener('ac-motion-change', syncMotionUI);

'''
css='''.motion-status{position:absolute;left:20px;right:20px;top:45%;z-index:4;text-align:center;pointer-events:none;font-size:13px;color:#a5b8ce}
.motion-status[hidden]{display:none}
#clips button:disabled,.ctl button:disabled{opacity:.4;cursor:wait}
'''
count=0
for p in [BASE/'scripts/ac_split_pages.py',*sorted((PACK/'pages').glob('*.html'))]:
    t=p.read_text('utf-8')
    if 'function select(r){' not in t:continue
    dest=BACK/p.relative_to(BASE);dest.parent.mkdir(parents=True,exist_ok=True)
    if not dest.exists():shutil.copy2(p,dest)
    for old,new in [(old_select,new_select),(old_click,new_click),(old_reset,new_reset)]:
        assert t.count(old)==1,(str(p),old[:60]);t=t.replace(old,new)
    t=t.replace('function select(r){',helper+'function select(r){')
    t=t.replace('<div class="hud">','<div class="motion-status" id="motionStatus" role="status">模型加载中…</div>\n      <div class="hud">')
    t=t.replace('.hud{position:absolute;',css+'\n.hud{position:absolute;',1)
    t=t.replace('camera-controls interaction-prompt="none"','camera-controls animation-crossfade-duration="0" interaction-prompt="none"')
    if p.suffix=='.py':
        t=t.replace('FXVER = "20261028f"','MOTIONVER = "20261029a"\nFXVER = "20261028f"')
        t=t.replace('motion.js?v={fxver}','motion.js?v={motionver}')
        t=t.replace('fxver=FXVER,','fxver=FXVER, motionver=MOTIONVER,')
    else:
        t=t.replace('motion.js?v=20261028f','motion.js?v=20261029a');count+=1
    p.write_text(t,'utf-8')
assert count==16
p=PACK/'_fxverify.html';t=p.read_text('utf-8').replace('motion.js?v=20261028f','motion.js?v=20261029a');p.write_text(t,'utf-8')
print('16 pages + generator use independent motion version 20261029a; FX remains 20261028f')
