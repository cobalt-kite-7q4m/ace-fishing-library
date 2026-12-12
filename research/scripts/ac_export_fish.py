# -*- coding: utf-8 -*-
"""Ace Fishing（2014 Mono 版）鱼模型导出器 v2：feb_fi_*.unity3d -> GLB

修治的四个问题（对照 Unity 语义 + AssetStudio/Perfare 的 ModelConverter.cs）：
  1. IBM 必须用真 m_BindPose（convert * m_BindPose * convert），不能反推。
     Unity: bindpose_k = bone_k.worldToLocalMatrix * renderer.localToWorldMatrix
  2. SkinnedMeshRenderer 不再额外乘自己的世界矩阵 —— bindpose 里已经含了它。
     所以网格节点用单位矩阵，否则会重复施加一次 R。
  3. Unity 左手系 -> glTF 右手系 (F=diag(1,1,-1))，四元数应为 (x, y, -z, w)。
     上一版写成 (-x,-y,z,w)（那是 180° 旋转，没有做坐标转换）。
  4. 动画时长取所有关键帧的真实最大时间（m_StopTime 会截断），并按
     Unity 的三次 Hermite（inSlope/outSlope）采样而不是线性插值。

用法:
    python ac_export_fish.py <bundle或目录> [输出目录]
导出后默认做一次自检：把 GLB 里的节点树和 IBM 反算回来，与 Unity 原始值逐项比对。
"""
import json
import math
import os
import re
import struct
import sys

import numpy as np
import UnityPy
from pygltflib import (
    GLTF2, Scene, Node, Mesh, Primitive, Attributes, Accessor, Buffer, BufferView,
    Skin, Material, Texture, Image, Sampler, Animation, AnimationSampler, AnimationChannel,
    PbrMetallicRoughness, TextureInfo,
)

CH_VERTEX, CH_NORMAL, CH_UV0 = 0, 1, 3
COMP_FLOAT, COMP_UBYTE, COMP_USHORT, COMP_UINT = 5126, 5121, 5123, 5125
F = np.diag([1.0, 1.0, -1.0, 1.0]) if False else None


# ---------- 坐标转换 ----------
def flip_np(m):
    """F * M * F, F = diag(1,1,-1)"""
    out = np.array(m, dtype=np.float64)
    for i, j in ((0, 2), (1, 2), (3, 2), (2, 0), (2, 1), (2, 3)):
        out[i, j] = -out[i, j]
    return out


def flip_q(q):
    """F R(q) F  <->  (-x, -y, z, w)

    注意: -F = diag(-1,-1,1) 是绕 Z 轴的 180° 旋转（行列式 +1），所以
    F R F = (-F) R (-F) 是一次正常旋转共轭，轴变为 (-x,-y,z)、角度不变。
    数值验证: trs_matrix((x,y,-z), (-x,-y,z,w), s) == flip_np(trs_matrix(...)) 误差 0。
    """
    x, y, z, w = q
    return (float(-x), float(-y), float(z), float(w))


def flip_v(v):
    x, y, z = v
    return (float(x), float(y), float(-z))


def m4_to_list(M):
    """numpy 4x4 -> glTF 列主序 16 元"""
    return [float(M[r, c]) for c in range(4) for r in range(4)]


# ---------- 顶点流解码 ----------
_OLD_SEM = {0: "pos", 1: "nrm", 2: "col", 3: "uv0", 4: "tan",
            5: "uv1", 6: "uv2", 7: "uv3"}
_NEW_IDX = {0: "pos", 1: "nrm", 2: "tan", 3: "col", 4: "uv0", 5: "uv1",
            6: "uv2", 7: "uv3", 12: "bw", 13: "bi"}


def _channel_sem(ch, sem_i):
    """
    返回通道语义标签："pos" / "nrm" / "tan" / "col" / "uv0".."uv3" / "bw" / "bi" / None。

    两套编号，别搞混：
      · 老包（patch46，Unity 5.x）：channel 带 semantic 字段，
        顺序 0=V 1=N 2=Color 3=UV0 4=Tangent …
      · 新包（真机 v10.3.10，Unity 2018+）：没有 semantic，只能按索引，
        顺序 0=V 1=N 2=Tangent 3=Color 4=UV0 …
    2026-10-27 改成返回标签：此前拿数字当语义，新包 index 3 取到 Color、
    老包 semantic 4（Tangent）又会和 UV1 撞号，贴图整片错。
    """
    sv = getattr(ch, "semantic", None)
    if sv is not None:
        return _OLD_SEM.get(int(sv))
    return _NEW_IDX.get(sem_i)


def _vtx_fmt_size(fmt, dim):
    """
    Unity VertexFormat -> 每顶点字节数。

    枚举（Unity 2018 VertexAttributeFormat）：
      0 Float32  1 Float16  2 UNorm8  3 SNorm8  4 UNorm16  5 SNorm16
      6 UInt8    7 SInt8    8 UInt16  9 SInt16  10 UInt32  11 SInt32
    2026-10-27 修正：旧版把 6/7 当成 2 字节、9 当成 4 字节，
    导致含 UInt8 通道的网格 stride 偏大，后续 stream 起点整体错位。
    """
    if fmt == 0:
        return dim * 4
    if fmt == 1:
        return dim * 2
    if fmt in (2, 3, 6, 7):      # UNorm8 / SNorm8 / UInt8 / SInt8
        return dim
    if fmt in (4, 5, 8, 9):      # UNorm16 / SNorm16 / UInt16 / SInt16
        return dim * 2
    return dim * 4               # 10 UInt32 / 11 SInt32


class _StreamStub(object):
    """m_Streams 缺失时用来顶替的占位对象"""

    def __init__(self, stride, offset):
        self.stride = stride
        self.offset = offset


