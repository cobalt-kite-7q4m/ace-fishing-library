"""从 dump.cs 批量提取一批 FishingReq* 接口的请求/响应字段, 输出精简 json.

用法: python ac_extract_api.py <batch_file> <out_json>
只做提取, 不解释. 解释由人/下游写大白话.
"""
import json
import re
import sys
from pathlib import Path

DUMP = Path(r'D:\钓鱼发烧友脚本\artifacts\acefishing-source-review\latest-10.3.1\current-version-dump-runtime-layout\dump.cs')
BATCH = Path(sys.argv[1])
OUT = Path(sys.argv[2])

text = DUMP.read_text(encoding='utf-8', errors='ignore')
lines = text.split('\n')

# 预切分: 每个 'public class Xxx' 起始行索引
class_starts = []
for i, ln in enumerate(lines):
    m = re.match(r'^public (?:sealed |abstract |static )?class (\w+)', ln)
    if m:
        class_starts.append((i, m.group(1)))

name2idx = {nm: i for i, nm in class_starts}

def class_block(name):
    if name not in name2idx:
        return None
    start = name2idx[name]
    # 找下一个类起点
    end = len(lines)
    for j in range(start + 1, len(class_starts)):
        if class_starts[j][0] > start:
            end = class_starts[j][0]
            break
    return lines[start:end]

def fields(block):
    out = []
    if not block:
        return out
    for ln in block:
        m = re.search(r'public (?:const )?(?:int|float|string|bool|long|double|List<[^>]+>|Dictionary<[^>]+>|[\w<> ,]+?)\s+(\w+)\s*[;{]', ln)
        if m:
            out.append(m.group(1))
    return out

names = [l.strip() for l in BATCH.read_text(encoding='utf-8').split('\n') if l.strip()]
result = {}
for nm in names:
    req_block = class_block(nm)
    req_fields = fields(req_block)
    # 找响应类: FishingRes + 去掉 FishingReq 前缀剩余, 或同 TypeDefIndex 的 FishingRes*
    suffix = nm.replace('FishingReq', '')
    res_candidates = [f'FishingRes{suffix}', f'FishingRes{suffix}2']
    res_fields = []
    res_name = None
    for rc in res_candidates:
        if rc in name2idx:
            res_fields = fields(class_block(rc))
            res_name = rc
            break
    result[nm] = {
        'request_fields': req_fields,
        'response_class': res_name,
        'response_fields': res_fields,
    }

OUT.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
print(f'提取 {len(result)} 个接口 -> {OUT}', flush=True)
