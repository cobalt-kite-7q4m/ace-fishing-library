"""Read protocol IDs only from source-proven literal ARM64 returns."""
import json
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM, CS_OP_IMM, CS_OP_REG
from ac_native_metadata import NativeMetadata


def main():
    n = NativeMetadata()
    cs = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    cs.detail = True
    packets = []
    for t in n.types.values():
        if t["image_id"] != 0 or t["namespace"] or not t["name"].startswith(("FishingReq", "FishingRes")):
            continue
        rows = n.db.execute("SELECT * FROM methods WHERE type_id=? AND name IN ('get_PACKET_ID','PacketID')", [t["id"]]).fetchall()
        ids, evidence = set(), []
        for m in rows:
            start = m["native_rva"]
            if start is None:
                continue
            code = list(cs.disasm(n.image[start:start + 8], start))
            if (len(code) == 2 and code[0].mnemonic == "mov" and cs.reg_name(code[0].operands[0].reg) == "w0"
                    and code[1].mnemonic == "ret"):
                source = code[0].operands[1]
                if source.type == CS_OP_IMM:
                    value = source.imm
                elif source.type == CS_OP_REG and cs.reg_name(source.reg) == "wzr":
                    value = 0
                else:
                    continue
                if not 0 <= value <= 65535:
                    continue
                ids.add(value)
                evidence.append({"method": m["name"], "rva": hex(start), "instructions": [i.mnemonic + " " + i.op_str for i in code]})
        if not ids:
            continue
        if len(ids) != 1:
            raise ValueError("Packet ID getter and override disagree")
        fields = []
        for f in n.db.execute("SELECT * FROM fields WHERE type_id=?", [t["id"]]):
            fields.append({"name": f["name"], "type": n.pointer_type_name(n.type_pointer(f["native_type_index"]))})
        value = ids.pop()
        packets.append({"name": t["name"], "type_id": t["id"], "packet_id": value,
                        "positive_numeric_dispatch_id": value > 0,
                        "native_evidence": evidence, "fields": fields})
    selected = [p for p in packets if p["name"] in {"FishingReqSyncInventory", "FishingResSyncInventory", "FishingReqBuyCashItem", "FishingResBuyCashItem", "FishingReqBuyItem", "FishingResBuyItem", "FishingReqFish2", "FishingResFish2"}]
    report = {"scope": "Current native literal-return IDs and metadata declarations; no packet forging or live backend calls",
              "packets_with_verified_constant_id": len(packets),
              "positive_id_messages": sum(p["packet_id"] > 0 for p in packets),
              "zero_id_messages": sum(p["packet_id"] == 0 for p in packets),
              "zero_id_interpretation": "Literal zero is recorded without assuming a numeric network dispatch ID. Its higher-level command must be traced separately.",
              "packets": packets, "selected_resource_messages": selected}
    (n.folder / "protocol-message-index.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"packets_with_verified_constant_id": len(packets), "selected": [{"name": p["name"], "id": p["packet_id"]} for p in selected]}))


if __name__ == "__main__":
    main()
