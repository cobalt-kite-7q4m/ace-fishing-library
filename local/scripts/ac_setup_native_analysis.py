"""Install portable official native-analysis tools inside this workspace only."""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache" / "native-analysis"
TOOLS = ROOT / "tools" / "native-analysis"


def fetch_json(url: str) -> object:
    request = urllib.request.Request(url, headers={"User-Agent": "AceFishing local static analysis"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 << 20), b""):
            value.update(chunk)
    return value.hexdigest()


def install(item: dict) -> dict:
    target = CACHE / item["filename"]
    if not target.is_file():
        temporary = target.with_suffix(target.suffix + ".part")
        request = urllib.request.Request(item["url"], headers={"User-Agent": "AceFishing local static analysis"})
        total = 0
        mark = 0
        with urllib.request.urlopen(request, timeout=30) as response, temporary.open("wb") as stream:
            for chunk in iter(lambda: response.read(4 << 20), b""):
                stream.write(chunk)
                total += len(chunk)
                if total - mark >= 128 << 20:
                    print(json.dumps({"download": item["tool"], "MiB": round(total / (1 << 20))}), flush=True)
                    mark = total
        if digest(temporary) != item["sha256"]:
            raise RuntimeError(f"Publisher checksum mismatch: {item['tool']}")
        temporary.replace(target)
    actual = digest(target)
    if actual != item["sha256"]:
        raise RuntimeError(f"Existing archive checksum mismatch: {target}")
    with zipfile.ZipFile(target) as archive:
        roots = {Path(name).parts[0] for name in archive.namelist() if Path(name).parts}
        if len(roots) != 1:
            raise RuntimeError("Unexpected archive layout")
        destination = TOOLS / next(iter(roots))
        marker = destination / ".acefishing-tool-ready.json"
        if not marker.is_file():
            if destination.exists():
                raise RuntimeError(f"Incomplete tool directory needs inspection: {destination}")
            for entry in archive.infolist():
                resolved = (TOOLS / entry.filename).resolve()
                if not resolved.is_relative_to(TOOLS.resolve()):
                    raise RuntimeError("Archive entry leaves intended tool directory")
            archive.extractall(TOOLS)
            marker.write_text(json.dumps(item, indent=2) + "\n", encoding="utf-8")
    return {**item, "archive_sha256_verified": actual, "directory": str(destination)}


def main() -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    TOOLS.mkdir(parents=True, exist_ok=True)
    release = fetch_json("https://api.github.com/repos/NationalSecurityAgency/ghidra/releases/latest")
    ghidra = next(asset for asset in release["assets"] if asset["name"].endswith(".zip"))
    java = fetch_json("https://api.adoptium.net/v3/assets/latest/25/hotspot?architecture=x64&image_type=jdk&os=windows&vendor=eclipse")[0]
    package = java["binary"]["package"]
    items = [
        {"tool": "Ghidra", "version": release["tag_name"], "filename": ghidra["name"],
         "url": ghidra["browser_download_url"], "sha256": ghidra["digest"].split(":", 1)[1]},
        {"tool": "Temurin JDK", "version": java["version"]["semver"], "filename": package["name"],
         "url": package["link"], "sha256": package["checksum"]},
    ]
    print(json.dumps({"downloads": [{k: v for k, v in item.items() if k != "url"} for item in items]}), flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        installed = list(executor.map(install, items))
    report = {"source": "Official Ghidra GitHub releases and Eclipse Adoptium API", "global_settings_modified": False, "tools": installed}
    (TOOLS / "toolchain.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
