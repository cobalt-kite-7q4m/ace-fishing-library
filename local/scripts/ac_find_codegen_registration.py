"""Find current codegen modules by exact image name, method-token count and pointers."""
from __future__ import annotations
import json
import sqlite3
import struct
from ac_emulate_loader_init import OUT

BASE = 0x8000000


def positions(data, needle):
    start = 0
    while (start := data.find(needle, start)) >= 0:
        yield start
        start += 1


def main():
    data = (OUT / "emulated-game-library/libil2cpp.virtual-memory.bin").read_bytes()
    database = OUT / "current-version-metadata-index/metadata.sqlite"
    db = sqlite3.connect(database)
    images = db.execute("SELECT i.id,i.name,COALESCE(MAX(m.token & 16777215),0) FROM images i "
                        "LEFT JOIN types t ON t.image_id=i.id LEFT JOIN methods m ON m.type_id=t.id GROUP BY i.id").fetchall()

    def pointer(address, count=1):
        offset = address - BASE
        if offset < 0 or offset + count * 8 > len(data):
            return None
        return struct.unpack_from("<" + "Q" * count, data, offset)

    modules = []
    for image_id, name, expected in images:
        if not expected:
            continue
        found = []
        for name_offset in positions(data, name.encode() + b"\0"):
            for location in positions(data, struct.pack("<Q", BASE + name_offset)):
                if location & 7 or location + 24 > len(data):
                    continue
                module_name, count, method_pointers = struct.unpack_from("<3Q", data, location)
                if count != expected:
                    continue
                methods = pointer(method_pointers, count)
                if methods is None:
                    continue
                valid = [m == 0 or (BASE <= m < BASE + len(data) and not m & 3) for m in methods]
                if not all(valid):
                    continue
                found.append({"module_address": hex(BASE + location), "module_rva": hex(location),
                              "method_pointers_address": hex(method_pointers), "method_count": count,
                              "nonnull_methods": sum(bool(m) for m in methods)})
        modules.append({"image_id": image_id, "name": name, "expected_method_tokens": expected, "candidates": found})
    registry = []
    known = {int(c["module_address"], 16) for row in modules for c in row["candidates"]}
    # Generated metadata-only images need not have their own codegen module.
    for module_count in range(len(images) - 6, len(images) + 4):
        for offset in positions(data, struct.pack("<Q", module_count)):
            if offset & 7 or offset + 16 > len(data):
                continue
            array = struct.unpack_from("<Q", data, offset + 8)[0]
            members = pointer(array, module_count)
            if members is None:
                continue
            matches = sum(m in known for m in members)
            if matches >= module_count - 4:
                registry.append({"count_field_address": hex(BASE + offset), "array_address": hex(array), "count": module_count,
                                 "registration_address_for_unity_2021_3": hex(BASE + offset - 0x68),
                                 "matching_modules": matches, "members": [hex(m) for m in members]})
    metadata_registry = []
    type_count = db.execute("SELECT COUNT(*) FROM types").fetchone()[0]
    for offset in positions(data, struct.pack("<Q", type_count)):
        if offset & 7 or offset < 80 or offset + 32 > len(data):
            continue
        a, first, b, second = struct.unpack_from("<4Q", data, offset)
        if a == b == type_count and pointer(first, type_count) is not None and pointer(second, type_count) is not None:
            metadata_registry.append({"field_offsets_count_address": hex(BASE + offset),
                                      "registration_address": hex(BASE + offset - 80),
                                      "field_offsets": hex(first), "type_definition_sizes": hex(second), "type_count": type_count})
    report = {"scope": "Exact metadata-image names, per-image token counts, and in-image method pointers checked; candidate registration structures",
              "base": hex(BASE), "modules": modules, "codegen_module_arrays": registry, "metadata_registration_candidates": metadata_registry,
              "images_with_unique_module": sum(len(r["candidates"]) == 1 for r in modules)}
    destination = OUT / "current-version-metadata-index/codegen-module-discovery.json"
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"images_with_unique_module": report["images_with_unique_module"],
                      "main_module": modules[:1], "codegen_module_arrays": registry,
                      "metadata_registration_candidates": metadata_registry}, ensure_ascii=True))


if __name__ == "__main__":
    main()
