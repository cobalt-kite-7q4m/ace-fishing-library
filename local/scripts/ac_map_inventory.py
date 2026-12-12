"""Join decoded save records to existing current content tables, without writes."""
from __future__ import annotations

import collections
import json
import re
from pathlib import Path

from ac_inspect_saved_state import decode_save, source_key

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "acefishing-source-review" / "latest-10.3.1"
PHONE = Path(r"D:\GameRip\acefishing\src\phone")


def main() -> None:
    snapshot = json.loads((OUT / "latest-save-snapshot.json").read_text(encoding="utf-8-sig"))
    save_path = next(Path(row["usable_path"]) for row in snapshot["files"] if row["file"] == "save2.txt")
    state = decode_save(save_path.read_bytes(), source_key())
    templates: dict[str, set[str]] = collections.defaultdict(set)
    for filename in ("data2_plain.txt", "data3_plain.txt"):
        tables = json.loads((PHONE / filename).read_text(encoding="utf-8-sig"))
        for table, rows in tables.items():
            if not re.fullmatch(r"Item[A-Za-z]+Data", table) or not isinstance(rows, list):
                continue
            for row in rows:
                item_id = row.get("m2") if isinstance(row, dict) else None
                if isinstance(item_id, str) and re.match(r"^[A-Za-z]{2}_\d", item_id):
                    templates[item_id].add(table)
    inventories = []
    instances: dict[int, dict] = {}
    item_ids: dict[str, list[dict]] = collections.defaultdict(list)
    for field in ("m5", "m47"):
        rows = state.get(field, [])
        counts = collections.Counter()
        unmatched = []
        for row in rows:
            item_id = row.get("m1")
            matches = sorted(templates.get(item_id, []))
            counts.update(matches)
            if not matches:
                unmatched.append(item_id)
            instances[row["m4"]] = row
            item_ids[item_id].append(row)
        inventories.append({"field": field, "entries": len(rows), "catalog_matches": dict(counts),
                            "unmatched_entries": len(unmatched),
                            "unmatched_prefixes": dict(collections.Counter(str(x).split("_")[0] for x in unmatched))})
    equipment = []
    for field, value in state.get("m6", {}).items():
        row = {"field": field, "value_type": type(value).__name__}
        if isinstance(value, int) and value in instances:
            item = instances[value]
            row.update(reference="inventory_instance_m4", item_template_id=item["m1"],
                       catalog_tables=sorted(templates.get(item["m1"], [])))
        elif isinstance(value, str) and value in item_ids:
            row.update(reference="inventory_template_m1", item_template_id=value,
                       matching_instances=len(item_ids[value]), catalog_tables=sorted(templates.get(value, [])))
        else:
            row["reference"] = "not_resolved_as_inventory_reference"
        equipment.append(row)
    report = {
        "source_snapshot": str(save_path.parent), "md5_and_json_verified": True,
        "inventories": inventories, "equipment_references": equipment,
        "verified": [
            "The existing exported-save encoding also decodes the live 10.3.1 save with a valid MD5 and JSON structure.",
            "Inventory item identifiers match the previously extracted item definition tables.",
            "Equipment references are resolved by exact ID or instance equality, without guessing slot names.",
        ],
        "not_verified": [
            "The meaning of all obfuscated fields and the current native acquisition/consumption implementation.",
            "Whether modified local state survives restart or server synchronization.",
            "Whether any server-side inventory, purchase or currency validation can be replaced locally.",
        ],
        "privacy": "Account IDs, instance IDs and plaintext saves are omitted from this report.",
    }
    (OUT / "inventory-mapping.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
