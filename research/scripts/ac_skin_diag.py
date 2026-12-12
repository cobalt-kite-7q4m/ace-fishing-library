# -*- coding: utf-8 -*-
"""诊断：m_BindPose 的元素序（行/列主序）与 bindpose 是否就是层级世界矩阵的逆。

Unity 蒙皮公式: out = rendererWorld * Σ_k w_k * (boneWorld_k * bindpose_k) * v
若当前的骨骼层级就处于绑定姿势，则 boneWorld_k * bindpose_k = I。
"""
import sys

import numpy as np
import UnityPy

sys.path.insert(0, __file__.rsplit("\\", 1)[0].rsplit("/", 1)[0])
from ac_export_fish import collect_transforms, unity_world  # noqa: E402


def raw_mat(m):
    e = [[getattr(m, "e%d%d" % (i, j), 0.0) for j in range(4)] for i in range(4)]
    return np.array(e, dtype=np.float64)


def read_mat(m, rowmajor=True):
    a = raw_mat(m)
    return a if rowmajor else a.T


def load_primary(path):
    env = UnityPy.load(path)
    mesh = None
    smr = None
    for o in env.objects:
        tn = o.type.name
        try:
            if tn == "Mesh" and mesh is None:
                mesh = o.read()
            elif tn == "SkinnedMeshRenderer" and smr is None:
                smr = o.read()
        except Exception:
            continue
    if smr is not None and getattr(smr, "m_Mesh", None) is not None:
        try:
            mesh = smr.m_Mesh.read()
        except Exception:
            pass
    return env, smr, mesh


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else r"D:\GameRip\acefishing\src\dex\mono\feb_fi_0091_01.unity3d"
    env, smr, mesh = load_primary(src)
    print("bundle:", src)
    print("mesh:", getattr(mesh, "m_Name", "?"), " verts:", mesh.m_VertexData.m_VertexCount)
    print("SMR m_Bones:", len(smr.m_Bones), " mesh.m_BindPose:", len(mesh.m_BindPose),
          " mesh.m_BoneNameHashes:", len(getattr(mesh, "m_BoneNameHashes", None) or []))

    by_path = collect_transforms(env)
    bone_ids = [p.m_PathID for p in smr.m_Bones]

    # SMR 自身的世界矩阵
    smr_world = np.eye(4)
    go_id = smr.m_GameObject.m_PathID
    for o in env.objects:
        if o.type.name != "Transform":
            continue
        t = o.read()
        if t.m_GameObject is not None and t.m_GameObject.m_PathID == go_id:
            smr_world = unity_world(by_path, o.path_id)
            break
    print("SMR world:\n", np.round(smr_world, 4))

    # Unity 文档: bindpose = bone.worldToLocalMatrix * renderer.localToWorldMatrix
    # 因此在绑定姿势下应有 W * BP == rendererWorld（而不是单位阵）
    targets = [("单位阵 I", np.eye(4)), ("SMR世界 R", smr_world)]
    print("\n骨骼 0 (%s) 明细:" % by_path[bone_ids[0]]["name"])
    W = unity_world(by_path, bone_ids[0])
    print("  boneWorld W:\n", np.round(W, 4))
    for tag, order in (("行", True), ("列", False)):
        BP = read_mat(mesh.m_BindPose[0], order)
        print("  bindpose(%s主序):\n" % tag, np.round(BP, 4))
        for nm, T in targets:
            for mul, M in (("W*BP", W @ BP), ("BP*W", BP @ W)):
                print("    |%s - %s| max = %.4e" % (mul, nm, np.abs(M - T).max()))

    print("\n%-22s" % "bone", end="")
    print("  W*BP vs SMR世界 最大残差 (行主序 | 列主序)")
    best = {}
    for bi, pid in enumerate(bone_ids):
        name = by_path[pid]["name"]
        W = unity_world(by_path, pid)
        row = "%-22s" % (name or "?")
        for order in ("行", "列"):
            BP = read_mat(mesh.m_BindPose[bi], order == "行")
            for mul in ("WxBP", "BPxW"):
                M = W @ BP if mul == "WxBP" else BP @ W
                err = float(np.abs(M - smr_world).max())
                row += "   %.3e" % err
                key = (order, mul)
                best[key] = max(best.get(key, 0.0), err)
        print(row)
    print("\n最大残差汇总 (W*BP 或 BP*W 相对 SMR 世界矩阵):")
    for k in sorted(best):
        print("  order=%s mul=%s -> %.3e" % (k[0], k[1], best[k]))
    winner = min(best, key=best.get)
    print("\n最优组合: %s主序, %s  残差=%.3e" % (winner[0], winner[1], best[winner]))
    if best[winner] < 1e-4:
        print("=> 骨骼层级正处于绑定姿势；IBM 直接用 m_BindPose 即可，与游戏完全一致")
    else:
        print("=> 存档姿势 ≠ 绑定姿势，残差 %.3e" % best[winner])


if __name__ == "__main__":
    main()
