# -*- coding: utf-8 -*-
"""
把 GLB 的蒙皮结果烘成静态网格，用于肉眼验收（不依赖 GPU / model-viewer）。

做法与 glTF 规范一致：
    p' = Σ_k w_k · ( W[j_k] · IBM[j_k] ) · p
其中 W = 节点层级累乘出来的世界矩阵，IBM 取 skin.inverseBindMatrices。

输出一个不含 skin 的 GLB（POSITION 已是最终姿态、法线按三角形重算），
可直接丢给 preview_glb.py 出三视图。

用法:
  python ac_bake_skin.py <in.glb> <out.glb>
  python ac_bake_skin.py --batch <indir> <outdir> [数量]
"""
import json
import os
import sys

import numpy as np
from pygltflib import (
    GLTF2, Scene, Node, Mesh, Primitive, Attributes, Accessor, BufferView,
    Buffer,
)

COMP_FLOAT, COMP_UINT = 5126, 5125
ARRAY_BUFFER, ELEMENT_ARRAY_BUFFER = 34962, 34963


def read_bin(g):
    blob = g.binary_blob()
    return blob


def acc_array(g, blob, ai):
    a = g.accessors[ai]
    bv = g.bufferViews[a.bufferView]
    nc = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[a.type]
    dt = {5126: np.float32, 5121: np.uint8, 5123: np.uint16, 5125: np.uint32}[a.componentType]
    off = (bv.byteOffset or 0) + (a.byteOffset or 0)
    n = a.count * nc
    arr = np.frombuffer(blob[off:off + n * np.dtype(dt).itemsize], dtype=dt)
    return arr.reshape(a.count, nc).astype(np.float64)


def local_matrix(nd):
    if nd.matrix:
        return np.array(nd.matrix, dtype=np.float64).reshape(4, 4).T   # 列主序 -> 行主序
    t = np.array(nd.translation or [0, 0, 0], dtype=np.float64)
    q = np.array(nd.rotation or [0, 0, 0, 1], dtype=np.float64)
    s = np.array(nd.scale or [1, 1, 1], dtype=np.float64)
    x, y, z, w = q
    R = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    M = np.eye(4)
    M[:3, :3] = R @ np.diag(s)
    M[:3, 3] = t
    return M


def node_worlds(g):
    n = len(g.nodes)
    parent = [-1] * n
    for i, nd in enumerate(g.nodes):
        for c in (nd.children or []):
            parent[c] = i
    worlds = [None] * n
    for i in range(n):
        chain, cur = [], i
        while cur != -1 and worlds[cur] is None:
            chain.append(cur)
            cur = parent[cur]
        base = np.eye(4) if cur == -1 else worlds[cur]
        for k in reversed(chain):
            base = base @ local_matrix(g.nodes[k])
            worlds[k] = base
    return worlds


def sample_channel(g, blob, ch, t):
    """LINEAR 插值取 t 时刻的值（跳过 CUBICSPLINE 的切线槽）"""
    s_ = g.animations[0].samplers[ch.sampler] if False else None
    return None


def apply_animation(g, blob, name, t):
    """把 clip 在 t 时刻的姿态写回节点 TRS"""
    n = 0
    for anim in g.animations:
        if anim.name != name:
            continue
        for ch in anim.channels:
            smp = anim.samplers[ch.sampler]
            times = acc_array(g, blob, smp.input).ravel()
            vals = acc_array(g, blob, smp.output)
            if smp.interpolation == "CUBICSPLINE":
                vals = vals.reshape(len(times), 3, -1)[:, 1, :]
            if t <= times[0]:
                v = vals[0]
            elif t >= times[-1]:
                v = vals[-1]
            else:
                k = int(np.searchsorted(times, t) - 1)
                k = max(0, min(k, len(times) - 2))
                span = times[k + 1] - times[k]
                a = 0.0 if span <= 0 else (t - times[k]) / span
                v = vals[k] * (1 - a) + vals[k + 1] * a
            nd = g.nodes[ch.target.node]
            if ch.target.path == "translation":
                nd.translation = [float(x) for x in v[:3]]
            elif ch.target.path == "rotation":
                q = np.array(v[:4], dtype=np.float64)
                nd.rotation = [float(x) for x in (q / max(np.linalg.norm(q), 1e-9))]
            elif ch.target.path == "scale":
                nd.scale = [float(x) for x in v[:3]]
            n += 1
    return n


