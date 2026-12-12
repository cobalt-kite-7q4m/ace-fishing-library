"""Viewer ordering from acquired game tables, with no invented unlock levels."""
import collections,json,re
from pathlib import Path
ROOT=Path('D:/GameRip/acefishing/src/phone')
BASE=Path(__file__).resolve().parents[1]
DATA=json.loads((ROOT/'data_plain.txt').read_text('utf-8-sig'))
D1=json.loads((ROOT/'data1_plain.txt').read_text('utf-8-sig'))
D3=json.loads((ROOT/'data3_plain.txt').read_text('utf-8-sig'))
FISH={r['m2']:r for r in DATA['FishData']}
MAPS={r['m2']:{'level':r.get('m9'),'order':i} for i,r in enumerate(DATA['MapData'])}
APPEARANCES=collections.defaultdict(list)
for i,r in enumerate(D1['MapFishData']):APPEARANCES[r['m3']].append((r['m2'],i,'MapFishData'))
for i,r in enumerate(D3['HardModeFishData']):APPEARANCES[r['m1']].append((r['m2'],i,'HardModeFishData'))
for i,r in enumerate(D3['DungeonFishData']):APPEARANCES[r['m2']].append((r['m1'],i,'DungeonFishData'))
SOURCE_INDEX={r['m2']:i for i,r in enumerate(DATA['FishData'])}
HOME_KINDS=['常规','隐藏鱼','野生鱼','狂暴','月长石']
TURNS=collections.defaultdict(list)
for r in D3['DungeonTurnData']:TURNS[r['m1']].append(r)
SECRET_BOSS_ROWS=[max(rows,key=lambda r:r['m3']) for rows in TURNS.values()]
SECRET_BOSS_IDS={r['m4'] for r in SECRET_BOSS_ROWS}

def belongs(point,scopes):
    return not scopes or any(point==s or point.startswith(s+'_') for s in scopes if s and s!='X')

def placement(r,scopes=()):
    candidates=[]
    for a in r.get('app',[]):
        fid=a[0];source=FISH.get(fid,{})
        if a[1] not in {'常规','隐藏鱼','野生鱼','狂暴','月长石'}:continue
        slots=list(APPEARANCES.get(fid,()))
        # The fallback is an actual point key in FishData, never an invented
        # point for a chapter-wide label or a decoration's copied location.
        point=str(source.get('m61','')).removesuffix('_Name')
        if point in MAPS:slots.append((point,SOURCE_INDEX.get(fid,10**9),'FishData.m61'))
        for point,index,table in slots:
            if point not in MAPS or not belongs(point,scopes):continue
            info=MAPS[point];level=info['level']
            if not isinstance(level,(int,float)) or level<=0:continue
            candidates.append((HOME_KINDS.index(a[1]),level,info['order'],int(source.get('m8') or r.get('star') or 0),index,
                               SOURCE_INDEX.get(fid,10**9),point,fid,table))
    if candidates:
        # Choose the fish's ordinary home appearance before an alternate mode
        # copies it into an earlier-unlocked secret ground. The displayed sort
        # still uses that actual home point's level, point order and stars.
        best=min(candidates)[1:]
        return {'key':best[:5],'map':best[5],'fish':best[6],'table':best[7],'level':best[0]}
    source_index=min((SOURCE_INDEX.get(a[0],10**9) for a in r.get('app',[])),default=10**9)
    return {'key':(10**9,10**9,int(r.get('star') or 0),source_index,source_index),
            'map':None,'fish':None,'table':None,'level':None}

def sort_key(r,scopes=()):return placement(r,scopes)['key']

def secret_boss_names(catalog):
    return sorted(r['name'] for r in catalog if r.get('stamp')=='secret' and any(a[0] in SECRET_BOSS_IDS for a in r['app']))

def write_audit(catalog,out):
    p=Path(out);p.parent.mkdir(parents=True,exist_ok=True)
    report={'ordering':['MapData.m9 ascending','MapData original point order','FishData.m8 ascending','source appearance order'],
            'homeAppearancePriority':HOME_KINDS,
            'unknownLevel':'placed after known point levels, no fabricated level',
            'bossEvidence':'legacy DungeonInfo.GetCurrTargetInfo chooses first target of highest stage; current DungeonTurnData values',
            'secretBossRows':SECRET_BOSS_ROWS,'secretBossNames':secret_boss_names(catalog),
            'models':[{k:r[k] for k in ('name','cn')}|placement(r,r.get('maps') or ()) for r in catalog]}
    p.write_text(json.dumps(report,ensure_ascii=False,indent=1),'utf-8')
    return report
