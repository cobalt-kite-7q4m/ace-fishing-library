"""Targeted install; preserve page data and the accepted FX/motion changes."""
from pathlib import Path
import shutil

BASE = Path(__file__).resolve().parents[1]
PACK = BASE / "packs/acefishing"
BACKUP = Path("D:/GameRip/acefishing/logs/size_rank_20261028/before_ui")
SCRIPT = '<script src="../_lib/size-ranks.js?v=20261028c"></script>'
HOOK = '  if (window.__ACSizeRanks) window.__ACSizeRanks.select(r);\n'
paths = sorted(p for p in (PACK / "pages").glob("*.html") if p.stem != "story")
assert len(paths) == 16
paths += [BASE / "scripts/ac_split_pages.py"]
for p in paths:
    source = p.read_text("utf-8")
    if SCRIPT in source:
        assert HOOK in source
        continue
    target = BACKUP / p.relative_to(BASE)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(p, target)
    anchor = 'function select(r){\n'
    assert source.count(anchor) == 1, p
    source = source.replace(anchor, anchor + HOOK, 1)
    anchor = '<script src="../_lib/motion.js?v='
    start = source.index(anchor)
    end = source.index('</script>', start) + len('</script>')
    source = source[:end] + '\n' + SCRIPT + source[end:]
    p.write_text(source, "utf-8")
    assert SCRIPT in p.read_text("utf-8") and HOOK in p.read_text("utf-8")
print("Installed on 16 pages and generator; existing embedded catalog unchanged.")
