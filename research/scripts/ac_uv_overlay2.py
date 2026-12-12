# -*- coding: utf-8 -*-
"""把 GLB 的三角形 UV 线框直接叠到贴图上，看 UV 到底映射到哪。"""
import io
import json
import struct
import sys

import numpy as np
from PIL import Image, ImageDraw


def read_glb(path):
    with open(path, "rb") as fh:
        magic, ver, total = struct.unpack("<III", fh.read(12))
        js, binb, read = None, b"", 12
        while read < total:
            ln, ty = struct.unpack("<II", fh.read(8))
            body = fh.read(ln)
            read += 8 + ln
            if ty == 0x4E4F534A:
                js = json.loads(body.decode("utf-8"))
            elif ty == 0x004E4942:
                binb = body
    return js, binb


def acc(js, binb, idx):
    a = js["accessors"][idx]
    bv = js["bufferViews"][a["bufferView"]]
    off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    nc = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[a["type"]]
    dt = {5126: "<f4", 5123: "<u2", 5125: "<u4", 5121: "<u1"}[a["componentType"]]
    return np.frombuffer(binb, dtype=dt, count=a["count"] * nc, offset=off).reshape(a["count"], nc)


src, out = sys.argv[1], sys.argv[2]
js, binb = read_glb(src)
prim = js["meshes"][0]["primitives"][0]
UV = acc(js, binb, prim["attributes"]["TEXCOORD_0"]).astype(np.float64)
P = acc(js, binb, prim["attributes"]["POSITION"]).astype(np.float64)
I = acc(js, binb, prim["indices"]).ravel().astype(np.int64)

m = js["materials"][prim["material"]]
ti = m["pbrMetallicRoughness"]["baseColorTexture"]
im = js["images"][js["textures"][ti["index"]]["source"]]
bv = js["bufferViews"][im["bufferView"]]
off = bv.get("byteOffset", 0)
img = Image.open(io.BytesIO(binb[off:off + bv["byteLength"]])).convert("RGB")
W, H = img.size
img = img.resize((W * 2, H * 2), Image.NEAREST)
d = ImageDraw.Draw(img)

tri = I.reshape(-1, 3)
uvs = UV[tri] * [W * 2, H * 2]

# UV 面积分布
e1 = uvs[:, 1] - uvs[:, 0]
e2 = uvs[:, 2] - uvs[:, 0]
area2 = np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]) / 2
full = W * 2 * H * 2
print("三角形 UV 面积占贴图比例: 中位 %.4f%%  最大 %.2f%%  总和 %.1f%%"
      % (np.median(area2) / full * 100, area2.max() / full * 100, area2.sum() / full * 100))
print("UV 包围盒 u:[%.3f,%.3f] v:[%.3f,%.3f]" % (UV[:, 0].min(), UV[:, 0].max(), UV[:, 1].min(), UV[:, 1].max()))

for t in uvs:
    d.line([tuple(t[0]), tuple(t[1]), tuple(t[2]), tuple(t[0])], fill=(0, 255, 0), width=1)

img.save(out)
print("写出", out, img.size)
