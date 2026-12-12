"""Cache original font ZIPs against their exact compressed and raw manifests."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
CACHE = Path(r'D:\GameRip\acefishing\build\current-client-cache')
NAMES = {
    'font2.txt', 'chatword2.txt', 'font5.txt', 'chatword5.txt',
    'bm_en.txt', 'bm_en.txt_0.alpha', 'bm_special.txt', 'bm_special.txt_0.alpha',
    'bm_special_out.txt', 'bm_special_out.txt_0.alpha', 'bm_ch_hans.txt',
    'bm_ch_hans.txt_0.alpha', 'bm_special_hans.txt', 'bm_special_hans.txt_0.alpha',
    'bm_special_out_hans.txt', 'bm_special_out_hans.txt_0.alpha',
}


def md5(data):
    return hashlib.md5(data).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--revision', required=True)
    parser.add_argument('--publish-current', action='store_true')
    args = parser.parse_args()
    if not re.fullmatch(r'f[0-9]{1,8}', args.revision):
        raise ValueError('Unexpected font revision')
    current = CACHE / 'patch_font'
    target = CACHE / 'revisions/patch_font' / args.revision
    if not target.exists():
        if (current/'ver.txt').read_text().strip() != args.revision:
            raise ValueError('Requested original manifest is not available')
        target.mkdir(parents=True)
        for item in current.iterdir():
            if item.is_file():
                shutil.copyfile(item, target/item.name)
    if (target/'ver.txt').read_text().strip() != args.revision:
        raise ValueError('Snapshot revision mismatch')
    manifest = (target/'hash.txt').read_bytes()
    entries = [row.split() for row in manifest.decode().splitlines()
               if row.split() and row.split()[0] in NAMES]
    if len(entries) != len(NAMES) or any(len(row) != 7 for row in entries):
        raise ValueError('Incomplete original font manifest')
    report = {'revision': args.revision, 'manifest_md5': md5(manifest),
              'original_account_used': False, 'files': []}
    report_path = ROOT/'artifacts/local-game'/('font-revision-'+args.revision+'-archive-audit.json')

    def prepare(row):
        name, raw_hash, raw_size, zip_size, _, _, zip_hash = row
        url = 'http://acefishing-fn.qpyou.cn/acefishing/patch_nu/'+args.revision+'/'+name+'.zip'
        archive = target/(name+'.zip')
        downloaded = not archive.exists()
        if downloaded:
            with urllib.request.urlopen(url, timeout=25) as response:
                data = response.read(int(zip_size)+1)
        else:
            data = archive.read_bytes()
        if len(data) != int(zip_size) or md5(data) != zip_hash.lower():
            raise ValueError(name+': compressed manifest mismatch')
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            members = package.infolist()
            if len(members) != 1 or members[0].file_size != int(raw_size):
                raise ValueError(name+': original archive layout mismatch')
            raw = package.read(members[0])
        if len(raw) != int(raw_size) or md5(raw) != raw_hash.lower():
            raise ValueError(name+': raw manifest mismatch')
        if downloaded:
            archive.write_bytes(data)
        raw_path = target/name
        if raw_path.exists():
            if md5(raw_path.read_bytes()) != raw_hash.lower():
                raise ValueError(name+': existing snapshot file differs')
        else:
            raw_path.write_bytes(raw)
        return {'name': name, 'source_url': url, 'downloaded': downloaded,
                'compressed_bytes': len(data), 'raw_bytes': len(raw),
                'compressed_md5': md5(data), 'raw_md5': md5(raw),
                'compressed_and_raw_manifest_verified': True}

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(prepare, row): row[0] for row in entries}
        for future in as_completed(futures):
            try:
                report['files'].append(future.result())
            except Exception as error:
                report['files'].append({'name': futures[future], 'error': str(error)})
            report_path.write_text(json.dumps(report, indent=2)+'\n', encoding='utf8')
    report['all_requested_verified'] = all(item.get('compressed_and_raw_manifest_verified') for item in report['files'])
    if args.publish_current:
        if ((current/'ver.txt').read_text().strip() != args.revision
                or (current/'hash.txt').read_bytes() != manifest):
            raise ValueError('Current cache changed; validated snapshot retained without publication')
        for item in report['files']:
            if item.get('compressed_and_raw_manifest_verified'):
                name = item['name']+'.zip'
                shutil.copyfile(target/name, current/name)
        report['validated_archives_published_to_matching_current_revision'] = True
    report_path.write_text(json.dumps(report, indent=2)+'\n', encoding='utf8')
    print(json.dumps({'revision': args.revision, 'verified': sum(bool(x.get('compressed_and_raw_manifest_verified')) for x in report['files']), 'requested': len(entries)}))
    if not report['all_requested_verified']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
