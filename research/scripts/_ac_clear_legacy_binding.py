"""Decode the legacy camera's public reference fields in original declaration order.

No guessed offsets: UnityPy reads the MonoBehaviour header; C# declarations give
the following reference/array sequence. Validate all Transform reference types.
"""
import json,re,struct,sys
from pathlib import Path
import UnityPy
from UnityPy.helpers import TypeTreeHelper
# The optional accelerated reader consumes the whole byte buffer even for a
# partial header read. Use the Python reader to retain the true header offset.
TypeTreeHelper.read_typetree_boost=None
sys.stdout.reconfigure(encoding='utf-8')
ROOT=Path('D:/GameRip/acefishing');LOG=ROOT/'logs/black_clear_20261029'
cs=Path('D:/钓鱼发烧友脚本/artifacts/acefishing-source-review/legacy-csharp-existing/PopupLandingSuccessCamera.cs').read_text('utf-8-sig')
fields=[]
for typ,arr,name in re.findall(r'^\s*public\s+(\w+)(\[\])?\s+(\w+);',cs,re.M):
    fields.append((typ,bool(arr),name))
    if name=='m_imgStampBoss':break
env=UnityPy.load(str(ROOT/'src/apk/application_2014.apk'))
print('MONOSCRIPTS',sum(o.type.name=='MonoScript' for o in env.objects),flush=True)
result={'source':'application_2014.apk','cameraBindings':[],'literalSpriteObjects':[],'errors':[],'rejectedOtherComponents':[]}
def describe(ptr):
    target=ptr.deref();row={'file':target.assets_file.name,'id':target.path_id,'type':target.type.name}
    if target.type.name=='MonoBehaviour':
        head=target.parse_monobehaviour_head()
        row['gameObject']=head.m_GameObject.read().m_Name
        try:row['script']=head.m_Script.read().m_ClassName
        except Exception:row['scriptPointer']={'fileId':head.m_Script.m_FileID,'pathId':head.m_Script.m_PathID}
    else:row['name']=getattr(target.read(),'m_Name','')
    return row
for o in env.objects:
    if o.type.name!='MonoBehaviour':continue
    raw=o.get_raw_data()
    try:
        head=o.parse_monobehaviour_head();header_len=o.reader.Position-o.byte_start
        if b'popup2_landing_stamp_clear' in raw:
            print('LITERAL HEAD',o.path_id,head.m_Script.m_FileID,head.m_Script.m_PathID,
                  [(e.path,str(e.guid)) for e in o.assets_file.externals],flush=True)
            row=describe(type(head.m_Script)(m_FileID=0,m_PathID=o.path_id,assetsfile=o.assets_file))
            row['literalOffset']=raw.index(b'popup2_landing_stamp_clear')
            result['literalSpriteObjects'].append(row)
        go_name=head.m_GameObject.read().m_Name
        if 'LandingSuccess' not in go_name:continue
        print('CAMERA CANDIDATE',o.assets_file.name,o.path_id,go_name,header_len,flush=True)
        pos=header_len;bindings=[];long_id=o.assets_file.header.version>=14
        fmt=o.reader.endian+('iq' if long_id else 'ii');pptr_len=struct.calcsize(fmt)
        def pointer():
            global pos
            fid,pid=struct.unpack_from(fmt,raw,pos);pos+=pptr_len
            return type(head.m_Script)(m_FileID=fid,m_PathID=pid,assetsfile=o.assets_file)
        for typ,arr,name in fields:
            assert typ in ('Transform','SpriteRoot','SpriteText','UIButton','ParticleSystem'),typ
            count=1
            if arr:
                count=struct.unpack_from(o.reader.endian+'i',raw,pos)[0];pos+=4
                assert 0<=count<100,(name,count)
            refs=[]
            for i in range(count):
                p=pointer()
                if not p:refs.append(None);continue
                target=describe(p)
                if typ=='Transform':assert target['type']=='Transform',(name,target)
                refs.append(target)
            bindings.append({'field':name,'declaredType':typ+('[]' if arr else ''),'references':refs})
        result['cameraBindings'].append({'file':o.assets_file.name,'id':o.path_id,'headerBytes':header_len,'fields':bindings})
    except Exception as e:
        if b'popup2_landing_stamp_clear' in raw:
            result['errors'].append({'file':o.assets_file.name,'id':o.path_id,'error':str(e)})
        elif 'LandingSuccess' in locals().get('go_name',''):
            result['rejectedOtherComponents'].append({'file':o.assets_file.name,'id':o.path_id,'reason':'does not match camera reference layout: '+str(e)})
assert len(result['cameraBindings'])==1 and not result['errors']
cam=result['cameraBindings'][0]
clear=next(f for f in cam['fields'] if f['field']=='m_imgStampBattleClear')['references'][0]
literal=next(r for r in result['literalSpriteObjects'] if r['file']==clear['file'] and r['id']==clear['id'])
assert clear['gameObject']=='IMG_STAMP_BATTLE_CLEAR' and literal['literalOffset']==201
result['verifiedDirectBinding']={'cameraId':cam['id'],'field':'m_imgStampBattleClear','spriteComponentId':clear['id'],
                                 'spriteGameObject':clear['gameObject'],'serializedSpriteName':'popup2_landing_stamp_clear'}
(LOG/'clear_legacy_binding.json').write_text(json.dumps(result,ensure_ascii=False,indent=1),'utf-8')
print(json.dumps({'cameras':len(result['cameraBindings']),'literalSpriteObjects':result['literalSpriteObjects'],'errors':result['errors']},ensure_ascii=False))
for c in result['cameraBindings']:
    print(json.dumps([r for r in c['fields'] if 'Stamp' in r['field']],ensure_ascii=False))
