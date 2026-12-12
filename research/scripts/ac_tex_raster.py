# -*- coding: utf-8 -*-
"""用 UV 采样 GLB 内嵌贴图，软件光栅化出一张图 —— 专门用来判断贴图映射对不对。

绑定姿态下 joint_world @ IBM = I，所以 POSITION 可以直接画。

CLI:
  python ac_tex_raster.py <out.png> <in.glb> [--flipv] [--view side|front|top] [--flat]
导入:
  from ac_tex_raster import render_glb
"""
import io
import json
import struct
import sys

import numpy as np
from PIL import Image

SIZE = 640


def read_glb(path):
    with open(path, "rb") as fh:
        magic, ver, total = struct.unpack("<III", fh.read(12))
        if magic != 0x46546C67:
            raise ValueError("不是 GLB")
        js, binb = None, b""
        read = 12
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
    arr = np.frombuffer(binb, dtype=dt, count=a["count"] * nc, offset=off)
    return arr.reshape(a["count"], nc)


def load_parts(path):
    js, binb = read_glb(path)
    prim = js["meshes"][0]["primitives"][0]
    P = acc(js, binb, prim["attributes"]["POSITION"]).astype(np.float64)
    N = acc(js, binb, prim["attributes"]["NORMAL"]).astype(np.float64)
    UV = acc(js, binb, prim["attributes"]["TEXCOORD_0"]).astype(np.float64)
    I = acc(js, binb, prim["indices"]).ravel().astype(np.int64)
    tex = None
    if prim.get("material") is not None:
        m = js["materials"][prim["material"]]
        ti = m.get("pbrMetallicRoughness", {}).get("baseColorTexture")
        if ti is not None:
            im = js["images"][js["textures"][ti["index"]]["source"]]
            bv = js["bufferViews"][im["bufferView"]]
            off = bv.get("byteOffset", 0)
            tex = np.asarray(Image.open(
                io.BytesIO(binb[off:off + bv["byteLength"]])).convert("RGB"),
                dtype=np.float64) / 255.0
    return P, N, UV, I, tex


def render_glb(path, size=SIZE, view="side", flipv=False, flat=False):
    P, N, UV, I, tex = load_parts(path)

    if view == "side":
        ex, ey = np.array([0, 0, -1.0]), np.array([0, 1.0, 0])
    elif view == "front":
        ex, ey = np.array([1.0, 0, 0]), np.array([0, 1.0, 0])
    else:
        ex, ey = np.array([1.0, 0, 0]), np.array([0, 0, -1.0])
    ez = np.cross(ex, ey)

    sx, sy, sz = P @ ex, P @ ey, P @ ez
    x0, x1, y0, y1 = sx.min(), sx.max(), sy.min(), sy.max()
    span = max(x1 - x0, y1 - y0) * 1.12 + 1e-9
    scale = (size - 1) / span
    px = (sx - (x0 + x1) / 2) * scale + size / 2
    py = size / 2 - (sy - (y0 + y1) / 2) * scale

    img = np.zeros((size, size, 3), dtype=np.float64)
    zbuf = np.full((size, size), -1e30)

    L = np.array([0.35, 0.5, -0.79])
    L = L / np.linalg.norm(L)
    nrm = N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
    shade = np.ones(len(P)) if flat else 0.45 + 0.55 * np.clip(nrm @ L, 0, 1)

    def sample(uu, vv):
        TH, TW = tex.shape[:2]
        tx = np.clip((uu % 1.0) * (TW - 1), 0, TW - 1)
        ty = np.clip((vv % 1.0) * (TH - 1), 0, TH - 1)
        return tex[ty.astype(np.int64), tx.astype(np.int64)]

    tri = I.reshape(-1, 3)
    for t in tri:
        x, y, z = px[t], py[t], sz[t]
        minx, maxx = int(max(0, np.floor(x.min()))), int(min(size - 1, np.ceil(x.max())))
        miny, maxy = int(max(0, np.floor(y.min()))), int(min(size - 1, np.ceil(y.max())))
        if maxx < minx or maxy < miny:
            continue
        d = (y[1] - y[2]) * (x[0] - x[2]) + (x[2] - x[1]) * (y[0] - y[2])
        if abs(d) < 1e-12:
            continue
        gx, gy = np.meshgrid(np.arange(minx, maxx + 1) + 0.5,
                             np.arange(miny, maxy + 1) + 0.5)
        w0 = ((y[1] - y[2]) * (gx - x[2]) + (x[2] - x[1]) * (gy - y[2])) / d
        w1 = ((y[2] - y[0]) * (gx - x[2]) + (x[0] - x[2]) * (gy - y[2])) / d
        w2 = 1 - w0 - w1
        m = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
        if not m.any():
            continue
        zz = w0 * z[0] + w1 * z[1] + w2 * z[2]
        sub = zbuf[miny:maxy + 1, minx:maxx + 1]
        upd = m & (zz > sub)
        if not upd.any():
            continue
        sub[upd] = zz[upd]
        if tex is None:
            col = np.ones((1, 1, 3))
        else:
            uu = w0 * UV[t[0], 0] + w1 * UV[t[1], 0] + w2 * UV[t[2], 0]
            vv = w0 * UV[t[0], 1] + w1 * UV[t[1], 1] + w2 * UV[t[2], 1]
            if flipv:
                vv = 1.0 - vv
            col = sample(uu, vv)
        sh = w0 * shade[t[0]] + w1 * shade[t[1]] + w2 * shade[t[2]]
        dst = img[miny:maxy + 1, minx:maxx + 1]
        dst[upd] = col[upd] * sh[upd][:, None]
    return img


def to_image(arr):
    return Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8))


def main():
    out = sys.argv[1]
    src = sys.argv[2]
    view = "side"
    for i, a in enumerate(sys.argv):
        if a == "--view":
            view = sys.argv[i + 1]
    img = render_glb(src, view=view, flipv="--flipv" in sys.argv, flat="--flat" in sys.argv)
    to_image(img).save(out)
    print("写出 %s  view=%s" % (out, view))


if __name__ == "__main__":
    main()
