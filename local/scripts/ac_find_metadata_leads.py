"""Find verifiable ARM64 references to the restored metadata filename."""
from __future__ import annotations

import io
import json
import re
import struct
from pathlib import Path
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "acefishing-source-review" / "latest-10.3.1" / "emulated-game-library"


def main() -> None:
    data = (OUT / "libil2cpp.partial-emulated.so").read_bytes()
    elf = ELFFile(io.BytesIO(data))
    segments = [s for s in elf.iter_segments() if s["p_type"] == "PT_LOAD"]
    locations = []
    for segment in segments:
        position = data.find(b"global-metadata.dat\0", segment["p_offset"], segment["p_offset"] + segment["p_filesz"])
        if position >= 0:
            locations.append(segment["p_vaddr"] + position - segment["p_offset"])
    references = []
    disassembler = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    for segment in segments:
        if not segment["p_flags"] & 1:
            continue
        blob = data[segment["p_offset"]:segment["p_offset"] + segment["p_filesz"]]
        for match in re.finditer(b"[\x90\xb0\xd0\xf0]", blob):
            position = match.start() - 3
            if position < 0 or position % 4:
                continue
            instruction = struct.unpack_from("<I", blob, position)[0]
            if instruction & 0x9F000000 != 0x90000000:
                continue
            rd = instruction & 31
            immediate = ((instruction >> 29) & 3) | (((instruction >> 5) & 0x7FFFF) << 2)
            if immediate & (1 << 20):
                immediate -= 1 << 21
            pc = segment["p_vaddr"] + position
            page = (pc & ~0xFFF) + (immediate << 12)
            for location in locations:
                if page != location & ~0xFFF:
                    continue
                for distance in range(4, 28, 4):
                    if position + distance + 4 > len(blob):
                        break
                    following = struct.unpack_from("<I", blob, position + distance)[0]
                    # ADD Xd, Xn, #imm12 with Xn equal to ADRP's destination.
                    if following & 0xFFC00000 != 0x91000000 or (following >> 5) & 31 != rd:
                        continue
                    if page + ((following >> 10) & 0xFFF) != location:
                        continue
                    start = max(0, position - 24)
                    instructions = [{"address": hex(i.address), "bytes": i.bytes.hex(), "instruction": i.mnemonic + " " + i.op_str}
                                    for i in disassembler.disasm(blob[start:position + distance + 36], segment["p_vaddr"] + start)]
                    references.append({"adrp": hex(pc), "add": hex(pc + distance), "string": hex(location), "instructions": instructions})
    result = {"scope": "Exact ADRP+ADD references in the partially restored game ELF; function roles need further tracing",
              "filename_addresses": [hex(a) for a in locations], "references": references,
              "runtime_init_export": "0x1223dcc", "runtime_init_next_call": "0x1252540"}
    (OUT / "metadata-code-references.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"filename_addresses": result["filename_addresses"],
                      "reference_addresses": [x["adrp"] for x in references]}))


if __name__ == "__main__":
    main()
