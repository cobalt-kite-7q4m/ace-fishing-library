"""Validate a legacy-derived save transform against existing phone exports.

Only schema summaries are saved; account identifiers and plaintext saves are not
printed or written. Successful decoding establishes format compatibility only.
"""
from __future__ import annotations

import base64
import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "acefishing-source-review" / "latest-10.3.1"
SOURCE = ROOT / "artifacts" / "acefishing-source-review" / "legacy-csharp-existing" / "PhpManagerUtil.cs"
PHONE_FILES = Path(r"D:\GameRip\acefishing\src\phone\files_all\files")


def schema(value: object) -> dict:
    row = {"type": type(value).__name__}
    if isinstance(value, (list, dict, str)):
        row["length"] = len(value)
    if isinstance(value, dict):
        row["fields"] = list(value)
    elif isinstance(value, list) and value:
        row["first_element"] = schema(value[0])
    return row


def source_key() -> bytes:
    source_text = SOURCE.read_text(encoding="utf-8-sig")
    match = re.search(r"public static byte\[\] \w+ = new byte\[256\]\s*\{(.*?)\};", source_text, re.S)
    if match is None:
        raise ValueError("Cannot locate source XOR table")
    key = bytes(int(x) for x in re.findall(r"\d+", match.group(1)))
    if len(key) != 256:
        raise ValueError("Unexpected key table length")
    return key


def decode_save(raw: bytes, key: bytes) -> object:
    text = raw.decode("ascii").strip()
    if not re.fullmatch(r"[0-9a-fA-F]{32}\d{2}[A-Za-z0-9+/=]+", text):
        raise ValueError("Does not match the candidate save envelope")
    expected_md5 = text[:32].lower()
    seed = int(text[32:34])
    data = bytearray(base64.b64decode(text[34:], validate=True))
    position = 0
    for index in range(len(data)):
        position = (position + index + seed) % 256
        data[index] ^= key[position]
    if hashlib.md5(data).hexdigest() != expected_md5:
        raise ValueError("Candidate transform fails the save's MD5 integrity check")
    return json.loads(data.decode("utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path)
    args = parser.parse_args()
    key = source_key()
    report = {
        "algorithm_source": str(SOURCE),
        "algorithm_source_is_legacy": True,
        "scope": "Read existing exported save files only. No live-device data copied, no original modified.",
        "privacy": "Only field names, types and lengths retained; no account identifiers or plaintext state exported.",
        "files": [],
    }
    paths = ([args.input_dir / name for name in ("save2.txt", "play2.txt")] if args.input_dir
             else sorted(PHONE_FILES.glob("*/save2.txt")) + sorted(PHONE_FILES.glob("*/play2.txt")))
    for path in paths:
        raw = path.read_bytes()
        row = {"file": path.name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        try:
            obj = decode_save(raw, key)
            row["md5_matches"] = True
            row["valid_json"] = True
            row["format_key_is_99"] = isinstance(obj, dict) and obj.get("key_dec") == 99
            row["top_level_schema"] = {k: schema(v) for k, v in obj.items()} if isinstance(obj, dict) else schema(obj)
            row["conclusion"] = "Legacy-derived transform validated against this exported file by MD5 and JSON parsing. This does not establish server acceptance of edits."
        except (ValueError, UnicodeError) as exc:
            row["error"] = str(exc)
        report["files"].append(row)
    report_out = args.input_dir if args.input_dir else OUT
    report_out.mkdir(parents=True, exist_ok=True)
    (report_out / "saved-state-schema.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for row in report["files"]:
        print(json.dumps({k: v for k, v in row.items() if k != "top_level_schema"}, ensure_ascii=False))
        print("SCHEMA", json.dumps(row.get("top_level_schema"), ensure_ascii=False))


if __name__ == "__main__":
    main()
