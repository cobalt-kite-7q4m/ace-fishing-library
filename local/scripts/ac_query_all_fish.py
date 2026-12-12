"""Query fish-book records with a resumable checkpoint."""
import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import tempfile
import time

from ac_full_chain_once import APP_VERSION, ORIGIN, query_record as query_single_record


def record_is_complete(record):
    length = record.get('worldbest_fish_len_raw', record.get('worldbest_fish_len_m'))
    if 'error' in record or type(length) not in (int, float) or not math.isfinite(length):
        return False
    return length > 0 or (length == 0 and record.get('response_verified') is True)


def query_record(fish_id):
    return query_single_record(fish_id)['worldbest_fish_len']


def collect(fish_id):
    for attempt in range(3):
        try:
            length = query_record(fish_id)
            return {'fish_id': fish_id, 'worldbest_fish_len_raw': length,
                    'worldbest_fish_len_cm': round(length * 100, 2),
                    'has_record': length > 0, 'response_verified': True}
        except ValueError as exc:
            if attempt == 2:
                return {'fish_id': fish_id, 'error': str(exc)[:200]}
            time.sleep(1.5)


def save_checkpoint(path, records):
    data = {'source': ORIGIN, 'app_version': APP_VERSION,
            'updated': datetime.now(timezone.utc).isoformat(), 'records': list(records.values())}
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                         prefix=path.name + '.', suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, indent=2, ensure_ascii=False)
            stream.write('\n')
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--ids', required=True, type=Path)
    parser.add_argument('--delay', type=float, default=0.4)
    parser.add_argument('--limit', type=int, default=0)
    args = parser.parse_args()
    if args.delay < 0 or args.limit < 0:
        parser.error('--delay and --limit must be nonnegative')

    results = {}
    if args.out.exists():
        checkpoint = json.loads(args.out.read_text(encoding='utf-8-sig'))
        results = {record['fish_id']: record for record in checkpoint['records']}
    ids = dict.fromkeys(record['fish_id'] for record in json.loads(
        args.ids.read_text(encoding='utf-8-sig'))['records'])
    todo = [fish_id for fish_id in ids if not record_is_complete(results.get(fish_id, {}))]
    print(f'总 {len(ids)} 已查 {len(ids) - len(todo)} 待查 {len(todo)}', flush=True)
    if args.limit:
        todo = todo[:args.limit]

    ok = zero = fail = 0
    for index, fish_id in enumerate(todo, 1):
        record = collect(fish_id)
        if 'error' in record:
            fail += 1
        elif record['has_record']:
            ok += 1
        else:
            zero += 1
        results[fish_id] = record
        if index % 10 == 0 or index == len(todo):
            save_checkpoint(args.out, results)
            print(f'[{index}/{len(todo)}] ok={ok} zero={zero} fail={fail} 已落盘', flush=True)
        time.sleep(args.delay)
    print(f'完成: ok={ok} zero={zero} fail={fail} 总计 {len(results)}', flush=True)


if __name__ == '__main__':
    main()
