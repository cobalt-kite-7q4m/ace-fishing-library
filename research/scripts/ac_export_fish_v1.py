# -*- coding: utf-8 -*-
"""Ace Fishing 鱼模型导出器：Unity 4/5 的 feb_fi_*.unity3d -> GLB（网格+骨骼+蒙皮+动画+贴图）。

用法:
    python ac_export_fish.py <bundle或目录> [输出目录]

坐标处理：Unity 左手系 -> glTF 右手系（Z 取反、绕序反转、骨骼与 bindpose 同步变换）。
"""
import math
import os
import struct
import sys

import numpy as np
import UnityPy
from pygltflib import (
    GLTF2, Scene, Node, Mesh, Primitive, Attributes, Accessor, Buffer, BufferView,
    Skin, Material, Texture, Image, Sampler, Animation, AnimationSampler, AnimationChannel,
    PbrMetallicRoughness, TextureInfo,
)

# 通道语义: 0=Vertex 1=Normal 2=Color 3=UV0 4=UV1 5=Tangent
CH_VERTEX, CH_NORMAL, CH_UV0 = 0, 1, 3
COMP_FLOAT = 5126
COMP_UBYTE = 5121
COMP_USHORT = 5123
COMP_UINT = 5125


# ---------- 顶点流解码 ----------
def decode_vertices(mesh):
    vd = mesh.m_VertexData
    data = bytes(vd.m_DataSize)
    n = vd.m_VertexCount
    streams = vd.m_Streams or []
    pos = np.zeros((n, 3), dtype=np.float32)
    nrm = np.zeros((n, 3), dtype=np.float32)
    uv = np.zeros((n, 2), dtype=np.float32)
    have_uv = False
    have_nrm = False
    for sem_i, ch in enumerate(vd.m_Channels or []):
        sem = getattr(ch, "stream", None)
        off = getattr(ch, "offset", None)
        dim = getattr(ch, "dimension", None)
        fmt = getattr(ch, "format", None)
        # Unity 4 的 ChannelInfo 没有 semantic 字段，语义 = 数组下标（0顶点 1法线 2色 3UV 4UV2 5切线）
        cnt = getattr(ch, "semantic", sem_i)
        if sem is None or not dim or dim == 0:
            continue
        if sem >= len(streams):
            continue
        st = streams[sem]
        stride = st.stride
        base = st.offset
        if fmt != 0 or stride == 0:
            continue  # 只支持 float32
        for i in range(n):
            o = base + i * stride + off
            vals = struct.unpack_from("<%df" % dim, data, o)
            if cnt == CH_VERTEX:
                pos[i] = vals[:3]
            elif cnt == CH_NORMAL and dim >= 3:
                nrm[i] = vals[:3]
                have_nrm = True
            elif cnt == CH_UV0 and dim >= 2:
                uv[i] = vals[:2]
                have_uv = True
    return pos, (nrm if have_nrm else None), (uv if have_uv else None)


def decode_indices(mesh):
    ib = mesh.m_IndexBuffer
    if ib is None:
        return None
    raw = bytes(ib)
    sub = mesh.m_SubMeshes or []
    total = sum(s.indexCount for s in sub)
    if len(raw) >= total * 4 and getattr(mesh, "m_IndexFormat", 0) == 1:
        idx = np.frombuffer(raw[: total * 4], dtype="<u4").astype(np.uint32)
    else:
        idx = np.frombuffer(raw[: total * 2], dtype="<u2").astype(np.uint32)
    return idx


