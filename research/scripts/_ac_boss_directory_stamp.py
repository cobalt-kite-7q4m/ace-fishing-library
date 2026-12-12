"""User preference: show BOSS alone in directory rows, retain game eligibility data."""
from pathlib import Path
import shutil
BASE=Path(__file__).resolve().parents[1];PACK=BASE/'packs/acefishing'
BACK=Path('D:/GameRip/acefishing/logs/black_clear_20261029/before')
paths=[BASE/'scripts/ac_split_pages.py',PACK/'index.html',*sorted((PACK/'pages').glob('*.html'))]
count=0
for p in paths:
    t=p.read_text('utf-8');old=t
    if 'function stampImages(r){' in t:
        t=t.replace('function stampImages(r){','function stampImages(r, directory = false){')
        t=t.replace("if (r.star >= 4 && !keys.includes('special'))", "if (r.star >= 4 && !(directory && r.stamp === 'boss') && !keys.includes('special'))")
        t=t.replace("const stamp = '<span class=\"stamp-group\">' + stampImages(r) + '</span>';", "const stamp = '<span class=\"stamp-group\">' + stampImages(r, true) + '</span>';")
        assert 'stampImages(r, true)' in t
        count+=p.suffix=='.html'
    t=t.replace('SPECIAL FISH 对应四星及以上，可与 Boss、隐藏鱼等身份章并存。BIG FISH、NEW FISH、NEW RECORD 随本次捕获结果出现，收藏页可逐张保存原图。',
                'SPECIAL FISH 对应四星及以上。目录中的 Boss 仅展示 BOSS 章。BIG FISH、NEW FISH、NEW RECORD 随本次捕获结果出现，收藏页可逐张保存原图。')
    if t!=old:
        b=BACK/p.relative_to(BASE);b.parent.mkdir(parents=True,exist_ok=True)
        if not b.exists():shutil.copy2(p,b)
        p.write_text(t,'utf-8')
assert count==16
print('16 directory lists + generator: BOSS only; catalog and star data unchanged')
