import os, re

META = r"D:\钓鱼发烧友脚本\artifacts\acefishing-source-review\latest-10.3.1\inputs\metadata\global-metadata.dat"
data = open(META, "rb").read()
print("metadata size:", hex(len(data)))

# IL2CPP 字符串字面量在 metadata 里以 UTF-8 存储(带长度前缀)。
# 直接扫描可见 ASCII 串，聚焦可能的请求字段名。
# 收集所有长度>=3 的 ASCII 串
strings = []
for m in re.finditer(rb'[\x20-\x7e]{4,}', data):
    s = m.group().decode("ascii")
    strings.append((m.start(), s))

# 候选字段名/请求相关词
candidates = ["user_uid","hub_uid","u_id","n_id","s_id","m_id","device_id","device","token",
              "auth","login","session","market","uuid","lang","country","os_version","model",
              "app_id","version","first_data","world","fish","casting","equip","reward","grade"]

print("\n=== 命中的候选 key（含附近上下文） ===")
for off, s in strings:
    low = s.lower()
    if any(c in low for c in candidates):
        # 打印上下文前后若干串
        ctx = []
        for o2, s2 in strings:
            if off-120 <= o2 <= off+120 and o2 != off:
                ctx.append(s2)
        print(f"@{off:#x}: {s!r}")
        if ctx:
            print("    near:", " | ".join(ctx[:6]))
