"""Report gameplay fields from an already exported Fish2 request or reply."""

import argparse
import json
import math
from pathlib import Path


CONTRACT = (Path(__file__).resolve().parents[1] / "artifacts" / "local-game"
            / "hy3-fish2-collection-20261111" / "input" / "contract.json")
FIELD_TYPES = {"str": (str,), "int": (int,), "bool": (bool,), "number": (int, float)}


def read_object(path):
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


def length_cm(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError("Expected a finite, non-negative fish length")
    return round(value * 100, 8)


def field_type_matches(name, value, expected_type):
    if name.startswith("equip_"):
        return type(value) is int and -(2**63) <= value < 2**63
    if type(value) not in FIELD_TYPES[expected_type]:
        return False
    return type(value) is not float or math.isfinite(value)


def compare_request_fields(value, reference):
    return {
        "reference_top_level_fields": len(reference),
        "missing_from_export": sorted(reference.keys() - value.keys()),
        "extra_in_export": sorted(value.keys() - reference.keys()),
        "different_json_types": sorted(
            name for name in reference.keys() & value.keys()
            if type(reference[name]) is not type(value[name])
            and {type(reference[name]), type(value[name])} != {int, float}
        ),
    }


def inspect_export(value, contract, reference=None):
    if reference is not None:
        if reference.get("api") != contract["api"]:
            raise ValueError("The reference must be an exported Fish2 request")
        if not isinstance(value.get("api"), str):
            raise ValueError("Only requests can be compared to a request reference")
    if value.get("api") == contract["api"]:
        fields = contract["request_fields"]
        invalid = [name for name, expected in fields.items()
                   if name in value and not field_type_matches(name, value[name], expected)]
        report = {
            "kind": "request",
            "total_top_level_fields": len(value),
            "gameplay": {name: value[name] for name in fields
                         if name in value and not name.startswith("equip_") and name not in invalid},
            "missing_gameplay_fields": [name for name in fields if name not in value],
            "invalid_gameplay_field_types": invalid,
        }
        if reference is not None:
            report["field_comparison"] = compare_request_fields(value, reference)
        return report

    if value.get("api") is not None:
        if reference is not None:
            return {"kind": "other_request", "api_matches_reference": False,
                    "field_comparison": compare_request_fields(value, reference)}
        raise ValueError("This API is not the Fish2 draw")
    payload = value.get("res", value)
    if not isinstance(payload, dict):
        raise ValueError("Expected an exported Fish2 reply object")
    fish_id = payload.get("fish_id")
    if not isinstance(fish_id, str) or not fish_id.strip():
        raise ValueError("Reply has no fish_id")
    return {"kind": "reply_candidate", "fish_id": fish_id,
            "display_length_cm": length_cm(payload.get("fish_len")),
            "hp_length_cm": length_cm(payload.get("fish_len_for_hp"))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    parser.add_argument("--reference", type=Path, help="compare field names and types with an exported Fish2 request")
    args = parser.parse_args()
    try:
        reference = read_object(args.reference) if args.reference is not None else None
        print(json.dumps(inspect_export(read_object(args.export), read_object(CONTRACT), reference),
                         indent=2, ensure_ascii=False, allow_nan=False))
    except (OSError, ValueError, OverflowError) as exc:
        parser.exit(1, f"Invalid export: {exc}\n")


if __name__ == "__main__":
    main()
