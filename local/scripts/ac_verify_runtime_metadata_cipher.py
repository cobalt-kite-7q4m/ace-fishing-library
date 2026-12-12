"""Check standard AES against key bytes produced by the actual native loader.

Only fixed local analysis snapshots are loaded. No keys are printed. A candidate
must reproduce the already-observed native plaintext before it is considered.
"""
import hashlib
import json
import struct
from Crypto.Cipher import AES
import lz4.block

from ac_emulate_loader_init import Emulator, OUT, UC_ARM64_REG_X0


def main():
    directory = OUT / "emulated-metadata-loader"
    e = Emulator.resume_local_checkpoint(directory / "constructor.checkpoint.private.pkl.gz")
    context = e.uc.reg_read(UC_ARM64_REG_X0)
    if context != 0x701FD520:
        raise ValueError("VM is not in the reviewed native metadata AES context")
    material = bytes(e.uc.mem_read(context, 0x3D0))
    wrapped = (OUT / "inputs/metadata/global-metadata.dat").read_bytes()
    size, first, second = struct.unpack_from("<III", wrapped, 3)
    ciphertext, iv = wrapped[31:31 + second], wrapped[15:31]
    observed = bytes(e.uc.mem_read(0x57951000, 64))
    candidates, attempts = [], 0
    for offset in range(0, len(material) - 15, 4):
        for length in [16, 24, 32]:
            raw = material[offset:offset + length]
            if len(raw) != length:
                continue
            forms = {"raw": raw, "swap32": b"".join(raw[i:i + 4][::-1] for i in range(0, length, 4))}
            for order, key in forms.items():
                for mode, cipher in [("CBC", AES.new(key, AES.MODE_CBC, iv=iv)), ("ECB", AES.new(key, AES.MODE_ECB))]:
                    attempts += 1
                    if cipher.decrypt(ciphertext[:64]) == observed:
                        candidates.append((offset, length, order, mode, key))
    report = {"scope": "Keys derived from actual native AES context; no account or server secrets",
              "native_context": hex(context), "attempts": attempts, "matches": []}
    for offset, length, order, mode, key in candidates:
        cipher = AES.new(key, AES.MODE_CBC, iv=iv) if mode == "CBC" else AES.new(key, AES.MODE_ECB)
        decoded = cipher.decrypt(ciphertext)
        observed_length = e.uc.reg_read(UC_ARM64_REG_X0 + 23)
        existing = bytes(e.uc.mem_read(0x57951000, observed_length))
        match = decoded[:observed_length] == existing
        row = {"key_schedule_offset": hex(offset), "key_bytes": length, "word_order": order,
               "mode": mode, "native_plaintext_prefix_bytes": observed_length, "native_prefix_exact_match": match,
               "decoded_prefix_hex": decoded[:32].hex(), "decompression_candidates": []}
        if not match:
            raise ValueError("AES candidate matched the header but not the full native decrypted prefix")
        key_path = directory / "metadata-key.native-derived.private.bin"
        if key_path.exists() and key_path.read_bytes() != key:
            raise ValueError("Two distinct native keys matched the same metadata prefix")
        key_path.write_bytes(key)
        (directory / "metadata-decrypted-compressed.bin").write_bytes(decoded)
        for trim in range(0, 17):
            try:
                data = lz4.block.decompress(decoded[:len(decoded) - trim] if trim else decoded, uncompressed_size=size)
            except lz4.block.LZ4BlockError:
                continue
            if len(data) != size or data[:4] != bytes.fromhex("af1bb1fa"):
                continue
            target = directory / "global-metadata.decoded.dat"
            target.write_bytes(data)
            row["decompression_candidates"].append({"trim_bytes": trim, "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(), "magic": hex(struct.unpack_from("<I", data)[0]),
                "version": struct.unpack_from("<I", data, 4)[0], "path": str(target)})
        report["matches"].append(row)
    (OUT / "runtime-metadata-cipher-verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=True))


if __name__ == "__main__":
    main()
