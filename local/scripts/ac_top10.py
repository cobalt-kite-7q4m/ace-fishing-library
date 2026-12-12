import json
import sys

sys.stdout.reconfigure(encoding='utf-8')
d = json.load(open(r'D:\acefishing\catalog\worldrecord_with_names.json', encoding='utf-8'))
recs = d['records']
got = [r for r in recs if r.get('has_record')]
top = sorted(got, key=lambda r: r['worldbest_fish_len_cm'], reverse=True)[:10]
print('=== 世界纪录最长 TOP 10 (真服务器) ===')
for i, r in enumerate(top, 1):
    cm = r['worldbest_fish_len_cm']
    name = r.get('name') or '?'
    mp = r.get('map') or '?'
    fid = r['fish_id']
    print(f'{i:2}. {cm:>8.2f} cm | {name} | {mp} | {fid}')
print()
bot = sorted(got, key=lambda r: r['worldbest_fish_len_cm'])[:5]
print('=== 最短世界纪录(有纪录) 5 条 ===')
for r in bot:
    cm = r['worldbest_fish_len_cm']
    name = r.get('name') or '?'
    mp = r.get('map') or '?'
    print(f'{cm:>7.2f} cm | {name} | {mp}')
