"""Inspect current game ordering and dungeon boss inputs."""
import json,sys
from pathlib import Path
sys.stdout.reconfigure(encoding='utf-8')
ROOT=Path('D:/GameRip/acefishing/src/phone')
for fn in ('data_plain.txt','data1_plain.txt','data2_plain.txt','data3_plain.txt'):
    d=json.loads((ROOT/fn).read_text('utf-8-sig'))
    print(fn,'vdir',d.get('vdir_name'),'version',d.get('version_name'))
    for k in ('MapData','MapFishData','FishBookData','DungeonTurnData','DungeonData','DungeonFishData','HardModeFishData'):
        if k in d:print(k,len(d[k]),json.dumps(d[k][:2]+d[k][-1:],ensure_ascii=False))
