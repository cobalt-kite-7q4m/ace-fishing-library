"""Join verified per-image codegen pointer arrays to current metadata tokens."""
import json
import sqlite3
import struct
from ac_emulate_loader_init import OUT

BASE = 0x8000000


def main():
    directory = OUT / "current-version-metadata-index"
    evidence = json.loads((directory / "codegen-module-discovery.json").read_text(encoding="utf-8"))
    data = (OUT / "emulated-game-library/libil2cpp.virtual-memory.bin").read_bytes()
    db = sqlite3.connect(directory / "metadata.sqlite")
    db.row_factory = sqlite3.Row
    mapped, null, images = 0, 0, 0
    for image in evidence["modules"]:
        if len(image["candidates"]) != 1:
            continue
        module = image["candidates"][0]
        offset = int(module["method_pointers_address"], 16) - BASE
        pointers = struct.unpack_from("<" + "Q" * module["method_count"], data, offset)
        methods = db.execute("SELECT m.id,m.token FROM methods m JOIN types t ON t.id=m.type_id WHERE t.image_id=?", [image["image_id"]]).fetchall()
        updates = []
        for m in methods:
            token = m["token"]
            index = (token & 0xFFFFFF) - 1
            if token >> 24 != 6 or not 0 <= index < len(pointers):
                raise ValueError("Method token is not compatible with its verified image module")
            address = pointers[index]
            if address:
                if not BASE <= address < BASE + len(data) or address & 3:
                    raise ValueError("Codegen method address is outside the restored native image")
                updates.append((address - BASE, m["id"]))
                mapped += 1
            else:
                null += 1
        db.executemany("UPDATE methods SET native_rva=? WHERE id=?", updates)
        images += 1
    db.commit()
    focused = []
    for name in ["UserInfo", "FishingUserInfo", "MyBagLureInventory", "MyBagLineInventory", "FishingReqSyncInventory", "FishingResSyncInventory"]:
        t = db.execute("SELECT * FROM types WHERE image_id=0 AND name=?", [name]).fetchone()
        if t is None:
            continue
        methods = [dict(m) for m in db.execute("SELECT id,name,token,parameter_count,native_rva FROM methods WHERE type_id=?", [t["id"]])]
        for m in methods:
            m["token"] = hex(m["token"])
            m["native_rva"] = hex(m["native_rva"]) if m["native_rva"] is not None else None
        fields = [dict(f) for f in db.execute("SELECT name,native_type_index FROM fields WHERE type_id=?", [t["id"]])]
        focused.append({"type_id": t["id"], "name": name, "namespace": t["namespace"], "methods": methods, "fields": fields})
    result = {"scope": "Current metadata tokens joined to exact-name and exact-count verified native codegen modules; addresses are analysis RVAs",
              "images_mapped": images, "methods_with_native_address": mapped, "null_generic_or_abstract_entries": null,
              "native_method_bodies_decompiled": False, "resource_changes_verified": False, "focused_types": focused}
    (directory / "mapped-resource-methods.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"images_mapped": images, "methods_with_native_address": mapped,
                      "focused": [{"name": t["name"], "methods": [m for m in t["methods"] if any(k in m["name"].lower() for k in ["item", "money", "cash", "bait", "gold", "pearl", "inventory", "parse", "write", "merge", "sync"])]} for t in focused]}, ensure_ascii=True)[:11000])
    db.close()


if __name__ == "__main__":
    main()
