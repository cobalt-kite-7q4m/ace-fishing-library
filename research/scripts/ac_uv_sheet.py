# -*- coding: utf-8 -*-
"""把指定 GLB 的 UV 线框叠到它自己的贴图上，拼成一张核对图。

用法:
  python ac_uv_sheet.py <out.png> <glb_dir> <name1,name2,...>
"""
import io
import json
import os
import struct
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

CELL = 430
COLS = 3


def read_glb(p):
    with open(p, "rb") as fh:
        struct.unpack("<III", fh.read(12))
        ln, ty = struct.unpack("<II", fh.read(8))
        js = json.loads(fh.read(ln))
        ln2, ty2 = struct.unpack("<II", fh.read(8))
        b = fh.read(ln2)
    return js, b


def acc(js, b, i):
    a = js["accessors"][i]
    bv = js["bufferViews"][a["bufferView"]]
    off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    nc = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[a["type"]]
    dt = {5126: "<f4", 5123: "<u2", 5125: "<u4", 5121: "<u1"}[a["componentType"]]
    return np.frombuffer(b, dtype=dt, count=a["count"] * nc, offset=off).reshape(a["count"], nc)


out, glb_dir, names = sys.argv[1], sys.argv[2], sys.argv[3].split(",")
rows = (len(names) + COLS - 1) // COLS
sheet = Image.new("RGB", (COLS * CELL, rows * (CELL + 16)), (12, 12, 14))
draw = ImageDraw.Draw(sheet)
try:
    font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 12)
except Exception:
    font = ImageFont.load_default()

for i, nm in enumerate(names):
    p = os.path.join(glb_dir, nm + ".glb")
    js, b = read_glb(p)
    pr = js["meshes"][0]["primitives"][0]
    UV = acc(js, b, pr["attributes"]["TEXCOORD_0"]).astype(np.float64)
    I = acc(js, b, pr["indices"]).ravel().astype(np.int64).reshape(-1, 3)
    im = js["images"][js["textures"][js["materials"][pr["material"]]
                                ["pbrMetallicRoughness"]["baseColorTexture"]["index"]]["source"]]
    bv = js["bufferViews"][im["bufferView"]]
    off = bv.get("byteOffset", 0)
    tex = Image.open(io.BytesIO(b[off:off + bv["byteLength"]])).convert("RGB")
    W, H = tex.size
    tex = tex.resize((CELL, CELL), Image.LANCZOS)
    d = ImageDraw.Draw(tex)
    for t in UV[I]:
        pts = [(float(u) * (CELL - 1), float(v) * (CELL - 1)) for u, v in t]
        d.line(pts + [pts[0]], fill=(0, 255, 0), width=1)
    cx, cy = (i % COLS) * CELL, (i // COLS) * (CELL + 16)
    sheet.paste(tex, (cx, cy))
    draw.text((cx + 4, cy + CELL + 2), nm, fill=(200, 200, 200), font=font)

sheet.save(out)
print("写出", out, len(names))
