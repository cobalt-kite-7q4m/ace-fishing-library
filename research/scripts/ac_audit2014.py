# -*- coding: utf-8 -*-
"""审计 Ace Fishing 2014 版（v2.1.2，Mono，assets/bin/Data 分片）里的 Mesh / Animation。

用法: python ac_audit2014.py
"""
import collections
import os
import zipfile

import UnityPy

APK = r"D:\GameRip\acefishing\src\patch46\patch46\application.apk"
OUT = r"D:\GameRip\acefishing\src\data\data2014"
RES = r"C:\Users\LOCAL_USER\Desktop\ai大学习\blender一号基地！\_game_assets\_research\ac_2014_mesh.txt"


def main():
    os.makedirs(OUT, exist_ok=True)
    z = zipfile.ZipFile(APK)
    names = [i for i in z.infolist() if i.filename.startswith("assets/bin/Data/")]
    print("待提取:", len(names))
    for i in names:
        dst = os.path.join(OUT, i.filename.split("/")[-1])
        if os.path.exists(dst) and os.path.getsize(dst) == i.file_size:
            continue
        with z.open(i) as f, open(dst, "wb") as o:
            while True:
                c = f.read(1 << 20)
                if not c:
                    break
                o.write(c)
    print("提取完成")

    types = collections.Counter()
    rows = []
    names_m = {}
    for fn in os.listdir(OUT):
        p = os.path.join(OUT, fn)
        if os.path.getsize(p) < 512:
            continue
        try:
            env = UnityPy.load(p)
        except Exception:
            continue
        for o in env.objects:
            types[o.type.name] += 1
            if o.type.name != "Mesh":
                continue
            try:
                d = o.read()
                vc = getattr(getattr(d, "m_VertexData", None), "m_VertexCount", 0) or 0
            except Exception:
                vc = -1
            try:
                nm = getattr(d, "m_Name", "") or ""
            except Exception:
                nm = ""
            if vc >= 200:
                rows.append((fn, o.path_id, vc, nm))
                names_m.setdefault(fn, []).append(nm)
    print("\n对象类型合计:")
    for k, v in types.most_common(14):
        print("   %-22s %d" % (k, v))
    rows.sort(key=lambda r: -r[2])
    with open(RES, "w", encoding="utf-8") as f:
        f.write("file\tpath_id\tverts\tname\n")
        for r in rows:
            f.write("%s\t%d\t%d\t%s\n" % r)
    print("\n>=200 顶点的 Mesh:", len(rows))
    for r in rows[:40]:
        print("   %-38s pid=%-6d verts=%-7d %s" % r)
    # 按文件聚合成"可能的鱼"
    byfile = collections.Counter()
    for fn, pid, vc, nm in rows:
        byfile[fn] += 1
    print("\nMesh 数最多的文件:")
    for fn, c in byfile.most_common(15):
        print("   %-38s %d 个 mesh  %s" % (fn, c, names_m.get(fn, [])[:3]))


if __name__ == "__main__":
    main()
