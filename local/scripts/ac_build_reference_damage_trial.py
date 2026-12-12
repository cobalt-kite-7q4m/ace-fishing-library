"""Build the bounded reference trial with an exact owned-VM marker guard."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
STAGE=Path('D:/GameRip/acefishing/build/android-probes')
ZIG=Path('D:/GameRip/acefishing/tools/native-analysis-portable/zig-windows-x86_64-0.13.0/zig.exe')


def main():
    metadata=json.loads((ROOT/'.cache/emulator-analysis/memu-instance.json').read_text(encoding='utf8'))
    marker=metadata.get('owned_guest_identity_token')
    if (metadata.get('created_by_this_task') is not True or metadata.get('index')!=1
            or metadata.get('name')!='AceFishing-Compat' or not isinstance(marker,str)
            or not 16<=len(marker)<=128 or not marker.isascii()):raise ValueError('Owned reference identity missing')
    (STAGE/'reference-owned-identity.private.h').write_text(
        'static const char reference_owned_identity[]='+json.dumps(marker)+';\n',encoding='ascii')
    image=ROOT/'artifacts/acefishing-source-review/latest-10.3.1/emulated-game-library/libil2cpp.virtual-memory.bin'
    with image.open('rb') as stream:stream.seek(0x1dfa0dc);context=stream.read(32)
    if len(context)!=32:raise ValueError('Original diagnostic initialization code missing')
    from capstone import Cs,CS_ARCH_ARM64,CS_MODE_ARM
    branch=list(Cs(CS_ARCH_ARM64,CS_MODE_ARM).disasm(context[12:16],0x1dfa0e8))
    if len(branch)!=1 or branch[0].mnemonic!='cbz' or branch[0].op_str!='w8, #0x1dfa1fc':
        raise ValueError('Original chart initialization gate does not match')
    header='#define DIAG_CONTEXT_RVA 0x1dfa0dcUL\n#define DIAG_PATCH_RVA 0x1dfa0e8UL\n'
    header+='static const unsigned char diagnostic_init_original[32]={'+','.join(hex(v) for v in context)+'};\n'
    header+='static const unsigned char diagnostic_init_nop[4]={0x1f,0x20,0x03,0xd5};\n'
    (STAGE/'reference-diagnostic-init-signature.h').write_text(header,encoding='ascii')
    binaries={}
    for source,target in (('ac_reference_damage_trial.c','af-reference-damage-trial'),
                          ('ac_read_reference_fight.c','af-read-reference-fight'),
                          ('ac_reference_reel_trial.c','af-reference-reel-trial')):
        destination=STAGE/target
        subprocess.run([str(ZIG),'cc','-target','x86_64-linux-musl','-O2','-nostdlib','-static',
            '-ffreestanding','-fno-builtin','-fno-stack-protector','-Wl,-e,_start','-I'+str(STAGE),
            str(ROOT/'scripts'/source),'-o',str(destination)],check=True,creationflags=subprocess.CREATE_NO_WINDOW)
        binaries[target]=hashlib.sha256(destination.read_bytes()).hexdigest()
    print(json.dumps({'binaries_sha256':binaries,'marker_contents_printed':False,'game_memory_modified':False}))


if __name__=='__main__':main()
