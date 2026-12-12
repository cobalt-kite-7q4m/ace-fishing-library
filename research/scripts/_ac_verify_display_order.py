"""Refresh ordering after source audit and verify all preserved memberships."""
import json,re,sys
from pathlib import Path
import ac_split_pages as pages
import ac_display_order as order
sys.stdout.reconfigure(encoding='utf-8')
reports=[]
for slug,title,areas,expected,key in pages.PAGES:
    p=Path(pages.OUT)/(slug+'.html');text=p.read_text('utf-8')
    m=re.search(r'(<script[^>]*id="rows"[^>]*>)([\s\S]*?)(</script>)',text)
    before=json.loads(m[2]);scopes=['M_'+slug[1:]] if re.fullmatch(r'm\d{4}',slug) else pages.EVENT if slug=='hard' else []
    rows=sorted(before,key=lambda r:order.sort_key(r,scopes))
    assert len(rows)==len(expected) and {r['name'] for r in rows}=={r['name'] for r in expected}
    assert [r['name'] for r in rows]==[r['name'] for r in expected]
    assert all(a==b for a,b in zip(sorted(before,key=lambda r:r['name']),sorted(rows,key=lambda r:r['name'])))
    text=text[:m.start(2)]+json.dumps(rows,ensure_ascii=False,separators=(',',':'))+text[m.end(2):]
    p.write_text(text,'utf-8')
    regenerated=pages.page_html(slug,title,areas,expected,0,16,None,None)
    assert 'motion.js?v=20261029a' in regenerated and 'booster.js?v=20261028f' in regenerated
    assert "SECRET_BOSSES.has(r.name)" in regenerated
    reports.append({'page':p.name,'rows':len(rows),'first':[{'cn':r['cn'],**order.placement(r,scopes)} for r in rows[:6]]})
log=Path('D:/GameRip/acefishing/logs/trilingual_order_20261029')
(log/'order_pages_verified.json').write_text(json.dumps(reports,ensure_ascii=False,indent=1),'utf-8')
order.write_audit(pages.C,log/'display_order.json')
print(json.dumps({'pages':len(reports),'generator_order_matches':True,'memberships_preserved':True},ensure_ascii=False))
