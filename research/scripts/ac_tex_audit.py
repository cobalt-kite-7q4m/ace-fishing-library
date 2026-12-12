# -*- coding: utf-8 -*-
"""全量体检：挑出「贴图和建模对不上」的 GLB。

判据：
  1. UV 三角形总面积占贴图比例过小 / 过大
  2. UV 采样点在贴图里的 alpha=0 或近黑比例过高（说明落到了 atlas 的空白区）
  3. 采样颜色的方差过低（整片单色 = 没采到花纹）
"""
import io
import json
import os
import struct
import sys

import numpy as np
from PIL import Image

D = r"D:\GameRip\acefishing\build\fish_glb"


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
    img = Image.open(io.BytesIO(b[off:off + bv["byteLength"]]))
    W, H = img.size
    rgba = np.asarray(img.convert("RGBA"), dtype=np.uint8)
    tex = rgba[..., :3].astype(np.float64) / 255.0
    alpha = rgba[..., 3]

    tri = UV[I]
    e1 = tri[:, 1] - tri[:, 0]
    e2 = tri[:, 2] - tri[:, 0]
    area = np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]) / 2
    area_pct = area.sum() * 100.0        # UV 空间已归一化到 0~1

    # 采样：三角形重心
    cen = tri.mean(1)
    tx = np.clip((cen[:, 0] % 1.0) * (W - 1), 0, W - 1).astype(np.int64)
    ty = np.clip((cen[:, 1] % 1.0) * (H - 1), 0, H - 1).astype(np.int64)
    col = tex[ty, tx]
    a = alpha[ty, tx]
    dark = float((col.max(1) < 0.06).mean()) if len(col) else 1.0
    trans = float((a < 8).mean()) if len(col) else 1.0
    var = float(col.var(axis=0).mean())

    rows.append(dict(name=f[:-4], tex=im.get("name", ""), area=area_pct,
                     dark=dark, trans=trans, var=var, W=W, H=H, tris=len(I)))

json.dump(rows, open(os.path.join(D, "_tex_audit.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)


def line(r):
    return "%-22s area=%6.1f%% dark=%4.0f%% alpha0=%4.0f%% var=%.4f %dx%d" % (
        r["name"], r["area"], r["dark"] * 100, r["trans"] * 100, r["var"], r["W"], r["H"])


bad = [r for r in rows if r["dark"] > 0.35 or r["trans"] > 0.35 or r["var"] < 2e-4
       or r["area"] < 3 or r["area"] > 120]
print("总 %d 条，可疑 %d 条" % (len(rows), len(bad)))
for r in sorted(bad, key=lambda r: -(r["dark"] + r["trans"])):
    print(" ", line(r))

print("\n--- 面积分布分位 ---")
ar = np.array([r["area"] for r in rows])
for q in (0, 1, 5, 25, 50, 75, 95, 99, 100):
    print("  p%-3d %7.2f%%" % (q, np.percentile(ar, q)))