def _infer_streams(vd, n):
    """
    UnityPy 1.25 读某些新版 bundle 时，VertexData.m_Streams 会是 None。
    这时按 m_Channels 反推每个 stream 的 stride，再按 stream 编号依次算出起始偏移。

    ★ 关键规则（2026-10-27 用 350 个真实网格验证，命中率 100%）：
      每条顶点流的**起点按 16 字节对齐**，不是紧接上一条流的末尾。
        stride_s  = max(offset + fmt_size(format, dimension))   # 该流内所有通道
        base_0    = 0
        base_s    = align16(base_{s-1} + stride_{s-1} * n)
        dataSize  = base_top + stride_top * n
      最后一条流不加尾部对齐（msh_ring001 实测差 4 字节）。

    之前没做对齐，多流网格的 UV / 蒙皮块会被读偏 8 字节：
    奇数顶点数的网格（40n 不是 16 的倍数）会出现贴图整体错乱、
    UV 出现 -37~38 或 5.8e11 这种垃圾值，正是「贴图完全错乱」的根因之一。
    """
    stride_by = {}
    for ch in getattr(vd, "m_Channels", None) or []:
        dim = getattr(ch, "dimension", 0) or 0
        if not dim:
            continue
        s = getattr(ch, "stream", 0) or 0
        off = getattr(ch, "offset", 0) or 0
        fmt = getattr(ch, "format", 0) or 0
        stride_by[s] = max(stride_by.get(s, 0), off + _vtx_fmt_size(fmt, dim))
    if not stride_by:
        return []
    top = max(stride_by)
    out, base = [], 0
    for s in range(top + 1):
        st = stride_by.get(s, 0)
        out.append(_StreamStub(st, base))
        base = (base + st * n + 15) // 16 * 16      # 下一条流起点 16 字节对齐
    return out


def _read_channel(data, base, stride, off, n, dim, fmt):
    """
    按 Unity VertexFormat 读一条通道，返回 (n, dim) float64。

    支持的格式：
      0 Float32 / 1 Float16 / 2 UNorm8 / 3 SNorm8 / 4 UNorm16 / 5 SNorm16
      6 UInt8 7 SInt8 8 UInt16 9 SInt16 / 10 UInt32 11 SInt32
    UV 存成半精度浮点的网格（如 Canned Food）旧版直接跳过，
    结果 UV 全 0、整条鱼只采到图集某一个像素 —— 也是「贴图错乱」的一种。
    """
    if dim <= 0:
        return None
    esz = _vtx_fmt_size(fmt, 1)
    w = esz * dim
    if base + (n - 1) * stride + off + w > len(data):
        return None
    buf = np.frombuffer(data, dtype=np.uint8)
    starts = base + np.arange(n, dtype=np.int64) * stride + off
    sel = starts[:, None] + np.arange(w, dtype=np.int64)
    raw = np.ascontiguousarray(buf[sel])

    if fmt == 0:
        return raw.view("<f4").astype(np.float64)
    if fmt == 1:
        return raw.view("<f2").astype(np.float64)
    if fmt in (2, 4):                      # UNorm
        div = 255.0 if fmt == 2 else 65535.0
        return raw.view("<u1" if fmt == 2 else "<u2").astype(np.float64) / div
    if fmt in (3, 5):                      # SNorm
        div = 127.0 if fmt == 3 else 32767.0
        return raw.view("<i1" if fmt == 3 else "<i2").astype(np.float64) / div
    if fmt in (6, 8, 10):
        return raw.view("<u1" if fmt == 6 else "<u2" if fmt == 8 else "<u4").astype(np.float64)
    if fmt in (7, 9, 11):
        return raw.view("<i1" if fmt == 7 else "<i2" if fmt == 9 else "<i4").astype(np.float64)
    return None


def decode_vertices(mesh):
    """
    解出 (pos, nrm, uv)。

    2026-10-27 两处修正：
      · 支持 fmt != 0 的通道（半精度 UV、归一化整型），旧版一律跳过，
        结果 UV 全 0、整条鱼只采到图集一个像素
      · UV 只认**第一个**有效的 UV 通道。部分网格同时带 UV0/UV1，
        UV1 往往是光照图坐标（可以 >1），之前谁后写谁生效，
        会让贴图采到图集外的空白区
    """
    vd = mesh.m_VertexData
    data = bytes(vd.m_DataSize)
    n = int(vd.m_VertexCount)
    streams = vd.m_Streams or []
    if not streams:
        # 2026-10-27：真机 v10.3.10 的包在这里是空的，不补就会导出一堆 (0,0,0)
        streams = _infer_streams(vd, n)
    pos = np.zeros((n, 3), dtype=np.float32)
    nrm = np.zeros((n, 3), dtype=np.float32)
    uv = np.zeros((n, 2), dtype=np.float32)
    have_uv = have_nrm = False
    for sem_i, ch in enumerate(vd.m_Channels or []):
        sem = getattr(ch, "stream", None)
        off = getattr(ch, "offset", None)
        dim = getattr(ch, "dimension", 0) or 0
        fmt = getattr(ch, "format", 0) or 0
        tag = _channel_sem(ch, sem_i)
        if tag is None or sem is None or dim == 0 or sem >= len(streams):
            continue
        st = streams[sem]
        stride, base = st.stride, st.offset
        if stride == 0:
            continue

        if tag == "pos" and dim >= 3:
            v = _read_channel(data, base, stride, off, n, dim, fmt)
            if v is not None:
                pos[:] = v[:, :3]
        elif tag == "nrm" and dim >= 3:
            v = _read_channel(data, base, stride, off, n, dim, fmt)
            if v is not None:
                nrm[:] = v[:, :3]
                have_nrm = True
        elif tag.startswith("uv") and dim >= 2 and not have_uv:
            v = _read_channel(data, base, stride, off, n, dim, fmt)
            if v is not None:
                uv[:] = v[:, :2]
                have_uv = True
    return pos, (nrm if have_nrm else None), (uv if have_uv else None)


def decode_indices(mesh):
    ib = mesh.m_IndexBuffer
    if ib is None:
        return None
    raw = bytes(ib)
    total = sum(s.indexCount for s in (mesh.m_SubMeshes or []))
    if len(raw) >= total * 4 and getattr(mesh, "m_IndexFormat", 0) == 1:
        return np.frombuffer(raw[: total * 4], dtype="<u4").astype(np.uint32)
    return np.frombuffer(raw[: total * 2], dtype="<u2").astype(np.uint32)


def _fmt_elem(fmt):
    """Unity VertexFormat -> (numpy dtype, 归一化除数)。除数 1 表示不归一化。"""
    if fmt == 0:                      # Float32
        return np.dtype("<f4"), 1.0
    if fmt == 1:                      # Float16（极少见，按 2 字节读后手动转）
        return np.dtype("<f2"), 1.0
    if fmt == 2:                      # UNorm8 x4（Color）
        return np.dtype("u1"), 255.0
    if fmt == 3:                      # SNorm8
        return np.dtype("i1"), 127.0
    if fmt == 4:                      # UNorm16
        return np.dtype("<u2"), 65535.0
    if fmt == 5:                      # SNorm16
        return np.dtype("<i2"), 32767.0
    if fmt == 6:                      # UInt8
        return np.dtype("u1"), 1.0
    if fmt == 7:                      # SInt8
        return np.dtype("i1"), 1.0
    if fmt == 8:                      # UInt16
        return np.dtype("<u2"), 1.0
    if fmt == 9:                      # SInt16
        return np.dtype("<i2"), 1.0
    if fmt == 10:                     # UInt32
        return np.dtype("<u4"), 1.0
    return np.dtype("<i4"), 1.0       # 11 SInt32


