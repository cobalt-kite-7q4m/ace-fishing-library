# -*- coding: utf-8 -*-
"""定点重导：只跑指定 bundle，输出到临时目录，供体检对比。

用法: python ac_export_test.py <outdir> <bundle1> [bundle2 ...]
"""
import os
import sys

import ac_export_v8 as V


def main():
    outdir = sys.argv[1]
    names = sys.argv[2:]
    os.makedirs(outdir, exist_ok=True)
    by_bundle, meta, fish = V.load_official()
    ok = 0
    for b in names:
        want = set(by_bundle.get(b, {}))
        if not want:
            print("  ?? 无官方条目:", b)
            continue
        p = os.path.join(V.BUNDLE_DIR, b + ".unity3d")
        if not os.path.exists(p):
            print("  ?? 缺文件:", b)
            continue
        try:
            res, err = V.export_bundle_want(p, outdir, want)
        except Exception as e:
            import traceback
            print("  FAIL", b, e)
            traceback.print_exc()
            continue
        if not res:
            print("  SKIP", b, err)
            continue
        for out, r in res:
            print("  OK  %-26s 顶点%5d 骨骼%2d 动画%d" %
                  (os.path.basename(out), r["verts"], r["bones"], r["clips"]))
            ok += 1
    print("重导 %d 个 -> %s" % (ok, outdir))


if __name__ == "__main__":
    main()
