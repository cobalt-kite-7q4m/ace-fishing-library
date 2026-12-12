"""Read original stamp atlas entries and compare Special Fish flags with stars."""
import collections, json, re, shutil, sys
from pathlib import Path
import UnityPy
sys.stdout.reconfigure(encoding='utf-8')
ROOT=Path('D:/GameRip/acefishing')
LOG=ROOT/'logs/stamps_20261029'
LOG.mkdir(parents=True,exist_ok=True)
BUNDLE=ROOT/'src/phone/patch_asset_2021357_1/patch_asset_2021357_1/AtlasDataStorage.unity3d'
env=UnityPy.load(str(BUNDLE))
storage=next(json.loads(o.read().m_Script) for o in env.objects if o.type.name=='TextAsset' and len(o.read().m_Script)>1000)
entries=[{'atlas':a['m_MaterialName'],**t} for a in storage['m_lstAtlasData'] for t in a['m_lstTexData'] if re.search(r'stamp|bigfish|newrecord',t['m_imgName'],re.I)]
(LOG/'atlas_entries.json').write_text(json.dumps(entries,ensure_ascii=False,indent=2),'utf-8')
for r in entries: print(r['atlas'],r['m_imgName'],r['m_uv'])
fish=json.loads((ROOT/'src/phone/data_plain.txt').read_text('utf-8-sig'))['FishData']
legacy=Path('D:/钓鱼发烧友脚本/artifacts/acefishing-source-review/legacy-csharp-existing')
evidence={}
for name,needles in [('FishData.cs',['get_Item("m8")']),('FishObject.cs',['TargetFishInfo.ࡘ =','m_bStampSpecial =']),('PopupLandingSuccessCamera.cs',['if (m_bStampSpecial)','if (m_bStampBig)','if (m_bStampNewfish)','if (m_bStampNewrecord)'])]:
    lines=(legacy/name).read_text('utf-8-sig').splitlines()
    evidence[name]=[{'line':i+1,'code':line.strip()} for i,line in enumerate(lines) if any(n in line for n in needles)]
    shutil.copy2(legacy/name,LOG/name)
assert any('_08E7 > 3' in x['code'] for x in evidence['FishObject.cs'])
assert any('_08E7 =' in x['code'] for x in evidence['FishData.cs'])
report={'source':'acquired legacy Mono code; user also independently confirmed star >=4',
        'landingSpecial':'FishData.m8 > 3',
        'doNotConfuse':'GameData.IsSpecialFish checks m9 type tags, a different flag from the landing stamp',
        'currentFishDataM9':'all null; not used to infer landing stamp eligibility',
        'stars':dict(collections.Counter(str(r.get('m8')) for r in fish)),'evidence':evidence}
(LOG/'special_star_flag_comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf-8')
print(json.dumps(report,ensure_ascii=False))
