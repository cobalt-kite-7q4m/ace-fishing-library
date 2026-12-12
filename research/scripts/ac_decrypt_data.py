# -*- coding: utf-8 -*-
"""
Ace Fishing patch_data/data.txt 解密器

格式（来自 FirstScene.LoadGameDataFromNu + PhpManager.DecBin 反编译）：
    [0:16]    md5(解压后的明文)
    [16:20]   int32 = LZF 解压后的长度
    [20:36]   md5(XOR 解密后的字节)
    [36:]     XOR 密文  ->  LZF 解压  ->  UTF-8 文本

XOR 规则： idx = (acc + i + 37) % 256 ；acc 累加 i
           out[i] = cipher[i] ^ TABLE[idx]
TABLE 是 DecBin 里的 256 字节常量。

用法： python ac_decrypt_data.py <data.txt> [输出路径]
"""
import hashlib
import re
import struct
import sys
import zipfile

SRC_CS = r"C:/Users/LOCAL_USER/AppData/Local/Temp/acsrc/PhpManager.cs"


def load_table(path=SRC_CS):
    """从反编译源码里抠出 DecBin 内的 256 字节表"""
    s = open(path, encoding="utf-8", errors="replace").read()
    i = s.index("private IEnumerator DecBin")
    seg = s[i:i + 6000]
    m = re.search(r"new byte\[256\]\s*\{(.*?)\}", seg, re.S)
    if not m:
        raise RuntimeError("没找到 XOR 表")
    nums = [int(x) for x in re.findall(r"\d+", m.group(1))]
    if len(nums) != 256:
        raise RuntimeError("表长度不是 256：%d" % len(nums))
    return bytes(nums)


def lzf_decompress(data, expected_len=0):
    """标准 liblzf 解压"""
    out = bytearray()
    i, n = 0, len(data)
    while i < n:
        ctrl = data[i]
        i += 1
        if ctrl < 32:                       # 字面量段
            ln = ctrl + 1
            out += data[i:i + ln]
            i += ln
        else:                               # 回溯引用
            ln = ctrl >> 5
            if ln == 7:
                ln += data[i]
                i += 1
            ref = len(out) - ((ctrl & 0x1F) << 8) - data[i] - 1
            i += 1
            if ref < 0:
                raise ValueError("回溯越界 @%d" % i)
            for k in range(ln + 2):
                out.append(out[ref + k])
    if expected_len and len(out) != expected_len:
        print("  [注意] 解压长度 %d，头部声明 %d" % (len(out), expected_len))
    return bytes(out)


def decrypt(raw, table, verbose=True):
    md5_outer = raw[0:16]
    out_len = struct.unpack("<i", raw[16:20])[0]
    payload = raw[20:]
    md5_inner = payload[0:16]
    cipher = payload[16:]

    buf = bytearray(cipher)
    acc = 0
    for i in range(len(buf)):
        acc = (acc + i + 37) % 256
        buf[i] ^= table[acc]
    got_inner = hashlib.md5(bytes(buf)).digest()
    if verbose:
        print("  头部声明解压长度 : %d" % out_len)
        print("  密文长度         : %d" % len(cipher))
        print("  内层 MD5         : %s" % ("通过" if got_inner == md5_inner else "失败"))
    if got_inner != md5_inner:
        return None, {"outer": False, "inner": False}

    plain = lzf_decompress(bytes(buf), out_len)
    got_outer = hashlib.md5(plain).digest()
    ok = got_outer == md5_outer
    if verbose:
        print("  明文长度         : %d" % len(plain))
        print("  外层 MD5         : %s" % ("通过" if ok else "失败"))
    return plain, {"outer": ok, "inner": True, "size": len(plain)}


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    src = sys.argv[1]
    if src.lower().endswith(".zip"):
        z = zipfile.ZipFile(src)
        name = [n for n in z.namelist() if n.endswith("patch_data/data.txt")][0]
        raw = z.read(name)
    else:
        raw = open(src, "rb").read()
    print("读入 %d 字节" % len(raw))
    table = load_table()
    print("XOR 表 %d 字节，首 6 个 %s" % (len(table), list(table[:6])))
    plain, info = decrypt(raw, table)
    if plain is None:
        print("解密失败")
        return
    out = sys.argv[2] if len(sys.argv) > 2 else r"D:/GameRip/acefishing/src/decrypted/data_plain.txt"
    open(out, "wb").write(plain)
    print("明文 -> %s" % out)
    try:
        txt = plain.decode("utf-8")
        print("UTF-8 解码成功，前 300 字：")
        print(txt[:300])
    except UnicodeDecodeError as e:
        print("UTF-8 解码失败：%s" % e)
        print(plain[:120])


if __name__ == "__main__":
    main()
