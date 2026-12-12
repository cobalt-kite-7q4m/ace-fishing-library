"""Keep stamp/name and animation/navigation controls apart on narrow viewer panes."""
from pathlib import Path
BASE=Path(__file__).resolve().parents[1];PACK=BASE/'packs/acefishing'
for p in [BASE/'scripts/ac_split_pages.py',*sorted((PACK/'pages').glob('*.html'))]:
    t=p.read_text('utf-8')
    if 'stampImages(r)' not in t:continue
    old='.hud{position:absolute;left:18px;top:15px;pointer-events:none;max-width:52%}'
    new='.hud{position:absolute;left:18px;top:58px;pointer-events:none;width:calc(100% - 36px);max-width:calc(100% - 36px)}'
    assert t.count(old)==1;t=t.replace(old,new)
    old='bottom:14px;display:flex;gap:6px;flex-wrap:wrap;max-width:70%}'
    assert t.count(old)==1
    t=t.replace(old,'bottom:54px;display:flex;gap:6px;flex-wrap:wrap;max-width:calc(100% - 32px)}')
    anchor='.hud .top{display:flex;align-items:flex-start;gap:11px}'
    assert t.count(anchor)==1
    t=t.replace(anchor,anchor+'\n.hud .top>div:last-child{flex:1;min-width:0}\n.asset-status{margin-top:8px;color:#e5b768;font-size:12px;line-height:1.6}\n.asset-status[hidden]{display:none}')
    old='<div id="hStars"></div>'
    assert t.count(old)==1
    t=t.replace(old,old+'\n        <div class="asset-status" id="assetStatus" hidden></div>')
    old="  document.getElementById('hStars').innerHTML = starHtml(r.star);"
    assert t.count(old)==1
    t=t.replace(old,old+'''
  const assetStatus = document.getElementById('assetStatus');
  assetStatus.hidden = r.name.toLowerCase() !== 'feb_fi_0428_01';
  assetStatus.textContent = assetStatus.hidden ? '' : '黑色蝾螈的原资源引用了其他鱼的贴图，正确贴图仍待核实。';''')
    p.write_text(t,'utf-8')
print('16 pages + generator: controls separated; black axolotl unresolved status visible')
