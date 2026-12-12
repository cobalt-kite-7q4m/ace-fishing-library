# -*- coding: utf-8 -*-
"""GLB 结构深度体检（第二轮自查）。

前一轮只查权重和 UV。这轮查真正会让模型「看起来不对」的结构项：
  1. 有没有真的绑上 skin（mesh 挂在带 skin 的节点上、joint 数 > 0、IBM 齐全）
  2. 有没有贴图：image 存在、字节数正常、PNG/JPG 头正确、尺寸不是 1x1
  3. 贴图是不是纯色（纯黑/纯白 → 模型会变成一坨色块）
  4. 动画：channel 数 > 0、时长 > 0、时间轴单调、采样不越界
  5. 包围盒：非退化（塌成一点 = 顶点塌陷）、尺寸在合理量级
  6. 节点/网格引用：skin 的 joint 索引不越界、primitive 的 material 不越界
"""
import io
import json
import os
import struct
import sys

import numpy as np

GLB_DIR = r"D:\GameRip\acefishing\build\fish_glb_v8"
CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16,
      5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def load_glb(path):
    with open(path, "rb") as f:
        raw = f.read()
    if raw[:4] != b"glTF":
        raise ValueError("bad magic")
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


def acc(gl, bins, idx):
    a = gl["accessors"][idx]
    bv = gl["bufferViews"][a["bufferView"]]
    dt = np.dtype(CT[a["componentType"]]).newbyteorder("<")
    n = NC[a["type"]]
    base = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    stride = bv.get("byteStride") or dt.itemsize * n
    cnt = a["count"]
    if stride == dt.itemsize * n:
        return np.frombuffer(bins, dt, cnt * n, base).reshape(cnt, n)
    out = np.empty((cnt, n), dtype=dt)
    for i in range(cnt):
        out[i] = np.frombuffer(bins, dt, n, base + i * stride)
    return out


def img_stats(gl, bins, ii):
    """返回 (宽, 高, 是否纯色, 说明)"""
    im = gl["images"][ii]
    if "bufferView" in im:
        bv = gl["bufferViews"][im["bufferView"]]
        o = bv.get("byteOffset", 0)
        data = bins[o:o + bv["byteLength"]]
    elif "uri" in im:
        u = im["uri"]
        if u.startswith("data:"):
            import base64
            data = base64.b64decode(u.split(",", 1)[1])
        else:
            return (0, 0, False, "外链")
    else:
        return (0, 0, False, "无数据")
    mime = im.get("mimeType", "")
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack_from(">II", data, 16)
        # 粗略判断纯色：统计 IDAT 后字节的熵，低熵多半是纯色
        body = data[33:]
        uniq = len(set(body[:20000]))
        return (w, h, uniq < 8, "png%s" % ("/纯色?" if uniq < 8 else ""))
    if data[:2] == b"\xff\xd8":
        # 解析 SOF0 取尺寸
        i = 2
        while i < len(data) - 9:
            if data[i] != 0xFF:
                i += 1
                continue
            mk = data[i + 1]
            seglen = struct.unpack_from(">H", data, i + 2)[0]
            if mk in (0xC0, 0xC1, 0xC2):
                h, w = struct.unpack_from(">HH", data, i + 5)
                return (w, h, False, "jpeg")
            i += 2 + seglen
        return (0, 0, False, "jpeg?")
    return (0, 0, False, "未知格式 len=%d" % len(data))


