"""Export the current partially restored game ELF and validate native symbols.

This is an offline-emulation artifact, not an installable or fully validated game.
"""
from __future__ import annotations

import io
import json
import hashlib
import argparse
from pathlib import Path
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "acefishing-source-review" / "latest-10.3.1"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--module", choices=["libil2cpp", "libstub"], default="libil2cpp")
    options = parser.parse_args()
    stage = OUT / ("emulated-game-library" if options.module == "libil2cpp" else "emulated-stub-library")
    source = OUT / "inputs" / "arm64-v8a" / (options.module + ".so")
    original = source.read_bytes()
    elf = ELFFile(io.BytesIO(original))
    restored = bytearray(original)
    changed_load_segments = []
    with (stage / (options.module + ".virtual-memory.bin")).open("rb") as memory:
        for segment in elf.iter_segments():
            if segment["p_type"] != "PT_LOAD":
                continue
            offset, address, length = segment["p_offset"], segment["p_vaddr"], segment["p_filesz"]
            memory.seek(address)
            data = memory.read(length)
            if len(data) != length:
                raise ValueError("Incomplete virtual image")
            if data != original[offset:offset + length]:
                changed_load_segments.append({"address": hex(address), "bytes": length})
            restored[offset:offset + length] = data
    target = stage / (options.module + ".partial-emulated.so")
    target.write_bytes(restored)
    recovered = ELFFile(io.BytesIO(restored))
    dynamic = next(s for s in recovered.iter_segments() if s["p_type"] == "PT_DYNAMIC")
    symbols = [{"name": s.name, "type": s["st_info"]["type"], "value": hex(s["st_value"]),
                "bytes": s["st_size"], "defined": s["st_shndx"] != "SHN_UNDEF"}
               for s in dynamic.iter_symbols() if s.name]
    runtime = [s for s in symbols if s["defined"] and s["name"].startswith("il2cpp_")]
    rows = {"source_sha256": hashlib.sha256(original).hexdigest(),
            "partial_elf_sha256": hashlib.sha256(restored).hexdigest(),
            "scope": "Partially restored native ELF from synthetic offline emulation; not original source or a runnable game",
            "changed_load_segments": changed_load_segments, "named_dynamic_symbols": len(symbols),
            "il2cpp_runtime_exports": len(runtime), "runtime_exports": runtime,
            "metadata_decoded": False, "inventory_modification_validated": False,
            "symbols": symbols}
    (stage / "recovered-native-symbols.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"partial_elf": str(target), "named_symbols": len(symbols),
                      "il2cpp_runtime_exports": len(runtime), "examples": runtime[:6]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
