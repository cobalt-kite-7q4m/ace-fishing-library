#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Ace Fishing 真机取证工具。

通过 adb 从手机上拿两样东西：
  1) 游戏当前生效的资源（比我们手上的 patch46 更新、且一定是正确版本）
  2) 游戏内图鉴/水族箱的实拍截图 —— 贴图对不对的唯一 ground truth

用法：
  python ac_phone.py devices            列出已连接设备
  python ac_phone.py find               找 Ace Fishing 包名
  python ac_phone.py info               游戏 apk 路径 + 数据目录 + 版本
  python ac_phone.py shot [名字]        截当前屏，存 notes/shots/phone/
  python ac_phone.py tap X Y            点击屏幕坐标
  python ac_phone.py swipe X1 Y1 X2 Y2  滑动
  python ac_phone.py ls <远程目录>      列目录
  python ac_phone.py pull <远> <近>     拉文件/目录
  python ac_phone.py scan               扫 sdcard 里所有 unity3d / 图片资源
  python ac_phone.py book [N]           自动翻图鉴：翻一页截一张，共 N 页

环境变量 ADB_SERIAL 可指定设备；不指定就用第一个真机。
"""
import os
import subprocess
import sys
import time

ADB = r"D:\GameRip\_tools\platform-tools\platform-tools\adb.exe"
OUT = r"D:\GameRip\acefishing\notes\shots\phone"

# Ace Fishing 包名候选关键词
PKG_KEYS = ["acefish", "com2us", "ace", "fishing"]


_SER = [None]


def serial():
    """返回要用的设备序列号：环境变量优先，否则自动取第一个已连接设备。"""
    env = os.environ.get("ADB_SERIAL")
    if env:
        return env
    if _SER[0] is None:
        r = subprocess.run([ADB, "devices"], capture_output=True, timeout=30)
        lines = r.stdout.decode("utf-8", "replace").splitlines()[1:]
        ds = [l.split()[0] for l in lines if l.strip().endswith("device")]
        _SER[0] = ds[0] if ds else ""
    return _SER[0] or None


def sh(*args, **kw):
    cmd = [ADB]
    s = serial()
    if s:
        cmd += ["-s", s]
    cmd += list(args)
    r = subprocess.run(cmd, capture_output=True, timeout=kw.get("timeout", 60))
    return r.returncode, r.stdout, r.stderr


def sh_bytes(*args):
    cmd = [ADB]
    s = serial()
    if s:
        cmd += ["-s", s]
    cmd += list(args)
    r = subprocess.run(cmd, capture_output=True, timeout=120)
    return r.returncode, r.stdout, r.stderr


def devices():
    rc, out, _ = sh("devices", "-l")
    lines = [l for l in out.decode("utf-8", "replace").splitlines() if l.strip()][1:]
    return [l.split()[0] for l in lines if "device" in l]


def find_pkg():
    rc, out, _ = sh("shell", "pm list packages")
    pkgs = [l.replace("package:", "").strip()
            for l in out.decode("utf-8", "replace").splitlines() if l.strip()]
    hits = []
    for p in pkgs:
        low = p.lower()
        if any(k in low for k in PKG_KEYS):
            hits.append(p)
    return pkgs, hits


def info(pkg):
    print("包:", pkg)
    rc, out, _ = sh("shell", "pm path " + pkg)
    print("APK 路径:", out.decode("utf-8", "replace").strip())
    rc, out, _ = sh("shell", "dumpsys package " + pkg + " | grep -E 'versionName|versionCode|firstInstallTime|lastUpdateTime'")
    print(out.decode("utf-8", "replace").strip() or "(版本信息需 root 或不可读)")

    for d in ["/sdcard/Android/data/%s" % pkg,
              "/sdcard/Android/obb/%s" % pkg,
              "/data/data/%s" % pkg]:
        rc, out, _ = sh("shell", "ls -la '%s' 2>&1 | head -20" % d)
        t = out.decode("utf-8", "replace").strip()
        print("\n--- %s ---" % d)
        print(t if "No such file" not in t else "(不存在)")


def shot(name=None):
    os.makedirs(OUT, exist_ok=True)
    if name is None:
        name = time.strftime("scr_%H%M%S")
    p = os.path.join(OUT, name + ".png")
    rc, out, err = sh_bytes("exec-out", "screencap", "-p")
    if rc != 0 or len(out) < 1000:
        print("截图失败:", err.decode("utf-8", "replace")[:300])
        return None
    open(p, "wb").write(out)
    print("已存", p, len(out), "字节")
    return p


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    cmd = sys.argv[1]

    if cmd == "devices":
        for d in devices():
            rc, out, _ = sh("-s", d, "shell", "getprop ro.product.manufacturer")
            rc2, out2, _ = sh("-s", d, "shell", "getprop ro.product.model")
            print("%-22s %s %s" % (d,
                                   out.decode("utf-8", "replace").strip(),
                                   out2.decode("utf-8", "replace").strip()))

    elif cmd == "find":
        pkgs, hits = find_pkg()
        print("总包数", len(pkgs))
        if hits:
            print("命中 Ace Fishing 候选:")
            for h in hits:
                print("  ", h)
        else:
            print("未找到含 acefish / com2us / fishing 的包")

    elif cmd == "info":
        pkg = sys.argv[2] if len(sys.argv) > 2 else None
        if not pkg:
            _, hits = find_pkg()
            pkg = hits[0] if hits else None
        if not pkg:
            print("没找到游戏，插对手机了吗？")
            return
        info(pkg)

    elif cmd == "shot":
        shot(sys.argv[2] if len(sys.argv) > 2 else None)

    elif cmd == "tap":
        sh("shell", "input", "tap", sys.argv[2], sys.argv[3])
        print("点击", sys.argv[2], sys.argv[3])

    elif cmd == "swipe":
        sh("shell", "input", "swipe", *sys.argv[2:6])
        print("滑动 ok")

    elif cmd == "ls":
        rc, out, _ = sh("shell", "ls -la '%s'" % sys.argv[2])
        print(out.decode("utf-8", "replace"))

    elif cmd == "pull":
        rc, out, err = sh_bytes("pull", sys.argv[2], sys.argv[3])
        print(out.decode("utf-8", "replace")[-1500:] or err.decode("utf-8", "replace")[-500:])

    elif cmd == "scan":
        # 扫 sdcard 里所有可能的资源文件
        pats = ["*.unity3d", "*.ab", "*.obb"]
        for pat in pats:
            rc, out, _ = sh("shell",
                            "find /sdcard/Android /sdcard/DCIM -name '%s' 2>/dev/null | head -40" % pat)
            t = out.decode("utf-8", "replace").strip()
            if t:
                print("--- %s ---" % pat)
                print(t)

    elif cmd == "book":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 10
        # 默认：右滑翻页（图鉴多为左右翻页），每次截一张
        for i in range(n):
            shot("book_%02d" % i)
            sh("shell", "input", "swipe", "900", "1000", "200", "1000", "300")
            time.sleep(1.2)
        print("翻页截图完成，共", n, "张，在", OUT)

    else:
        print(__doc__)


if __name__ == "__main__":
    main()
