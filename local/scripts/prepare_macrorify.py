"""Validate the downloaded APKPure XAPK and prepare original split APKs."""
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
archive = ROOT / ".cache/android/Macrorify_1.6.0.2_x86.xapk"
expected_sha1 = "dec06e27f7b2207e7b7692fd8a144b73b25cb949"
blob = archive.read_bytes()
if hashlib.sha1(blob).hexdigest() != expected_sha1:
    raise RuntimeError("XAPK does not match the published x86 file hash; stopped")
destination = ROOT / ".cache/android/macrorify-1.6.0.2-x86"
destination.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(archive) as bundle:
    if bundle.testzip():
        raise RuntimeError("XAPK CRC check failed")
    manifest = json.loads(bundle.read("manifest.json"))
    if manifest["package_name"] != "com.kok_emm.mobile":
        raise RuntimeError("Unexpected app package")
    apk_names = [name for name in bundle.namelist() if name.endswith(".apk")]
    for name in apk_names:
        path = (destination / name).resolve()
        if not path.is_relative_to(destination.resolve()):
            raise RuntimeError("Unexpected path in XAPK")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(bundle.read(name))
        with zipfile.ZipFile(path) as apk:
            signers = [p for p in apk.namelist() if p.upper().startswith("META-INF/") and p.upper().endswith((".RSA", ".DSA", ".EC"))]
            if not signers:
                raise RuntimeError("APK has no expected v1 certificate block")
            path.with_suffix(".pkcs7").write_bytes(apk.read(signers[0]))
report = {
    "source": "https://apkpure.net/macrorify-image-auto-clicker/com.kok_emm.mobile/download",
    "download_url": "https://d.apkpure.net/b/XAPK/com.kok_emm.mobile?nc=x86&sv=21&versionCode=218",
    "sha1": hashlib.sha1(blob).hexdigest(), "sha256": hashlib.sha256(blob).hexdigest(),
    "package": manifest["package_name"], "version": manifest.get("version_name"),
    "apks": apk_names, "extracted_to": str(destination),
    "expected_certificate_sha256": "5acc3d54c8b1b1eaf58a1e441b50cb9692f27230a7b21ae59edae60d5917936a",
    "certificate_checked": False,
}
output = ROOT / "artifacts/android-test/macrorify-source.json"
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps(report, indent=2), encoding="utf-8")
print(json.dumps(report, indent=2))
