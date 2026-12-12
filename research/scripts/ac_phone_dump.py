#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Ace Fishing 真机资源拉取工具。

用途：我们手上的 patch46（内容版本 v0538）是老快照，只覆盖鱼编号 2~265 / 352~413。
当前 apk（v10.3.1）自带的水族馆鱼表有 738 条，编号到 744。
要补齐后期地图的鱼，必须从装了当前版本的手机上拿最新的 patch 目录。

要拉的东西（优先级从高到低）：
  1) files/patch_data/   —— data.txt（加密的鱼→bundle 映射表）+ ver.txt + hash.txt
  2) files/patch_font/   —— font5.txt（中文名/地图名）
  3) files/patchNN/      —— 所有 unity3d 资源包（鱼模型 + 图集都在这）

用法：
  python ac_phone_dump.py probe     探测手机与数据目录可达性（先跑这个）
  python ac_phone_dump.py dump      全量拉取
  python ac_phone_dump.py data      只拉数据表和字体表（几十 KB，先验证通路）
"""
import os
import subprocess
import sys
import time

ADB = r"D:\GameRip\_tools\platform-tools\platform-tools\adb.exe"
PKG = "com.com2us.acefishing.normal.freefull.google.global.android.common"
DEST_ROOT = r"D:\GameRip\acefishing\src\phone"

# 外部存储的候选路径（不同安卓版本/厂商路径不同）
EXT_CANDS = [
    "/sdcard/Android/data/%s/files" % PKG,
    "/storage/emulated/0/Android/data/%s/files" % PKG,
    "/mnt/sdcard/Android/data/%s/files" % PKG,
]

_SER = [None]


def serial():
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
    r = subprocess.run(cmd, capture_output=True, timeout=kw.get("timeout", 120))
    return r.returncode, r.stdout, r.stderr


def out(*args):
    """取 shell 命令的 stdout 文本。"""
    rc, so, se = sh("shell", *args)
    return rc, so.decode("utf-8", "replace"), se.decode("utf-8", "replace")


def find_pkg():
    rc, so, se = out("pm", "list", "packages")
    for l in so.splitlines():
        l = l.strip().replace("package:", "")
        if "acefish" in l.lower() or ("com2us" in l.lower() and "ace" in l.lower()):
            return l
    return None


def probe_ext(path):
    """测试某个外部路径能否被 adb 读到。"""
    rc, so, se = out("ls", "-1", path)
    if rc == 0 and so.strip():
        return sorted(x for x in so.split() if x)
    return None


def cmd_probe():
    print("=== 设备 ===")
    s = serial()
    if not s:
        print("没有已连接的设备。")
        return 1
    print("序列号:", s)
    for p in ("ro.product.model", "ro.build.version.release", "ro.build.version.sdk"):
        rc, so, se = out("getprop", p)
        print("  %-28s %s" % (p, so.strip()))

    pkg = find_pkg()
    print("\n=== 游戏包 ===")
    if not pkg:
        print("  未找到 Ace Fishing。请确认装了游戏的那台手机已连接并开了 USB 调试。")
        return 2
    print("  包名:", pkg)
    global PKG
    PKG = pkg

    rc, so, se = out("pm", "path", pkg)
    print("  安装路径:", so.strip())

    print("\n=== 数据目录可达性 ===")
    paths = [
        p.replace("com.com2us.acefishing.normal.freefull.google.global.android.common", pkg)
        for p in EXT_CANDS
    ]
    ok = None
    for p in paths:
        r = probe_ext(p)
        print("  %-62s %s" % (p, "可读（%d 项）" % len(r) if r else "不可读"))
        if r and ok is None:
            ok = (p, r)

    print("\n=== 内部目录 ===")
    rc, so, se = out("run-as", pkg, "ls", "-1", "/data/data/%s" % pkg)
    print("  run-as /data/data: %s" % ("可读" if rc == 0 else "不可读 (%s)" % se.strip()[:60]))

    if ok:
        p, items = ok
        print("\n=== files/ 下的内容 ===")
        for it in items:
            print("   ", it)
        for sub in ("patch_data", "patch_font"):
            rc, so, se = out("ls", "-1", "%s/%s" % (p, sub))
            if rc == 0:
                print("\n  %s/ :" % sub, sorted(so.split()))
        # 找 patch 目录
        rc, so, se = out("ls", "-1", p)
        dirs = [x for x in so.split() if x.startswith("patch")]
        print("\n  patch* 目录:", sorted(dirs))
        for d in sorted(dirs):
            rc2, so2, se2 = out("du", "-sh", "%s/%s" % (p, d))
            print("    %-12s %s" % (d, so2.strip()))
    else:
        print("\n数据目录全部不可读（Android 11+ 常见）。")
        print("解决办法二选一：")
        print("  A. 用手机自带「文件管理」把 Android/data/%s/files 整个复制到" % pkg)
        print("     内部存储的 Download 目录，再让我从 Download 拉。")
        print("  B. 用 adb backup 导出（脚本里 backup 子命令）。")
    return 0


def pull(remote, local, quiet=False):
    os.makedirs(os.path.dirname(local), exist_ok=True)
    rc, so, se = sh("pull", remote, local, timeout=1800)
    if not quiet:
        tag = "OK " if rc == 0 else "FAIL"
        print("  [%s] %s" % (tag, remote))
    return rc == 0


def resolve_files_dir():
    pkg = find_pkg() or PKG
    for tpl in ("/sdcard/Android/data/%s/files", "/storage/emulated/0/Android/data/%s/files",
                "/mnt/sdcard/Android/data/%s/files"):
        p = tpl % pkg
        if probe_ext(p):
            return pkg, p
    return pkg, None


def cmd_data():
    pkg, base = resolve_files_dir()
    if not base:
        print("数据目录不可读，先跑 probe 看替代方案。")
        return 2
    stamp = time.strftime("%Y%m%d_%H%M")
    dst = os.path.join(DEST_ROOT, "dump_" + stamp)
    print("包名:", pkg)
    print("远端:", base)
    print("落地:", dst)
    ok = 0
    for sub in ("patch_data", "patch_font"):
        for f in ("data.txt", "ver.txt", "hash.txt", "font5.txt",
                  "bm_ch_hans.txt", "chatword.txt"):
            r = "%s/%s/%s" % (base, sub, f)
            rc, so, se = out("ls", r)
            if rc != 0:
                continue
            ok += pull(r, os.path.join(dst, sub, f))
    print("\n拉到 %d 个文件 -> %s" % (ok, dst))
    return 0


def cmd_dump():
    pkg, base = resolve_files_dir()
    if not base:
        print("数据目录不可读，先跑 probe。")
        return 2
    stamp = time.strftime("%Y%m%d_%H%M")
    dst = os.path.join(DEST_ROOT, "dump_" + stamp)
    print("包名:", pkg)
    print("远端:", base)
    print("落地:", dst)

    rc, so, se = out("ls", "-1", base)
    dirs = sorted(x for x in so.split() if x.startswith("patch"))
    print("将拉取:", dirs)

    t0 = time.time()
    total = 0
    for d in dirs:
        n = 0
        # 逐文件拉，方便断点续传与进度显示
        rc, so, se = out("ls", "-1", "%s/%s" % (base, d))
        files = sorted(x for x in so.split() if x.endswith(".unity3d"))
        print("\n--- %s  共 %d 个 unity3d ---" % (d, len(files)))
        for i, f in enumerate(files):
            r = "%s/%s/%s" % (base, d, f)
            l = os.path.join(dst, d, f)
            if os.path.exists(l):
                n += 1
                continue
            if pull(r, l, quiet=True):
                n += 1
            if (i + 1) % 50 == 0:
                print("    %d/%d  (%.0fs)" % (i + 1, len(files), time.time() - t0))
        total += n
        print("  完成 %d 个" % n)
    print("\n全部完成：%d 个包，用时 %.0fs，落地 %s" % (total, time.time() - t0, dst))

    # 数据表
    cmd_data()
    return 0


def cmd_backup():
    """Android 11+ 读不到 /sdcard/Android/data 时的兜底。"""
    pkg = find_pkg() or PKG
    dst = os.path.join(DEST_ROOT, "backup.ab")
    os.makedirs(DEST_ROOT, exist_ok=True)
    print("正在备份 %s -> %s" % (pkg, dst))
    print("（手机屏幕上会要求确认备份，请输入密码或直接点「备份我的数据」）")
    rc, so, se = sh("backup", "-f", dst, "-noapk", pkg, timeout=600)
    print("返回码", rc)
    if os.path.exists(dst):
        print("备份文件 %.1f MB" % (os.path.getsize(dst) / 1048576))
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(0)
    c = sys.argv[1]
    if c == "probe":
        sys.exit(cmd_probe())
    if c == "data":
        sys.exit(cmd_data())
    if c == "dump":
        sys.exit(cmd_dump())
    if c == "backup":
        sys.exit(cmd_backup())
    print(__doc__)