# ---------- 骨骼 ----------
def collect_transforms(env):
    by_path = {}
    for o in env.objects:
        if o.type.name != "Transform":
            continue
        try:
            t = o.read()
        except Exception:
            continue
        go = getattr(t, "m_GameObject", None)
        name = ""
        if go is not None:
            try:
                name = getattr(go.read(), "m_Name", "") or ""
            except Exception:
                name = ""
        lp = getattr(t, "m_LocalPosition", None)
        lr = getattr(t, "m_LocalRotation", None)
        ls = getattr(t, "m_LocalScale", None)
        fa = getattr(t, "m_Father", None)
        rec = {
            "name": name,
            "t": (getattr(lp, "x", 0.0), getattr(lp, "y", 0.0), getattr(lp, "z", 0.0)),
            "r": (getattr(lr, "x", 0.0), getattr(lr, "y", 0.0),
                  getattr(lr, "z", 0.0), getattr(lr, "w", 1.0)),
            "s": (getattr(ls, "x", 1.0), getattr(ls, "y", 1.0), getattr(ls, "z", 1.0)),
            "father": getattr(fa, "m_PathID", 0) if fa else 0,
            "path_id": o.path_id,
        }
        by_path[o.path_id] = rec
    return by_path


def unity_world(by_path, pid, use_scale=True):
    """Unity 空间里某 Transform 的世界矩阵（含全部祖先）。"""
    chain = []
    cur = pid
    while cur:
        chain.append(cur)
        cur = by_path[cur]["father"]
    out = np.eye(4)
    for k in reversed(chain):
        r = by_path[k]
        t = np.array(r["t"], dtype=np.float64)
        x, y, z, w = r["r"]
        R = np.array([
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
        m = np.eye(4)
        m[:3, :3] = R @ np.diag(r["s"]) if use_scale else R
        m[:3, 3] = t
        out = out @ m
    return out


def flip_np(m):
    """F * M * F, F = diag(1,1,-1)（numpy 版）"""
    out = m.copy()
    out[0, 2] *= -1
    out[1, 2] *= -1
    out[2, 0] *= -1
    out[2, 1] *= -1
    out[2, 3] *= -1
    out[3, 2] *= -1
    return out


def collect_bones(env, smr, by_path=None):
    """返回 (nodes, parents, joint_idx, smr_world)。

    nodes:  [(name, trs)]  包含骨骼**及其全部祖先**（祖先可能不在 SMR.m_Bones 里，
            但必须导出，否则父链被截断、世界矩阵与 bindpose 对不上）
    parents: 每个节点的父节点下标（-1 表示根）
    joint_idx: SMR.m_Bones 顺序对应的 nodes 下标，用于 glTF joints 与 JOINTS_0 索引
    smr_world: SMR 节点的 Unity 世界矩阵（网格节点要带上它，鱼的朝向才对）
    """
    if by_path is None:
        by_path = collect_transforms(env)
    bone_ids = [getattr(p, "m_PathID", None) for p in (getattr(smr, "m_Bones", None) or [])]
    bone_ids = [pid for pid in bone_ids if pid in by_path]
    if not bone_ids:
        bone_ids = list(by_path.keys())

    nodes = []
    node_of = {}

    def add(pid):
        if pid in node_of or pid not in by_path:
            return
        fa = by_path[pid]["father"]
        if fa and fa != pid and fa in by_path:
            add(fa)
        r = by_path[pid]
        nodes.append({"name": r["name"] or ("node%d" % r["path_id"]),
                      "trs": (r["t"], r["r"], r["s"]), "id": pid})
        node_of[pid] = len(nodes) - 1

    for pid in bone_ids:
        add(pid)

    parents = []
    for nd in nodes:
        fa = by_path[nd["id"]]["father"]
        parents.append(node_of.get(fa, -1) if fa else -1)

    joint_idx = [node_of[pid] for pid in bone_ids]

    # SMR 所在 Transform 的世界矩阵（通过 GameObject 反查）
    smr_world = None
    try:
        go_id = smr.m_GameObject.m_PathID
        for o in env.objects:
            if o.type.name != "Transform":
                continue
            t = o.read()
            if t.m_GameObject is not None and t.m_GameObject.m_PathID == go_id:
                smr_world = unity_world(by_path, o.path_id)
                break
    except Exception:
        smr_world = None

    return [(nd["name"], nd["trs"]) for nd in nodes], parents, joint_idx, smr_world


def mat_to_quat(R):
    """旋转矩阵 -> 四元数 (x,y,z,w)"""
    tr = R[0, 0] + R[1, 1] + R[2, 2]
    if tr > 0:
        s = math.sqrt(tr + 1.0) * 2
        w = 0.25 * s
        x = (R[2, 1] - R[1, 2]) / s
        y = (R[0, 2] - R[2, 0]) / s
        z = (R[1, 0] - R[0, 1]) / s
    elif R[0, 0] > R[1, 1] and R[0, 0] > R[2, 2]:
        s = math.sqrt(1.0 + R[0, 0] - R[1, 1] - R[2, 2]) * 2
        w = (R[2, 1] - R[1, 2]) / s
        x = 0.25 * s
        y = (R[0, 1] + R[1, 0]) / s
        z = (R[0, 2] + R[2, 0]) / s
    elif R[1, 1] > R[2, 2]:
        s = math.sqrt(1.0 + R[1, 1] - R[0, 0] - R[2, 2]) * 2
        w = (R[0, 2] - R[2, 0]) / s
        x = (R[0, 1] + R[1, 0]) / s
        y = 0.25 * s
        z = (R[1, 2] + R[2, 1]) / s
    else:
        s = math.sqrt(1.0 + R[2, 2] - R[0, 0] - R[1, 1]) * 2
        w = (R[1, 0] - R[0, 1]) / s
        x = (R[0, 2] + R[2, 0]) / s
        y = (R[1, 2] + R[2, 1]) / s
        z = 0.25 * s
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    return (x / n, y / n, z / n, w / n)


def trs_matrix(t, q, s):
    x, y, z, w = q
    R = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    M = np.eye(4)
    M[:3, :3] = R @ np.diag(s)
    M[:3, 3] = t
    return M


def decompose_trs(M):
    t = M[:3, 3].copy()
    R3 = M[:3, :3]
    sx = np.linalg.norm(R3[:, 0])
    sy = np.linalg.norm(R3[:, 1])
    sz = np.linalg.norm(R3[:, 2])
    for v in (sx, sy, sz):
        if v < 1e-8:
            v = 1.0
    R = R3 @ np.diag([1.0 / sx, 1.0 / sy, 1.0 / sz])
    if np.linalg.det(R) < 0:
        R[:, 2] *= -1
        sz *= -1
    q = mat_to_quat(R)
    return (float(t[0]), float(t[1]), float(t[2])), q, (float(sx), float(sy), float(sz))


def flip_trs(trs):
    t, r, s = trs
    return ((t[0], t[1], -t[2]), (-r[0], -r[1], r[2], r[3]), s)


def flip_mat4(m):
    """F * M * F, F = diag(1,1,-1)。UnityPy 的元素名是 e<row><col>（e00..e33）"""
    e = [[getattr(m, "e%d%d" % (i, j), 0.0) for j in range(4)] for i in range(4)]
    for i in range(4):
        for j in range(4):
            if (i == 2) ^ (j == 2):
                e[i][j] = -e[i][j]
    return e


# ---------- 动画曲线 ----------
def sample_curve(curve, times):
    keys = list(getattr(curve, "m_Curve", None) or [])
    if not keys:
        return None
    kt = [k.time for k in keys]
    kv = [k.value for k in keys]

    def comp(v):
        if hasattr(v, "w"):
            return np.array([v.x, v.y, v.z, v.w], dtype=np.float64)
        if hasattr(v, "z"):
            return np.array([v.x, v.y, v.z], dtype=np.float64)
        return np.array([v.x], dtype=np.float64)

    vals = [comp(v) for v in kv]
    out = []
    for t in times:
        if t <= kt[0]:
            out.append(vals[0]); continue
        if t >= kt[-1]:
            out.append(vals[-1]); continue
        i = 0
        while i + 1 < len(kt) and kt[i + 1] < t:
            i += 1
        span = kt[i + 1] - kt[i]
        a = 0.0 if span <= 0 else (t - kt[i]) / span
        v = vals[i] * (1 - a) + vals[i + 1] * a
        if v.size == 4:
            n = np.linalg.norm(v)
            if n > 0:
                v = v / n
        out.append(v)
    return np.array(out, dtype=np.float32)


# ---------- glTF 构建 ----------
class GltfBuilder:
    def __init__(self):
        self.blob = bytearray()
        self.bviews = []
        self.accessors = []
        self.g = GLTF2()

    def _align(self):
        while len(self.blob) % 4:
            self.blob.append(0)

    def add(self, arr, comp_type, type_str, target=None, with_minmax=False):
        self._align()
        off = len(self.blob)
        raw = np.asarray(arr, dtype={
            COMP_FLOAT: np.float32, COMP_UBYTE: np.uint8,
            COMP_USHORT: np.uint16, COMP_UINT: np.uint32}[comp_type]).tobytes()
        self.blob.extend(raw)
        bv = len(self.bviews)
        self.bviews.append(BufferView(buffer=0, byteOffset=off, byteLength=len(raw),
                                      target=target))
        n = len(arr)
        acc = Accessor(bufferView=bv, componentType=comp_type, count=n, type=type_str)
        if with_minmax:
            a = np.asarray(arr, dtype=np.float32)
            if a.ndim == 1:
                a = a.reshape(-1, 1)
            acc.min = [float(x) for x in a.min(axis=0)]
            acc.max = [float(x) for x in a.max(axis=0)]
        self.accessors.append(acc)
        return len(self.accessors) - 1

    def add_bytes(self, raw, mime=None):
        self._align()
        off = len(self.blob)
        self.blob.extend(raw)
        self.bviews.append(BufferView(buffer=0, byteOffset=off, byteLength=len(raw)))
        return len(self.bviews) - 1

    def save(self, path):
        self.g.buffers = [Buffer(byteLength=len(self.blob))]
        self.g.bufferViews = self.bviews
        self.g.accessors = self.accessors
        self.g.set_binary_blob(bytes(self.blob))
        self.g.scene = 0
        self.g.scenes = [Scene(nodes=[0])] if not self.g.scenes else self.g.scenes
        self.g.save_binary(path)


def export_bundle(src, outdir):
    env = UnityPy.load(src)
    mesh = None
    smr = None
    mrs = []
    clips = []
    tex = None
    for o in env.objects:
        t = o.type.name
        try:
            if t == "Mesh" and mesh is None:
                mesh = o.read()
            elif t == "SkinnedMeshRenderer" and smr is None:
                smr = o.read()
            elif t == "AnimationClip":
                clips.append(o.read())
            elif t == "Texture2D" and tex is None:
                tex = o
        except Exception:
            continue

    name = getattr(mesh, "m_Name", "") or os.path.splitext(os.path.basename(src))[0]
    if smr is None and mesh is None:
        return None, "无网格"

    src_mesh = getattr(smr, "m_Mesh", None)
    if smr is not None and src_mesh is not None:
        try:
            mesh = src_mesh.read()
        except Exception:
            pass

    pos, nrm, uv = decode_vertices(mesh)
    idx = decode_indices(mesh)
    pos = pos.astype(np.float32)
    pos[:, 2] *= -1.0
    if nrm is not None:
        nrm = nrm.astype(np.float32)
        nrm[:, 2] *= -1.0
    if idx is not None and len(idx) % 3 == 0:
        idx = idx.reshape(-1, 3)[:, ::-1].reshape(-1)

    b = GltfBuilder()
    a_pos = b.add(pos, COMP_FLOAT, "VEC3", target=34962, with_minmax=True)
    a_nrm = b.add(nrm, COMP_FLOAT, "VEC3", target=34962) if nrm is not None else None
    a_uv = b.add(uv, COMP_FLOAT, "VEC2", target=34962) if uv is not None else None
    a_idx = b.add(idx, COMP_UINT, "SCALAR", target=34963) if idx is not None else None

    joints = weights = None
    bone_nodes = []
    skin_idx = None
    root_children = []
    mesh_node_matrix = None

    if smr is not None:
        entries, parents, joint_idx, smr_world = collect_bones(env, smr)
        if smr_world is not None:
            # 网格节点必须带 SMR 的世界变换（F·S·F），否则鱼的朝向和蒙皮全错
            mg = flip_np(smr_world)
            mesh_node_matrix = [float(mg[j][i]) for i in range(4) for j in range(4)]
        skin = getattr(mesh, "m_Skin", None) or []
        bind = getattr(mesh, "m_BindPose", None) or []
        n = len(pos)
        J = np.zeros((n, 4), dtype=np.uint8)
        W = np.zeros((n, 4), dtype=np.float32)
        for i in range(min(n, len(skin))):
            bw = skin[i]
            J[i] = [getattr(bw, "boneIndex_0_", 0), getattr(bw, "boneIndex_1_", 0),
                    getattr(bw, "boneIndex_2_", 0), getattr(bw, "boneIndex_3_", 0)]
            W[i] = [getattr(bw, "weight_0_", 0.0), getattr(bw, "weight_1_", 0.0),
                    getattr(bw, "weight_2_", 0.0), getattr(bw, "weight_3_", 0.0)]
        ssum = W.sum(axis=1, keepdims=True)
        W = np.where(ssum > 0, W / np.maximum(ssum, 1e-6), W)
        joints = b.add(J, COMP_UBYTE, "VEC4", target=34962)
        weights = b.add(W, COMP_FLOAT, "VEC4", target=34962)

        # 骨骼 rest 用存储层级（flip 后）；IBM 不信 m_BindPose（存档姿势与绑定姿势
        # 不一致时会整体糊掉），直接用本树的世界矩阵求逆 —— rest 恒等于原始几何
        worlds = {}
        for i, (bn, trs) in enumerate(entries):
            p = parents[i]
            pw = worlds[p] if (p >= 0 and p in worlds) else np.eye(4)
            t, r, s = flip_trs(trs)
            worlds[i] = pw @ trs_matrix(t, r, s)

        ibm = []
        for i in joint_idx:
            Wg = worlds[i]
            Ig = np.linalg.inv(Wg)
            ibm.extend(float(Ig[j][i2]) for i2 in range(4) for j in range(4))  # 列主序
        a_ibm = b.add(ibm, COMP_FLOAT, "MAT4") if ibm else None

        node_of = {}
        for i, (bn, trs) in enumerate(entries):
            t, r, s = flip_trs(trs)
            nd = Node(name=bn or ("node%d" % i), translation=list(t),
                      rotation=list(r), scale=list(s))
            b.g.nodes.append(nd)
            node_of[i] = len(b.g.nodes) - 1
        for i, _ in enumerate(entries):
            p = parents[i]
            if p >= 0 and p != i and p in node_of:
                b.g.nodes[node_of[p]].children.append(node_of[i])
            else:
                root_children.append(node_of[i])
        if a_ibm is not None:
            skin_idx = len(b.g.skins)
            b.g.skins.append(Skin(joints=[node_of[i] for i in joint_idx],
                                  inverseBindMatrices=a_ibm))

    mat_idx = None
    if tex is not None:
        try:
            img = tex.read().image
            import io
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            png = buf.getvalue()
            bv = b.add_bytes(png)
            img_idx = len(b.g.images)
            b.g.images.append(Image(bufferView=bv, mimeType="image/png"))
            b.g.samplers = [Sampler(magFilter=9729, minFilter=9987,
                                    wrapS=10497, wrapT=10497)]
            t_idx = len(b.g.textures)
            b.g.textures.append(Texture(sampler=0, source=img_idx))
            mat_idx = len(b.g.materials)
            b.g.materials.append(Material(
                name=name,
                pbrMetallicRoughness=PbrMetallicRoughness(
                    baseColorTexture=TextureInfo(index=t_idx),
                    metallicFactor=0.0, roughnessFactor=0.85)))
        except Exception as e:
            print("    [贴图失败]", e)

    attrs = Attributes(POSITION=a_pos)
    if a_nrm is not None:
        attrs.NORMAL = a_nrm
    if a_uv is not None:
        attrs.TEXCOORD_0 = a_uv
    if joints is not None:
        attrs.JOINTS_0 = joints
        attrs.WEIGHTS_0 = weights
    prim = Primitive(attributes=attrs, indices=a_idx, material=mat_idx)
    m_idx = len(b.g.meshes)
    b.g.meshes.append(Mesh(name=name, primitives=[prim]))

    mesh_node = len(b.g.nodes)
    b.g.nodes.append(Node(name=name, mesh=m_idx, skin=skin_idx,
                          matrix=mesh_node_matrix))
    root = len(b.g.nodes)
    b.g.nodes.append(Node(name="root", children=root_children + [mesh_node]))
    b.g.scenes = [Scene(nodes=[root])]

    # 动画
    bone_by_name = {}
    for i, nd in enumerate(b.g.nodes):
        if nd.name:
            bone_by_name.setdefault(nd.name, i)
    for clip in clips:
        cname = getattr(clip, "m_Name", "") or "clip"
        rate = getattr(clip, "m_SampleRate", 30.0) or 30.0
        dur = 1.0
        mc = getattr(clip, "m_MuscleClip", None)
        if mc is not None:
            dur = getattr(mc, "m_StopTime", 1.0) or 1.0
        nframes = max(2, int(round(dur * rate)))
        times = np.linspace(0.0, dur, nframes, dtype=np.float32)
        a_time = b.add(times, COMP_FLOAT, "SCALAR", with_minmax=True)
        chans = []
        samplers = []
        groups = [("m_PositionCurves", "translation"),
                  ("m_RotationCurves", "rotation"),
                  ("m_ScaleCurves", "scale")]
        for field, path in groups:
            for cc in (getattr(clip, field, None) or []):
                p = getattr(cc, "path", "") or ""
                leaf = p.split("/")[-1]
                node = bone_by_name.get(leaf, bone_by_name.get(p))
                if node is None:
                    continue
                arr = sample_curve(cc.curve, times)
                if arr is None:
                    continue
                if path == "rotation":
                    if arr.shape[1] == 4:
                        arr = np.stack([-arr[:, 0], -arr[:, 1], arr[:, 2], arr[:, 3]], axis=1)
                    tstr = "VEC4"
                elif path == "translation":
                    if arr.shape[1] == 3:
                        arr = np.stack([arr[:, 0], arr[:, 1], -arr[:, 2]], axis=1)
                    tstr = "VEC3"
                else:
                    tstr = "VEC3" if arr.shape[1] == 3 else "SCALAR"
                a_val = b.add(arr.astype(np.float32), COMP_FLOAT, tstr)
                samplers.append(AnimationSampler(input=a_time, output=a_val,
                                                 interpolation="LINEAR"))
                chans.append(AnimationChannel(sampler=len(samplers) - 1,
                                              target={"node": node, "path": path}))
        if chans:
            b.g.animations.append(Animation(name=cname, samplers=samplers, channels=chans))

    os.makedirs(outdir, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in name)
    out = os.path.join(outdir, safe + ".glb")
    b.save(out)
    info = "%s: 顶点%d 三角%d 骨骼%d 动画%d" % (
        name, len(pos), (len(idx) // 3) if idx is not None else 0,
        len(b.g.skins[0].joints) if b.g.skins else 0, len(b.g.animations))
    return out, info


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    src = sys.argv[1]
    outdir = sys.argv[2] if len(sys.argv) > 2 else r"D:\GameRip\acefishing\build\fish_glb"
    files = []
    if os.path.isdir(src):
        for fn in sorted(os.listdir(src)):
            if fn.endswith(".unity3d"):
                files.append(os.path.join(src, fn))
    else:
        files = [src]
    ok = 0
    for f in files:
        try:
            out, info = export_bundle(f, outdir)
            print(("  OK   " if out else "  SKIP ") + info)
            if out:
                ok += 1
        except Exception as e:
            import traceback
            print("  FAIL %s: %s" % (os.path.basename(f), e))
            traceback.print_exc()
    print("\n导出成功 %d / %d -> %s" % (ok, len(files), outdir))


if __name__ == "__main__":
    main()