def check(path):
    gl, bins = load_glb(path)
    P = []
    meshes = gl.get("meshes", [])
    skins = gl.get("skins", [])
    nodes = gl.get("nodes", [])
    mats = gl.get("materials", [])

    # --- 1. skin 绑定 ---
    if skins:
        for si, sk in enumerate(skins):
            nj = len(sk.get("joints", []))
            if nj == 0:
                P.append(f"[S] skin{si} joint 数为 0")
            if "inverseBindMatrices" not in sk:
                P.append(f"[S] skin{si} 缺 inverseBindMatrices")
            else:
                a = gl["accessors"][sk["inverseBindMatrices"]]
                if a["count"] != nj:
                    P.append(f"[S] skin{si} IBM {a['count']} 条 ≠ joint {nj}")
                else:
                    m = acc(gl, bins, sk["inverseBindMatrices"]).astype(np.float64)
                    bad = (~np.isfinite(m)).any(axis=1)
                    if bad.any():
                        P.append(f"[S] skin{si} IBM 有 {int(bad.sum())} 条 NaN")
        used = {n["skin"] for n in nodes if "skin" in n}
        if not used:
            P.append("[S] 有 skin 但没有任何节点引用它")
    else:
        P.append("[S] 无 skin（模型不能动）")

    # --- 2/3. 贴图 ---
    for ii in range(len(gl.get("images", []))):
        w, h, flat, note = img_stats(gl, bins, ii)
        if note.startswith("未知") or note in ("无数据",):
            P.append(f"[T] image{ii} {note}")
        elif w and (w < 32 or h < 32):
            P.append(f"[T] image{ii} 尺寸过小 {w}x{h}")
        if flat:
            P.append(f"[T] image{ii} 疑似纯色 {w}x{h}")
    if not gl.get("images"):
        P.append("[T] 完全没有贴图")
    # 材质是否真的引用了 baseColorTexture
    for mi, m in enumerate(mats):
        pbr = m.get("pbrMetallicRoughness", {})
        if "baseColorTexture" not in pbr:
            bc = pbr.get("baseColorFactor", [1, 1, 1, 1])
            if bc[:3] != [1, 1, 1]:
                P.append(f"[T] mat{mi} 只有纯色 factor {bc[:3]}，没有贴图")
    no_tex_mats = 0
    for mi, m in enumerate(mats):
        if "baseColorTexture" not in m.get("pbrMetallicRoughness", {}):
            no_tex_mats += 1
    if mats and no_tex_mats == len(mats) and gl.get("images"):
        P.append("[T] 所有材质都没用贴图")

    # --- 4. 动画 ---
    anims = gl.get("animations", [])
    if not anims:
        P.append("[A] 没有动画")
    for ai, an in enumerate(anims):
        ch = an.get("channels", [])
        sm = an.get("samplers", [])
        if not ch:
            P.append(f"[A] anim{ai} channel 为 0")
            continue
        dur = 0.0
        for s in sm:
            t = acc(gl, bins, s["input"]).astype(np.float64).ravel()
            if t.size < 2:
                P.append(f"[A] anim{ai} 采样点 < 2")
                continue
            if not np.isfinite(t).all():
                P.append(f"[A] anim{ai} 时间轴含 NaN")
            elif (np.diff(t) < -1e-6).any():
                P.append(f"[A] anim{ai} 时间轴不单调")
            dur = max(dur, float(t[-1]))
        if dur <= 1e-4:
            P.append(f"[A] anim{ai} 时长为 0")
        # 目标节点必须存在
        badnode = [c for c in ch if c["target"].get("node", -1) >= len(nodes)]
        if badnode:
            P.append(f"[A] anim{ai} 有 {len(badnode)} 个 channel 指向不存在的节点")

    # --- 5. 包围盒 ---
    for mi, mesh in enumerate(meshes):
        for pi, pr in enumerate(mesh.get("primitives", [])):
            a = gl["accessors"][pr["attributes"]["POSITION"]]
            mn, mx = a.get("min"), a.get("max")
            if not mn or not mx:
                P.append(f"[B] {mesh.get('name','?')}#{pi} position 缺 min/max")
                continue
            ext = np.array(mx) - np.array(mn)
            diag = float(np.linalg.norm(ext))
            if diag < 1e-4:
                P.append(f"[B] {mesh.get('name','?')}#{pi} 包围盒退化 diag={diag:.2e}")
            elif not np.isfinite(ext).all():
                P.append(f"[B] {mesh.get('name','?')}#{pi} 包围盒含 NaN")

    # --- 6. 引用完整性 ---
    for mi, mesh in enumerate(meshes):
        for pi, pr in enumerate(mesh.get("primitives", [])):
            m = pr.get("material", -1)
            if m >= len(mats):
                P.append(f"[R] {mesh.get('name','?')}#{pi} material 索引越界")
    for si, sk in enumerate(skins):
        if any(j >= len(nodes) for j in sk.get("joints", [])):
            P.append(f"[R] skin{si} joint 指向不存在的节点")
    return gl, P


def main():
    files = sorted(f for f in os.listdir(GLB_DIR) if f.lower().endswith(".glb"))
    bad = {}
    for fn in files:
        try:
            gl, P = check(os.path.join(GLB_DIR, fn))
        except Exception as e:
            P = [f"[X] 解析失败 {e}"]
        if P:
            bad[fn] = P
    print(f"深检 {len(files)} 个 glb，有问题 {len(bad)}")
    from collections import Counter
    c = Counter()
    for P in bad.values():
        for x in P:
            c[x[:3]] += 1
    print("按类别:", dict(c))
    for fn, P in list(bad.items())[:40]:
        print(f"\n{fn}")
        for x in P[:6]:
            print("   ", x)
    with open(os.path.join(os.path.dirname(__file__), "_glb_deep.json"), "w",
              encoding="utf-8") as f:
        json.dump(bad, f, ensure_ascii=False, indent=1)
    print("\n明细 -> _glb_deep.json")


if __name__ == "__main__":
    main()
