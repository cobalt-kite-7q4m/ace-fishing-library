"""Validate and index v31 metadata declarations, without inventing method bodies.

Layouts checked against Perfare/Il2CppDumper's MetadataClass.cs. Native type
indices stay numeric until the current binary's registration tables are mapped.
"""
from __future__ import annotations
import functools
import hashlib
import json
import sqlite3
import struct
from pathlib import Path
from ac_emulate_loader_init import OUT

NAMES = ["stringLiteral", "stringLiteralData", "string", "events", "properties", "methods",
         "parameterDefaultValues", "fieldDefaultValues", "fieldAndParameterDefaultValueData",
         "fieldMarshaledSizes", "parameters", "fields", "genericParameters", "genericParameterConstraints",
         "genericContainers", "nestedTypes", "interfaces", "vtableMethods", "interfaceOffsets",
         "typeDefinitions", "images", "assemblies", "fieldRefs", "referencedAssemblies",
         "attributeData", "attributeDataRange", "unresolvedVirtualCallParameterTypes",
         "unresolvedVirtualCallParameterRanges", "windowsRuntimeTypeNames", "windowsRuntimeStrings",
         "exportedTypeDefinitions"]


def main():
    source = OUT / "emulated-metadata-loader/global-metadata.decoded.dat"
    data = source.read_bytes()
    if struct.unpack_from("<II", data) != (0xFAB11BAF, 31):
        raise ValueError("Not a valid v31 metadata header")
    tables = {name: dict(zip(["offset", "bytes"], struct.unpack_from("<II", data, 8 + i * 8))) for i, name in enumerate(NAMES)}
    for name, row in tables.items():
        if row["offset"] < 256 or row["offset"] + row["bytes"] > len(data):
            raise ValueError("Metadata table exceeds the decoded file: " + name)
    strings = data[tables["string"]["offset"]:tables["string"]["offset"] + tables["string"]["bytes"]]

    @functools.lru_cache(maxsize=None)
    def string(index):
        if not 0 <= index < len(strings):
            raise ValueError("Metadata string index outside heap")
        end = strings.index(0, index)
        return strings[index:end].decode("utf-8", errors="strict")

    def rows(name, fmt):
        table, size = tables[name], struct.calcsize(fmt)
        if table["bytes"] % size:
            raise ValueError("Metadata table is not divisible by its v31 row size: " + name)
        return list(struct.iter_unpack(fmt, data[table["offset"]:table["offset"] + table["bytes"]]))

    images = rows("images", "<10I")
    types = rows("typeDefinitions", "<16i8H2I")
    methods = rows("methods", "<7i4H")
    fields = rows("fields", "<IiI")
    parameters = rows("parameters", "<IIi")
    ownership = {}
    image_rows = []
    for index, image in enumerate(images):
        name, start, count = string(image[0]), image[2], image[3]
        if start + count > len(types):
            raise ValueError("Image type range exceeds the type table")
        for type_id in range(start, start + count):
            if type_id in ownership:
                raise ValueError("Overlapping image type ownership")
            ownership[type_id] = index
        image_rows.append((index, name, start, count, image[1]))
    if len(ownership) != len(types):
        raise ValueError("Not all types belong to a metadata image")

    target = OUT / "current-version-metadata-index"
    target.mkdir(exist_ok=True)
    database = target / "metadata.sqlite"
    db = sqlite3.connect(database)
    db.executescript("""
    DROP TABLE IF EXISTS images; DROP TABLE IF EXISTS types; DROP TABLE IF EXISTS methods;
    DROP TABLE IF EXISTS fields; DROP TABLE IF EXISTS parameters;
    CREATE TABLE images(id INTEGER PRIMARY KEY, name TEXT, type_start INTEGER, type_count INTEGER, assembly_id INTEGER);
    CREATE TABLE types(id INTEGER PRIMARY KEY, image_id INTEGER, namespace TEXT, name TEXT, token INTEGER,
        field_start INTEGER, field_count INTEGER, method_start INTEGER, method_count INTEGER, native_type_index INTEGER);
    CREATE TABLE methods(id INTEGER PRIMARY KEY, type_id INTEGER, name TEXT, token INTEGER, flags INTEGER,
        parameter_start INTEGER, parameter_count INTEGER, return_type_index INTEGER, native_rva INTEGER);
    CREATE TABLE fields(id INTEGER PRIMARY KEY, type_id INTEGER, name TEXT, token INTEGER, native_type_index INTEGER);
    CREATE TABLE parameters(id INTEGER PRIMARY KEY, name TEXT, token INTEGER, native_type_index INTEGER);
    """)
    db.executemany("INSERT INTO images VALUES(?,?,?,?,?)", image_rows)
    assigned_methods, assigned_fields = set(), set()
    for index, t in enumerate(types):
        field_start, method_start, method_count, field_count = t[8], t[9], t[16], t[18]
        if field_count and (field_start < 0 or field_start + field_count > len(fields)):
            raise ValueError("Type field range is invalid")
        if method_count and (method_start < 0 or method_start + method_count > len(methods)):
            raise ValueError("Type method range is invalid")
        db.execute("INSERT INTO types VALUES(?,?,?,?,?,?,?,?,?,?)", (index, ownership[index], string(t[1]), string(t[0]),
                   t[25], field_start, field_count, method_start, method_count, t[2]))
        for method_id in range(method_start, method_start + method_count):
            m = methods[method_id]
            if m[1] != index or method_id in assigned_methods:
                raise ValueError("Method ownership does not match its declaring type")
            if m[10] and (m[4] < 0 or m[4] + m[10] > len(parameters)):
                raise ValueError("Method parameter range is invalid")
            db.execute("INSERT INTO methods VALUES(?,?,?,?,?,?,?,?,NULL)", (method_id, index, string(m[0]), m[6], m[7], m[4], m[10], m[2]))
            assigned_methods.add(method_id)
        for field_id in range(field_start, field_start + field_count):
            f = fields[field_id]
            if field_id in assigned_fields:
                raise ValueError("Overlapping type field ownership")
            db.execute("INSERT INTO fields VALUES(?,?,?,?,?)", (field_id, index, string(f[0]), f[2], f[1]))
            assigned_fields.add(field_id)
    if len(assigned_methods) != len(methods) or len(assigned_fields) != len(fields):
        raise ValueError("Not all fields and methods have verified owners")
    db.executemany("INSERT INTO parameters VALUES(?,?,?,?)", ((i, string(p[0]), p[1], p[2]) for i, p in enumerate(parameters)))
    db.executescript("CREATE INDEX method_name ON methods(name); CREATE INDEX method_type ON methods(type_id);"
                     "CREATE INDEX type_name ON types(name); CREATE INDEX field_type ON fields(type_id);")
    db.commit()
    check = db.execute("PRAGMA integrity_check").fetchone()[0]
    report = {"source": str(source), "source_sha256": hashlib.sha256(data).hexdigest(), "metadata_version": 31,
              "layouts_reference": "https://github.com/Perfare/Il2CppDumper/blob/master/Il2CppDumper/Il2Cpp/MetadataClass.cs",
              "counts": {"images": len(images), "types": len(types), "methods": len(methods), "fields": len(fields), "parameters": len(parameters)},
              "validation": {"all_table_ranges_in_bounds": True, "all_rows_aligned": True, "all_type_owners_verified": True,
                             "all_method_owners_verified": True, "all_fields_owned": True, "sqlite_integrity": check},
              "images": [{"id": i, "name": n, "type_count": c} for i, n, s, c, a in image_rows],
              "scope": "Exact current-version names and declarations; native method bodies and resource edits are not yet recovered",
              "database": str(database)}
    (target / "validation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    db.close()
    print(json.dumps({k: report[k] for k in ["counts", "validation", "images"]}, ensure_ascii=True))


if __name__ == "__main__":
    main()
