"""Build the read-only UI observer against the checked original Unity engine."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
STAGE=Path('D:/GameRip/acefishing/build/android-probes')
ZIG=Path('D:/GameRip/acefishing/tools/native-analysis-portable/zig-windows-x86_64-0.13.0/zig.exe')
ENGINE=Path('D:/GameRip/acefishing/logs/scene_atmosphere_20261029/engine/libunity.so')
ENGINE_SHA='766de1e87c15d7aaf2d30174939ffbca17cf0cbe319685087a9abb193a28e786'


def main():
    engine=ENGINE.read_bytes()
    if hashlib.sha256(engine).hexdigest()!=ENGINE_SHA:
        raise ValueError('Original 10.3.1 Unity engine fingerprint changed')
    regions={
        'unity_component_gameobject':(0xf14a8,0xc0),
        'unity_find_instance':(0xf6958,0x68),
        'unity_instance_lookup':(0xffef0,0xe4),
        'unity_native_wrapper':(0x2efb0c,0x30),
    }
    header='/* Source-pinned original Unity 10.3.1: read-only object lookup. */\n'
    signatures={}
    for name,(rva,size) in regions.items():
        data=engine[rva:rva+size]
        header+=f'#define {name.upper()}_RVA 0x{rva:x}UL\n'
        header+=f'static const unsigned char {name}_signature[{size}]={{'+','.join(hex(x) for x in data)+'};\n'
        signatures[name]={'rva':hex(rva),'bytes':size,'sha256':hashlib.sha256(data).hexdigest()}
    header_path=STAGE/'local_unity_object_layout_signature.h'
    header_path.write_text(header,encoding='ascii')
    target=STAGE/'af-read-local-ui'
    subprocess.run([str(ZIG),'cc','-target','x86_64-linux-musl','-O2','-nostdlib','-static',
        '-ffreestanding','-fno-builtin','-fno-stack-protector','-Wl,-e,_start','-I'+str(STAGE),
        str(ROOT/'scripts/ac_read_local_ui.c'),'-o',str(target)],check=True,timeout=60)
    report={'engine_path':str(ENGINE),'engine_sha256':ENGINE_SHA,'source_regions':signatures,
        'source_sha256':hashlib.sha256((ROOT/'scripts/ac_read_local_ui.c').read_bytes()).hexdigest(),
        'binary_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
        'header_sha256':hashlib.sha256(header_path.read_bytes()).hexdigest(),
        'read_only':True,'game_memory_modified':False,'game_functions_executed':False}
    dest=ROOT/'artifacts/local-game/local-ui-observer-build-20261128.json'
    dest.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print(json.dumps({'read_only':True,'binary_sha256':report['binary_sha256']}))


if __name__=='__main__':main()
