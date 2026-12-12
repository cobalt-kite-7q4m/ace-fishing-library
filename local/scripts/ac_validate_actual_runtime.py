"""Cross-check the offline restoration against the captured real game load."""
from __future__ import annotations
import hashlib
import json
import struct
from ac_native_metadata import NativeMetadata, BASE


def main():
    n = NativeMetadata()
    folder = n.folder.parent / "lab-runtime-capture-20261029"
    capture = json.loads((folder / "capture-validation.json").read_text(encoding="utf-8"))
    if capture.get("error"):
        raise ValueError("The real runtime capture did not complete")
    actual = (folder / "libil2cpp.actual-runtime.private.bin").read_bytes()
    metadata = (folder / "global-metadata.actual-runtime.dat").read_bytes()
    base = int(capture["module_base"], 16)

    def read(address, fmt):
        start, size = address - base, struct.calcsize(fmt)
        if not 0 <= start <= len(actual) - size:
            raise ValueError("Actual native pointer lies outside the captured module")
        return struct.unpack_from(fmt, actual, start)

    starts = [r[0] for r in n.db.execute("SELECT native_rva FROM methods WHERE native_rva>0 UNION SELECT native_rva FROM generic_methods WHERE native_rva>0 ORDER BY native_rva")]
    exact, short, mismatches = 0, 0, []
    compared = 0
    for i, rva in enumerate(starts):
        length = min(128, starts[i + 1] - rva) if i + 1 < len(starts) else 128
        if rva + length > len(actual) or length <= 0:
            raise ValueError("Mapped method prefix is outside the actual runtime image")
        a, b = actual[rva:rva + length], n.image[rva:rva + length]
        if a == b:
            exact += 1
        else:
            mismatches.append({"rva": hex(rva), "compared_bytes": length,
                               "first_16_bytes_equal": a[:16] == b[:16],
                               "methods": n.methods_at(rva)[:5]})
        short += length < 128
        compared += length
    focused = []
    for rva in [0x26EFE5C, 0x3F6C4B8, 0x3F6CF2C, 0x3F6D484, 0x3E70EE8, 0x3E73208,
                0x4A1C80C, 0x4B50F90, 0x4B4D724, 0x154ACA0, 0x18C3B68]:
        index = starts.index(rva)
        end = starts[index + 1]
        focused.append({"rva": hex(rva), "methods": n.methods_at(rva), "extent_end_rva": hex(end),
                        "compared_bytes": end - rva, "exact_match": actual[rva:end] == n.image[rva:end],
                        "extent_note": "Ends at the next known direct/generic method entry; not a recovered source boundary"})

    # The codegen module layout is moduleName/count/methodPointers. Its exact
    # current-version address was already independently identified offline.
    module_rva = 0x61FF8B8
    name_ptr, count, pointers = read(base + module_rva, "<QQQ")
    name_start = name_ptr - base
    if not 0 <= name_start < len(actual):
        raise ValueError("Module name is outside the actual load")
    name = actual[name_start:actual.index(0, name_start)].decode("utf-8")
    if name != "Assembly-CSharp.dll" or count != 125921:
        raise ValueError("Actual codegen module does not match supplied game metadata")
    pointer_rows = read(pointers, "<" + "Q" * count)
    method_rows = n.db.execute("SELECT m.token,m.native_rva FROM methods m JOIN types t ON t.id=m.type_id JOIN images i ON i.id=t.image_id WHERE i.name=?", [name]).fetchall()
    actual_mapped, disagreement = 0, []
    for m in method_rows:
        rid = (m["token"] & 0xFFFFFF) - 1
        pointer = pointer_rows[rid]
        value = pointer - base if pointer else None
        if value != m["native_rva"]:
            disagreement.append({"token": hex(m["token"]), "runtime_rva": hex(value) if value is not None else None,
                                 "offline_rva": hex(m["native_rva"]) if m["native_rva"] is not None else None})
        actual_mapped += pointer != 0
    report = {"scope": "Read-only comparison of actual no-injection emulator capture and offline restoration",
              "game_version": "10.3.1", "actual_module_base": hex(base),
              "actual_native_image_sha256": hashlib.sha256(actual).hexdigest(),
              "metadata_exact_byte_match": metadata == n.metadata,
              "metadata_sha256": hashlib.sha256(metadata).hexdigest(),
              "method_prefixes": {"unique_native_entries": len(starts), "exact_matches": exact,
                                  "compared_bytes": compared, "prefixes_under_128_bytes": short,
                                  "mismatches": mismatches},
              "focused_resource_function_extents": focused,
              "main_codegen_module": {"name": name, "method_slots": count,
                                      "metadata_method_rows_checked": len(method_rows), "nonnull_pointers": actual_mapped,
                                      "rva_disagreements": disagreement},
              "working_modification_verified": False,
              "limitations": ["The original game was paused for capture, not played through a local backend",
                              "Whole native images differ because relocations and runtime state differ",
                              "The bounded native-prefix comparison is not a reconstruction of original C# method bodies"]}
    report["all_cross_checks_passed"] = (report["metadata_exact_byte_match"] and not mismatches
                                         and not disagreement and all(x["exact_match"] for x in focused))
    (folder / "actual-vs-offline-validation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"metadata_exact_byte_match": report["metadata_exact_byte_match"],
                      "native_prefixes": len(starts), "prefix_matches": exact, "prefix_mismatches": len(mismatches),
                      "focused_extents_match": all(x["exact_match"] for x in focused),
                      "main_module_pointer_disagreements": len(disagreement),
                      "all_cross_checks_passed": report["all_cross_checks_passed"]}))


if __name__ == "__main__":
    main()