def bake(g, blob):
    skin = g.skins[0]
    joints = skin.joints
    ibm = acc_array(g, blob, skin.inverseBindMatrices).reshape(-1, 4, 4)
    ibm = np.transpose(ibm, (0, 2, 1))            # 列主序 -> 行主序
    worlds = node_worlds(g)

    prim = g.meshes[0].primitives[0]
    P = acc_array(g, blob, prim.attributes.POSITION)
    J = acc_array(g, blob, prim.attributes.JOINTS_0).astype(np.int64)
    Wt = acc_array(g, blob, prim.attributes.WEIGHTS_0)
    Wt = Wt / np.maximum(Wt.sum(axis=1, keepdims=True), 1e-9)
    idx = acc_array(g, blob, prim.indices).ravel().astype(np.int64)

    M = np.array([worlds[joints[j]] @ ibm[j] for j in range(len(joints))])
    out = np.zeros_like(P)
    for slot in range(J.shape[1]):
        for j in range(len(joints)):
            sel = J[:, slot] == j
            if not sel.any():
                continue
            out[sel] += Wt[sel, slot:slot + 1] * (P[sel] @ M[j][:3, :3].T + M[j][:3, 3])
    return out, idx


def write_plain(out_path, P, idx, name="baked"):
    tri = idx.reshape(-1, 3)
    e1 = P[tri[:, 1]] - P[tri[:, 0]]
    e2 = P[tri[:, 2]] - P[tri[:, 0]]
    fn = np.cross(e1, e2)
    N = np.zeros_like(P)
    for k in range(3):
        np.add.at(N, tri[:, k], fn)
    ln = np.linalg.norm(N, axis=1, keepdims=True)
    N = N / np.maximum(ln, 1e-12)

    pos = P.astype(np.float32).tobytes()
    nrm = N.astype(np.float32).tobytes()
    ind = idx.astype(np.uint32).tobytes()
    pad = lambda b: b + b"\x00" * ((4 - len(b) % 4) % 4)
    pos, nrm, ind = pad(pos), pad(nrm), pad(ind)
    blob = pos + nrm + ind
    o1, o2, o3 = 0, len(pos), len(pos) + len(nrm)

    g = GLTF2()
    g.scenes = [Scene(nodes=[0])]
    g.nodes = [Node(name=name, mesh=0)]
    g.meshes = [Mesh(name=name, primitives=[Primitive(
        attributes=Attributes(POSITION=0, NORMAL=1), indices=2)])]
    g.accessors = [
        Accessor(bufferView=0, componentType=COMP_FLOAT, count=len(P), type="VEC3",
                 min=P.min(0).tolist(), max=P.max(0).tolist()),
        Accessor(bufferView=1, componentType=COMP_FLOAT, count=len(P), type="VEC3"),
        Accessor(bufferView=2, componentType=COMP_UINT, count=len(idx), type="SCALAR"),
    ]
    g.bufferViews = [
        BufferView(buffer=0, byteOffset=o1, byteLength=len(pos), target=ARRAY_BUFFER),
        BufferView(buffer=0, byteOffset=o2, byteLength=len(nrm), target=ARRAY_BUFFER),
        BufferView(buffer=0, byteOffset=o3, byteLength=len(ind), target=ELEMENT_ARRAY_BUFFER),
    ]
    g.buffers = [Buffer(byteLength=len(blob))]
    g.set_binary_blob(blob)
    g.save_binary(out_path)


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return
    if sys.argv[1] == "--batch":
        indir, outdir = sys.argv[2], sys.argv[3]
        limit = int(sys.argv[4]) if len(sys.argv) > 4 else 0
        os.makedirs(outdir, exist_ok=True)
        files = [f for f in sorted(os.listdir(indir)) if f.endswith(".glb")]
        files.sort(key=lambda f: -os.path.getsize(os.path.join(indir, f)))
        if limit:
            files = files[:limit]
        ok = 0
        for f in files:
            try:
                g = GLTF2().load(os.path.join(indir, f))
                P, idx = bake(g, read_bin(g))
                write_plain(os.path.join(outdir, f), P, idx, f[:-4])
                ok += 1
            except Exception as e:
                print("  跳过", f, e)
        print("烘焙 %d / %d -> %s" % (ok, len(files), outdir))
        return
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    anim_name, anim_t = None, 0.0
    for i, a in enumerate(sys.argv):
        if a == "--anim":
            anim_name = sys.argv[i + 1]
        if a == "--time":
            anim_t = float(sys.argv[i + 1])
    src, dst = args[0], args[1]
    g = GLTF2().load(src)
    blob = read_bin(g)
    if anim_name:
        k = apply_animation(g, blob, anim_name, anim_t)
        print("  应用动画 %s @ %.2fs，通道 %d 条" % (anim_name, anim_t, k))
    P, idx = bake(g, blob)
    write_plain(dst, P, idx, os.path.splitext(os.path.basename(src))[0])
    e = P.max(0) - P.min(0)
    print("烘焙完成 %s  尺寸 X=%.3f Y=%.3f Z=%.3f" % (dst, e[0], e[1], e[2]))


if __name__ == "__main__":
    main()
