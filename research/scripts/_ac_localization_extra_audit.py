"""Check original APK text assets for real multilingual fish strings."""
import collections,hashlib,io,json,re,sys,zipfile
from pathlib import Path
import UnityPy
sys.stdout.reconfigure(encoding='utf-8')
ROOT=Path('D:/GameRip/acefishing');LOG=ROOT/'logs/trilingual_order_20261029/localization_extra';LOG.mkdir(exist_ok=True)
fish=json.loads((ROOT/'src/phone/data_plain.txt').read_text('utf-8-sig'))['FishData'];fids={r['m2'] for r in fish}
report=[]
def save(raw,label,name):
    try:data=json.loads(raw.decode('utf-8-sig'))
    except Exception:return
    keys=set()
    def walk(x):
        if isinstance(x,dict):
            keys.update(x.keys())
            if isinstance(x.get('k'),str):keys.add(x['k'])
            for v in x.values():walk(v)
        elif isinstance(x,list):
            for v in x:walk(v)
    walk(data)
    hits=sorted(keys&fids)
    out=LOG/(hashlib.sha256(raw).hexdigest()[:12]+'.json');out.write_bytes(raw)
    report.append({'source':label,'asset':name,'bytes':len(raw),'json':str(out),'fishKeys':hits,'sha256':hashlib.sha256(raw).hexdigest()})
def scan(z,label):
    for n in z.namelist():
        if n.lower().endswith('.apk'):
            with zipfile.ZipFile(io.BytesIO(z.read(n))) as inner:scan(inner,label+'!'+n)
        elif n.endswith('font_mini.txt'):save(z.read(n),label+'!'+n,'font_mini')
        elif 'assets/bin/Data/' in n and z.getinfo(n).file_size<12_000_000 and not n.endswith(('.dll','.dat','.so','.resS','.resource')):
            b=z.read(n)
            if not b or len(b)<20:continue
            try:
                env=UnityPy.load(b)
                for o in env.objects:
                    if o.type.name!='TextAsset':continue
                    d=o.read();raw=d.m_Script
                    if isinstance(raw,str):raw=raw.encode('utf-8','surrogateescape')
                    save(raw,label+'!'+n,d.m_Name)
            except Exception:pass
for name in ['application_2014.apk','acefishing_patch46.zip']:
    with zipfile.ZipFile(ROOT/'src/apk'/name) as z:scan(z,name)
(LOG/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=1),'utf-8')
print(json.dumps([{'asset':r['asset'],'bytes':r['bytes'],'fishKeys':len(r['fishKeys'])} for r in report],ensure_ascii=False))
