# -*- coding: utf-8 -*-
"""批量把 GLB 渲成带贴图的缩略图并拼成验收网格图。

用法:
  python ac_tex_sheet.py <out.png> <glb_dir> [数量] [起始偏移]
"""
import os
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
COLS = 4
CELL = 300


def label(draw, xy, text, font):
    draw.rectangle([xy[0] - 3, xy[1] - 3, xy[0] + len(text) * 8 + 6, xy[1] + 15],
                   fill=(0, 0, 0))
    draw.text(xy, text, fill=(235, 235, 235), font=font)


def main():
    out = sys.argv[1]
    glb_dir = sys.argv[2]
    limit = int(sys.argv[3]) if len(sys.argv) > 3 else 12
    offset = int(sys.argv[4]) if len(sys.argv) > 4 else 0
    files = sorted(f for f in os.listdir(glb_dir) if f.endswith(".glb"))
    files = files[offset:offset + limit]
    rows = (len(files) + COLS - 1) // COLS
    sheet = Image.new("RGB", (COLS * CELL, rows * (CELL + 22)), (18, 18, 20))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 14)
    except Exception:
        font = ImageFont.load_default()

    tmp = tempfile.mkdtemp()
    for i, f in enumerate(files):
        p = os.path.join(tmp, "t.png")
        subprocess.run([PY, os.path.join(HERE, "ac_tex_raster.py"), p,
                        os.path.join(glb_dir, f)], check=True,
                       stdout=subprocess.DEVNULL)
        im = Image.open(p).convert("RGB").resize((CELL, CELL), Image.LANCZOS)
        cx = (i % COLS) * CELL
        cy = (i // COLS) * (CELL + 22)
        sheet.paste(im, (cx, cy))
        label(draw, (cx + 6, cy + CELL + 4), f[:-4], font)
    sheet.save(out)
    print("写出 %s (%d 条)" % (out, len(files)))


if __name__ == "__main__":
    main()
