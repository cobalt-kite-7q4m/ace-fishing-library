"""Close enabled-but-zero Noise false positives without adding guessed motion."""
import ast,copy,json,sys
from pathlib import Path
from types import SimpleNamespace
sys.stdout.reconfigure(encoding='utf-8')
BASE=Path(__file__).resolve().parents[1];LOG=Path('D:/GameRip/acefishing/logs/particle_followup_20261029')
source=json.loads((LOG/'original_modules.json').read_text('utf-8'))
path=BASE/'packs/acefishing/fx.json';before=json.loads(path.read_text('utf-8'));fx=copy.deepcopy(before)
def obj(x):
    if isinstance(x,dict):return SimpleNamespace(**{k:obj(v) for k,v in x.items()})
    if isinstance(x,list):return [obj(v) for v in x]
    return x
# Load the exact exporter predicate without executing the full export.
tree=ast.parse((BASE/'scripts/_export_fx.py').read_text('utf-8-sig'))
env={};exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ('gv','zero_noise')],type_ignores=[]),'<exporter predicates>','exec'),env)
closed=[];remaining=[]
for r in source:
    raw=r['raw']
    if r['module']=='NoiseModule' and env['zero_noise'](obj(raw)):
        hits=[e for f in fx.values() if f['bundle']==r['bundle'] for e in f['emitters'] if e['go']==r['go']]
        assert len(hits)==1
        e=hits[0];e['pendingModules'].remove('NoiseModule')
        e['inactiveModules']=['NoiseModule: shared constant strength=0; rotation=0; size=0; remap off']
        closed.append({'bundle':r['bundle'],'go':r['go'],'strength':raw['strength'],'separateAxes':raw['separateAxes']})
    else:remaining.append({'bundle':r['bundle'],'go':r['go'],'module':r['module']})
assert len(closed)==2 and all(r['bundle']=='tex_0787.unity3d' for r in closed)
assert len(remaining)==2
for k,f in fx.items():
    for old,new in zip(before[k]['emitters'],f['emitters']):
        assert {k:v for k,v in old.items() if k not in ('pendingModules','inactiveModules')}=={k:v for k,v in new.items() if k not in ('pendingModules','inactiveModules')}
path.write_text(json.dumps(fx,ensure_ascii=False,indent=1),'utf-8')
assert json.loads(path.read_text('utf-8'))==fx
report={'closedAsSourceNoOp':closed,'stillPending':remaining,'visualParametersChanged':False,
        'engineDocs':['https://docs.unity3d.com/2021.3/Documentation/Manual/PartSysNoiseModule.html','https://docs.unity3d.com/2021.3/Documentation/Manual/PartSysTrailsModule.html']}
(LOG/'pending_audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf-8')
print(json.dumps({'closed':len(closed),'remaining':remaining,'visualParametersChanged':False},ensure_ascii=False))
