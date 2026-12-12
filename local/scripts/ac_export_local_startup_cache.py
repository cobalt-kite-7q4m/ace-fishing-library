"""Verify and stream original Android startup caches from the imported files."""

import argparse
from contextlib import nullcontext
import hashlib
import io
import json
from pathlib import Path
import re
import sys
import tarfile


DEFAULT_CACHE = Path('D:/GameRip/acefishing/build/current-client-cache')
FONT_VERSION = 'f6187'
BILINGUAL_FONTS = {
    'font2.txt', 'chatword2.txt', 'font5.txt', 'chatword5.txt',
    *(name + suffix for name in (
        'bm_en.txt', 'bm_special.txt', 'bm_special_out.txt',
        'bm_ch_hans.txt', 'bm_special_hans.txt', 'bm_special_out_hans.txt',
    ) for suffix in ('', '_0.alpha')),
}


def manifest_entries(raw):
    entries = {}
    for line in raw.decode('utf-8-sig').splitlines():
        if not line.strip():
            continue
        name, digest, length, *_ = line.split()
        if (not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,199}', name)
                or not re.fullmatch(r'[a-fA-F0-9]{32}', digest)
                or name.lower() in entries):
            raise ValueError(f'Invalid or duplicated cache manifest entry: {name!r}')
        size = int(length)
        if size < 0:
            raise ValueError(f'Invalid original size for {name}')
        entries[name.lower()] = (name, digest.lower(), size)
    if not entries:
        raise ValueError('Empty cache manifest')
    return entries.values()


def export_cache(root, stream=None):
    """Archive raw cache files at the Android external-files layout."""
    folders = {
        'patch_asset_2021357_1': root/'patch_asset_2021357_1',
        'patch_data': root/'patch_data',
        'patch_font': root/'revisions'/'patch_font'/FONT_VERSION,
    }
    report = {}
    archive_context = tarfile.open(fileobj=stream, mode='w|') if stream is not None else nullcontext()
    with archive_context as archive:
        for family, folder in folders.items():
            version_bytes = (folder/'ver.txt').read_bytes()
            entries_bytes = (folder/'hash.txt').read_bytes()
            version = version_bytes.decode('utf-8-sig').strip()
            if not re.fullmatch(r'[A-Za-z0-9_]{1,64}', version):
                raise ValueError(f'Invalid cache version for {family}')
            entries = [(name, digest, size) for name, digest, size in manifest_entries(entries_bytes)
                       if name != '_pack' and (family != 'patch_font' or name in BILINGUAL_FONTS)]
            if family == 'patch_font' and (version != FONT_VERSION
                    or {name for name, _, _ in entries} != BILINGUAL_FONTS):
                raise ValueError('Incomplete bilingual font manifest')

            if archive is not None:
                _add_file(archive, family, 'ver.txt', version_bytes)
                _add_file(archive, family, 'hash.txt', entries_bytes)
            for name, digest, size in entries:
                data = (folder/name).read_bytes()
                if len(data) != size or hashlib.md5(data).hexdigest() != digest:
                    raise ValueError(f'Cache contents do not match the manifest for {family}/{name}')
                if archive is not None:
                    _add_file(archive, family, name, data)
            report[family] = {'version': version, 'verified_files': len(entries),
                              'verified_bytes': sum(size for _, _, size in entries)}
    return report


def _add_file(archive, family, name, data):
    entry = tarfile.TarInfo(f'{family}/{name}')
    entry.size = len(data)
    archive.addfile(entry, io.BytesIO(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache-root', type=Path, default=DEFAULT_CACHE)
    parser.add_argument('--tar', action='store_true', help='Write a verified tar stream on stdout')
    args = parser.parse_args()
    report = export_cache(args.cache_root, sys.stdout.buffer if args.tar else None)
    print(json.dumps(report, indent=2), file=sys.stderr if args.tar else sys.stdout)


if __name__ == '__main__':
    main()
