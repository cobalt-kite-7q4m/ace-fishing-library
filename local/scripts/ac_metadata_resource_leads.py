"""Export current-version declaration leads for the requested resource systems."""
import json
import sqlite3
from ac_emulate_loader_init import OUT


def main():
    directory = OUT / "current-version-metadata-index"
    db = sqlite3.connect(directory / "metadata.sqlite")
    db.row_factory = sqlite3.Row
    patterns = ["item", "bait", "invent", "resource", "currency", "userinfo", "userdata", "network", "packet", "purchase", "iap", "shop"]
    selected = []
    for row in db.execute("SELECT * FROM types WHERE image_id=0 ORDER BY id"):
        lowered = row["name"].lower()
        matches = [p for p in patterns if p in lowered]
        if not matches:
            continue
        methods = [dict(m) for m in db.execute("SELECT id,name,token,parameter_count FROM methods WHERE type_id=?", [row["id"]])]
        fields = [dict(f) for f in db.execute("SELECT id,name,token,native_type_index FROM fields WHERE type_id=?", [row["id"]])]
        score = len(matches) + min(row["method_count"], 100) / 100
        if any(p in lowered for p in ["manager", "userdata", "userinfo", "inventory", "packet"]):
            score += 3
        if any(p in lowered for p in ["ui", "popup", "<", "displayclass", "d__"]):
            score -= 2
        selected.append({"type_id": row["id"], "namespace": row["namespace"], "name": row["name"],
                         "method_count": row["method_count"], "field_count": row["field_count"],
                         "matched_name_patterns": matches, "triage_score": score, "methods": methods, "fields": fields})
    selected.sort(key=lambda r: (-r["triage_score"], -r["method_count"], r["type_id"]))
    report = {"source": "Decoded supplied 10.3.1 metadata, Assembly-CSharp.dll only",
              "scope": "Name-based leads, not verified implementation behavior or resource modification points",
              "matching_classes": len(selected), "classes": selected}
    (directory / "resource-system-leads.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"matching_classes": len(selected), "top_classes": [{k: r[k] for k in ["type_id", "namespace", "name", "method_count", "field_count"]} for r in selected[:35]]}, ensure_ascii=True))


if __name__ == "__main__":
    main()
