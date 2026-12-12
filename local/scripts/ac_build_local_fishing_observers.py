"""Reproducibly build and audit the source-pinned read-only state observers."""
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess

ROOT=Path(__file__).resolve().parents[1]
STAGE=Path('D:/GameRip/acefishing/build/android-probes')
ZIG=Path('D:/GameRip/acefishing/tools/native-analysis-portable/zig-windows-x86_64-0.13.0/zig.exe')
OUT=ROOT/'artifacts/acefishing-source-review/latest-10.3.1'


def main():
    folder=OUT/'current-version-metadata-index'
    lines=(folder/'annotated-1319c74.asm.txt').read_text(encoding='utf8').splitlines()
    image=OUT/'emulated-game-library/libil2cpp.virtual-memory.bin'
    with image.open('rb') as stream:
        stream.seek(0x4d31f24);raw=stream.read(42)
    table=struct.unpack('<21H',raw)
    header=(ROOT/'scripts/ac_fishing_state_reader.h').read_text(encoding='utf8')
    mapping=[]
    for state,entry in enumerate(table):
        target=0x1319e74+entry*4
        index=next(i for i,s in enumerate(lines) if s.startswith(f'{target:08x}'))
        names=[]
        for line in lines[index:index+28]:
            match=re.search(r'Singleton`1.get_Instance<([^>]+)>',line)
            if match:names.append(match.group(1))
        if state==19:
            if names:raise ValueError('Expected original case 19 error path, not a typed dispatch')
            mapping.append({'state':state,'native_branch_rva':hex(target),'dispatch':'original error path; not mapped'})
            continue
        if len(names)!=1:raise ValueError((state,target,names))
        name=names[0]
        if f'{{"{name}",{state}}}' not in header:raise ValueError(('State header differs from original dispatch',state,name))
        mapping.append({'state':state,'native_branch_rva':hex(target),'class_name':name,'header_matches':True})
    binaries={}
    for source,name in [('ac_read_fishing_state.c','af-read-fishing-state'),('ac_local_reel_trial.c','af-local-reel-trial')]:
        target=STAGE/name
        subprocess.run([str(ZIG),'cc','-target','x86_64-linux-musl','-O2','-nostdlib','-static',
            '-ffreestanding','-fno-builtin','-fno-stack-protector','-Wl,-e,_start','-I'+str(STAGE),
            str(ROOT/'scripts'/source),'-o',str(target)],check=True,timeout=60)
        binaries[name]=hashlib.sha256(target.read_bytes()).hexdigest()
    report={'scope':'Original ordinary-mode jump table and typed metadata; no game code execution',
        'table_rva':'0x4d31f24','table_sha256':hashlib.sha256(raw).hexdigest(),
        'verified_state_dispatches':20,'excluded_original_error_case':19,'mapping':mapping,
        'source_sha256':{name:hashlib.sha256((ROOT/'scripts'/name).read_bytes()).hexdigest()
                         for name in ['ac_fishing_state_reader.h','ac_read_fishing_state.c','ac_local_reel_trial.c']},
        'binary_sha256':binaries,'game_memory_modified':False,'official_instance_deployed':False}
    target=ROOT/'artifacts/local-game/fishing-state-source-audit-20261103.json'
    target.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print(json.dumps({'verified_state_dispatches':20,'excluded_error_case':19,'binary_sha256':binaries}))


if __name__=='__main__':main()
