"""Apply source-table ordering and the user's primary-badge display policy."""
import json,re,shutil,sys
from pathlib import Path
import ac_display_order as order
sys.stdout.reconfigure(encoding='utf-8')
BASE=Path(__file__).resolve().parents[1];PACK=BASE/'packs/acefishing'
LOG=Path('D:/GameRip/acefishing/logs/trilingual_order_20261029');BACKUP=LOG/'before'
catalog=json.loads((PACK/'catalog.json').read_text('utf-8'))
bosses=order.secret_boss_names(catalog)
assert len(bosses)==12
old="""  // Source landing flag: star > 3, independently of the main identity stamp.
  const keys = r.stamp ? [r.stamp] : [];
  if (r.star >= 4 && !(directory && r.stamp === 'boss') && !keys.includes('special')) keys.push('special');"""
new="""  // Directory/viewer policy requested by the user; original landing flags remain independent.
  const keys = r.stamp ? [r.stamp] : (r.star >= 4 ? ['special'] : []);
  if (r.stamp === 'secret' && SECRET_BOSSES.has(r.name)) keys.push('boss');"""
script=BASE/'scripts/ac_split_pages.py'
t=script.read_text('utf-8')
assert old in t
backup=BACKUP/'ac_split_pages_before_order.py';shutil.copy2(script,backup)
t=t.replace('import json, os, re, sys, collections, html','import json, os, re, sys, collections, html\nfrom ac_display_order import sort_key, secret_boss_names')
t=t.replace('def sortkey(r):\n    return (KRANK.get(r["kind"], 50), str(r.get("name", "")))','def sortkey(r, scopes=()):\n    return sort_key(r, scopes)')
t=t.replace('for g in groups.values():\n    g.sort(key=sortkey)','for mid, g in groups.items():\n    g.sort(key=lambda r: sortkey(r, [mid]))')
t=t.replace('ev.sort(key=sortkey)','ev.sort(key=lambda r: sortkey(r, EVENT))')
t=t.replace('C = json.load(open(CAT, encoding="utf-8"))','C = json.load(open(CAT, encoding="utf-8"))\nSECRET_BOSSES = secret_boss_names(C)')
t=t.replace('+ "const GLBVER = " + json.dumps(GLBVER) + ";\\n")', '+ "const GLBVER = " + json.dumps(GLBVER) + ";\\n"\n            + "const SECRET_BOSSES = new Set(" + json.dumps(SECRET_BOSSES) + ");\\n")')
assert 'const SECRET_BOSSES = new Set(' in t
t=t.replace(old,new)
script.write_text(t,'utf-8')
reports=[]
for p in sorted((PACK/'pages').glob('*.html')):
    text=p.read_text('utf-8')
    if 'const ROWS = JSON.parse' not in text:continue
    match=re.search(r'(<script[^>]*id="rows"[^>]*>)([\s\S]*?)(</script>)',text)
    rows=json.loads(match[2]);before=[r['name'] for r in rows]
    scopes=['M_'+p.stem[1:]] if re.fullmatch(r'm\d{4}',p.stem) else sorted({m for r in rows for m in r.get('maps',[]) if m.startswith('M_10')}) if p.stem=='hard' else []
    rows.sort(key=lambda r:order.sort_key(r,scopes))
    after=[r['name'] for r in rows]
    assert set(after)==set(before) and len(set(after))==len(after)
    dest=BACKUP/'before_order_pages'/p.name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dest)
    text=text[:match.start(2)]+json.dumps(rows,ensure_ascii=False,separators=(',',':'))+text[match.end(2):]
    assert old in text
    text=text.replace(old,new)
    text=text.replace('const ROWS = JSON.parse', 'const SECRET_BOSSES = new Set('+json.dumps(bosses)+');\nconst ROWS = JSON.parse',1)
    p.write_text(text,'utf-8')
    reports.append({'page':p.name,'rows':len(rows),'changedOrder':before!=after,'scopes':scopes,
                    'first':[{'name':r['name'],'cn':r['cn'],**order.placement(r,scopes)} for r in rows[:8]]})
assert len(reports)==16
order.write_audit(catalog,LOG/'display_order.json')
(LOG/'order_badges_applied.json').write_text(json.dumps({'secretBosses':bosses,'pages':reports},ensure_ascii=False,indent=1),'utf-8')
print(json.dumps({'pages':len(reports),'orderChanged':sum(r['changedOrder'] for r in reports),'secretBosses':len(bosses)},ensure_ascii=False))
