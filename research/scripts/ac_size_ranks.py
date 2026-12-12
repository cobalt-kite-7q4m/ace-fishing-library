"""Extract per-fish length thresholds without changing catalog or CSV columns.

Values: acquired phone FishData snapshot. D--SSS field interpretation and <=
boundary: the acquired legacy Mono FishData/GetFishGrade implementation; this is
explicitly labelled on the webpage, not asserted to be current IL2CPP code.
"""
import collections
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parents[1]
PACK = BASE / "packs/acefishing"
SOURCE = Path("D:/GameRip/acefishing/src/phone/data_plain.txt")
RANK_SOURCE = SOURCE.with_name("data3_plain.txt")
LOG = Path("D:/GameRip/acefishing/logs/size_rank_20261028")
FIELDS = [f"m{i}" for i in range(62, 69)]


def main():
    rows = json.loads(SOURCE.read_text("utf-8-sig"))["FishData"]
    by_id = {r["m2"]: r for r in rows}
    assert len(by_id) == len(rows)
    catalog = json.loads((PACK / "catalog.json").read_text("utf-8"))
    used = {a[0] for r in catalog for a in r["app"]}
    assert used <= by_id.keys()
    profiles, profile_index, fish = [], {}, {}
    bad, zero = [], []
    for fid in sorted(used):
        row = by_id[fid]
        raw = tuple(str(row[f]) for f in FIELDS)
        nums = [Decimal(n) for n in raw]
        if not any(nums):
            status = "zero"
            zero.append(fid)
        elif any(n <= 0 for n in nums) or any(a >= b for a, b in zip(nums, nums[1:])):
            status = "invalid"
            bad.append(fid)
        else:
            status = "valid"
        key = (status, raw)
        if key not in profile_index:
            profile_index[key] = len(profiles)
            cm = [format(n * 100, "f").rstrip("0").rstrip(".") if n * 100 != (n * 100).to_integral() else str(int(n * 100)) for n in nums]
            profiles.append({"status": status, "upperCm": cm})
        fish[fid] = profile_index[key]
    ranks = json.loads(RANK_SOURCE.read_text("utf-8-sig"))["BigFishRankPoint"]
    payload = {
        "schema": 1,
        "source": {"file": str(SOURCE), "sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                   "fields": FIELDS, "values": "phone resource snapshot",
                   "interpretation": "legacy Mono FishData + GameData.GetFishGrade; current IL2CPP mapping unverified",
                   "upperInclusive": True, "unit": "cm", "dMinimum": None,
                   "knownRankNames": [r["m1"] for r in ranks]},
        "grades": ["D", "C", "B", "A", "S", "SS", "SSS"],
        "numerals": ["Ⅰ", "Ⅱ", "Ⅲ", "Ⅳ", "Ⅴ", "Ⅵ", "Ⅶ"],
        "profiles": profiles, "fish": fish,
    }
    output = PACK / "size-ranks.json"
    output.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", "utf-8")
    assert json.loads(output.read_text("utf-8")) == payload
    # Verify every exported value against the source using decimal arithmetic.
    for fid, pi in fish.items():
        for f, value in zip(FIELDS, profiles[pi]["upperCm"]):
            assert Decimal(value) == Decimal(str(by_id[fid][f])) * 100, (fid, f)
    def valid_profiles(r):
        return {fish[a[0]] for a in r["app"] if profiles[fish[a[0]]]["status"] == "valid"}
    counts = collections.Counter(p["status"] for p in profiles)
    report = {"source_rows": len(rows), "catalog_models": len(catalog), "used_fish_ids": len(used),
              "models_with_valid_thresholds": sum(bool(valid_profiles(r)) for r in catalog),
              "models_with_multiple_valid_profiles": sum(len(valid_profiles(r)) > 1 for r in catalog),
              "profiles": len(profiles), "profile_statuses": dict(counts),
              "zero_ids": zero, "invalid_ids": bad,
              "models_without_valid_thresholds": [{"name": r["name"], "cn": r["cn"]} for r in catalog if not valid_profiles(r)],
              "source_sha256": payload["source"]["sha256"], "file_bytes": output.stat().st_size}
    LOG.mkdir(parents=True, exist_ok=True)
    # These additional numeric fields exist in the source, but are deliberately
    # not assigned to R/SR/SSR until a compatible client implementation is read.
    extra = {fid: {f: by_id[fid][f] for f in ["m73", "m75"]} for fid in sorted(used)}
    (LOG / "extra_thresholds_unmapped.json").write_text(json.dumps(extra, ensure_ascii=False, indent=1) + "\n", "utf-8")
    (LOG / "extraction_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", "utf-8")
    print(json.dumps({k: v for k, v in report.items() if not isinstance(v, list)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
