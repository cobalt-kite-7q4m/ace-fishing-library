"""Inventory original localization data without inventing or translating names."""
import hashlib,json,re,sys,zipfile
from pathlib import Path
import UnityPy
sys.stdout.reconfigure(encoding='utf-8')
ROOT=Path('D:/GameRip/acefishing');LOG=ROOT/'logs/trilingual_order_20261029';LOG.mkdir(exist_ok=True)
report=[]
for p in sorted((ROOT/'src/phone').glob('*plain.txt')):
    d=json.loads(p.read_text('utf-8-sig'));hit={}
    for k,v in d.items():
        if re.search('font|lang|local|string',k,re.I):hit[k]={'rows':len(v),'samples':v[:2] if isinstance(v,list) else str(v)[:150]}
    row={'source':str(p),'tables':list(d),'localization':hit};report.append(row)
    print(p.name,len(d),'LANG TABLES',json.dumps(hit,ensure_ascii=False))
for p in (ROOT/'src').rglob('*'):
    if not p.is_file() or not re.search(r'(?:^|__)font(?:_txt)?\.unity3d$',p.name,re.I):continue
    env=UnityPy.load(str(p))
    for o in env.objects:
        if o.type.name!='TextAsset':continue
        t=o.read();b=t.m_Script
        if isinstance(b,str):b=b.encode('utf-8','surrogateescape')
        try:d=json.loads(b.decode('utf-8-sig'))
        except Exception:continue
        out=LOG/('font_original_'+hashlib.sha256(b).hexdigest()[:12]+'.json')
        out.write_bytes(b)
        row={'source':str(p),'textasset':t.m_Name,'output':str(out),'sha256':hashlib.sha256(b).hexdigest(),
             'tables':list(d) if isinstance(d,dict) else 'array','sample':next(iter(d.values()))[:2] if isinstance(d,dict) else d[:2]}
        report.append(row);print('BUNDLE FONT',json.dumps(row,ensure_ascii=False))
with zipfile.ZipFile(ROOT/'src/apk/acefishing_v10.3.1.apk') as z:
    b=z.read('assets/font_mini.txt');(LOG/'font_mini_apk.bin').write_bytes(b)
    try:d=json.loads(b.decode('utf-8-sig'));print('MINI',type(d).__name__,str(d)[:400])
    except Exception:print('MINI bytes',len(b),b[:30].hex())
    inventory=json.loads((ROOT/'logs/fx_jump_20261028/source_water_texture/apk_inventory.json').read_text('utf-8'))
    for entry in inventory:
        if not entry.get('counts',{}).get('TextAsset'):continue
        name=entry['source'];env=UnityPy.load(z.read(name))
        for o in env.objects:
            if o.type.name!='TextAsset':continue
            t=o.read();raw=t.m_Script
            if isinstance(raw,str):raw=raw.encode('utf-8','surrogateescape')
            row={'source':'acefishing_v10.3.1.apk!'+name,'textasset':t.m_Name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
            out=LOG/('apk_text_'+hashlib.sha256(raw).hexdigest()[:12]+'.bin');out.write_bytes(raw);row['output']=str(out)
            try:
                d=json.loads(raw.decode('utf-8-sig'));row['jsonKeys']=list(d) if isinstance(d,dict) else 'array'
            except Exception:pass
            report.append(row);print('APK TEXT',json.dumps(row,ensure_ascii=False))
(LOG/'source_inventory.json').write_text(json.dumps(report,ensure_ascii=False,indent=1),'utf-8')
