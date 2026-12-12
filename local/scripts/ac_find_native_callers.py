"""Exact ARM64 B/BL callers in the already restored client image."""
import argparse
import bisect
import json
import numpy as np
from ac_native_metadata import NativeMetadata


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--rvas', required=True)
    parser.add_argument('--report-name', required=True)
    args = parser.parse_args()
    if not args.report_name.isascii() or any(c in args.report_name for c in '/\\:'):
        raise ValueError('Expected a local report filename')
    targets = {int(value, 0) for value in args.rvas.split(',')}
    native = NativeMetadata()
    labels = {}
    for method in native.methods.values():
        if method['native_rva']:
            labels.setdefault(method['native_rva'], []).append(native.method_label(method['id']))
    for address, method_id in native.db.execute('select native_rva,method_id from generic_methods'):
        label = native.method_label(method_id) + ' (generic)'
        if label not in labels.setdefault(address, []):
            labels[address].append(label)
    starts = sorted(labels)
    begin, end = 0x1200000, 0x4d52000
    words = np.frombuffer(native.image[begin:end], dtype='<u4')
    kinds = words & 0xfc000000
    selected = np.flatnonzero((kinds == 0x94000000) | (kinds == 0x14000000))
    displacement = (words[selected] & 0x3ffffff).astype(np.int64)
    displacement = np.where(displacement & 0x2000000, displacement - 0x4000000, displacement)
    destination = begin + selected * 4 + displacement * 4
    hits = []
    for index, target in zip(selected, destination):
        if int(target) not in targets:
            continue
        site = int(begin + index * 4)
        caller = starts[bisect.bisect_right(starts, site) - 1]
        hits.append({'site_rva':hex(site), 'target_rva':hex(int(target)),
                     'candidate_caller_rva':hex(caller), 'candidate_callers':labels[caller]})
    (native.folder / args.report_name).write_text(json.dumps(hits, indent=2), encoding='utf8')
    print(json.dumps({'report':str(native.folder / args.report_name), 'count':len(hits), 'first_callers':hits[:25]}))


if __name__ == '__main__':
    main()