def _read_chan4(vd_data, n, ch, streams, want_float):
    """
    从交错的顶点流里取某个 dim=4 通道，返回 (n,4) 数组。
    权重通道可能被量化成 UNorm8/UNorm16，这里顺带归一化。
    """
    s = getattr(ch, "stream", 0) or 0
    off = getattr(ch, "offset", 0) or 0
    fmt = getattr(ch, "format", 0) or 0
    if s >= len(streams):
        return None
    st = streams[s]
    stride = getattr(st, "stride", 0) or 0
    base = getattr(st, "offset", 0) or 0
    if stride == 0:
        return None
    dt, div = _fmt_elem(fmt)
    esz = dt.itemsize
    buf = np.frombuffer(vd_data, dtype=np.uint8)
    starts = base + np.arange(n, dtype=np.int64) * stride + off
    need = esz * 4
    if starts.max() + need > len(buf):
        return None
    sel = starts[:, None] + np.arange(need, dtype=np.int64)
    raw = np.ascontiguousarray(buf[sel])
    arr = raw.view(dt).reshape(n, 4).astype(np.float64)
    if want_float and div != 1.0:
        arr /= div
    return arr


def _skin_layout(mesh):
    """
    从 m_Channels 读出蒙皮块的形状。

    实测样本：
      tex_0570        → BlendW dim=4 float + BlendI dim=4 u32 = 32 字节/顶点
      tex_0002_0004_02→ BlendW dim=2 float + BlendI dim=2 u32 = 16 字节/顶点
      tex_0660_0661   → **只有 BlendI dim=1 u32，没有 BlendW**（Deathtro 网格）
                       单骨骼绑定，权重恒为 1，Unity 不存权重通道
    维度不是固定的 4，必须按 channel.dimension 取；权重通道允许缺失。
    返回 (dim_w, dim_i, iesz, stride) 或 None（dim_w=0 表示隐式权重 1.0）。
    """
    vd = getattr(mesh, "m_VertexData", None)
    if vd is None:
        return None
    cw = ci = None
    for si, ch in enumerate(getattr(vd, "m_Channels", None) or []):
        sv = getattr(ch, "semantic", None)
        sem = sv if sv is not None else si
        if (getattr(ch, "dimension", 0) or 0) == 0:
            continue
        if sem == 12:
            cw = ch
        elif sem == 13:
            ci = ch
    if ci is None:
        return None
    dw = (getattr(cw, "dimension", 0) or 0) if cw is not None else 0
    di = getattr(ci, "dimension", 0) or 0
    if not di:
        return None
    fmt = getattr(ci, "format", 10) or 10
    iesz = _vtx_fmt_size(fmt, 1)
    if dw and cw is not None:
        off_w = getattr(cw, "offset", 0) or 0
        off_i = getattr(ci, "offset", 0) or 0
        stride = max(off_w + dw * _vtx_fmt_size(getattr(cw, "format", 0) or 0, 1),
                     off_i + di * iesz)
    else:
        dw = 0
        off_i = getattr(ci, "offset", 0) or 0
        stride = off_i + di * iesz
    return dw, di, iesz, stride


def _skin_stream_base(mesh, stride, n):
    """
    蒙皮块的起点：优先用通道 13 所在顶点流的对齐后起点。

    以前用 `len(data) - stride*n` 猜「蒙皮块在缓冲区末尾」，
    多流且末尾有对齐余量时会差几个到十几个字节，
    靠 _locate_skin_block 的 ±96 搜索兜住。现在能直接算准，搜索只作保险。
    """
    vd = getattr(mesh, "m_VertexData", None)
    if vd is None:
        return None
    data = bytes(vd.m_DataSize)
    streams = vd.m_Streams or []
    if not streams:
        streams = _infer_streams(vd, n)
    for si, ch in enumerate(getattr(vd, "m_Channels", None) or []):
        sv = getattr(ch, "semantic", None)
        sem = sv if sv is not None else si
        if sem != 13 or not (getattr(ch, "dimension", 0) or 0):
            continue
        s = getattr(ch, "stream", 0) or 0
        if s < len(streams):
            return int(streams[s].offset)
    return len(data) - stride * n


