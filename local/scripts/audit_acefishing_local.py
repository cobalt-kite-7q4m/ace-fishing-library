"""Read-only inventory of existing Ace Fishing evidence; no game or device runs."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path('D:/GameRip/acefishing/src')
ASSETS = Path('C:/Users/LOCAL_USER/Desktop/ai大学习/blender一号基地！/_game_assets')
OLD_CS = Path('C:/Users/LOCAL_USER/AppData/Local/Temp/acsrc')
OUT = ROOT / 'artifacts/acefishing-source-review'


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def inspect_apk(path: Path) -> dict:
    result = {'path': str(path), 'bytes': path.stat().st_size, 'sha256': sha(path)}
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            result['entries'] = len(names)
            result['mono_assemblies'] = [
                {'entry': n, 'bytes': archive.getinfo(n).file_size,
                 'sha256': hashlib.sha256(archive.read(n)).hexdigest()}
                for n in names if n.endswith('/Assembly-CSharp.dll')
            ]
            result['il2cpp'] = [
                {'entry': n, 'bytes': archive.getinfo(n).file_size}
                for n in names if n.endswith(('/libil2cpp.so', '/global-metadata.dat'))
            ]
            result['unity_header_versions'] = []
            for name in names:
                if name.endswith(('/mainData', '/globalgamemanagers')):
                    with archive.open(name) as handle:
                        header = handle.read(512)
                    result['unity_header_versions'].extend(
                        v.decode('ascii') for v in re.findall(rb'\d+\.\d+\.\d+[abfp]\d+', header))
    except zipfile.BadZipFile:
        result['error'] = 'Not a readable ZIP/APK'
    return result


def table_summary(path: Path) -> dict:
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    return {'path': str(path), 'bytes': path.stat().st_size, 'sha256': sha(path),
            'tables': {k: len(v) if isinstance(v, (dict, list)) else v
                       for k, v in data.items()}}


def main() -> None:
    sys.stdout.reconfigure(encoding='utf-8')
    OUT.mkdir(parents=True, exist_ok=True)
    assemblies = []
    for path in [SOURCE / 'dex/mono/Assembly-CSharp.dll',
                 SOURCE / 'dex/mono/dlls/Assembly-CSharp.dll',
                 SOURCE / 'data/data2014/Assembly-CSharp.dll']:
        if path.is_file():
            assemblies.append({'path': str(path), 'bytes': path.stat().st_size,
                               'sha256': sha(path)})
    apks = [inspect_apk(p) for p in sorted((SOURCE / 'apk').glob('*.apk'))]
    cache_apk = ROOT / '.cache/android/AceFishing_1031.apk'
    if cache_apk.is_file():
        apks.append(inspect_apk(cache_apk))
    patch_apk = SOURCE / 'patch46/patch46/application.apk'
    if patch_apk.is_file():
        apks.append(inspect_apk(patch_apk))
    plaintext = [table_summary(p) for p in [SOURCE / 'decrypted/data_plain.txt',
                 *sorted((SOURCE / 'phone').glob('*_plain.txt'))] if p.is_file()]
    source_files = sorted(OLD_CS.rglob('*.cs')) if OLD_CS.is_dir() else []
    source_manifest = [
        {'path': str(p.relative_to(OLD_CS)), 'bytes': p.stat().st_size, 'sha256': sha(p)}
        for p in source_files
    ]
    snapshot = OUT / 'legacy-csharp-existing'
    if OLD_CS.is_dir() and not snapshot.exists():
        shutil.copytree(OLD_CS, snapshot)
    bundle = SOURCE / 'phone/files_all/files/patch_asset_2021357_1'
    catalog = ASSETS / 'packs/acefishing/catalog.json'
    catalog_data = json.loads(catalog.read_text(encoding='utf-8-sig')) if catalog.is_file() else []
    report = {
        'date': '2026-10-28', 'scope': 'Local static inventory only; no original source modified',
        'assemblies': assemblies, 'apks': apks, 'plaintext': plaintext,
        'existing_decompilation': {'path': str(OLD_CS), 'csharp_files': len(source_files),
            'bytes': sum(p.stat().st_size for p in source_files), 'snapshot': str(snapshot)},
        'assets': {'catalog_path': str(catalog), 'catalog_entries': len(catalog_data),
            'glb_files': len(list((ASSETS / 'packs/acefishing/fish').glob('*.glb'))),
            'legacy_bundles': len(list((SOURCE / 'patch46/patch46_fish').glob('*'))),
            'phone_bundles': len(list(bundle.glob('*.unity3d'))), 'phone_bundle_path': str(bundle)},
    }
    old_data = json.loads((SOURCE / 'decrypted/data_plain.txt').read_text(encoding='utf-8-sig'))
    phone_font = json.loads((SOURCE / 'phone/files_all/files/patch_font/font5.txt').read_text(encoding='utf-8-sig'))
    font = {row['k']: row['v'] for row in phone_font}
    report['legacy_mariana_hidden_fish'] = [
        {key: row.get(key) for key in ('m2', 'm18', 'm59', 'm61')} |
        {'name_from_phone_font': font.get(row['m2']),
         'map_name_from_phone_font': font.get(row['m61'])}
        for row in old_data['FishData']
        if str(row.get('m2', '')).startswith('Hf') and str(row.get('m61', '')).startswith('M_0003')
    ]
    (OUT / 'inventory.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    (OUT / 'existing-csharp-manifest.json').write_text(json.dumps(source_manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({
        'report': str(OUT / 'inventory.json'), 'existing_decompilation': report['existing_decompilation'],
        'assets': report['assets'], 'assembly_hashes': assemblies,
        'apk_summary': [{'name': Path(p['path']).name, 'mono': bool(p.get('mono_assemblies')),
                         'il2cpp': bool(p.get('il2cpp')), 'sha256': p['sha256']} for p in apks],
        'plaintext_summary': [{'path': p['path'], 'tables': len(p['tables']),
                              'fish': p['tables'].get('FishData'), 'version_name': p['tables'].get('version_name')}
                             for p in plaintext]
    }, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
