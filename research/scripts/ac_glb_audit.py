# -*- coding: utf-8 -*-
"""GLB 全量体检：蒙皮权重 / UV 范围 / 法线 / 索引越界。

只读 build/fish_glb_v8/*.glb，不修改任何文件。
"""
import json
import os
import struct
import sys

import numpy as np

GLB_DIR = r"D:\GameRip\acefishing\build\fish_glb_v8"

CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16,
      5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4,
      "MAT2": 4, "MAT3": 9, "MAT4": 16}


def load_glb(path):
    with open(path, "rb") as f:
        raw = f.read()
    if raw[:4] != b"glTF":
        raise ValueError("not glb")
    ver, total = struct.unpack_from("<II", raw, 4)
    off = 12
    js, bins = None, None
    while off < len(raw):
        clen, ctype = struct.unpack_from("<II", raw, off)
        body = raw[off + 8:off + 8 + clen]
        if ctype == 0x4E4F534A:
            js = json.loads(body.decode("utf-8"))
        elif ctype == 0x004E4942:
            bins = body
        off += 8 + clen
    return js, bins


def acc_array(gl, bins, idx):
    a = gl["accessors"][idx]
    bv = gl["bufferViews"][a["bufferView"]]
    dt = np.dtype(CT[a["componentType"]]).newbyteorder("<")
    ncomp = NC[a["type"]]
    count = a["count"]
    base = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    stride = bv.get("byteStride") or (dt.itemsize * ncomp)
    if stride == dt.itemsize * ncomp:
        arr = np.frombuffer(bins, dtype=dt, count=count * ncomp, offset=base)
        return arr.reshape(count, ncomp)
    out = np.empty((count, ncomp), dtype=dt)
    for i in range(count):
        o = base + i * stride
        out[i] = np.frombuffer(bins, dtype=dt, count=ncomp, offset=o)
    return out


def audit(path):
    gl, bins = load_glb(path)
    probs = []
    for mi, mesh in enumerate(gl.get("meshes", [])):
        mname = mesh.get("name", "?")
        for pi, prim in enumerate(mesh.get("primitives", [])):
            at = prim.get("attributes", {})
            npos = gl["accessors"][at["POSITION"]]["count"] if "POSITION" in at else 0

            # --- 权重 ---
            if "WEIGHTS_0" in at:
                w = acc_array(gl, bins, at["WEIGHTS_0"]).astype(np.float64)
                s = w.sum(axis=1)
                bad = np.abs(s - 1.0) > 0.02
                if bad.any():
                    probs.append(
                        f"[W] {mname}#{pi} 权重和异常 {int(bad.sum())}/{len(s)} "
                        f"范围{s.min():.3f}~{s.max():.3f}")
                if "JOINTS_0" in at:
                    j = acc_array(gl, bins, at["JOINTS_0"])
                    js_ = gl.get("skins", [{}])
                    nj = len(js_[0].get("joints", [])) if js_ else 0
                    if nj and int(j.max()) >= nj:
                        probs.append(f"[J] {mname}#{pi} 骨骼索引越界 max={int(j.max())} njoints={nj}")
            elif gl.get("skins"):
                probs.append(f"[W] {mname}#{pi} 有 skin 但缺 WEIGHTS_0")

            # --- UV ---
            for k in at:
                if not k.startswith("TEXCOORD_"):
                    continue
                uv = acc_array(gl, bins, at[k]).astype(np.float64)
                lo, hi = uv.min(), uv.max()
                if lo < -0.001 or hi > 1.001:
                    probs.append(f"[U] {mname}#{pi} {k} 超界 {lo:.2f}~{hi:.2f}")
                if not np.isfinite(uv).all():
                    probs.append(f"[U] {mname}#{pi} {k} 含 NaN/Inf")

            # --- 法线 ---
            if "NORMAL" in at:
                nr = acc_array(gl, bins, at["NORMAL"]).astype(np.float64)
                ln = np.linalg.norm(nr, axis=1)
                if not np.isfinite(nr).all():
                    probs.append(f"[N] {mname}#{pi} 法线含 NaN/Inf")
                elif npos and (np.abs(ln - 1.0) > 0.2).mean() > 0.05:
                    probs.append(f"[N] {mname}#{pi} 法线未归一化 "
                                 f"{(np.abs(ln - 1.0) > 0.2).mean()*100:.0f}%")

            # --- 索引 ---
            if "indices" in prim and npos:
                ix = acc_array(gl, bins, prim["indices"])
                if ix.size and int(ix.max()) >= npos:
                    probs.append(f"[I] {mname}#{pi} 索引越界 max={int(ix.max())} npos={npos}")

            # --- 位置 ---
            if "POSITION" in at:
                p = acc_array(gl, bins, at["POSITION"]).astype(np.float64)
                if not np.isfinite(p).all():
                    probs.append(f"[P] {mname}#{pi} 顶点含 NaN/Inf")
    return gl, probs


def main():
    files = sorted(f for f in os.listdir(GLB_DIR) if f.lower().endswith(".glb"))
    if len(sys.argv) > 1:
        files = [f for f in files if any(a in f for a in sys.argv[1:])]
    print(f"体检 {len(files)} 个 glb")
    bad = {}
    for i, fn in enumerate(files, 1):
        p = os.path.join(GLB_DIR, fn)
        try:
            gl, probs = audit(p)
        except Exception as e:
            probs = [f"[X] 解析失败 {e}"]
        if probs:
            bad[fn] = probs
        if i % 100 == 0:
            print(f"  {i}/{len(files)} 有问题 {len(bad)}")
    print(f"\n===== 有问题的模型 {len(bad)} / {len(files)} =====")
    from collections import Counter
    cat = Counter()
    for fn, probs in bad.items():
        for x in probs:
            cat[x[:3]] += 1
    print("按类别:", dict(cat))
    for fn, probs in list(bad.items()):
        print(f"\n{fn}")
        for x in probs[:8]:
            print("   ", x)
    with open(os.path.join(os.path.dirname(__file__), "_glb_audit.json"), "w",
              encoding="utf-8") as f:
        json.dump(bad, f, ensure_ascii=False, indent=1)
    print("\n明细写入 _glb_audit.json")


if __name__ == "__main__":
    main()
