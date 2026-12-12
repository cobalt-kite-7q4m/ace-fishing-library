"""Read-only names, typed metadata usages and generic instances from this VM image."""
from __future__ import annotations
import functools
import json
import sqlite3
import struct
from ac_emulate_loader_init import OUT
from ac_index_decoded_metadata import NAMES

BASE = 0x8000000


class NativeMetadata:
    def __init__(self):
        self.folder = OUT / "current-version-metadata-index"
        self.image = (OUT / "emulated-game-library/libil2cpp.virtual-memory.bin").read_bytes()
        self.metadata = (OUT / "emulated-metadata-loader/global-metadata.decoded.dat").read_bytes()
        self.db = sqlite3.connect(self.folder / "metadata.sqlite")
        self.db.row_factory = sqlite3.Row
        self.types = {r["id"]: dict(r) for r in self.db.execute("SELECT * FROM types")}
        self.methods = {r["id"]: dict(r) for r in self.db.execute("SELECT * FROM methods")}
        self.tables = {name: struct.unpack_from("<II", self.metadata, 8 + 8 * i) for i, name in enumerate(NAMES)}
        evidence = json.loads((self.folder / "codegen-module-discovery.json").read_text(encoding="utf-8"))
        self.registration = int(evidence["metadata_registration_candidates"][0]["registration_address"], 16)
        self.type_count, self.type_array = self.read(self.registration + 48, "<QQ")
        self.spec_count, self.spec_array = self.read(self.registration + 64, "<QQ")
        self.inst_count, self.inst_array = self.read(self.registration + 16, "<QQ")

    def read(self, address, fmt):
        start, size = address - BASE, struct.calcsize(fmt)
        if not 0 <= start <= len(self.image) - size:
            raise ValueError("Native address leaves the restored image")
        return struct.unpack_from(fmt, self.image, start)

    def type_label(self, index):
        t = self.types[index]
        return (t["namespace"] + "." if t["namespace"] else "") + t["name"]

    def method_label(self, index):
        m = self.methods[index]
        return self.type_label(m["type_id"]) + "." + m["name"]

    def type_pointer(self, index):
        if not 0 <= index < self.type_count:
            raise ValueError("Native type index is outside registration")
        return self.read(self.type_array + index * 8, "<Q")[0]

    def declaring_type(self, pointer, depth=0):
        if depth > 10:
            raise ValueError("Recursive native type definition")
        value, bits = self.read(pointer, "<QI")
        kind = (bits >> 16) & 255
        if kind in {0x11, 0x12} and value in self.types:
            return value
        if kind == 0x15:
            return self.declaring_type(self.read(value, "<Q")[0], depth + 1)
        raise ValueError("Native type is not a class/value type")

    def pointer_type_name(self, pointer, depth=0):
        if depth > 12:
            return "<recursive-type>"
        value, bits = self.read(pointer, "<QI")
        kind = (bits >> 16) & 255
        primitive = {1: "void", 2: "bool", 3: "char", 4: "sbyte", 5: "byte", 6: "short", 7: "ushort",
                     8: "int", 9: "uint", 10: "long", 11: "ulong", 12: "float", 13: "double", 14: "string", 0x1c: "object"}
        if kind in primitive:
            return primitive[kind]
        if kind in {0x11, 0x12}:
            return self.type_label(value) if value in self.types else "<null-type>"
        if kind == 0x15:
            parent, inst = self.read(value, "<QQ")
            return self.pointer_type_name(parent, depth + 1) + "<" + ",".join(self.inst_names(inst, depth + 1)) + ">"
        if kind in {0x0f, 0x1d}:
            return self.pointer_type_name(value, depth + 1) + ("*" if kind == 0x0f else "[]")
        if kind in {0x13, 0x1e}:
            return ("T" if kind == 0x13 else "M") + str(value)
        return f"<native-type-{kind:x}>"

    def inst_names(self, pointer, depth=0):
        if not pointer:
            return []
        count, array = self.read(pointer, "<QQ")
        if count > 100:
            raise ValueError("Generic argument count exceeds the documented analysis bound")
        return [self.pointer_type_name(p, depth + 1) for p in self.read(array, "<" + "Q" * count)]

    def spec(self, index):
        if not 0 <= index < self.spec_count:
            raise ValueError("Method specification index is outside registration")
        method, class_inst, method_inst = self.read(self.spec_array + 12 * index, "<3i")
        r = {"method_id": method, "name": self.method_label(method)}
        for label, inst in [("class_arguments", class_inst), ("method_arguments", method_inst)]:
            if inst >= 0:
                if inst >= self.inst_count:
                    raise ValueError("Method specification generic arguments are outside registration")
                r[label] = self.inst_names(self.read(self.inst_array + inst * 8, "<Q")[0])
        return r

    def decode_usage(self, encoded):
        if not encoded & 1 or encoded > 0xffffffff:
            raise ValueError("Not an unresolved encoded metadata usage")
        kind, index = (encoded & 0xe0000000) >> 29, (encoded & 0x1ffffffe) >> 1
        result = {"kind": kind, "index": index}
        if kind in {1, 2}:
            result["name"] = self.pointer_type_name(self.type_pointer(index))
        elif kind == 3:
            result["name"] = self.method_label(index)
        elif kind == 6:
            result.update(self.spec(index))
        elif kind == 5:
            start, size = self.tables["stringLiteral"]
            if index >= size // 8:
                raise ValueError("Literal index outside the validated table")
            length, offset = struct.unpack_from("<II", self.metadata, start + index * 8)
            data_start, data_size = self.tables["stringLiteralData"]
            if offset + length > data_size:
                raise ValueError("Literal data exceeds its validated heap")
            result["string"] = self.metadata[data_start + offset:data_start + offset + length].decode("utf-8", errors="strict")
        elif kind == 4:
            start, size = self.tables["fieldRefs"]
            if index >= size // 8:
                raise ValueError("Field reference index outside metadata")
            type_index, field_index = struct.unpack_from("<ii", self.metadata, start + index * 8)
            owner = self.declaring_type(self.type_pointer(type_index))
            t = self.types[owner]
            if not 0 <= field_index < t["field_count"]:
                raise ValueError("Field reference outside declaring type")
            field = self.db.execute("SELECT name FROM fields WHERE id=?", [t["field_start"] + field_index]).fetchone()
            result["name"] = self.type_label(owner) + "." + field["name"]
        else:
            raise ValueError("Unsupported metadata usage kind")
        return result

    def slot(self, address):
        chain = []
        for _ in range(3):
            chain.append(hex(address))
            value = self.read(address, "<Q")[0]
            try:
                decoded = self.decode_usage(value)
                return {"address_chain": chain, "encoded": hex(value), **decoded}
            except (ValueError, KeyError, UnicodeDecodeError):
                address = value
        raise ValueError("No encoded metadata usage within the reviewed pointer depth")

    def methods_at(self, rva):
        result = [{"id": m["id"], "name": self.method_label(m["id"])} for m in self.db.execute("SELECT id FROM methods WHERE native_rva=?", [rva])]
        result.extend({"generic_spec": r[0], **self.spec(r[0])} for r in self.db.execute("SELECT spec_id FROM generic_methods WHERE native_rva=?", [rva]))
        return result


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("slots", nargs="+", type=lambda s: int(s, 0))
    args = p.parse_args()
    n = NativeMetadata()
    print(json.dumps([n.slot(a) for a in args.slots], ensure_ascii=True))
