"""Add event 32 without moving any later instruction or exception table.

The four equality tests 21,25,29,33 equal ((event - 21) & ~12) == 0.
This leaves room for event 32 inside the SAME 16 code units. The existing
hidden-event-50 comparison at unit 41 is unchanged.
"""
import hashlib
import json
from pathlib import Path
import struct
import zlib
from ac_inspect_proxy_dex import OUT,Dex

STAGE=Path(r'D:\GameRip\acefishing\build\android-probes')


def signed(n,bits):return n-(1<<bits) if n&(1<<(bits-1)) else n


def execute_block(words,event):
    """Interpret the actual emitted Dalvik words and branch destinations."""
    pc=21;v1=0
    while pc<37:
        w=words[pc-21];op=w&255
        if op==0:pc+=1
        elif op==0xd8:
            other=words[pc-20];assert w>>8==1 and other&255==9
            v1=((event+signed(other>>8,8)+2**31)%2**32)-2**31;pc+=2
        elif op==0xdd:
            other=words[pc-20];assert w>>8==1 and other&255==1
            v1 &= signed(other>>8,8);pc+=2
        elif op==0x13:v1=signed(words[pc-20],16);pc+=2
        elif op in (0x38,0x32):
            take=v1==0 if op==0x38 else event==v1
            if take:return pc+signed(words[pc-20],16)
            pc+=2
        else:raise ValueError('Unexpected emitted opcode')
    return pc


def main():
    folder=OUT/'lab-runtime-capture-20261029/fast-capture-delay25'
    original=bytearray((folder/'appguard-sdk.analysis.dex').read_bytes());dex=Dex(bytes(original))
    method=next(m for m in dex.find('Lcom/inca/security/Core/AppGuardEngine;') if m['name']=='conditionCallback')
    offset=int(method['code_offset'],16);assert offset==0x326c4 and method['code']['code_units']==371
    start=offset+16+21*2
    expected=[0x0113,21,0x1932,53,0x0113,25,0x1932,49,0x0113,29,0x1932,45,0x0113,33,0x1932,41]
    assert list(struct.unpack_from('<16H',original,start))==expected
    words=[0x01d8,0xeb09,0x01dd,0xf301,0x0138,76-25,0x0113,32,0x1932,64-29]+[0]*6
    events=list(range(-65536,65536))+[-2**31,2**31-1,2**31-2,0x7fffff15]
    for event in events:
        desired=76 if event in (21,25,29,33) else (64 if event==32 else 37)
        assert execute_block(words,event)==desired
    patched=bytearray(original);patched[start:start+32]=struct.pack('<16H',*words)
    assert patched[offset:offset+16]==original[offset:offset+16]
    assert patched[offset+16+37*2:offset+810]==original[offset+16+37*2:offset+810]
    decoded=Dex(bytes(patched)).instructions(offset)
    assert next(x for x in decoded['instructions'] if x['unit_offset']==41)['words']==['0113','0032']
    oldbody=bytes(original[offset:offset+810]);newbody=bytes(patched[offset:offset+810])
    patched[12:32]=hashlib.sha1(patched[32:]).digest();struct.pack_into('<I',patched,8,zlib.adler32(patched[12:]))
    (folder/'appguard-sdk.precise-policy.analysis.dex').write_bytes(patched)
    header='/* Generated from verified captured DEX; preserve external PCs. */\n'
    for name,data in [('original_callback',oldbody),('precise_callback',newbody)]:
        header+=f'static const unsigned char {name}[{len(data)}]={{'+','.join(f'0x{b:02x}' for b in data)+'};\n'
    (STAGE/'guard_callback_patch.h').write_text(header,encoding='ascii')
    report={'method':'com.inca.security.Core.AppGuardEngine.conditionCallback(II[B)V','code_offset':offset,
            'code_units_unchanged':371,'validated_method_bytes':810,'patch_bytes':32,'patch_unit_range':[21,37],
            'emulator_event_added':32,'hidden_event_retained':50,'exception_tables_unchanged':True,
            'all_instruction_positions_after_block_unchanged':True,'interpreted_event_cases_verified':len(events),
            'original_sha256':hashlib.sha256(oldbody).hexdigest(),'patched_sha256':hashlib.sha256(newbody).hexdigest(),
            'limitation':'Runtime observation is still required; this is not a patched APK.',
            'apk_modified':False,'runtime_validation_pending':True}
    (folder/'compact-callback-block.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:report[k] for k in ('patch_bytes','emulator_event_added','hidden_event_retained','interpreted_event_cases_verified')}))


if __name__=='__main__':main()
