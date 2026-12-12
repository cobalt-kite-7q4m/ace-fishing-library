"""Compare available Ace Fishing packages and stage immutable analysis inputs."""
from __future__ import annotations

import hashlib
import json
import shutil
import struct
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "acefishing-source-review" / "latest-10.3.1"
PACKAGES = [
    ROOT / ".cache" / "android" / "AceFishing_1031.apk",
    Path(r"D:\GameRip\acefishing\src\apk\acefishing_v10.3.1.apk"),
]
PHONE_METADATA = Path(
    r"D:\GameRip\acefishing\src\phone\files_all\files\il2cpp\Metadata\global-metadata.dat"
)
ENTRIES = [
    "lib/arm64-v8a/libil2cpp.so",
    "lib/armeabi-v7a/libil2cpp.so",
    "assets/bin/Data/Managed/Metadata/global-metadata.dat",
]
TOOL_SOURCE = Path(r"D:\钓鱼大师_工程\04_脚本工具\tools\il2cppdumper")
TOOL_TARGET = ROOT / "tools" / "il2cppdumper-6.7.46"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def save_if_absent_or_equal(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != data:
            raise RuntimeError(f"Existing analysis input differs: {path}")
    else:
        path.write_bytes(data)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    report: dict = {
        "source_policy": "Read originals only; staged copies used for analysis",
        "selected_apk": str(PACKAGES[0]),
        "packages": [],
    }
    for index, apk in enumerate(PACKAGES):
        row = {"path": str(apk), "bytes": apk.stat().st_size,
               "sha256": sha256(apk.read_bytes()), "entries": []}
        with zipfile.ZipFile(apk) as archive:
            for entry in ENTRIES:
                data = archive.read(entry)
                details = {"entry": entry, "bytes": len(data), "sha256": sha256(data)}
                if entry.endswith("global-metadata.dat"):
                    magic, version = struct.unpack_from("<II", data)
                    details.update(
                        header_word_0=f"0x{magic:08X}", header_word_1=version,
                        standard_metadata_header=magic == 0xFAB11BAF,
                    )
                row["entries"].append(details)
                if index == 0:
                    folder = entry.split("/")[1] if entry.startswith("lib/") else "metadata"
                    target = OUT / "inputs" / folder / Path(entry).name
                    save_if_absent_or_equal(target, data)
                    details["staged_path"] = str(target)
        report["packages"].append(row)
    phone = PHONE_METADATA.read_bytes()
    magic, version = struct.unpack_from("<II", phone)
    report["phone_metadata"] = {
        "path": str(PHONE_METADATA), "bytes": len(phone), "sha256": sha256(phone),
        "header_word_0": f"0x{magic:08X}", "header_word_1": version,
        "standard_metadata_header": magic == 0xFAB11BAF,
        "matches_selected_apk": sha256(phone) == report["packages"][0]["entries"][2]["sha256"],
    }
    report["native_and_metadata_match_between_packages"] = all(
        a["sha256"] == b["sha256"]
        for a, b in zip(report["packages"][0]["entries"], report["packages"][1]["entries"])
    )
    TOOL_TARGET.mkdir(parents=True, exist_ok=True)
    for source in TOOL_SOURCE.iterdir():
        if source.suffix in {".dll", ".exe", ".json", ".py"}:
            destination = TOOL_TARGET / source.name
            if not destination.exists():
                shutil.copy2(source, destination)
    config_path = TOOL_TARGET / "config.json"
    config = json.loads(config_path.read_text(encoding="utf-8-sig"))
    config["RequireAnyKey"] = False
    config_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    report["tool"] = {
        "directory": str(TOOL_TARGET), "version": "6.7.46",
        "sha256_dll": sha256((TOOL_TARGET / "Il2CppDumper.dll").read_bytes()),
    }
    (OUT / "input-manifest.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
