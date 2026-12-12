# -*- coding: utf-8 -*-
"""客观判据：UV 覆盖区与贴图前景（鱼身）的重合率。

正确映射 -> UV 落在画了鱼的地方，重合率高；
UV 落到图集空白 / 画的是别的东西 -> 重合率低。

用法:
  python ac_uv_fg.py [glb_dir]
"""
import io
import json
import os
import struct
import sys

import numpy as np
from PIL import Image

G = 128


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


def uv_mask(uv, I, size):
    m = np.zeros((size, size), dtype=bool)
    tri = uv[I]
    for t in tri:
        p = (t * (size - 1)).astype(np.int64)
        x0, x1 = max(0, p[:, 0].min()), min(size - 1, p[:, 0].max())
        y0, y1 = max(0, p[:, 1].min()), min(size - 1, p[:, 1].max())
        if x1 < x0 or y1 < y0:
            continue
        xs = np.arange(x0, x1 + 1) + 0.5
        ys = np.arange(y0, y1 + 1) + 0.5
        d = (p[1, 1] - p[2, 1]) * (p[0, 0] - p[2, 0]) + (p[2, 0] - p[1, 0]) * (p[0, 1] - p[2, 1])
        if abs(d) < 1e-9:
            continue
        gx, gy = np.meshgrid(xs, ys)
        w0 = ((p[1, 1] - p[2, 1]) * (gx - p[2, 0]) + (p[2, 0] - p[1, 0]) * (gy - p[2, 1])) / d
        w1 = ((p[2, 1] - p[0, 1]) * (gx - p[2, 0]) + (p[0, 0] - p[2, 0]) * (gy - p[2, 1])) / d
        w2 = 1 - w0 - w1
        m[y0:y1 + 1, x0:x1 + 1] |= ((w0 >= 0) & (w1 >= 0) & (w2 >= 0))
    return m


def fg_mask(rgba):
    """背景色取四角中位像素，差异大的算前景"""
    h, w = rgba.shape[:2]
    corners = np.concatenate([rgba[:4, :4].reshape(-1, 4), rgba[:4, -4:].reshape(-1, 4),
                              rgba[-4:, :4].reshape(-1, 4), rgba[-4:, -4:].reshape(-1, 4)])
    bg = np.median(corners, axis=0)
    d = np.abs(rgba.astype(np.float64) - bg).max(axis=2)
    return d > 28


D = sys.argv[1] if len(sys.argv) > 1 else r"D:\GameRip\acefishing\build\fish_glb"
rows = []
for f in sorted(os.listdir(D)):
    if not f.endswith(".glb"):
        continue
    js, b = read_glb(os.path.join(D, f))
    pr = js["meshes"][0]["primitives"][0]
    UV = acc(js, b, pr["attributes"]["TEXCOORD_0"]).astype(np.float64)
    I = acc(js, b, pr["indices"]).ravel().astype(np.int64).reshape(-1, 3)
    m = js["materials"][pr["material"]]
    ti = m["pbrMetallicRoughness"]["baseColorTexture"]
    im = js["images"][js["textures"][ti["index"]]["source"]]
    bv = js["bufferViews"][im["bufferView"]]
    off = bv.get("byteOffset", 0)
    rgba = np.asarray(Image.open(io.BytesIO(b[off:off + bv["byteLength"]])).convert("RGBA"))

    um = uv_mask(UV, I, G)
    fm = fg_mask(rgba)
    # 前景按比例缩到 G
    fi = Image.fromarray((fm * 255).astype(np.uint8)).resize((G, G), Image.NEAREST)
    fgs = np.asarray(fi) > 0
    inter = (um & fgs).sum()
    uni = (um | fgs).sum()
    cover = inter / max(1, um.sum())          # UV 区域里有多少是"有内容"的
    prec = inter / max(1, uni)
    rows.append((f[:-4], cover, prec, fm.mean()))

rows.sort(key=lambda r: r[1])
print("%-26s %8s %8s %8s" % ("name", "UV覆盖内容", "IoU", "前景占比"))
for r in rows[:40]:
    print("%-26s %8.3f %8.3f %8.3f" % r)
print("...")
for r in rows[-5:]:
    print("%-26s %8.3f %8.3f %8.3f" % r)
cov = np.array([r[1] for r in rows])
print("\n覆盖率分布: min %.3f  p5 %.3f  p25 %.3f  中位 %.3f" %
      (cov.min(), np.percentile(cov, 5), np.percentile(cov, 25), np.median(cov)))
print("覆盖率 < 0.85 的条目数: %d / %d" % ((cov < 0.85).sum(), len(cov)))
json.dump([{"name": r[0], "cover": r[1], "iou": r[2]} for r in rows],
          open(os.path.join(D, "_uv_fg.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
