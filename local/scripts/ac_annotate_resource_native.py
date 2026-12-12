"""Annotate copied native resource methods with verified metadata usages and calls."""
from __future__ import annotations
import argparse
import bisect
import json
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM, CS_OP_IMM, CS_OP_REG, CS_OP_MEM
from ac_native_metadata import NativeMetadata, BASE


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rvas", default="0x4b50f90,0x4b4d724,0x4a1c80c,0x3f6cf2c,0x3f6d484,0x3e70ee8,0x3e73208,0x18c3b68")
    parser.add_argument("--report-name", default="annotated-resource-flow.json")
    args = parser.parse_args()
    native = NativeMetadata()
    starts = [r[0] for r in native.db.execute("SELECT native_rva FROM methods WHERE native_rva IS NOT NULL UNION SELECT native_rva FROM generic_methods ORDER BY native_rva")]
    cs = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    cs.detail = True
    reports = []

    def register(reg):
        name = cs.reg_name(reg)
        return "x" + name[1:] if name.startswith("w") and name[1:].isdigit() else name

    for text in args.rvas.split(","):
        start = int(text, 0)
        index = bisect.bisect_left(starts, start)
        if index >= len(starts) - 1 or starts[index] != start:
            raise ValueError("Requested method lacks a verified direct or generic native entry")
        end = starts[index + 1]
        constants, lines, usages, calls = {}, [], [], []
        instructions=list(cs.disasm(native.image[start:end], start))
        branch_targets=set()
        for instruction in instructions:
            if instruction.mnemonic=='b' or instruction.mnemonic.startswith('b.') or instruction.mnemonic in {'cbz','cbnz','tbz','tbnz'}:
                immediates=[o.imm for o in instruction.operands if o.type==CS_OP_IMM]
                if immediates and start<=immediates[-1]<end:branch_targets.add(immediates[-1])
        for instruction in instructions:
            # Sequential propagation across a control-flow join can invent a
            # metadata label from an unrelated branch. Be conservative here;
            # this annotator does not model merges or execute the function.
            if instruction.address in branch_targets:constants.clear()
            operands, mnemonic = instruction.operands, instruction.mnemonic
            comment, assigned = [], {}
            if mnemonic in {"adrp", "adr"} and len(operands) == 2 and operands[1].type == CS_OP_IMM:
                assigned[register(operands[0].reg)] = BASE + operands[1].imm
            elif mnemonic == "add" and len(operands) == 3 and operands[2].type == CS_OP_IMM:
                source = constants.get(register(operands[1].reg))
                if source is not None:
                    assigned[register(operands[0].reg)] = source + operands[2].imm
            elif mnemonic == "mov" and len(operands) == 2:
                value = operands[1].imm if operands[1].type == CS_OP_IMM else constants.get(register(operands[1].reg)) if operands[1].type == CS_OP_REG else None
                if value is not None:
                    assigned[register(operands[0].reg)] = value
            elif mnemonic == "ldr" and len(operands) == 2 and operands[1].type == CS_OP_MEM and not operands[1].mem.index:
                base = constants.get(register(operands[1].mem.base))
                if base is not None:
                    address = base + operands[1].mem.disp
                    try:
                        fmt = "<I" if cs.reg_name(operands[0].reg).startswith("w") else "<Q"
                        assigned[register(operands[0].reg)] = native.read(address, fmt)[0]
                        usage = native.slot(address)
                        shown = repr(usage["string"]) if "string" in usage else usage.get("name", "")
                        if usage.get("class_arguments"):
                            shown += "<" + ",".join(usage["class_arguments"]) + ">"
                        comment.append(shown)
                        usages.append({"site_rva": hex(instruction.address), **usage})
                    except (ValueError, KeyError, UnicodeDecodeError):
                        pass
            if mnemonic in {"b", "bl"} and operands and operands[0].type == CS_OP_IMM:
                target = operands[0].imm
                methods = native.methods_at(target)
                if methods:
                    calls.append({"site_rva": hex(instruction.address), "target_rva": hex(target), "methods": methods})
                    comment.extend(m["name"] + ("<" + ",".join(m.get("class_arguments", [])) + ">" if m.get("class_arguments") else "") for m in methods[:5])
            line = f"{instruction.address:08x}  {mnemonic:8} {instruction.op_str}"
            if comment:
                line += "  ; " + " | ".join(comment)
            lines.append(line)
            _, written = instruction.regs_access()
            for reg in written:
                constants.pop(register(reg), None)
            if mnemonic in {"bl", "blr"}:
                for number in range(19):
                    constants.pop("x" + str(number), None)
            constants.update(assigned)
            if mnemonic in {'b','br','ret'}:constants.clear()
        destination = native.folder / f"annotated-{start:x}.asm.txt"
        destination.write_text("; Supplied 10.3.1 native code with exact metadata labels. No game or server modification.\n"
                               "; Contains conservative address propagation within basic blocks; inferred extent ends at the next known direct/generic method.\n"
                               + "; " + json.dumps(native.methods_at(start), ensure_ascii=False) + "\n" + "\n".join(lines) + "\n", encoding="utf-8")
        reports.append({"rva": hex(start), "end_rva": hex(end), "methods": native.methods_at(start),
                        "metadata_usages": usages, "direct_calls": calls, "disassembly": str(destination)})
    if not args.report_name.endswith(".json") or "/" in args.report_name or "\\" in args.report_name:
        raise ValueError("Report name must be a JSON basename in the analysis folder")
    path = native.folder / args.report_name
    path.write_text(json.dumps({"scope": "Static native instruction and metadata evidence; no live backend requests", "functions": reports}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps([{"rva": r["rva"], "method": r["methods"], "literal_values": sorted({u["string"] for u in r["metadata_usages"] if "string" in u}),
                       "call_count": len(r["direct_calls"])} for r in reports], ensure_ascii=True))


if __name__ == "__main__":
    main()
