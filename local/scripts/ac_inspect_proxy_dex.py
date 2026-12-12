"""Extract a specific shipped Java proxy method to guide faithful JNI modeling."""
from __future__ import annotations

import functools
import json
import struct
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "acefishing-source-review" / "latest-10.3.1"
APK = ROOT / ".cache" / "android" / "AceFishing_1031.apk"
TARGET = "Lcom/inca/security/Proxy/iIiIiIiIii;"


def uleb(data: bytes, position: int) -> tuple[int, int]:
    value = 0
    for shift in range(0, 35, 7):
        item = data[position]
        position += 1
        value |= (item & 127) << shift
        if not item & 128:
            return value, position
    raise ValueError("Malformed ULEB128")


class Dex:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.strings, self.string_offset = struct.unpack_from("<II", data, 0x38)
        self.types, self.type_offset = struct.unpack_from("<II", data, 0x40)
        self.protos, self.proto_offset = struct.unpack_from("<II", data, 0x48)
        self.fields, self.field_offset = struct.unpack_from("<II", data, 0x50)
        self.methods, self.method_offset = struct.unpack_from("<II", data, 0x58)
        self.classes, self.class_offset = struct.unpack_from("<II", data, 0x60)

    @functools.lru_cache(maxsize=None)
    def string(self, index: int) -> str:
        offset = struct.unpack_from("<I", self.data, self.string_offset + 4 * index)[0]
        _, start = uleb(self.data, offset)
        return self.data[start:self.data.index(0, start)].decode("utf-8", errors="replace")

    def typename(self, index: int) -> str:
        return self.string(struct.unpack_from("<I", self.data, self.type_offset + index * 4)[0])

    def method(self, index: int) -> dict:
        owner, proto, name = struct.unpack_from("<HHI", self.data, self.method_offset + index * 8)
        _, returns, parameters = struct.unpack_from("<III", self.data, self.proto_offset + proto * 12)
        count = struct.unpack_from("<I", self.data, parameters)[0] if parameters else 0
        arguments = [self.typename(struct.unpack_from("<H", self.data, parameters + 4 + i * 2)[0]) for i in range(count)]
        return {"owner": self.typename(owner), "name": self.string(name),
                "signature": "(" + "".join(arguments) + ")" + self.typename(returns)}

    def field(self, index: int) -> str:
        owner, kind, name = struct.unpack_from("<HHI", self.data, self.field_offset + index * 8)
        return self.typename(owner) + "->" + self.string(name) + ":" + self.typename(kind)

    def instructions(self, offset: int) -> dict:
        registers, ins, outs, tries, debug, count = struct.unpack_from("<HHHHII", self.data, offset)
        if offset + 16 + count * 2 > len(self.data):
            raise ValueError("Code item exceeds DEX bounds")
        words = struct.unpack_from("<" + "H" * count, self.data, offset + 16)
        widths = {i: 2 for i in [2, 5, 8, 0x13, 0x15, 0x16, 0x19, 0x1A, 0x1C, 0x1F, 0x20, 0x22, 0x23, 0x29]}
        widths.update({i: 2 for i in [*range(0x2D, 0x3E), *range(0x44, 0x6E), *range(0x90, 0xB0), *range(0xD0, 0xE3), 0xFE, 0xFF]})
        widths.update({i: 3 for i in [3, 6, 9, 0x14, 0x17, 0x1B, 0x24, 0x25, 0x26, 0x2A, 0x2B, 0x2C, *range(0x6E, 0x73), *range(0x74, 0x79), 0xFC, 0xFD]})
        widths.update({0x18: 5, 0xFA: 4, 0xFB: 4})
        lines = []
        position = 0
        while position < count:
            word = words[position]
            opcode = word & 255
            size = widths.get(opcode, 1)
            label = ""
            if word == 0x0100:  # packed-switch payload, not executable opcodes
                size = 4 + 2 * words[position + 1]
                label = "packed-switch-payload"
            elif word == 0x0200:
                size = 2 + 4 * words[position + 1]
                label = "sparse-switch-payload"
            elif word == 0x0300:
                element_width = words[position + 1]
                elements = words[position + 2] | (words[position + 3] << 16)
                size = 4 + (element_width * elements + 1) // 2
                label = "fill-array-data-payload"
            elif opcode == 0x12:
                literal = word >> 12
                label = f"const/4 v{(word >> 8) & 15}, {literal if literal < 8 else literal - 16}"
            elif opcode == 0x0F:
                label = f"return v{word >> 8}"
            elif opcode == 0x0E:
                label = "return-void"
            elif opcode in {0x1A, 0x1B}:
                index = words[position + 1] | ((words[position + 2] << 16) if opcode == 0x1B else 0)
                label = "const-string " + repr(self.string(index))
            elif 0x52 <= opcode <= 0x6D:
                label = ("field-op " + hex(opcode) + " " + self.field(words[position + 1]))
            elif opcode in {*range(0x6E, 0x73), *range(0x74, 0x79)}:
                label = "invoke " + json.dumps(self.method(words[position + 1]), ensure_ascii=False)
            elif opcode == 0x13:
                label = f"const/16 v{word >> 8}, {struct.unpack('<h', struct.pack('<H', words[position + 1]))[0]}"
            if position + size > count:
                raise ValueError("DEX instruction or payload exceeds the code item")
            lines.append({"unit_offset": position, "words": [f"{x:04x}" for x in words[position:position + size]], "decoded_subset": label})
            position += size
        return {"registers": registers, "input_words": ins, "code_units": count, "instructions": lines}

    def find(self, target: str | None = None) -> list | None:
        for index in range(self.classes):
            fields = struct.unpack_from("<8I", self.data, self.class_offset + 32 * index)
            if self.typename(fields[0]) != (target or TARGET):
                continue
            position = fields[6]
            if position == 0:
                return []
            counts = []
            for _ in range(4):
                value, position = uleb(self.data, position)
                counts.append(value)
            for _ in range(counts[0] + counts[1]):
                _, position = uleb(self.data, position)
                _, position = uleb(self.data, position)
            methods = []
            for count in counts[2:]:
                method_index = 0
                for _ in range(count):
                    delta, position = uleb(self.data, position)
                    flags, position = uleb(self.data, position)
                    code, position = uleb(self.data, position)
                    method_index += delta
                    row = {**self.method(method_index), "flags": hex(flags), "code_offset": hex(code)}
                    if code:
                        row["code"] = self.instructions(code)
                    methods.append(row)
            return methods
        return None


def main() -> None:
    with zipfile.ZipFile(APK) as archive:
        for entry in archive.namelist():
            if entry.startswith("classes") and entry.endswith(".dex"):
                methods = Dex(archive.read(entry)).find()
                if methods is not None:
                    report = {"apk": str(APK), "dex": entry, "target": TARGET, "methods": methods,
                              "note": "Decoded mnemonics are a limited subset; raw code units retained for verification."}
                    (OUT / "proxy-dex-methods.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                    print(json.dumps({"dex": entry, "method_count": len(methods),
                                      "selected": [m for m in methods if m["name"] in {"IIiiIIiiII", "<clinit>"}]}, ensure_ascii=False, indent=2))
                    return
    raise SystemExit("Target proxy class not found in shipped DEX files")


if __name__ == "__main__":
    main()
