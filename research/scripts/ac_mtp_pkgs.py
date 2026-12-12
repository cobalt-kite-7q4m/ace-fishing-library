# -*- coding: utf-8 -*-
"""精准扫 MatePad：列出 /Android/data、/Android/obb 下所有包名目录，标出 com2us 相关。

用法: python ac_mtp_pkgs.py
"""
import sys

import win32com.client as win32

DEV = ("HUAWEI", "MatePad")
WANT = ("com2us", "acefishing", "com.com2us")

found = []


def items(folder):
    try:
        return list(folder.Items())
    except Exception:
        return []


def find_dir(folder, name, depth=0):
    """按名字找子目录（最多 3 层）"""
    if depth > 3:
        return None
    for it in items(folder):
        try:
            nm = it.Name
        except Exception:
            continue
        if nm.lower() == name.lower() and it.IsFolder:
            return it.GetFolder
    if depth < 3:
        for it in items(folder):
            try:
                if it.IsFolder:
                    r = find_dir(it.GetFolder, name, depth + 1)
                    if r is not None:
                        return r
            except Exception:
                continue
    return None


def walk_pkgs(folder, path, depth, maxdepth, budget):
    if depth > maxdepth or budget[0] <= 0:
        return
    for it in items(folder):
        budget[0] -= 1
        if budget[0] <= 0:
            return
        try:
            nm = it.Name
            isf = bool(it.IsFolder)
        except Exception:
            continue
        p = path + "/" + nm
        low = nm.lower()
        if isf and any(w in low for w in WANT):
            print("  ★★★ HIT 目录:", p)
            sys.stdout.flush()
            found.append(("DIR", p))
        if isf and depth < maxdepth:
            walk_pkgs(it.GetFolder, p, depth + 1, maxdepth, budget)
        elif not isf and any(w in low for w in WANT):
            print("  ★★★ HIT 文件:", p)
            sys.stdout.flush()
            found.append(("FILE", p))


def main():
    shell = win32.Dispatch("Shell.Application")
    thispc = shell.NameSpace(17)
    for d in items(thispc):
        if not any(t in d.Name for t in DEV):
            continue
        print("### 设备:", d.Name)
        sys.stdout.flush()
        for r in items(d.GetFolder):
            if not ("内部" in r.Name or "Internal" in r.Name or "存储" in r.Name):
                continue
            print("--- 存储:", r.Name)
            sys.stdout.flush()
            root = r.GetFolder
            for sub in ("Android", "android"):
                an = find_dir(root, sub)
                if an is None:
                    continue
                print("  找到 /%s" % sub)
                sys.stdout.flush()
                for t in ("data", "obb"):
                    dn = find_dir(an, t)
                    if dn is None:
                        print("    /%s/%s 不存在" % (sub, t))
                        continue
                    print("  扫描 /%s/%s 下的包名目录:" % (sub, t))
                    sys.stdout.flush()
                    n = 0
                    for it in items(dn):
                        try:
                            nm = it.Name
                        except Exception:
                            continue
                        n += 1
                        mark = "  ★" if any(w in nm.lower() for w in WANT) else "   "
                        print("%s %s" % (mark, nm))
                    print("    小计 %d 个" % n)
                    sys.stdout.flush()
            # 再深扫一层找 com2us（防止缓存不在 Android/data）
            print("  深扫 com2us（预算 30000）:")
            sys.stdout.flush()
            walk_pkgs(root, "", 0, 5, [30000])
    print("\n命中:", len(found))
    for k, p in found:
        print("   ", k, p)


if __name__ == "__main__":
    main()
