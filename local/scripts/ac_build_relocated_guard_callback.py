"""Insert event 32 into the nonterminating route while preserving event 50.

Keep code size and all following code-item offsets unchanged. Space is obtained
by replacing an immediate goto-to-return, dropping a redundant code-zero test,
and moving one catch handler after the method's terminal throw (fallthrough then
needs no goto). Its monitor-exit self-catch range is narrowed to normal code.
All ordinary dispatch branches and the other exception regions are relocated.
"""
import hashlib
import json
from pathlib import Path
import struct
import zlib
from ac_inspect_proxy_dex import OUT,Dex,uleb

STAGE=Path(r'D:\GameRip\acefishing\build\android-probes')


def signed(value,bits):return value-(1<<bits) if value&(1<<(bits-1)) else value


def encode_uleb(n):
    b=[]
    while True:
        part=n&127;n>>=7;b.append(part|(128 if n else 0))
        if not n:return bytes(b)


def main():
    folder=OUT/'lab-runtime-capture-20261029/fast-capture-delay25'
    original=bytearray((folder/'appguard-sdk.analysis.dex').read_bytes());dex=Dex(bytes(original))
    method=next(m for m in dex.find('Lcom/inca/security/Core/AppGuardEngine;') if m['name']=='conditionCallback')
    offset=int(method['code_offset'],16);insns=method['code']['instructions'];size=method['code']['code_units']
    assert offset==0x326c4 and size==371
    parsed=[(x['unit_offset'],[int(w,16) for w in x['words']]) for x in insns]
    bypos=dict(parsed)
    assert bypos[11]==[0x29,0x164] and bypos[139]==[0x0428] and bypos[145]==[0x0938,0xde]
    assert [bypos[x] for x in (140,141,142)]==[[0x080d],[0x001e],[0x0827]]
    rows=[];mapping={};pc=0
    def append(old,words):
        nonlocal pc
        mapping[old]=pc;rows.append((old,pc,words));pc+=len(words)
    for old,words in parsed:
        if old==13:
            rows.append(('emulator-constant',pc,[0x0113,32]));pc+=2
            rows.append(('emulator-branch',pc,[0x1932,0]));pc+=2
        if old in (139,145):mapping[old]=pc;continue
        if old in (140,141,142):continue
        append(old,[0x000e] if old==11 else words.copy())
    for old in (140,141,142):append(old,bypos[old].copy())
    mapping[size]=pc
    assert pc==size
    branch_checks=[]
    for old,new,words in rows:
        if old=='emulator-branch':words[1]=(mapping[64]-new)&0xffff;continue
        if not isinstance(old,int) or old==11:continue
        op=words[0]&255;target=None
        if op==0x28:
            target=old+signed(words[0]>>8,8);delta=mapping[target]-new
            assert -128<=delta<=127;words[0]=(delta&255)<<8|op
        elif op==0x29 or 0x32<=op<=0x3d:
            target=old+signed(words[1],16);delta=mapping[target]-new
            assert -32768<=delta<=32767;words[1]=delta&65535
        elif op in (0x2a,0x2b,0x2c,0x26):
            raise ValueError('Unexpected wide branch/payload; requires explicit relocation')
        if target is not None:branch_checks.append({'old_source':old,'old_target':target,'new_source':new,'new_target':mapping[target]})
    words=[w for _,_,r in rows for w in r]
    patched=bytearray(original)
    patched[offset+16:offset+16+2*size]=struct.pack('<'+'H'*size,*words)
    tries_start=(offset+16+2*size+3)&~3
    tries=[struct.unpack_from('<IHH',original,tries_start+8*i) for i in range(5)]
    newtries=[]
    for i,(start,count,handler) in enumerate(tries):
        end=mapping[139] if i==0 else mapping[start+count]
        item=(mapping[start],end-mapping[start],handler)
        assert item[1]>0;struct.pack_into('<IHH',patched,tries_start+8*i,*item);newtries.append(item)
    handlers_start=tries_start+40
    count,at=uleb(original,handlers_start);assert count==3
    handlers=bytearray(encode_uleb(count));handler_addresses=[]
    for _ in range(count):
        kind,at=uleb(original,at);assert kind==0
        address,at=uleb(original,at)
        handler_addresses.append({'old':address,'new':mapping[address]})
        handlers+=b'\0'+encode_uleb(mapping[address])
    assert len(handlers)==at-handlers_start
    patched[handlers_start:at]=handlers
    oldbody=bytes(original[offset:at]);newbody=bytes(patched[offset:at])
    # Independently decode all resulting instructions, fields and invocations.
    result=Dex(bytes(patched)).instructions(offset)
    assert result['code_units']==size
    oldhidden=next(x for x in result['instructions'] if x['unit_offset']==mapping[41])
    assert oldhidden['words']==['0113','0032']
    assert all(0<=h['new']<size for h in handler_addresses)
    starts={n for _,n,_ in rows}
    assert all(x['new_target'] in starts for x in branch_checks)
    patched[12:32]=hashlib.sha1(patched[32:]).digest();struct.pack_into('<I',patched,8,zlib.adler32(patched[12:]))
    (folder/'appguard-sdk.precise-policy.analysis.dex').write_bytes(patched)
    header='/* Generated from verified captured DEX by ac_build_precise_guard_callback.py. */\n'
    for name,data in [('original_callback',oldbody),('precise_callback',newbody)]:
        header+=f'static const unsigned char {name}[{len(data)}]={{'+','.join(f'0x{b:02x}' for b in data)+'};\n'
    (STAGE/'guard_callback_patch.h').write_text(header,encoding='ascii')
    report={'method':'com.inca.security.Core.AppGuardEngine.conditionCallback(II[B)V','code_offset':offset,
            'code_units_unchanged':size,'patch_bytes':len(oldbody),'original_sha256':hashlib.sha256(oldbody).hexdigest(),
            'patched_sha256':hashlib.sha256(newbody).hexdigest(),'emulator_event_added':32,'hidden_event_retained':50,
            'relocated_branches':branch_checks,'exception_regions_before':tries,'exception_regions_after':newtries,
            'handler_addresses':handler_addresses,'limitation':'One monitor-exit self-catch narrowed; normal valid monitor ownership is unchanged.',
            'apk_modified':False,'runtime_validation_pending':True}
    (folder/'precise-callback-relocation.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:report[k] for k in ('code_units_unchanged','patch_bytes','emulator_event_added','hidden_event_retained')}))


if __name__=='__main__':main()
