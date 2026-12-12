"""Reproduce this supplied 10.3.1 metadata decode using the native-derived key."""
import hashlib
import json
import struct
from Crypto.Cipher import AES
import lz4.block
from ac_emulate_loader_init import OUT


def main():
    source = OUT / "inputs/metadata/global-metadata.dat"
    wrapped = source.read_bytes()
    if hashlib.sha256(wrapped).hexdigest() != "5e702bcbcd49b8fe9579e1a7530448d8ca32dea17b3352e704a497c5194d1624":
        raise ValueError("Input differs from the supplied file whose native decryption was verified")
    if wrapped[:3] != b"AEI":
        raise ValueError("AEI container header missing")
    uncompressed_size, size1, size2 = struct.unpack_from("<III", wrapped, 3)
    if size1 != size2 or size2 % 16 or 31 + size2 > len(wrapped):
        raise ValueError("AEI payload lengths are not the reviewed layout")
    key = (OUT / "emulated-metadata-loader/metadata-key.native-derived.private.bin").read_bytes()
    if len(key) != 16:
        raise ValueError("Verified native AES key has the wrong size")
    compressed = AES.new(key, AES.MODE_ECB).decrypt(wrapped[31:31 + size2])
    decoded = lz4.block.decompress(compressed, uncompressed_size=uncompressed_size)
    digest = hashlib.sha256(decoded).hexdigest()
    if digest != "29e9bf03567ed20466376448282a6e2876fa19b2519bb951f028f09e56ae3ebd":
        raise ValueError("Decoded metadata did not match the independently validated result")
    target = OUT / "emulated-metadata-loader/global-metadata.decoded.dat"
    target.write_bytes(decoded)
    print(json.dumps({"decoded_bytes": len(decoded), "metadata_version": struct.unpack_from("<I", decoded, 4)[0],
                      "sha256": digest, "output": str(target)}, ensure_ascii=True))


if __name__ == "__main__":
    main()
