"""Copy only changed save2/play2 snapshots; never rescan or recopy game assets."""
from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "acefishing-source-review" / "latest-10.3.1"
ADB = ROOT / "tools" / "scrcpy-win64-v5.0.1" / "adb.exe"
EXISTING = Path(r"D:\GameRip\acefishing\src\phone\files_all\files\262313663")


def main() -> None:
    ready = json.loads((OUT / "device-readiness.json").read_text(encoding="utf-8-sig"))
    serial = ready.get("selected")
    if not serial:
        raise SystemExit("No authorized device selected")
    remote_folder = f"/sdcard/Android/data/{ready['package']}/files/{EXISTING.name}"

    def adb(*args: str, workdir: Path | None = None) -> str:
        result = subprocess.run([str(ADB), "-s", serial, *args], capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=30, cwd=workdir)
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or result.stdout.strip())
        return result.stdout.strip()

    def remote_hash(path: str) -> str:
        value = adb("shell", "sha256sum", path).split()[0]
        if len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
            raise ValueError("Unexpected remote hash response")
        return value

    session = OUT / ("live-saves-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    session.mkdir(exist_ok=False)
    report = {"source": "Connected phone, external game save files only", "files": [],
              "device_changes": False, "asset_files_copied": 0}
    for name in ("save2.txt", "play2.txt"):
        path = remote_folder + "/" + name
        before = remote_hash(path)
        existing_hash = hashlib.sha256((EXISTING / name).read_bytes()).hexdigest()
        row = {"file": name, "existing_sha256": existing_hash, "remote_sha256_before": before}
        if before == existing_hash:
            row.update(copied=False, usable_path=str(EXISTING / name), reason="Identical to existing export")
        else:
            target = session / name
            # This Windows adb build cannot create an absolute Chinese path.
            # Use an ASCII basename inside the already-created Unicode cwd.
            adb("pull", path, name, workdir=session)
            copied_hash = hashlib.sha256(target.read_bytes()).hexdigest()
            after = remote_hash(path)
            row.update(copied=True, usable_path=str(target), bytes=target.stat().st_size,
                       copied_sha256=copied_hash, remote_sha256_after=after,
                       matches_remote=copied_hash in (before, after),
                       remote_changed_during_copy=before != after)
            if not row["matches_remote"]:
                raise RuntimeError(f"Remote save changed while copying {name}; inspect before using it")
        report["files"].append(row)
    report["session_directory"] = str(session)
    (session / "export-manifest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (OUT / "latest-save-snapshot.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
