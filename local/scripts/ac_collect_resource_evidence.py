"""Collect named native calls and readable current-version declaration excerpts."""
from __future__ import annotations
import bisect
import hashlib
import json
import re
import sqlite3
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM, CS_OP_IMM
from ac_emulate_loader_init import OUT


def main():
    folder = OUT / "current-version-metadata-index"
    db = sqlite3.connect(folder / "metadata.sqlite")
    db.row_factory = sqlite3.Row
    db.execute("CREATE INDEX IF NOT EXISTS method_native_rva ON methods(native_rva)")
    db.commit()
    image = (OUT / "emulated-game-library/libil2cpp.virtual-memory.bin").read_bytes()
    starts = [r[0] for r in db.execute("SELECT DISTINCT native_rva FROM methods WHERE native_rva IS NOT NULL ORDER BY native_rva")]
    cs = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    cs.detail = True

    def names(address):
        return [dict(r) for r in db.execute("SELECT t.name AS declaring_type,m.name AS method,m.parameter_count "
                                             "FROM methods m JOIN types t ON t.id=m.type_id WHERE m.native_rva=?", [address])]

    methods = []
    for rva in [0x3E6D438, 0x3E6D454, 0x26EFE5C, 0x26E693C, 0x26E97E4]:
        position = bisect.bisect_left(starts, rva)
        if position >= len(starts) - 1 or starts[position] != rva:
            raise ValueError("Selected resource method lacks an exact metadata address match")
        end = starts[position + 1]
        calls, assembly = [], []
        for instruction in cs.disasm(image[rva:end], rva):
            line = f"{instruction.address:08x}  {instruction.mnemonic:8} {instruction.op_str}"
            if instruction.mnemonic in {"b", "bl"} and instruction.operands and instruction.operands[0].type == CS_OP_IMM:
                target = instruction.operands[0].imm
                target_names = names(target)
                if target_names:
                    line += "  ; " + " | ".join(n["declaring_type"] + "." + n["method"] for n in target_names[:8])
                    calls.append({"site_rva": hex(instruction.address), "target_rva": hex(target), "resolved_methods": target_names})
            assembly.append(line)
        path = folder / (f"resource-method-{rva:x}.asm.txt")
        path.write_text("; Current 10.3.1 native code, RVAs relative to libil2cpp\n"
                        "; Extent ends at the next distinct metadata method entry; not original C# source.\n" + "\n".join(assembly) + "\n", encoding="utf-8")
        methods.append({"rva": hex(rva), "next_known_method_rva": hex(end), "names": names(rva),
                        "named_direct_calls": calls, "disassembly": str(path)})

    sync = [dict(r) for r in db.execute("SELECT t.name AS declaring_type,m.name AS method,m.native_rva "
              "FROM methods m JOIN types t ON t.id=m.type_id WHERE t.image_id=0 AND m.name LIKE '%SyncInventory%'")]
    for row in sync:
        row["native_rva"] = hex(row["native_rva"]) if row["native_rva"] is not None else None
    selected_names = ["FishingUserInfo", "UserInfo", "FishingItem", "FishingReqSyncInventory", "FishingResSyncInventory", "MyBagLureInventory", "MyBagLineInventory"]
    selected_ids = {r["id"] for r in db.execute("SELECT id,name FROM types WHERE image_id=0") if r["name"] in selected_names}
    dump = OUT / "current-version-dump-runtime-layout/dump.cs"
    text = dump.read_text(encoding="utf-8-sig")
    declaration_ids = [int(v) for v in re.findall(r"// TypeDefIndex: (\d+)", text)]
    if len(declaration_ids) != 25804 or len(set(declaration_ids)) != 25804:
        raise ValueError("Full declaration export does not cover every independently validated metadata type")
    excerpts, current, capture = [], [], False
    for line in text.splitlines():
        marker = re.search(r"// TypeDefIndex: (\d+)", line)
        if marker:
            if capture:
                raise ValueError("Selected declaration ended without its closing brace")
            capture = int(marker.group(1)) in selected_ids
        if capture:
            current.append(line)
            if line == "}":
                excerpts.append("\n".join(current))
                current, capture = [], False
    if len(excerpts) != len(selected_ids):
        raise ValueError("A focused resource declaration is missing")
    excerpt_path = folder / "resource-model-declarations.cs"
    excerpt_path.write_text("// 从提供的 10.3.1 元数据导出的类声明；空方法体为占位，并非游戏原始实现。\n"
                            "// Native addresses and field offsets come from the restored analysis image.\n\n" + "\n\n".join(excerpts) + "\n", encoding="utf-8")
    report = {"scope": "Current-version declarations and direct native branch targets; server authority and resource modification remain unverified",
              "full_declaration_export": {"path": str(dump), "bytes": dump.stat().st_size,
                   "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(), "unique_type_definitions": len(set(declaration_ids))},
              "dummy_dll_count": len(list((OUT / "current-version-dump-runtime-layout/DummyDll").glob("*.dll"))),
              "focused_declarations": str(excerpt_path), "native_method_evidence": methods, "inventory_sync_methods": sync,
              "verified_resource_edit": False}
    (folder / "resource-native-evidence.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"type_definitions": len(set(declaration_ids)), "dummy_dll_count": report["dummy_dll_count"],
                       "cash_getter_calls": methods[0]["named_direct_calls"], "cash_setter_calls": methods[1]["named_direct_calls"],
                       "item_count_calls": methods[2]["named_direct_calls"], "sync_methods": sync}, ensure_ascii=True)[:9000])


if __name__ == "__main__":
    main()
