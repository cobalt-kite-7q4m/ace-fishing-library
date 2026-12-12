"""全库查询守护: 每跑完一轮(进程退出)自动续跑, 直到全部 4783 条查完.

续跑时跳过已确认记录，重新处理失败和未验证的零值。
"""
import json
import subprocess
import sys
import time
from pathlib import Path

from ac_query_all_fish import record_is_complete

ROOT = Path(r'D:\钓鱼发烧友脚本')
IDS = Path(r'D:\acefishing\catalog\worldrecord_data.json')
OUT = Path(r'D:\acefishing\catalog\worldrecord_live_full.json')
PY = ROOT / '.venv' / 'Scripts' / 'python.exe'
SCRIPT = ROOT / 'scripts' / 'ac_query_all_fish.py'


def count_done(fish_ids):
    if not OUT.exists():
        return 0
    try:
        data = json.loads(OUT.read_text(encoding='utf-8-sig'))
        return len({row['fish_id'] for row in data['records']
                    if row['fish_id'] in fish_ids and record_is_complete(row)})
    except OSError:
        return 0


def main():
    data = json.loads(IDS.read_text(encoding='utf-8-sig'))
    fish_ids = {row['fish_id'] for row in data['records']}
    total = len(fish_ids)
    print(f'目标总数 {total}', flush=True)
    round_n = 0
    while True:
        done = count_done(fish_ids)
        if done >= total:
            print(f'已完成 {done}/{total}, 退出守护', flush=True)
            break
        round_n += 1
        print(f'[第{round_n}轮] 当前 {done}/{total}, 启动续跑...', flush=True)
        try:
            subprocess.run([str(PY), str(SCRIPT), '--ids', str(IDS),
                            '--out', str(OUT), '--delay', '0.25'],
                           timeout=5400, check=False)
        except Exception as e:
            print(f'守护捕获异常: {e}', flush=True)
        done2 = count_done(fish_ids)
        print(f'[第{round_n}轮结束] 现在 {done2}/{total}', flush=True)
        if done2 <= done:
            # 一轮没进展, 可能是持续的瞬断, 稍等再试
            print('本轮无进展, 等 30s 重试', flush=True)
            time.sleep(30)
        else:
            time.sleep(2)


if __name__ == '__main__':
    main()
