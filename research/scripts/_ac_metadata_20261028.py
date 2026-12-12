"""Targeted user-authorized labels; preserve unrelated hand-curated catalog fields."""
import json,re,shutil,sys
from pathlib import Path
sys.stdout.reconfigure(encoding='utf-8')
BASE=Path(__file__).resolve().parents[1];PACK=BASE/'packs/acefishing'
LOG=Path('D:/GameRip/acefishing/logs/fx_jump_20261028/metadata')
LOG.mkdir(parents=True,exist_ok=True)
changes=[]
def fix(rows,source):
    for r in rows:
        before=json.dumps(r,ensure_ascii=False,sort_keys=True)
        if r['kind']=='裂缝Boss':r['stamp']='boss'
        if r['name'].lower()=='feb_fi_0505_01':
            r['cn']='冰岛鱼神'
            for a in r['app']:
                if a[1]=='鱼神':a[3]='冰岛鱼神'
        after=json.dumps(r,ensure_ascii=False,sort_keys=True)
        if before!=after:changes.append({'file':source,'model':r['name'],'before':json.loads(before),'after':r})
    return rows
p=PACK/'catalog.json'
shutil.copy2(p,LOG/'catalog.before.json')
rows=fix(json.loads(p.read_text('utf-8')),'catalog.json')
p.write_text(json.dumps(rows,ensure_ascii=False,indent=1)+'\n',encoding='utf-8')
for p in sorted((PACK/'pages').glob('*.html')):
    s=p.read_text('utf-8');m=re.search(r'(<script[^>]*id="rows"[^>]*>)(.*?)(</script>)',s,re.S)
    if not m:continue
    rows=fix(json.loads(m[2]),'pages/'+p.name)
    new=s[:m.start(2)]+json.dumps(rows,ensure_ascii=False,separators=(',',':'))+s[m.end(2):]
    if new!=s:
        shutil.copy2(p,LOG/(p.stem+'.before.html'));p.write_text(new,encoding='utf-8')
assert all(r['stamp']=='boss' for r in json.loads((PACK/'catalog.json').read_text('utf-8')) if r['kind']=='裂缝Boss')
(LOG/'changes.json').write_text(json.dumps(changes,ensure_ascii=False,indent=2),encoding='utf-8')
print('changed records',len(changes))
