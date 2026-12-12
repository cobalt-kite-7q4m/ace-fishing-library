"""Search every acquired APK/XAPK/patch archive for original axolotl assets."""
import hashlib,io,json,re,struct,sys,zipfile,zlib
from pathlib import Path
import UnityPy
sys.stdout.reconfigure(encoding='utf-8')
ROOT=Path('D:/GameRip/acefishing');LOG=ROOT/'logs/black_clear_20261029/archives';LOG.mkdir(parents=True,exist_ok=True)
PAT=re.compile(rb'(?:tex[_ ]?042\d|tiger.?salamander|axolotl)',re.I)
NAME=re.compile(r'042\d|tiger.?salamander|axolotl',re.I)
report=[]
def partial_zip(p):
    """Recover only complete CRC-verified local entries; never treat as a full APK."""
    b=p.read_bytes();pos=0;entries=[];buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,'w',zipfile.ZIP_DEFLATED) as out:
        while b[pos:pos+4]==b'PK\x03\x04' and pos+30<=len(b):
            sig,ver,flags,method,tm,dt,crc,csize,usize,nlen,xlen=struct.unpack_from('<IHHHHHIIIHH',b,pos)
            name=b[pos+30:pos+30+nlen].decode('utf-8','replace');start=pos+30+nlen+xlen
            if flags&1:break
            end=start+csize
            if method==8:
                try:
                    dec=zlib.decompressobj(-15);data=dec.decompress(b[start:] if flags&8 and csize==0 else b[start:end],160_000_001)
                    if not dec.eof or len(data)>160_000_000:break
                    consumed=(len(b)-start-len(dec.unused_data)) if flags&8 and csize==0 else csize
                    end=start+consumed
                except zlib.error:break
            elif method==0:
                if end>len(b):break
                data=b[start:end]
            else:break
            if flags&8:
                dpos=end+4 if b[end:end+4]==b'PK\x07\x08' else end
                if dpos+12>len(b):break
                crc,cs,us=struct.unpack_from('<III',b,dpos);end=dpos+12
            if zlib.crc32(data)&0xffffffff!=crc:break
            out.writestr(name,data);entries.append(name);pos=end
    target=LOG/(p.name+'.complete-local-entries.zip');target.write_bytes(buffer.getvalue())
    print('PARTIAL',p.name,len(entries),'complete entries; stop',pos,'of',len(b),flush=True)
    return target,len(entries),pos
def scan_zip(z,label):
    stats={'source':label,'entries':len(z.namelist()),'candidateFiles':[],'textures':[],'errors':[]}
    report.append(stats)
    for n in z.namelist():
        if n.endswith('/') or z.getinfo(n).file_size>160_000_000:continue
        suffix=n.rsplit('/',1)[-1]
        if n.lower().endswith('.apk'):
            with zipfile.ZipFile(io.BytesIO(z.read(n))) as inner:scan_zip(inner,label+'!'+n)
            continue
        if not ('assets/bin/Data/' in n or n.lower().endswith(('.unity3d','.bundle','.assets'))):continue
        if n.endswith(('.resS','.resource','.so','.dat','.dll','.xml')):continue
        b=z.read(n)
        compressed=b.startswith((b'UnityFS',b'UnityWeb',b'UnityRaw'))
        if not compressed and not PAT.search(b):continue
        try:
            env=UnityPy.load(b);hits=[]
            for o in env.objects:
                if o.type.name not in ('Texture2D','Material','Mesh','GameObject','AssetBundle'):continue
                d=o.read();name=getattr(d,'m_Name','')
                if not NAME.search(name):continue
                hit={'type':o.type.name,'name':name,'id':o.path_id}
                if o.type.name=='Texture2D':
                    try:
                        im=d.image.convert('RGBA');sha=hashlib.sha256(im.tobytes()).hexdigest()
                        out=LOG/(hashlib.sha256((label+'!'+n+name).encode()).hexdigest()[:12]+'_'+re.sub(r'[^\w.-]','_',name)+'.png')
                        im.save(out);hit.update(size=list(im.size),rgbaSha256=sha,png=str(out))
                        stats['textures'].append({'file':n,**hit})
                    except Exception as e:hit['imageError']=str(e)[:180]
                if o.type.name=='Material':hit['tree']=o.read_typetree()
                hits.append(hit)
            if hits:stats['candidateFiles'].append({'file':n,'sha256':hashlib.sha256(b).hexdigest(),'hits':hits})
        except Exception as e:
            if PAT.search(b):stats['errors'].append({'file':n,'error':str(e)[:180]})
    print(json.dumps({'source':label,'entries':stats['entries'],'candidateFiles':len(stats['candidateFiles']),'textures':len(stats['textures']),'errors':len(stats['errors'])},ensure_ascii=False),flush=True)
    (LOG/'archive_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=1,default=str),'utf-8')
partial_only='partial' in sys.argv[1:]
if partial_only:report=json.loads((LOG/'archive_report.json').read_text('utf-8'))
for p in sorted((ROOT/'src/apk').iterdir()):
    if p.suffix.lower() not in ('.apk','.xapk','.zip','.obb'):continue
    if not zipfile.is_zipfile(p):
        if partial_only:
            derived,count,stop=partial_zip(p)
            with zipfile.ZipFile(derived) as z:scan_zip(z,p.name+' [partial: CRC-verified complete local entries only]')
            report[-1].update(partialArchive=True,recoveredEntries=count,stopOffset=stop,originalBytes=p.stat().st_size)
            continue
        report.append({'source':p.name,'bytes':p.stat().st_size,'notUsableArchive':True})
        print('NOT ZIP',p.name,p.stat().st_size,flush=True)
        continue
    if partial_only:continue
    with zipfile.ZipFile(p) as z:scan_zip(z,p.name)
(LOG/'archive_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=1,default=str),'utf-8')
print('COMPLETE',len(report),flush=True)
