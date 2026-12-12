"""Plan returns for source-proven SDK termination threads, preserving all PCs.

Patch both entry and the first instruction after sleep so an already sleeping
termination thread can also return. Only five void run() methods are selected.
"""
import json
import hashlib
import struct
import zlib
from pathlib import Path
from ac_inspect_proxy_dex import OUT,Dex


def main():
    folder=OUT/'lab-runtime-capture-20261029/fast-capture-delay25'
    data=(folder/'appguard-sdk.analysis.dex').read_bytes();dex=Dex(data)
    classes=['Core/AppGuardEngine$1','Core/AppGuardEngine$4','Core/AppGuardClientImpl$1',
             'Log/AppGuardMessage$3','Proxy/AppGuardProxyManager$1']
    records=[];sites=[]
    for name in classes:
        owner='Lcom/inca/security/'+name+';'
        method=next(m for m in dex.find(owner) if m['name']=='run' and m['signature']=='()V')
        code=method['code'];offset=int(method['code_offset'],16)
        assert all('monitor' not in x['decoded_subset'] and int(x['words'][0],16)&255 not in (0x1d,0x1e) for x in code['instructions'])
        sleep=next((x for x in code['instructions'] if '"owner": "Ljava/lang/Thread;"' in x['decoded_subset'] and '"name": "sleep"' in x['decoded_subset']),None)
        reflective=False
        if sleep is None:
            assert any("'sleep'" in x['decoded_subset'] for x in code['instructions'])
            sleep=next(x for x in code['instructions'] if '"owner": "Ljava/lang/reflect/Method;"' in x['decoded_subset'] and '"name": "invoke"' in x['decoded_subset'])
            reflective=True
        after=sleep['unit_offset']+len(sleep['words'])
        starts={x['unit_offset'] for x in code['instructions']};assert after in starts
        selected=[code['instructions'][0],next(x for x in code['instructions'] if x['unit_offset']==after)]
        positions=[offset+16,offset+16+after*2]
        row={'class':owner,'code_offset':offset,'entry_offset':positions[0],'post_sleep_offset':positions[1],
             'reflective_sleep':reflective,'signature':'()V','no_monitor_regions':True}
        records.append(row)
        for position,instruction in zip(positions,selected):
            words=[int(w,16) for w in instruction['words']]
            assert 1<=len(words)<=5
            sites.append((position,words))
    text='/* Generated from the checksum-verified 183-class runtime DEX. */\n'
    text+='static const struct {U offset;W units;unsigned short original[5];} exit_worker_sites[]={'
    text+=','.join('{'+hex(off)+','+str(len(words))+',{'+','.join(hex(w) for w in words)+'}}' for off,words in sites)+'};\n'
    Path(r'D:\GameRip\acefishing\build\android-probes\exit_worker_sites.h').write_text(text,encoding='ascii')
    patched=bytearray(data)
    for position,words in sites:
        patched[position:position+len(words)*2]=b'\x0e\0'+b'\0\0'*(len(words)-1)
    check=Dex(bytes(patched))
    for name in classes:
        check.find('Lcom/inca/security/'+name+';')
    patched[12:32]=hashlib.sha1(patched[32:]).digest()
    struct.pack_into('<I',patched,8,zlib.adler32(patched[12:]))
    (folder/'appguard-sdk.exit-worker.analysis.dex').write_bytes(patched)
    (folder/'exit-worker-return-plan.json').write_text(json.dumps({'workers':records,'patch_sites':len(sites),
        'instruction_widths':[len(words) for _,words in sites],'every_instruction_width_preserved':True,
        'scope':'Only termination-worker run entries and post-sleep instructions; source code and APK unchanged'},indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'workers':len(records),'patch_sites':len(sites),'bytes':sum(len(words)*2 for _,words in sites)}))


if __name__=='__main__':main()
