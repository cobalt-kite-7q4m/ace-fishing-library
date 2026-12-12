"""Prepare browser regression using actual clip durations and representative models."""
import json,struct
from pathlib import Path
BASE=Path(__file__).resolve().parents[1];PACK=BASE/'packs/acefishing'
catalog=json.loads((PACK/'catalog.json').read_text('utf-8'))
ids=['0002','0309','0661','0757','0778','0787','0505','0428']
rows=[]
for fid in ids:
    r=next(r for r in catalog if ('_'+fid+'_') in r['name'].lower())
    b=(PACK/'fish'/(r['name']+'.glb')).read_bytes();n=struct.unpack_from('<I',b,12)[0];d=json.loads(b[20:20+n]);clips={}
    for a in d.get('animations',[]):clips[a['name']]=max(d['accessors'][s['input']]['max'][0] for s in a['samplers'])
    rows.append({'name':r['name'],'cn':r['cn'],'clips':clips})
page='''<!doctype html><meta charset="utf-8"><title>动画切换回归</title>
<script type="module" src="_lib/model-viewer.min.js?v=20261028f"></script><script src="_lib/motion.js?v=20261029a"></script>
<style>body{margin:0;background:#101a25;color:#dfebfa;font:14px sans-serif}header{padding:12px}button{padding:8px}#stage{height:450px;position:relative}model-viewer{width:100%;height:100%}pre{white-space:pre-wrap;font:11px monospace;padding:12px}</style>
<header><button id="run">运行切换回归</button> <span id="label"></span></header><div id="stage"><model-viewer id="mv" camera-controls camera-orbit="90deg 78deg 100%" environment-image="neutral" interaction-prompt="none"></model-viewer></div><pre id="report" data-status="idle">准备就绪</pre>
<script>const cases='''+json.dumps(rows,ensure_ascii=False)+''';
const mv=document.getElementById('mv'),report=document.getElementById('report'),label=document.getElementById('label');let records=[];
const frame=()=>new Promise(requestAnimationFrame);
async function wait(check){const start=performance.now();while(!check()){if(performance.now()-start>30000)throw Error('timeout: '+JSON.stringify({...mv.dataset}));await frame();}}
function assert(ok,message){if(!ok)throw Error(message);}
function snapshot(){return {fish:mv.dataset.motionFish,clip:mv.animationName,status:mv.dataset.motionStatus,policy:mv.dataset.motionTarget,radius:mv.getCameraOrbit().radius,duration:mv.duration,time:mv.currentTime,error:mv.dataset.motionError};}
function record(message){records.push({message,...snapshot()});report.textContent=JSON.stringify(records,null,1);}
function loop(r){return Object.keys(r.clips).find(c=>/swim/i.test(c))||Object.keys(r.clips).find(c=>/scamper/i.test(c))||Object.keys(r.clips)[0];}
function duration(r,c){assert(Math.abs(mv.duration-r.clips[c])<.002,r.name+' wrong clip duration '+c+': '+mv.duration+' expected '+r.clips[c]);}
async function choose(r){label.textContent=r.cn;await __ACMotion.select(mv,'fish/'+r.name+'.glb?v=20261029qa',{orbit:'90deg 78deg 100%'});await wait(()=>mv.dataset.motionFish===r.name&&mv.dataset.motionReady==='true'&&mv.dataset.motionClip===loop(r));}
document.getElementById('run').onclick=async()=>{
 document.getElementById('run').disabled=true;report.dataset.status='running';records=[];
 try{
  await customElements.whenDefined('model-viewer');
  for(const r of cases){
   await choose(r);const normal=mv.getCameraOrbit().radius;duration(r,loop(r));record('loaded normal');
   const jump=Object.keys(r.clips).find(c=>/jump/i.test(c));
   if(jump){
    await __ACMotion.play(mv,jump);duration(r,jump);assert(mv.dataset.motionTarget==='whole-clip-fixed','jump framing');record('jump');
    await __ACMotion.play(mv,loop(r));duration(r,loop(r));assert(mv.dataset.motionTarget==='model-auto','swim target');
    assert(Math.abs(mv.getCameraOrbit().radius-normal)/normal<.01,'normal radius changed after jump: '+r.name);record('restored normal radius');
    await Promise.all([__ACMotion.play(mv,jump),__ACMotion.play(mv,Object.keys(r.clips).find(c=>/splash/i.test(c))||loop(r)),__ACMotion.play(mv,loop(r))]);
    assert(mv.animationName===loop(r),'latest clip did not win');duration(r,loop(r));record('rapid clips latest wins');
   }
  }
  await __ACMotion.select(mv,'fish/'+cases[1].name+'.glb?v=20261029qa');
  await __ACMotion.select(mv,'fish/'+cases[2].name+'.glb?v=20261029qa');
  await __ACMotion.select(mv,'fish/'+cases[0].name+'.glb?v=20261029qa');
  await __ACMotion.play(mv,loop(cases[0]));
  await wait(()=>mv.dataset.motionFish===cases[0].name&&mv.dataset.motionReady==='true'&&mv.dataset.motionClip===loop(cases[0]));duration(cases[0],loop(cases[0]));record('rapid models latest wins');
  const r=cases[0],jump=Object.keys(r.clips).find(c=>/jump/i.test(c));await __ACMotion.play(mv,jump);
  await wait(()=>mv.dataset.motionStatus==='finished');assert(mv.paused,'once did not stop');record('once finished');
  await choose(r);assert(mv.dataset.motionTarget==='model-auto','same model did not restore normal');record('reselect same model resets');
  report.dataset.status='passed';report.textContent=JSON.stringify({status:'passed',models:cases.length,checks:records.length,records},null,1);
 }catch(error){report.dataset.status='failed';report.textContent=JSON.stringify({status:'failed',error:String(error),snapshot:snapshot(),records},null,1);console.error(error);}
 document.getElementById('run').disabled=false;
};</script>'''
(PACK/'_motionverify.html').write_text(page,'utf-8')
print('prepared',len(rows),'models with source clip durations')
