"""Build a source-pinned local identity + original scene entry adapter."""
import hashlib
import json
import struct
import subprocess
from pathlib import Path
from capstone import Cs,CS_ARCH_ARM64,CS_MODE_ARM
from ac_native_metadata import NativeMetadata


WORLD_MAP_READY_RVA=0x45bee1c
WORLD_MAP_STUB_RVA=0x2ad25e0
CONTROL_HIDE_RVA=0x3ad6f7c


def worldmap_ready_adapter(original):
    """Preserve the no-op ready callback, hiding only its covering input widget.

    The local bootstrap jumps over this 32-byte source region. All eight
    instructions fit before the next original branch target at 0x2ad2600.
    The tail call preserves the caller's LR and the map's other state handlers.
    """
    if original!=struct.pack('<I',0xd65f03c0):
        raise ValueError('WorldMapUI.UpdateMapPageReady is no longer the reviewed empty callback')
    start=WORLD_MAP_STUB_RVA
    words=[0xf9401000,  # ldr x0,[x0,#0x20]: WorldMapUI.m_imgTouchLock
        0xb4000000|(((start+28-(start+4))//4)<<5),
        0x39400008|(0x209<<10),  # SpriteRoot.m_hidden
        0x35000008|(((start+28-(start+12))//4)<<5),
        0x52800021,0xaa1f03e2,
        0x14000000|(((CONTROL_HIDE_RVA-(start+24))//4)&0x3ffffff),
        0xd65f03c0]
    stub=struct.pack('<8I',*words)
    hook=struct.pack('<I',0x14000000|(((start-WORLD_MAP_READY_RVA)//4)&0x3ffffff))
    assert start+len(stub)==0x2ad2600
    return stub,hook


def main():
    native=NativeMetadata();start=0x2ad2588
    instructions=[]
    def emit(word):instructions.append(word)
    def adrp(reg,target):
        delta=((target&~4095)-((start+4*len(instructions))&~4095))>>12
        emit(0x90000000|((delta&3)<<29)|(((delta>>2)&0x7ffff)<<5)|reg)
    def load(dst,src,offset=0):emit(0xf9400000|((offset//8)<<10)|(src<<5)|dst)
    def call(target):emit(0x94000000|(((target-start-4*len(instructions))//4)&0x3ffffff))
    adrp(8,0x62ba748);load(8,8,0x748);load(8,8);load(8,8,0xb8);load(8,8,0x28);load(0,8,0x38)
    emit(0xaa1f03e1);call(0x26d8324)
    adrp(8,0x62e3e68);load(8,8,0xe68);load(8,8);load(8,8,0xb8)
    emit(0xd2800009|(1031<<5));emit(0xf9000000|((0x30//8)<<10)|(8<<5)|9)
    emit(0xaa1303e0);emit(0xaa1f03e1);call(0x326cccc)
    emit(0xaa0003e1);emit(0xaa1303e0);emit(0xaa1f03e2);call(0x4af8884)
    emit(0x14000000|(((0x2ad2a48-start-4*len(instructions))//4)&0x3ffffff))
    patch=struct.pack('<'+'I'*len(instructions),*instructions)
    assert len(patch)==88 and start+len(patch)<0x2ad2600
    original=native.image[start:start+len(patch)]
    target=native.image[0x326cccc:0x326ccdc]
    def array(name,data):return f'static const unsigned char {name}[{len(data)}]={{'+','.join(hex(x) for x in data)+'};\n'
    stage=Path(r'D:\GameRip\acefishing\build\android-probes')
    header='#define LOCAL_ENTRY_RVA 0x2ad2588UL\n#define LOCAL_TARGET_RVA 0x326ccccUL\n#define LOCAL_ENTRY_SIZE 88UL\n'
    header+='#define LOCAL_AUTH_RVA 0x3269210UL\n'
    auth_original=native.image[0x3269210:0x3269220]
    header+=array('local_entry_original',original)+array('local_target_original',target)+array('local_entry_replacement',patch)
    header+=array('local_auth_original',auth_original)+array('local_auth_replacement',struct.pack('<I',0x14000000|((0x326cd40-0x3269210)//4)))
    ready_original=native.image[WORLD_MAP_READY_RVA:WORLD_MAP_READY_RVA+4]
    ui_stub,ui_hook=worldmap_ready_adapter(ready_original)
    if not any(m['name']=='WorldMapUI.UpdateMapPageReady' for m in native.methods_at(WORLD_MAP_READY_RVA)):
        raise ValueError('World-map callback metadata no longer matches')
    if start+len(patch)!=WORLD_MAP_STUB_RVA:
        raise ValueError('Local bootstrap reservation changed')
    header+=f'#define LOCAL_UI_READY_RVA 0x{WORLD_MAP_READY_RVA:x}UL\n#define LOCAL_UI_STUB_RVA 0x{WORLD_MAP_STUB_RVA:x}UL\n'
    header+=f'#define LOCAL_UI_HIDE_RVA 0x{CONTROL_HIDE_RVA:x}UL\n'
    header+=array('local_ui_ready_original',ready_original)+array('local_ui_ready_replacement',ui_hook)
    header+=array('local_ui_stub_original',native.image[WORLD_MAP_STUB_RVA:WORLD_MAP_STUB_RVA+32])
    header+=array('local_ui_stub_replacement',ui_stub)
    header+=array('local_ui_hide_original',native.image[CONTROL_HIDE_RVA:CONTROL_HIDE_RVA+16])
    (stage/'local_bootstrap_entry_signature.h').write_text(header,encoding='ascii')
    binary=stage/'af-local-bootstrap-entry'
    zig=Path('D:/GameRip/acefishing/tools/native-analysis-portable/zig-windows-x86_64-0.13.0/zig.exe')
    subprocess.run([str(zig),'cc','-target','x86_64-linux-musl','-O2','-nostdlib','-static',
        '-ffreestanding','-fno-builtin','-fno-stack-protector','-Wl,-e,_start','-I'+str(stage),
        str(Path(__file__).with_name('ac_local_bootstrap_entry.c')),'-o',str(binary)],check=True,timeout=60)
    disassembly=[f'{i.address:x} {i.mnemonic} {i.op_str}' for i in Cs(CS_ARCH_ARM64,CS_MODE_ARM).disasm(patch,start)]
    assert any('bl #0x26d8324' in line for line in disassembly)
    assert any('bl #0x326cccc' in line for line in disassembly)
    assert any('bl #0x4af8884' in line for line in disassembly)
    report={'bytes':len(patch),'original_bytes_sha256':hashlib.sha256(original).hexdigest(),
            'replacement_sha256':hashlib.sha256(patch).hexdigest(),'disassembly':disassembly,
            'local_hub_uid':1031,'managed_identity_from':'SResFirstData.m_strEmergencyLoginFailMessage',
            'managed_identity_setter':'UserInfo.set_HubID','account_credentials_used':False,
            'post_patch_local_entry':{'rva':'0x3269210','from':'OnHubLogin','to':'DoPatchLoading','bytes':4},
            'full_original_asset_and_font_initialization':True,'font_texture_trial_removed':True}
    report['worldmap_ready_adapter']={'callback_rva':hex(WORLD_MAP_READY_RVA),'stub_rva':hex(WORLD_MAP_STUB_RVA),
        'stub_bytes':len(ui_stub),'hook_bytes':len(ui_hook),'hide_method_rva':hex(CONTROL_HIDE_RVA),
        'disassembly':[f'{i.address:x} {i.mnemonic} {i.op_str}' for i in Cs(CS_ARCH_ARM64,CS_MODE_ARM).disasm(ui_stub,WORLD_MAP_STUB_RVA)],
        'purpose':'Hide only the world-map covering input widget in its ready callback; normal busy handlers and global locks remain'}
    report['helper_sha256']=hashlib.sha256(binary.read_bytes()).hexdigest()
    (native.folder/'local-entry-identity-plan.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print(json.dumps(report))


if __name__=='__main__':main()
