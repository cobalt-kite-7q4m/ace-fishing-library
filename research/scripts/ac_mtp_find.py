# -*- coding: utf-8 -*-
"""在 MatePad 上找 Ace Fishing 的缓存资源（com2us / acefishing / Fi_*.unity3d）。

用法: python ac_mtp_find.py
"""
import sys

import win32com.client as win32

DEV = ("HUAWEI", "MatePad")
KEY = ("com2us", "acefishing", "fish")
EXTS = (".unity3d", ".ab", ".obb", ".apk")

hits = []
seen = 0


def items(folder):
    try:
        return list(folder.Items())
    except Exception:
        return []


def walk(folder, path, depth, budget):
    global seen
    if depth > 6 or budget[0] <= 0:
        return
    for it in items(folder):
        budget[0] -= 1
        seen += 1
        if budget[0] <= 0:
            return
        try:
            nm = it.Name
            isf = bool(it.IsFolder)
        except Exception:
            continue
        p = path + "/" + nm
        low = nm.lower()
        if any(k in low for k in KEY) or low.endswith(EXTS):
            hits.append((p, isf))
            print("  HIT %s %s" % (("[目录]" if isf else "[文件]"), p))
            sys.stdout.flush()
        if isf and depth < 6:
            walk(it.GetFolder, p, depth + 1, budget)


def main():
    sh = win32.Application().NameSpace(17) if False else None
    shell = win32.Dispatch("Shell.Application")
    thispc = shell.NameSpace(17)
    for d in items(thispc):
        if not any(t in d.Name for t in DEV):
            continue
        print("### 设备:", d.Name)
        for r in items(d.GetFolder):
            if not ("内部" in r.Name or "Internal" in r.Name or "存储" in r.Name):
                continue
            print("--- 存储:", r.Name)
            walk(r.GetFolder, "", 0, [40000])
    print("\n访问项:", seen, " 命中:", len(hits))


if __name__ == "__main__":
    main()
