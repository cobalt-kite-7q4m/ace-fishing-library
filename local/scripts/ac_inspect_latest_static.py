"""Record static evidence without mixing legacy Mono code into the latest APK."""
from __future__ import annotations

import collections
import io
import json
import math
import re
import struct
from pathlib import Path

from elftools.elf.elffile import ELFFile
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_LITTLE_ENDIAN

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "acefishing-source-review" / "latest-10.3.1"
PHONE = Path(r"D:\GameRip\acefishing\src\phone")


def entropy(data: bytes) -> float:
    n = len(data)
    return -sum((v / n) * math.log2(v / n) for v in collections.Counter(data).values()) if n else 0


def inspect_elf(path: Path) -> dict:
    data = path.read_bytes()
    elf = ELFFile(io.BytesIO(data))
    symbols = elf.get_section_by_name(".dynsym")
    all_symbols = list(symbols.iter_symbols()) if symbols is not None else []
    exports = [s for s in all_symbols if s["st_shndx"] != "SHN_UNDEF" and s.name]
    sections = [
        {"name": section.name, "address": hex(section["sh_addr"]),
         "offset": section["sh_offset"], "bytes": section["sh_size"]}
        for section in elf.iter_sections()
    ]
    hits = []
    for match in re.finditer(rb"[ -~]{6,}", data):
        value = match.group().decode("ascii")
        if len(value) > 300:
            continue
        if any(x in value.lower() for x in (
            "global-metadata", "metadata.dat", "metadata.cpp", "metadata-loader",
            "metadataloader", "scriptingassemblies", "il2cpp_init", "il2cpp_data_dir",
        )):
            address = None
            for segment in elf.iter_segments():
                if segment["p_type"] == "PT_LOAD" and segment["p_offset"] <= match.start() < segment["p_offset"] + segment["p_filesz"]:
                    address = segment["p_vaddr"] + match.start() - segment["p_offset"]
                    break
            hits.append({"value": value, "file_offset": hex(match.start()),
                         "virtual_address": hex(address) if address is not None else None})
    selected = [s for s in exports if s.name.startswith("il2cpp_")]
    dynamic = next(s for s in elf.iter_segments() if s["p_type"] == "PT_DYNAMIC")
    tags = {t.entry.d_tag: t.entry.d_val for t in dynamic.iter_tags()}
    dependencies = [t.needed for t in dynamic.iter_tags() if t.entry.d_tag == "DT_NEEDED"]

    def offset(address: int) -> int:
        for segment in elf.iter_segments():
            if segment["p_type"] == "PT_LOAD" and segment["p_vaddr"] <= address < segment["p_vaddr"] + segment["p_filesz"]:
                return segment["p_offset"] + address - segment["p_vaddr"]
        raise ValueError(f"Address not file backed: {address:#x}")

    init = tags.get("DT_INIT")
    md = Cs(CS_ARCH_ARM64, CS_MODE_LITTLE_ENDIAN)
    init_disassembly = []
    if init is not None:
        init_disassembly = [f"{i.address:#x}: {i.mnemonic} {i.op_str}"
                            for i in md.disasm(data[offset(init):offset(init) + 8], init)]
    relocations = []
    if "DT_JMPREL" in tags and tags.get("DT_PLTRELSZ", 0) <= 4096:
        start = offset(tags["DT_JMPREL"])
        for i in range(0, tags["DT_PLTRELSZ"], 24):
            target, info, addend = struct.unpack_from("<QQq", data, start + i)
            sym = dynamic.get_symbol(info >> 32)
            relocations.append({"target": hex(target), "symbol": sym.name, "relocation_type": info & 0xFFFFFFFF})
    return {
        "path": str(path), "machine": elf["e_machine"], "elf_class": elf.elfclass,
        "sections": sections, "dynamic_symbol_count": len(all_symbols),
        "export_count": len(exports), "il2cpp_export_count": len(selected),
        "il2cpp_exports": [{"name": s.name, "address": hex(s["st_value"]), "bytes": s["st_size"]} for s in selected],
        "loader_string_hits": hits,
        "loader_imports": sorted({s.name for s in all_symbols if s["st_shndx"] == "SHN_UNDEF" and re.search(r"open|read|mmap|dlopen|dlsym|inflate|uncompress|LZ4", s.name)}),
        "dependencies": dependencies,
        "init_address": hex(init) if init is not None else None,
        "init_disassembly": init_disassembly,
        "jump_relocations": relocations,
        "interpretation": "Protected on-disk symbol tables; absence of normal IL2CPP exports is not absence of runtime game code.",
    }


def main() -> None:
    metadata = (OUT / "inputs" / "metadata" / "global-metadata.dat").read_bytes()
    prefix_length = len(metadata.rstrip(b"\0"))
    report = {
        "metadata": {
            "bytes": len(metadata), "first_32_bytes_hex": metadata[:32].hex(),
            "last_nonzero_byte_end": prefix_length,
            "zero_tail_bytes": len(metadata) - prefix_length,
            "prefix_entropy_bits_per_byte": entropy(metadata[:prefix_length]),
            "dumper_log": (OUT / "dumper-arm64.log").read_text(encoding="utf-8-sig").strip(),
            "standard_magic_present": metadata[:4] == bytes.fromhex("af1bb1fa"),
        },
        "native": inspect_elf(OUT / "inputs" / "arm64-v8a" / "libil2cpp.so"),
        "data_tables": [],
        "phone_dump_boundary": {
            "external_files_dump_present": (PHONE / "files_all" / "files").is_dir(),
            "private_internal_data_directory_in_this_dump": (PHONE / "files_all" / "data" / "user").is_dir(),
            "note": "External assets and settings do not establish possession of authoritative account inventory or server-side balances.",
        },
        "unresolved": [
            "Recover readable current-version code and metadata from the protected loader or runtime.",
            "Map obfuscated table fields to actual current-version code; do not guess prices or currency fields.",
            "Determine authority and persistence of equipment, bait, balances and acquisition responses.",
            "No modified APK built or validated; resource freedom is not yet established.",
        ],
    }
    for name in ("data_plain.txt", "data1_plain.txt", "data2_plain.txt", "data3_plain.txt"):
        path = PHONE / name
        tables = json.loads(path.read_text(encoding="utf-8-sig"))
        relevant = []
        for key, value in tables.items():
            if re.search(r"item|bait|rod|reel|equip|inventory|goods|shop|cash|gold|money|coupon|reward|cost|price", key, re.I):
                first = value[0] if isinstance(value, list) and value else None
                relevant.append({"table": key, "rows": len(value) if hasattr(value, "__len__") else None,
                                 "row_fields": list(first) if isinstance(first, dict) else None})
        report["data_tables"].append({"path": str(path), "top_level_keys": len(tables),
                                       "content_version": tables.get("version_name"),
                                       "relevant_tables": relevant})
    (OUT / "static-findings.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "metadata": report["metadata"],
        "native": {k: v for k, v in report["native"].items() if k not in {"sections", "il2cpp_exports"}},
        "data_tables": [{"file": Path(x["path"]).name, "top_level_keys": x["top_level_keys"],
                         "tables": [t["table"] for t in x["relevant_tables"]]} for x in report["data_tables"]],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
