import re

META = r"D:\钓鱼发烧友脚本\artifacts\acefishing-source-review\latest-10.3.1\inputs\metadata\global-metadata.dat"
data = open(META, "rb").read()
print("metadata size:", hex(len(data)))

# 直接扫 UTF-16LE 可见 ASCII 串（IL2CPP 字符串字面量区域）
def iter_utf16(start, end):
    i = start
    while i + 2 <= end:
        if data[i] == 0 and data[i+1] == 0:
            i += 2
            continue
        buf = b""
        j = i
        while j + 2 <= end:
            c = data[j] | (data[j+1] << 8)
            if 0x20 <= c <= 0x7e:
                buf += data[j:j+2]
                j += 2
            else:
                break
        if len(buf) >= 4:
            yield i, buf.decode("utf-16-le", "replace")
        i += 2

kw = re.compile(r'(uid|token|auth|login|session|device|hub|market|uuid|lang|country|version|model|first|world|fish|casting|equip|reward|grade|map|os_|server|hash|sign|timestamp|seq|key|id_|n_|m_)', re.I)
found = set()
for off, s in iter_utf16(0, len(data)):
    if kw.search(s) and 3 <= len(s) <= 64:
        found.add(s)

print("命中候选字段名数:", len(found))
for s in sorted(found):
    print(repr(s))
