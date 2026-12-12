"""把服务器世界纪录 与 静态鱼种清单(名字/地图) 按 fish_id 合并.

只读不写源文件: 输入静态表 + 服务器纪录, 输出合并表.
用法: python ac_merge_names.py
"""
import json
from pathlib import Path

ROOT = Path(r'D:\acefishing\catalog')
STATIC = ROOT / 'worldrecord_data.json'          # 鱼名/地图清单 (只读)
LIVE = ROOT / 'worldrecord_live_full.json'        # 服务器纪录 (只读, 全库跑出来)
OUT = ROOT / 'worldrecord_with_names.json'         # 合并输出

static = json.loads(STATIC.read_text(encoding='utf-8'))
live = json.loads(LIVE.read_text(encoding='utf-8')) if LIVE.exists() else {'records': []}

name_map = {r['fish_id']: r for r in static['records']}
live_map = {r['fish_id']: r for r in live.get('records', [])}

merged = []
for fid, info in name_map.items():
    rec = {
        'fish_id': fid,
        'name': info.get('name'),
        'map': info.get('map'),
        'model': info.get('model'),
    }
    sv = live_map.get(fid)
    if sv:
        rec['worldbest_fish_len_raw'] = sv.get('worldbest_fish_len_raw')
        rec['worldbest_fish_len_cm'] = sv.get('worldbest_fish_len_cm')
        rec['has_record'] = sv.get('has_record')
    else:
        rec['worldbest_fish_len_cm'] = None
        rec['has_record'] = False
    merged.append(rec)

with_records = [r for r in merged if r.get('has_record')]
print(f'静态清单 {len(merged)} 条, 已查到服务器纪录 {len(with_records)} 条', flush=True)
OUT.write_text(json.dumps({
    'source': live.get('source'),
    'app_version': live.get('app_version'),
    'note': 'name/map 来自本地静态清单(worldrecord_data.json), worldbest_fish_len 来自真服务器 top_fish_record',
    'merged_count': len(merged),
    'records_with_server_data': len(with_records),
    'records': merged,
}, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
print('已写出', OUT, flush=True)
