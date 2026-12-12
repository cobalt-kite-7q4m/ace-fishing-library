"""Map AOT generic method instances using the exact verified registration tables."""
import hashlib
import json
import sqlite3
import struct
from ac_emulate_loader_init import OUT

BASE = 0x8000000


def main():
    folder = OUT / "current-version-metadata-index"
    image = (OUT / "emulated-game-library/libil2cpp.virtual-memory.bin").read_bytes()
    evidence = json.loads((folder / "codegen-module-discovery.json").read_text(encoding="utf-8"))
    code = int(evidence["codegen_module_arrays"][0]["registration_address_for_unity_2021_3"], 16)
    metadata = int(evidence["metadata_registration_candidates"][0]["registration_address"], 16)

    def read(address, fmt):
        offset, size = address - BASE, struct.calcsize(fmt)
        if not 0 <= offset <= len(image) - size:
            raise ValueError("Generic registration read outside the restored native image")
        return struct.unpack_from(fmt, image, offset)

    pointer_count, pointer_array = read(code + 16, "<QQ")
    function_count, function_array = read(metadata + 32, "<QQ")
    spec_count, spec_array = read(metadata + 64, "<QQ")
    pointers = read(pointer_array, "<" + "Q" * pointer_count)
    db = sqlite3.connect(folder / "metadata.sqlite")
    method_count = db.execute("SELECT COUNT(*) FROM methods").fetchone()[0]
    db.executescript("DROP TABLE IF EXISTS generic_methods; CREATE TABLE generic_methods("
        "id INTEGER PRIMARY KEY, spec_id INTEGER, method_id INTEGER, class_inst_index INTEGER, "
        "method_inst_index INTEGER, pointer_index INTEGER, native_rva INTEGER);")
    rows, null = [], 0
    for index in range(function_count):
        spec_id, pointer_id, invoker, adjustor = read(function_array + index * 16, "<4i")
        if not 0 <= spec_id < spec_count or not 0 <= pointer_id < pointer_count:
            raise ValueError("Generic function table does not match the documented v29 native layout")
        method, class_inst, method_inst = read(spec_array + spec_id * 12, "<3i")
        if not 0 <= method < method_count:
            raise ValueError("Generic function points outside the verified method declaration table")
        address = pointers[pointer_id]
        if not address:
            null += 1
            continue
        if not BASE <= address < BASE + len(image) or address & 3:
            raise ValueError("Generic native method is outside the restored executable image")
        rows.append((index, spec_id, method, class_inst, method_inst, pointer_id, address - BASE))
    db.executemany("INSERT INTO generic_methods VALUES(?,?,?,?,?,?,?)", rows)
    db.executescript("CREATE INDEX generic_native_rva ON generic_methods(native_rva); CREATE INDEX generic_method_id ON generic_methods(method_id);")
    db.commit()
    report = {"scope": "AOT generic instances; these are multiple compiled specializations of existing metadata method declarations",
              "source_sha256": hashlib.sha256(image).hexdigest(), "native_generic_pointer_count": pointer_count,
              "generic_function_records": function_count, "method_specifications": spec_count,
              "mapped_generic_records": len(rows), "null_entries": null,
              "unique_generic_addresses": len({r[-1] for r in rows}),
              "new_addresses_beyond_direct_modules": db.execute("SELECT COUNT(DISTINCT g.native_rva) FROM generic_methods g "
                   "LEFT JOIN methods m ON m.native_rva=g.native_rva WHERE m.id IS NULL").fetchone()[0],
              "reference": "Official Perfare/Il2CppDumper Il2CppClass.cs: Il2CppGenericMethodFunctionsDefinitions, Il2CppMethodSpec"}
    (folder / "generic-method-mapping.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
