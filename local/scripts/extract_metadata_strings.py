import struct, re

META = r"D:\钓鱼发烧友脚本\artifacts\acefishing-source-review\latest-10.3.1\inputs\metadata\global-metadata.dat"
data = open(META, "rb").read()
print("metadata size:", hex(len(data)))

sanity = struct.unpack_from("<I", data, 0)[0]
version = struct.unpack_from("<i", data, 4)[0]
print("sanity=0x%08x version=%d" % (sanity, version))

# Il2CppGlobalMetadataHeader 关键字段偏移（常见版本布局）
# 0:sanity 4:version 8:stringLiteralOffset 12:stringLiteralCount
# 16:stringLiteralDataOffset 20:stringLiteralDataCount 24:stringLiteralHashesOffset 28:stringLiteralHashesCount
sl_off   = struct.unpack_from("<i", data, 8)[0]
sl_cnt   = struct.unpack_from("<i", data, 12)[0]
sld_off  = struct.unpack_from("<i", data, 16)[0]
sld_cnt  = struct.unpack_from("<i", data, 20)[0]
print("stringLiteralOffset=0x%08x count=%d" % (sl_off, sl_cnt))
print("stringLiteralDataOffset=0x%08x count=%d" % (sld_off, sld_cnt))

# 每条 string literal 表项: int32 length(UTF-16 单元) , int32 dataIndex(字节偏移)
def read_literal(idx):
    e = sl_off + idx * 8
    if e + 8 > len(data): return None
    length, di = struct.unpack_from("<ii", data, e)
    if length <= 0 or length > 4096: return None
    start = sld_off + di
    if start + length*2 > len(data): return None
    raw = data[start:start+length*2]
    try:
        s = raw.decode("utf-16-le")
    except Exception:
        return None
    return s

all_strings = []
for i in range(sl_cnt):
    s = read_literal(i)
    if s is not None and len(s) >= 2:
        all_strings.append(s)

print("提取到字符串字面量总数:", len(all_strings))

# 聚焦登录/会话/请求相关字段名
kw = re.compile(r'(uid|token|auth|login|session|device|hub|market|uuid|lang|country|version|model|first|world|fish|casting|equip|reward|grade|map|os_|server|key|hash|sign|timestamp|seq)', re.I)
picked = sorted({s for s in all_strings if kw.search(s) and 2 <= len(s) <= 64})
print("\n=== 候选请求/会话字段名 (来自 metadata 字符串字面量) ===")
for s in picked:
    print(repr(s))

# 额外：直接搜 user_uid / hub_uid / token 是否作为整串存在
print("\n=== 精确匹配关键串 ===")
for key in ["user_uid","hub_uid","token","m_strToken","session","device_id","device_key","market","uuid","lang","country","os_version","model","app_id","api_key"]:
    if any(key.lower() == s.lower() for s in all_strings):
        print("FOUND:", key)
