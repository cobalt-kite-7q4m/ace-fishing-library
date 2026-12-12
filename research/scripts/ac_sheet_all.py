# -*- coding: utf-8 -*-
"""单进程把目录里的鱼全部渲成分页验收图（每页 24 条，纯贴图色无光照）。

用法:
  python ac_sheet_all.py <glb_dir> <out_dir> <prefix> [filter]
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ac_tex_raster import render_glb, to_image  # noqa: E402

COLS, ROWS = 6, 4
CELL = 230

glb_dir, out_dir, prefix = sys.argv[1], sys.argv[2], sys.argv[3]
flt = sys.argv[4] if len(sys.argv) > 4 else "feb_fi_"
per = COLS * ROWS
files = sorted(f for f in os.listdir(glb_dir) if f.startswith(flt) and f.endswith(".glb"))
os.makedirs(out_dir, exist_ok=True)
try:
    font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 12)
except Exception:
    font = ImageFont.load_default()

for page, start in enumerate(range(0, len(files), per)):
    chunk = files[start:start + per]
    rows = (len(chunk) + COLS - 1) // COLS
    sheet = Image.new("RGB", (COLS * CELL, rows * (CELL + 16)), (14, 14, 16))
    draw = ImageDraw.Draw(sheet)
    for i, f in enumerate(chunk):
        im = to_image(render_glb(os.path.join(glb_dir, f), size=CELL, flat=True))
        cx, cy = (i % COLS) * CELL, (i // COLS) * (CELL + 16)
        sheet.paste(im, (cx, cy))
        draw.text((cx + 4, cy + CELL + 2), f[7:-4], fill=(200, 200, 200), font=font)
    out = os.path.join(out_dir, "%s_%02d.png" % (prefix, page))
    sheet.save(out)
    print(out, len(chunk), flush=True)
print("共 %d 页 / %d 条" % (page + 1, len(files)))
