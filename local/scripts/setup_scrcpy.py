"""Install a pinned official portable scrcpy build inside this workspace only."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import urllib.request
import zipfile

VERSION = "5.0.1"
ASSET = f"scrcpy-win64-v{VERSION}.zip"
URL = f"https://github.com/Genymobile/scrcpy/releases/download/v{VERSION}/{ASSET}"
# Published by Genymobile in doc/windows.md for this exact official release.
SHA256 = "b12a2c4ee8be317422451fc7dcf8ee20a71b5ea7ef9ad73ddd825a25316227a5"
ROOT = Path(__file__).resolve().parents[1]


def main():
    cache = ROOT / ".cache"
    destination = ROOT / "tools"
    cache.mkdir(exist_ok=True)
    destination.mkdir(exist_ok=True)
    archive = cache / ASSET
    if not archive.exists() or hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        print("Downloading official scrcpy portable archive...", flush=True)
        request = urllib.request.Request(URL, headers={"User-Agent": "acefishing-lab/0.1"})
        with urllib.request.urlopen(request, timeout=30) as response, archive.open("wb") as out:
            while chunk := response.read(1024 * 1024):
                out.write(chunk)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if digest != SHA256:
        raise RuntimeError("scrcpy checksum mismatch; archive was not extracted or executed")
    with zipfile.ZipFile(archive) as source:
        for entry in source.infolist():
            target = (destination / entry.filename).resolve()
            if not target.is_relative_to(destination.resolve()):
                raise RuntimeError("Invalid archive member path")
        source.extractall(destination)
    executable = destination / f"scrcpy-win64-v{VERSION}" / "scrcpy.exe"
    manifest = {
        "version": VERSION, "source": URL, "sha256": digest,
        "executable": str(executable),
        "exe_sha256": hashlib.sha256(executable.read_bytes()).hexdigest(),
        "installed_at": datetime.now(timezone.utc).isoformat(),
    }
    (destination / "scrcpy-install.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
