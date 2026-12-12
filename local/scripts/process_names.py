"""进程识别：把 Android 的进程名翻译成人话。

Android 的进程列表里混着内核线程、系统服务、HAL 守护进程，
对使用者没有意义。这个模块负责：
  1. 过滤掉纯系统进程
  2. 把包名翻译成中文应用名
  3. 给每个进程标注一句人话说明
"""

import re

# 系统进程前缀，一律不显示
SYSTEM_PREFIXES = (
    "/system/", "/sbin/", "/init", "/apex/", "/data/local/tmp/frida",
    "debuggerd", "logd", "vold", "servicemanager", "hwservicemanager",
    "mediaserver", "media.codec", "media.extractor", "mediadrm",
    "surfaceflinger", "netd", "rild", "zygote", "installd", "keystore",
    "storaged", "gatekeeperd", "healthd", "audioserver", "drmserver",
    "vendor.", "android.hardware.", "android.process.",
    "com.android.systemui", "com.android.phone", "com.android.bluetooth",
    "com.android.nfc", "com.android.settings", "system_server",
    "kworker", "ksoftirqd", "irq/", "migration/", "rcu_",
    "frida-server", "libpcapd", "tcpdump",
)

# 这些名字即使出现在进程表里，也是系统级的（ps 输出的边角）
SYSTEM_NAMES = frozenset({
    "ps", "logcat", "services", "app_process", "cmd", "sh", "su",
    "dumpstate", "dumpsys", "monkey", "input", "am", "pm", "settings",
    "latin", "qqpinyin", "extractor", "codec", "mediadrm", "bootanim",
    "logd", "adbd", "init", "zygote", "zygote64", "zygote32",
})

# 已知包名 → 中文名
KNOWN_APPS = {
    "com.com2us.acefishing.normal.freefull.google.global.android.common": "钓鱼发烧友（国际版）",
    "com.com2us.acefishing.normal": "钓鱼发烧友（中国版）",
    "com.tencent.mm": "微信",
    "com.tencent.mobileqq": "QQ",
    "com.tencent.tmgp.sgame": "王者荣耀",
    "com.tencent.tmgp.pubgmhd": "和平精英",
    "com.eg.android.AlipayGphone": "支付宝",
    "com.taobao.taobao": "淘宝",
    "com.jingdong.app.mall": "京东",
    "com.xingin.xhs": "小红书",
    "com.ss.android.ugc.aweme": "抖音",
    "com.sina.weibo": "微博",
    "com.netease.cloudmusic": "网易云音乐",
    "com.tencent.qqmusic": "QQ音乐",
    "com.android.chrome": "Chrome 浏览器",
    "com.android.vending": "Google Play 商店",
    "com.google.android.gms": "Google 服务",
    "com.google.android.gsf": "Google 框架",
    "com.pcapdroid.mitm": "PCAPdroid 抓包",
    "com.emanuelef.remote_capture": "PCAPdroid",
    "com.vphonegaga.titan": "光速虚拟机",
    "com.android.launcher3": "桌面启动器",
    "android.process.media": "媒体存储",
    "android.process.acore": "系统通讯录",
    "com.android.smspush": "短信推送",
    "com.android.keychain": "证书管理",
    "com.android.providers.downloads": "下载管理",
    "com.android.mms": "短信",
    "com.android.dialer": "拨号",
    "com.android.contacts": "联系人",
    "com.android.camera": "相机",
    "com.android.gallery3d": "相册",
    "com.android.documentsui": "文件管理",
    "com.android.packageinstaller": "安装程序",
    "com.android.defcontainer": "应用安装服务",
    "com.android.vpndialogs": "VPN 授权弹窗",
    "com.android.shell": "ADB Shell",
    "com.android.webview": "WebView 组件",
    "com.google.android.webview": "WebView 组件",
    "com.termux": "Termux 终端",
}

# 包名里的关键词 → 推断说明
HINTS = (
    ("acefishing", "钓鱼发烧友（游戏）"),
    ("com2us", "Com2uS 游戏"),
    ("hive", "Hive 平台服务"),
    ("appguard", "AppGuard 加固"),
    ("frida", "Frida 注入框架"),
    ("pcap", "抓包工具"),
    ("xposed", "Xposed 框架"),
    ("magisk", "Magisk Root"),
    ("supersu", "Root 管理"),
    ("superuser", "Root 管理"),
)


def humanize(name: str) -> tuple[str, str]:
    """返回 (显示名, 说明)。说明为 "system" 表示应折叠隐藏。"""
    # 去掉路径和参数
    raw = name.split()[0] if name else ""
    base = raw.rsplit("/", 1)[-1]

    if not raw:
        return "", "system"

    # 绝对路径 → 系统二进制
    if raw.startswith("/"):
        return "", "system"

    # 系统进程名前缀匹配
    if base in SYSTEM_NAMES or raw in SYSTEM_NAMES:
        return "", "system"
    if any(base.startswith(p) for p in SYSTEM_PREFIXES if not p.startswith("/")):
        return "", "system"

    # 已知应用
    if raw in KNOWN_APPS:
        return KNOWN_APPS[raw], ""

    # 工具类关键词
    lowered = raw.lower()
    for keyword, label in HINTS:
        if keyword in lowered:
            return label, ""

    # 分包进程：com.foo.bar:remote
    if ":" in raw:
        package, sub = raw.split(":", 1)
        label = KNOWN_APPS.get(package, package.rsplit(".", 1)[-1])
        return f"{label}（{sub}）", ""

    # 没有反斜杠也没有点，是裸命令名（ps/logcat 之类已被上面拦掉）
    if "." not in raw:
        return "", "system"

    # 普通应用：取包名最后一段
    segments = raw.split(".")
    if len(segments) < 3:
        return "", "system"
    return segments[-1], "app"


def classify(processes):
    """把进程分成 (应用, 系统) 两组。

    同一 App 的多个进程会合并成一条，标注「共 N 个进程」，
    避免用户面对多个同名条目无从下手。

    返回:
      apps:   [(pid, 显示名, 原始名, 进程数)]
      system: [(pid, 显示名, 原始名, 进程数)]
    """
    grouped = {}
    for pid, name in processes:
        label, kind = humanize(name)
        if kind == "system" or not label:
            key = ("sys", name.rsplit("/", 1)[-1])
            grouped.setdefault(key, [label or name.rsplit("/", 1)[-1], name, 0, pid])
            grouped[key][2] += 1
            continue
        # 主进程优先作为代表：包名本身不带冒号
        key = ("app", label)
        entry = grouped.setdefault(key, [label, name, 0, pid])
        entry[2] += 1
        if ":" not in name and ":" in entry[1]:
            entry[1] = name
            entry[3] = pid

    apps, system = [], []
    for (kind, _), (label, raw, count, pid) in grouped.items():
        item = (pid, label, raw, count)
        (apps if kind == "app" else system).append(item)
    apps.sort(key=lambda x: x[1])
    system.sort(key=lambda x: x[1])
    return apps, system