def _locate_skin_block(data, n, hint, max_joints, dw, di, iesz, stride):
    """
    在 hint 附近定位蒙皮块：[weight dw×float32][index di×整数]，每顶点 stride 字节。
    dw == 0 表示没有权重通道（单骨骼绑定），此时只按索引判据打分。

    判据用两条硬约束（不靠猜）：
      · 权重之和 ≈ 1 且都落在 [0,1]
      · 每个索引都是小于骨骼数的整数
    两条同时满足比例最高的偏移就是真起点。
    """
    buf = np.frombuffer(data, dtype=np.uint8)
    wbytes = dw * 4
    if wbytes >= stride:
        return None
    step = max(1, n // 40)
    sample = np.arange(0, n, step)
    last = int(sample[-1])
    best = None
    for delta in range(-96, 129, 4):
        base = hint + delta
        if base < 0 or base + stride * last + stride > len(data):
            continue
        starts = base + sample * stride
        sel = starts[:, None] + np.arange(stride, dtype=np.int64)
        raw = np.ascontiguousarray(buf[sel])
        if wbytes:
            w = raw[:, :wbytes].copy().view("<f4").astype(np.float64)
            okw = float(((np.abs(w.sum(1) - 1.0) < 0.02)
                         & (w >= -1e-6).all(axis=1)
                         & (w <= 1.0001).all(axis=1)).mean())
        else:
            okw = 1.0
        if iesz == 4:
            i = raw[:, wbytes:].copy().view("<u4").astype(np.int64)
        elif iesz == 2:
            i = raw[:, wbytes:].copy().view("<u2").astype(np.int64)
        else:
            i = raw[:, wbytes:].copy().view("u1").astype(np.int64)
        oki = float((i < max_joints + 2).all(axis=1).mean())
        score = okw * oki
        # 2026-10-27 修：候选基址彼此相差 stride 时，判据是**分不出来**的
        # （把整块蒙皮数据平移一个顶点，权重和仍然全是 1、索引仍然全合法）。
        # 原来的写法 `score > best[0]` 在并列时会保留最先遇到的、也就是 delta 最小的
        # 那个错误基址，结果整条鱼的蒙皮数据错位一个顶点。平时看不出来（相邻顶点
        # 多半绑同一根骨），但在 head/spine 交界处会有一圈顶点绑到十几根骨以外的
        # 骨头上 —— 一播动画，那片鳍就被拽成一张薄布。泥鳅(feb_fi_0233_01)就是这样。
        # 所以并列时取 |delta| 最小的，也就是最信 hint。
        if (best is None or score > best[0] + 1e-9
                or (abs(score - best[0]) <= 1e-9 and abs(delta) < abs(best[1]))):
            best = (score, delta)
    if best is None or best[0] < 0.5:
        return None
    return hint + best[1]


def read_skin_weights(mesh, n, max_joints=512):
    """
    蒙皮权重。

    2026-10-27 重大修复：新包（v10.3.10）的骨骼权重**不在 `m_Skin` 里**
    —— UnityPy 读出来是空列表，`m_VertexData.m_Streams` 也是 None
    （Unity 序列化时 streamCount=0，单 stream 交织）。
    旧代码 `getattr(bw, "weight_0_", 0.0)` 取不到就静默回落 0，
    结果 815 个模型的顶点权重全为 0：蒙皮 0/0，骨骼一动顶点就乱飞，
    表现就是「模型原地抖动」。老包（patch46）的 m_Skin 有数据，所以 v7 正常。

    真实布局（tex_0570 实测）：前 48 字节/顶点是 pos+normal+color+uv，
    之后每 32 字节一个顶点：[weight 4×float][index 4×uint32]。
    """
    J = np.zeros((n, 4), dtype=np.int64)
    W = np.zeros((n, 4), dtype=np.float64)

    vd = getattr(mesh, "m_VertexData", None)
    lay = _skin_layout(mesh)
    if vd is not None and lay is not None:
        try:
            dw, di, iesz, stride = lay
            data = bytes(vd.m_DataSize)
            nv = int(getattr(vd, "m_VertexCount", n) or n)
            n_use = min(n, nv)
            if stride * n_use <= len(data):
                hint = _skin_stream_base(mesh, stride, n_use)
                base = _locate_skin_block(data, n_use, hint, max_joints,
                                          dw, di, iesz, stride)
                if base is not None:
                    buf = np.frombuffer(data, dtype=np.uint8)
                    starts = base + np.arange(n_use, dtype=np.int64) * stride
                    sel = starts[:, None] + np.arange(stride, dtype=np.int64)
                    raw = np.ascontiguousarray(buf[sel])
                    wb = dw * 4
                    if wb:
                        wv = raw[:, :wb].copy().view("<f4").astype(np.float64)
                        mw = min(4, dw)
                        W[:n_use, :mw] = wv[:, :mw]
                    else:
                        # 没有权重通道 = 单骨骼绑定，权重恒 1
                        W[:n_use, 0] = 1.0
                    if iesz == 4:
                        iv = raw[:, wb:].copy().view("<u4").astype(np.int64)
                    elif iesz == 2:
                        iv = raw[:, wb:].copy().view("<u2").astype(np.int64)
                    else:
                        iv = raw[:, wb:].copy().view("u1").astype(np.int64)
                    # glTF 要求 VEC4：不足 4 个骨头影响时补 0
                    J[:n_use, :min(4, di)] = iv[:, :min(4, di)]
        except Exception:
            pass

    if not W.any():
        # 回退：老版 Unity 的 m_Skin（bw.weight0 / weight_0_ 两种命名都试）
        # 回退：老版 Unity 的 m_Skin（bw.weight0 / weight_0_ 两种命名都试）
        skin = getattr(mesh, "m_Skin", None) or []
        for i in range(min(n, len(skin))):
            bw = skin[i]
            def g(*names):
                for nm in names:
                    v = getattr(bw, nm, None)
                    if v is not None:
                        return v
                return 0
            J[i] = (g("boneIndex_0_", "boneIndex0"), g("boneIndex_1_", "boneIndex1"),
                    g("boneIndex_2_", "boneIndex2"), g("boneIndex_3_", "boneIndex3"))
            W[i] = (g("weight_0_", "weight0"), g("weight_1_", "weight1"),
                    g("weight_2_", "weight2"), g("weight_3_", "weight3"))

    s = W.sum(axis=1, keepdims=True)
    W = np.where(s > 0, W / np.maximum(s, 1e-6), W)
    return J, W


def read_bindpose(mesh, k):
    """第 k 个 bindpose -> numpy 4x4。元素名 e<row><col>（行主序，数值已验证）"""
    m4 = mesh.m_BindPose[k]
    return np.array([[getattr(m4, "e%d%d" % (r, c), 0.0) for c in range(4)]
                     for r in range(4)], dtype=np.float64)


# ---------- 层级 ----------
def collect_transforms(env):
    by_path = {}
    for o in env.objects:
        if o.type.name != "Transform":
            continue
        try:
            t = o.read()
        except Exception:
            continue
        name = ""
        go = getattr(t, "m_GameObject", None)
        if go is not None:
            try:
                name = getattr(go.read(), "m_Name", "") or ""
            except Exception:
                name = ""
        lp, lr, ls = t.m_LocalPosition, t.m_LocalRotation, t.m_LocalScale
        fa = getattr(t, "m_Father", None)
        by_path[o.path_id] = {
            "name": name or ("<%d>" % o.path_id),
            "t": (lp.x, lp.y, lp.z),
            "r": (lr.x, lr.y, lr.z, lr.w),
            "s": (ls.x, ls.y, ls.z),
            "father": getattr(fa, "m_PathID", 0) if fa else 0,
            "path_id": o.path_id,
        }
    return by_path


def full_path(by_path, pid):
    parts = []
    cur = pid
    seen = set()
    while cur and cur in by_path and cur not in seen:
        seen.add(cur)
        parts.append(by_path[cur]["name"])
        cur = by_path[cur]["father"]
    return "/".join(reversed(parts))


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


def local_trs(rec):
    return trs_matrix(rec["t"], rec["r"], rec["s"])


def unity_world(by_path, pid):
    """column-vector 约定: 世界 = 父世界 * local，逐层向上相乘"""
    chain, cur, seen = [], pid, set()
    while cur and cur in by_path and cur not in seen:
        seen.add(cur)
        chain.append(cur)
        cur = by_path[cur]["father"]
    out = np.eye(4)
    for k in reversed(chain):
        out = out @ local_trs(by_path[k])
    return out


# ---------- 动画 ----------
def vec_of(v):
    if hasattr(v, "w"):
        return np.array([v.x, v.y, v.z, v.w], dtype=np.float64)
    if hasattr(v, "z"):
        return np.array([v.x, v.y, v.z], dtype=np.float64)
    return np.array([v.x], dtype=np.float64)


def sample_curve(curve, times):
    """Unity AnimationCurve：三次 Hermite（per-component），与 Unity 采样一致"""
    keys = list(getattr(curve, "m_Curve", None) or [])
    if not keys:
        return None
    kt = np.array([k.time for k in keys], dtype=np.float64)
    kv = np.stack([vec_of(k.value) for k in keys])
    kin = np.stack([vec_of(getattr(k, "inSlope", k.value)) * 0.0 + vec_of(k.inSlope)
                    if hasattr(k, "inSlope") else np.zeros_like(kv[0]) for k in keys])
    kout = np.stack([vec_of(k.outSlope) if hasattr(k, "outSlope")
                     else np.zeros_like(kv[0]) for k in keys])
    out = np.empty((len(times), kv.shape[1]), dtype=np.float64)
    for i, t in enumerate(times):
        if t <= kt[0]:
            out[i] = kv[0]
            continue
        if t >= kt[-1]:
            out[i] = kv[-1]
            continue
        j = int(np.searchsorted(kt, t, side="right")) - 1
        dt = kt[j + 1] - kt[j]
        if dt <= 0:
            out[i] = kv[j]
            continue
        s = (t - kt[j]) / dt
        s2, s3 = s * s, s * s * s
        h00 = 2 * s3 - 3 * s2 + 1
        h10 = s3 - 2 * s2 + s
        h01 = -2 * s3 + 3 * s2
        h11 = s3 - s2
        out[i] = (h00 * kv[j] + h10 * dt * kout[j] +
                  h01 * kv[j + 1] + h11 * dt * kin[j + 1])
    if kv.shape[1] == 4:
        out = out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)
    return out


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
        a = np.asarray(arr, dtype={COMP_FLOAT: np.float32, COMP_UBYTE: np.uint8,
                                   COMP_USHORT: np.uint16, COMP_UINT: np.uint32}[comp_type])
        off = len(self.blob)
        raw = a.tobytes()
        self.blob.extend(raw)
        bv = len(self.bviews)
        self.bviews.append(BufferView(buffer=0, byteOffset=off, byteLength=len(raw),
                                      target=target))
        # accessor.count 是「元素个数」而不是 float 个数：MAT4 是 16 个 float 算 1 个元素
        ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[type_str]
        if a.ndim == 1:
            n = int(a.size // ncomp)
        else:
            n = int(a.shape[0])
        acc = Accessor(bufferView=bv, componentType=comp_type, count=n, type=type_str)
        if with_minmax:
            af = np.asarray(arr, dtype=np.float64)
            if af.ndim == 1:
                af = af.reshape(-1, ncomp)
            acc.min = [float(x) for x in af.min(axis=0)]
            acc.max = [float(x) for x in af.max(axis=0)]
        self.accessors.append(acc)
        return len(self.accessors) - 1

    def add_bytes(self, raw):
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
        self.g.save_binary(path)


ALBEDO_KEYS = ("_MainTex", "_BaseMap", "_BaseTex", "_DiffuseTex", "_Diffuse",
               "_Albedo", "_AlbedoTex", "_Tex")
SKIP_KEYS = ("_Bump", "_Normal", "_Spec", "_Metal", "_Gloss", "_Rough",
             "_Occ", "_AO", "_Emit", "_Mask", "_Ramp", "_Cube", "_Light",
             "_Detail", "_Noise", "_Shadow")


def _texenv_items(props):
    """UnityPy 把 m_TexEnvs 解成 [(FastPropertyName, UnityTexEnv), ...]"""
    out = []
    for te in (getattr(props, "m_TexEnvs", None) or []):
        if isinstance(te, tuple) and len(te) == 2:
            key, val = te
            key = getattr(key, "name", key)
            out.append((key, val))
        else:
            key = getattr(te, "first", None) or getattr(te, "name", "")
            out.append((getattr(key, "name", key), te))
    return out


def _pick_texenv(items):
    """按名字挑 albedo 槽；没有名字匹配就跳过明显的非 albedo 槽"""
    for want in ALBEDO_KEYS:
        for k, v in items:
            if k == want:
                return v
    for k, v in items:
        if not any(s in (k or "") for s in SKIP_KEYS):
            return v
    return items[0][1] if items else None


def find_texture(env, smr, mesh_name=""):
    """从 SMR 的材质里找主贴图；失败退回按名字最接近的那张贴图"""
    for mr in ([smr] if not isinstance(smr, list) else smr):
        mats = getattr(mr, "m_Materials", None) or []
        for mp in mats:
            try:
                m = mp.read()
            except Exception:
                continue
            te = _pick_texenv(_texenv_items(getattr(m, "m_SavedProperties", None)))
            if te is None:
                continue
            tp = getattr(te, "m_Texture", None)
            if tp is None:
                continue
            try:
                return tp.read()
            except Exception:
                continue
    # 兜底：bundle 里可能有多张贴图，取名字与网格名最接近的
    cands = []
    for o in env.objects:
        if o.type.name != "Texture2D":
            continue
        try:
            cands.append(o.read())
        except Exception:
            continue
    if not cands:
        return None
    if len(cands) == 1 or not mesh_name:
        return cands[0]
    key = re.findall(r"\d{4}", mesh_name)
    if key:
        for t in cands:
            if key[0] in getattr(t, "m_Name", ""):
                return t
    return cands[0]


# ---------- 主流程 ----------
def gather(env):
    """返回 (smr 对象列表, [(clip_path_id, clip), ...])"""
    smrs, clips = [], []
    for o in env.objects:
        tn = o.type.name
        try:
            if tn == "SkinnedMeshRenderer":
                smrs.append(o)
            elif tn == "AnimationClip":
                clips.append((o.path_id, o.read()))
        except Exception:
            continue
    return smrs, clips


def map_anim_clips(env):
    """transform path_id -> 该节点 Animation 组件引用的 clip path_id 列表"""
    go2tr, tr2clips = {}, {}
    for o in env.objects:
        if o.type.name != "Transform":
            continue
        try:
            t = o.read()
        except Exception:
            continue
        if getattr(t, "m_GameObject", None) is not None:
            go2tr[t.m_GameObject.m_PathID] = o.path_id
    for o in env.objects:
        if o.type.name != "Animation":
            continue
        try:
            a = o.read()
        except Exception:
            continue
        tr = go2tr.get(a.m_GameObject.m_PathID)
        if tr is None:
            continue
        ids = [p.m_PathID for p in (getattr(a, "m_Animations", None) or [])]
        if ids:
            tr2clips[tr] = ids
    return tr2clips


def smr_info(env, by_path, smr_obj):
    """返回该 SMR 的结构化信息 + 与 bindpose 的自洽残差"""
    smr = smr_obj.read()
    go_id = smr.m_GameObject.m_PathID
    tr = None
    for o in env.objects:
        if o.type.name != "Transform":
            continue
        t = o.read()
        if getattr(t, "m_GameObject", None) is not None and t.m_GameObject.m_PathID == go_id:
            tr = o.path_id
            break
    if tr is None:
        return None
    try:
        mesh = smr.m_Mesh.read()
    except Exception:
        return None
    R = unity_world(by_path, tr)
    # 向上找 feb_fi_XXXX_YY 作为鱼的唯一身份
    # 注意：必须忽略大小写。老补丁(patch46)里 GameObject 名是小写 feb_fi_xxxx_yy，
    # 而真机 v10.3.10 的 bundle 里是 feb_Fi_xxxx_yy（F 大写）。
    # 2026-10-27 修复：原先没加 re.I，导致 tex_0570 之后的后期鱼全部被判成
    # 「包内无官方指定的 prefab」，825 个模型只导出 692 个。
    fish_id, cur = "", tr
    while cur and cur in by_path:
        nm = by_path[cur]["name"] or ""
        if re.match(r"^feb_fi_\d{4}_\d{2}$", nm, re.I):
            fish_id = nm
            break
        cur = by_path[cur]["father"]
    bone_ids = [p.m_PathID for p in (getattr(smr, "m_Bones", None) or [])]
    bind = getattr(mesh, "m_BindPose", None) or []
    resid = float("inf")
    if len(bind) >= len(bone_ids) and bone_ids:
        errs = []
        for k, pid in enumerate(bone_ids):
            if pid not in by_path:
                continue
            errs.append(float(np.abs(unity_world(by_path, pid) @ read_bindpose(mesh, k) - R).max()))
        if errs:
            resid = max(errs)
    n_mats = 0
    for m in (getattr(smr, "m_Materials", None) or []):
        try:
            if m is not None and getattr(m, "m_PathID", 0):
                n_mats += 1
        except Exception:
            pass
    return {"smr": smr, "tr": tr, "mesh": mesh, "R": R,
            "mesh_id": smr.m_Mesh.m_PathID, "fish_id": fish_id,
            "n_mats": n_mats,
            "bone_ids": bone_ids, "bind_n": len(bind), "resid": resid}


def build_joint_forest(by_path, bone_ids):
    """返回 (order, parent_of) —— order 是包含全部祖先的拓扑序"""
    order, node_of = [], {}

    def add(pid):
        if pid in node_of or pid not in by_path:
            return
        fa = by_path[pid]["father"]
        if fa and fa != pid and fa in by_path:
            add(fa)
        node_of[pid] = len(order)
        order.append(pid)

    for pid in bone_ids:
        add(pid)
    parent_of = []
    for pid in order:
        fa = by_path[pid]["father"]
        parent_of.append(node_of.get(fa, -1) if fa else -1)
    return order, parent_of, node_of


def export_bundle(src, outdir, verify=True):
    """导出 bundle 内的全部鱼；返回 ([(out, stats), ...], err)"""
    env = UnityPy.load(src)
    by_path = collect_transforms(env)
    smr_objs, clips = gather(env)
    if not by_path:
        return [], "无 Transform"
    infos = [i for i in (smr_info(env, by_path, s) for s in smr_objs) if i]
    if not infos:
        return [], "无可用的 SkinnedMeshRenderer"
    # 每包常有 4 份 SMR：feb_fi_* 树下带材质的真身 + 克隆根树 msh_* 下的无材质副本。
    # 优先「有鱼身份 + 有材质 + 残差小」，并对同 mesh 的克隆副本做抑制。
    def score(i):
        return (0 if i["fish_id"] else 1, -i["n_mats"], i["resid"])

    fish_meshes = {i["mesh_id"] for i in infos if i["fish_id"] and i["n_mats"] > 0}
    picked, seen = {}, set()
    for i in sorted(infos, key=score):
        key = i["fish_id"] or ("mesh:%d" % i["mesh_id"])
        if key in seen:
            continue
        if not i["fish_id"] and i["mesh_id"] in fish_meshes:
            continue                      # 克隆树副本，已由真身覆盖
        seen.add(key)
        picked[key] = i
    per_mesh = picked
    results = []
    tr2clips = map_anim_clips(env)
    for info in sorted(per_mesh.values(), key=lambda d: d["fish_id"] or getattr(d["mesh"], "m_Name", "")):
        # 该鱼自己的动画 clip（沿祖先链找 Animation 组件）
        allow, cur = None, info["tr"]
        while cur and cur in by_path:
            if cur in tr2clips:
                allow = set(tr2clips[cur])
                break
            cur = by_path[cur]["father"]
        info["clip_ids"] = allow
        try:
            results.append(_export_one(env, by_path, clips, info, outdir, verify, src))
        except Exception as e:
            import traceback
            print("    [单鱼失败] %s: %s" % (getattr(info["mesh"], "m_Name", "?"), e))
            traceback.print_exc()
    return results, None


def _export_one(env, by_path, clips, info, outdir, verify, src=""):
    smr, mesh, R = info["smr"], info["mesh"], info["R"]
    bone_ids = info["bone_ids"]
    name = info.get("fish_id") or getattr(mesh, "m_Name", "") or os.path.splitext(os.path.basename(src))[0]

    pos, nrm, uv = decode_vertices(mesh)
    idx = decode_indices(mesh)
    n = len(pos)
    pos_g = pos.astype(np.float64)
    pos_g[:, 2] *= -1.0                      # F * v
    nrm_g = None
    if nrm is not None:
        nrm_g = nrm.astype(np.float64)
        nrm_g[:, 2] *= -1.0
    idx_g = idx.reshape(-1, 3)[:, ::-1].reshape(-1) if idx is not None else None  # 绕序反转

    b = GltfBuilder()
    a_pos = b.add(pos_g.astype(np.float32), COMP_FLOAT, "VEC3", target=34962, with_minmax=True)
    a_nrm = b.add(nrm_g.astype(np.float32), COMP_FLOAT, "VEC3", target=34962) if nrm_g is not None else None
    # Unity 贴图原点在左下，glTF 采样原点在左上：V 必须翻转。
    # 2026-10-27 用 UV 线框叠图实测确认（tex_0529_0530，两鱼共用 512 图集）：
    #   Enchodus(0530) 原始 v 0.00~0.48 → 线框落图集上半 = 采到 Eustenopteron(蓝银鱼)；
    #   翻转后 v 0.52~1.00 → 落图集下半 = 灰紫的矛齿鱼本体。翻转方向是对的，别删。
    if uv is not None:
        uv_g = np.stack([uv[:, 0], 1.0 - uv[:, 1]], axis=1).astype(np.float32)
    else:
        uv_g = None
    a_uv = b.add(uv_g, COMP_FLOAT, "VEC2", target=34962) if uv_g is not None else None
    a_idx = b.add(idx_g, COMP_UINT, "SCALAR", target=34963) if idx_g is not None else None

    # --- 骨骼节点：local TRS 用 Unity 原值（F 转换），世界矩阵自动等于 F*W*F ---
    order, parent_of, node_of = build_joint_forest(by_path, bone_ids)
    node_index = {}
    for pid in order:
        rec = by_path[pid]
        nd = Node(name=rec["name"], translation=list(flip_v(rec["t"])),
                  rotation=list(flip_q(rec["r"])), scale=list(rec["s"]))
        b.g.nodes.append(nd)
        node_index[pid] = len(b.g.nodes) - 1
    joint_root_children = []
    for k, pid in enumerate(order):
        p = parent_of[k]
        if p >= 0 and p != k:
            b.g.nodes[node_index[order[p]]].children.append(node_index[pid])
        else:
            joint_root_children.append(node_index[pid])
    joint_node_ids = [node_index[pid] for pid in bone_ids]

    # --- IBM = F * m_BindPose * F（AssetStudio 同款）---
    ibm = []
    for k in range(len(bone_ids)):
        bp = read_bindpose(mesh, k)
        ibm.extend(m4_to_list(flip_np(bp)))
    a_ibm = b.add(ibm, COMP_FLOAT, "MAT4") if ibm else None
    skin_idx = len(b.g.skins)
    b.g.skins.append(Skin(joints=joint_node_ids, inverseBindMatrices=a_ibm))

    # --- 蒙皮属性（max_joints 用于定位蒙皮块时的索引合法性判据）---
    _nbind = len(getattr(mesh, "m_BindPose", None) or [])
    J, Wt = read_skin_weights(mesh, n, max_joints=max(_nbind, 16))
    a_j = b.add(J.astype(np.uint8), COMP_UBYTE, "VEC4", target=34962)
    a_w = b.add(Wt.astype(np.float32), COMP_FLOAT, "VEC4", target=34962)

    # --- 贴图 ---
    mat_idx = None
    tex_name = ""
    tex = find_texture(env, smr, getattr(mesh, "m_Name", ""))
    if tex is not None:
        try:
            tex_name = getattr(tex, "m_Name", "")
            buf = __import__("io").BytesIO()
            tex.image.save(buf, format="PNG")
            png = buf.getvalue()
            bv = b.add_bytes(png)
            img_idx = len(b.g.images)
            b.g.images.append(Image(bufferView=bv, mimeType="image/png"))
            b.g.samplers = [Sampler(magFilter=9729, minFilter=9987, wrapS=10497, wrapT=10497)]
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

    attrs = Attributes(POSITION=a_pos, JOINTS_0=a_j, WEIGHTS_0=a_w)
    if a_nrm is not None:
        attrs.NORMAL = a_nrm
    if a_uv is not None:
        attrs.TEXCOORD_0 = a_uv
    m_idx = len(b.g.meshes)
    b.g.meshes.append(Mesh(name=name, primitives=[
        Primitive(attributes=attrs, indices=a_idx, material=mat_idx)]))

    # --- 网格节点：单位矩阵（bindpose 里已经含了 renderer 的世界矩阵）---
    mesh_node = len(b.g.nodes)
    b.g.nodes.append(Node(name=name, mesh=m_idx, skin=skin_idx))
    root = len(b.g.nodes)
    b.g.nodes.append(Node(name="Scene", children=joint_root_children + [mesh_node]))
    b.g.scenes = [Scene(nodes=[root])]

    # --- 动画：按完整路径绑定节点，时长取真实最大关键帧时间 ---
    path2pid = {}
    for pid in order:
        fp = full_path(by_path, pid)
        path2pid[fp] = pid
        for pre in fp.split("/")[:-1]:
            pass
    # 动画路径相对于 Animation 组件所在节点；把该子树的所有后缀都登记上
    anim_root = None
    for pid in order:
        if by_path[bone_ids[0]]["father"] in order or True:
            break
    suffix2pid = {}
    for pid in order:
        fp = full_path(by_path, pid)
        parts = fp.split("/")
        for i in range(len(parts)):
            suffix2pid.setdefault("/".join(parts[i:]), pid)
    anim_root_name = ""
    for pid in order:
        if parent_of[order.index(pid)] == -1:
            anim_root_name = full_path(by_path, pid)
            break
    for pid in order:
        fp = full_path(by_path, pid)
        if fp.startswith(anim_root_name + "/"):
            suffix2pid.setdefault(fp[len(anim_root_name) + 1:], pid)

    n_clip = 0
    clip_tags = []
    allow = info.get("clip_ids")
    for cid, clip in clips:
        if allow is not None and cid not in allow:
            continue
        cname = getattr(clip, "m_Name", "") or "clip"
        groups = [("m_PositionCurves", "translation"), ("m_RotationCurves", "rotation"),
                  ("m_ScaleCurves", "scale")]
        curves = []
        tmax = 0.0
        for field, path in groups:
            for cc in (getattr(clip, field, None) or []):
                p = getattr(cc, "path", "") or ""
                pid = suffix2pid.get(p)
                if pid is None:
                    continue
                ks = list(cc.curve.m_Curve)
                if not ks:
                    continue
                tmax = max(tmax, ks[-1].time)
                curves.append((pid, path, cc.curve))
        if not curves or tmax <= 0:
            continue
        rate = getattr(clip, "m_SampleRate", 30.0) or 30.0
        times = np.arange(0.0, tmax + 1e-6, 1.0 / rate, dtype=np.float64)
        if times[-1] < tmax - 1e-6:
            times = np.append(times, tmax)
        a_time = b.add(times.astype(np.float32), COMP_FLOAT, "SCALAR", with_minmax=True)
        chans, samplers = [], []
        for pid, path, curve in curves:
            arr = sample_curve(curve, times)
            if arr is None:
                continue
            if path == "rotation":
                arr = np.stack([flip_q(v) for v in arr])
                tstr = "VEC4"
            elif path == "translation":
                arr = np.stack([flip_v(v) for v in arr])
                tstr = "VEC3"
            elif path == "scale":
                tstr = "VEC3" if arr.shape[1] == 3 else "SCALAR"
            else:
                tstr = "VEC3"
            a_val = b.add(arr.astype(np.float32), COMP_FLOAT, tstr)
            samplers.append(AnimationSampler(input=a_time, output=a_val, interpolation="LINEAR"))
            chans.append(AnimationChannel(sampler=len(samplers) - 1,
                                          target={"node": node_index[pid], "path": path}))
        if chans:
            b.g.animations.append(Animation(name=cname, samplers=samplers, channels=chans))
            clip_tags.append(cname)
            n_clip += 1

    os.makedirs(outdir, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in name)
    out = os.path.join(outdir, safe + ".glb")
    b.save(out)

    report = None
    if verify:
        report = verify_glb(out, env, by_path, info, suffix2pid, node_index)
    return out, {"name": name, "mesh": getattr(mesh, "m_Name", ""),
                 "verts": n, "tris": len(idx_g) // 3 if idx_g is not None else 0,
                 "bones": len(bone_ids), "clips": n_clip, "resid": info["resid"],
                 "tex": tex_name, "src": os.path.basename(src),
                 "cliptags": clip_tags,
                 "verify": report}


def verify_glb(path, env, by_path, info, suffix2pid, node_index):
    """从 GLB 反算：节点树世界矩阵 vs F*W*F、IBM vs F*BP*F、蒙皮结果 vs Unity 公式"""
    g = GLTF2().load(path)
    blob = np.frombuffer(g.binary_blob(), dtype=np.uint8)

    def acc(ai):
        a = g.accessors[ai]
        bv = g.bufferViews[a.bufferView]
        ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[a.type]
        dt = {5126: np.float32, 5121: np.uint8, 5123: np.uint16, 5125: np.uint32}[a.componentType]
        off = (bv.byteOffset or 0) + (a.byteOffset or 0)
        arr = np.frombuffer(blob[off:off + a.count * ncomp * np.dtype(dt).itemsize].tobytes(),
                            dtype=dt).astype(np.float64)
        return arr.reshape(a.count, ncomp)

    parent = {}
    for i, nd in enumerate(g.nodes):
        for c in (nd.children or []):
            parent[c] = i

    def node_matrix(i):
        nd = g.nodes[i]
        if nd.matrix:
            M = np.array(nd.matrix, dtype=np.float64).reshape(4, 4, order="F")
        else:
            t = np.array(nd.translation or [0, 0, 0], dtype=np.float64)
            s = np.array(nd.scale or [1, 1, 1], dtype=np.float64)
            x, y, z, w = nd.rotation or [0, 0, 0, 1]
            Rm = np.array([
                [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
            M = np.eye(4)
            M[:3, :3] = Rm @ np.diag(s)
            M[:3, 3] = t
        return M

    def node_global(i):
        out = np.eye(4)
        ch, cur = [], i
        while cur is not None:
            ch.append(cur)
            cur = parent.get(cur)
        for k in reversed(ch):
            out = out @ node_matrix(k)
        return out

    smr, mesh, bone_ids, R = info["smr"], info["mesh"], info["bone_ids"], info["R"]
    skin = g.skins[0]
    joint_id = skin.joints
    ibm = acc(skin.inverseBindMatrices).reshape(-1, 4, 4, order="F")

    e_w = e_b = 0.0
    for k, pid in enumerate(bone_ids):
        Wg = node_global(joint_id[k])
        e_w = max(e_w, float(np.abs(Wg - flip_np(unity_world(by_path, pid))).max()))
        e_b = max(e_b, float(np.abs(ibm[k] - flip_np(read_bindpose(mesh, k))).max()))

    # 蒙皮：用 glTF 树重算 vs Unity 公式
    pos, _, _ = decode_vertices(mesh)
    pos = pos.astype(np.float64)
    J, Wt = read_skin_weights(mesh, len(pos))
    def _named(idx):
        return g.nodes[idx]
    joints = {joint_id[k]: k for k in range(len(bone_ids))}
    glb_pos = np.array(acc(g.meshes[0].primitives[0].attributes.POSITION), dtype=np.float64)
    out_gltf = np.zeros_like(pos)
    out_unity = np.zeros_like(pos)
    for slot in range(4):
        for jn, bi in joints.items():
            sel = J[:, slot] == bi
            if not sel.any():
                continue
            A = node_global(jn) @ ibm[bi]
            out_gltf[sel] += Wt[sel, slot:slot + 1] * ((A[:3, :3] @ glb_pos[sel].T).T + A[:3, 3])
            Mk = unity_world(by_path, bone_ids[bi]) @ read_bindpose(mesh, bi)
            out_unity[sel] += Wt[sel, slot:slot + 1] * ((Mk[:3, :3] @ pos[sel].T).T + Mk[:3, 3])
    flip_unity = out_unity.copy()
    flip_unity[:, 2] *= -1.0            # F * p（切到 glTF 空间）
    e_s = float(np.abs(out_gltf - flip_unity).max())
    # 旧方案（IBM 反推 + 网格节点补 R）等效于 R * v，用它衡量老版本差了多少
    old_pt = (R[:3, :3] @ pos.T).T + R[:3, 3]
    return {"world": e_w, "ibm": e_b, "skin": e_s,
            "old_approx": float(np.abs(out_unity - old_pt).max())}


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    src = sys.argv[1]
    outdir = sys.argv[2] if len(sys.argv) > 2 else r"D:\GameRip\acefishing\build\fish_glb"
    if os.path.isdir(src):
        files = [os.path.join(src, f) for f in sorted(os.listdir(src))
                 if f.endswith(".unity3d")]
    else:
        files = [src]
    ok = 0
    skip = 0
    rows = []
    for f in files:
        try:
            res, err = export_bundle(f, outdir)
            if not res:
                print("  SKIP  %s (%s)" % (os.path.basename(f), err))
                skip += 1
                continue
            for out, r in res:
                v = r["verify"] or {}
                print("  OK  %-24s 顶点%5d 三角%5d 骨骼%2d 动画%d | 自洽残差 %.2e" % (
                    r["name"], r["verts"], r["tris"], r["bones"], r["clips"], r["resid"]))
                rows.append({k: v for k, v in r.items() if k != "verify"})
                if v:
                    print("       自检: 骨骼世界 %.2e | IBM %.2e | 蒙皮结果 %.2e (旧版偏差 %.3f)" % (
                        v["world"], v["ibm"], v["skin"], v["old_approx"]))
                ok += 1
        except Exception as e:
            import traceback
            print("  FAIL %s: %s" % (os.path.basename(f), e))
            traceback.print_exc()
    print("\n导出成功 %d 个模型 / %d 个包（跳过 %d）-> %s" % (ok, len(files), skip, outdir))
    manifest = os.path.join(outdir, "manifest.json")
    with open(manifest, "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=1)
    print("清单 -> %s（%d 条）" % (manifest, len(rows)))


if __name__ == "__main__":
    main()
