"""Build a narrowly matched, process-private initial-image mapping experiment."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess

from elftools.elf.elffile import ELFFile

ROOT=Path(__file__).resolve().parents[1]
STAGE=Path('D:/GameRip/acefishing/build/android-probes')
SOURCE=ROOT/'artifacts/acefishing-source-review/latest-10.3.1/lab-runtime-capture-20261029/memu-system-libraries/libhoudini.so'
SHA='852d545fefbec5f216f9beb202306df0c255c31d3bf6ee569e2fee7eaa088291'
ENTRY=0x2f57e0
CAVE=0x656db0
ZIG=Path('D:/GameRip/acefishing/tools/native-analysis-portable/zig-windows-x86_64-0.13.0/zig.exe')


def trial_stub(original):
    code=bytearray();branches=[]
    def condition(hexbytes):
        code.extend(bytes.fromhex(hexbytes));code.extend(b'\x75\x00');branches.append(len(code)-1)
    condition('4883ff09')             # syscall == mmap
    condition('4885f6')               # requested address == NULL
    condition('4881fa0000a006')       # exact reviewed reservation: 0x6a00000
    condition('4885c9')               # PROT_NONE
    condition('4983f822')             # MAP_PRIVATE|MAP_ANONYMOUS, no MAP_FIXED
    condition('4183f9ff')             # int fd == -1, accept either extension
    condition('48837c240800')         # offset == 0
    code.extend(bytes.fromhex('4983c840')) # flags |= MAP_32BIT
    target=len(code)
    for at in branches:
        code[at]=target-(at+1)
    code.extend(original[:30])
    return bytes(code)


def execution_control(original,stub):
    from unicorn import Uc,UC_ARCH_X86,UC_MODE_64,UC_HOOK_INSN
    from unicorn import x86_const as r
    target=(9,0,0x6a00000,0,0x22,0xffffffff,0)
    cases=[target]
    for i in range(7):
        c=list(target);c[i]^=1;cases.append(tuple(c))
    cases.extend([(9,0,0x106a00000,0,0x22,0xffffffffffffffff,0),
                  (9,0,0x6a00000,0,0x32,0xffffffffffffffff,0),
                  (9,0,0x6a00000,0,0x22,0xffffffffffffffff,0),
                  (9,0,0x6a00000,0,0x22,0x12345678ffffffff,0),
                  (202,0x7ff700001000,128,0x7ff700002000,0x7ff700003000,0,0)])
    preserved=(r.UC_X86_REG_RBX,r.UC_X86_REG_RBP,r.UC_X86_REG_R12,
               r.UC_X86_REG_R13,r.UC_X86_REG_R14,r.UC_X86_REG_R15)
    for case in cases:
        outputs=[]
        for patched in (False,True):
            uc=Uc(UC_ARCH_X86,UC_MODE_64)
            base=0x1000000;stack=0x2000000;stop=0x3000000
            uc.mem_map(base+ENTRY//4096*4096,4096)
            uc.mem_map(base+CAVE//4096*4096,4096)
            uc.mem_map(stack,4096);uc.mem_map(stop,4096)
            uc.mem_write(base+ENTRY,original)
            if patched:
                uc.mem_write(base+CAVE,stub)
                uc.mem_write(base+ENTRY,b'\xe9'+struct.pack('<i',CAVE-(ENTRY+5))+b'\x90\x90')
            uc.reg_write(r.UC_X86_REG_RSP,stack+0x800)
            uc.mem_write(stack+0x800,struct.pack('<QQ',stop,case[6]))
            for register,value in zip((r.UC_X86_REG_RDI,r.UC_X86_REG_RSI,r.UC_X86_REG_RDX,
                    r.UC_X86_REG_RCX,r.UC_X86_REG_R8,r.UC_X86_REG_R9),case[:6]):uc.reg_write(register,value)
            for i,register in enumerate(preserved):uc.reg_write(register,0x77770000+i)
            calls=[]
            def syscall(machine,data):
                calls.append(tuple(machine.reg_read(reg) for reg in (r.UC_X86_REG_RAX,
                    r.UC_X86_REG_RDI,r.UC_X86_REG_RSI,r.UC_X86_REG_RDX,r.UC_X86_REG_R10,
                    r.UC_X86_REG_R8,r.UC_X86_REG_R9)))
                machine.reg_write(r.UC_X86_REG_RAX,0x44440000)
            uc.hook_add(UC_HOOK_INSN,syscall,None,1,0,r.UC_X86_INS_SYSCALL)
            uc.emu_start(base+ENTRY,stop,count=200)
            expected=list(case)
            selected=case[:5]==target[:5] and case[5]&0xffffffff==0xffffffff and case[6]==0
            if patched and selected:expected[4]|=0x40
            if calls!=[tuple(expected)]:raise ValueError('Syscall adaptation changed an unselected argument')
            if [uc.reg_read(reg) for reg in preserved]!=[0x77770000+i for i in range(6)]:
                raise ValueError('Callee-saved register changed')
            if uc.reg_read(r.UC_X86_REG_RSP)!=stack+0x808 or uc.reg_read(r.UC_X86_REG_RAX)!=0x44440000:
                raise ValueError('Stack or return value changed')
            outputs.append(calls)
    return {'cases':len(cases),'selected_request_flags_only':True,
            'other_requests_unchanged':True,'callee_saved_registers_and_stack_verified':True}


def main():
    data=SOURCE.read_bytes()
    if hashlib.sha256(data).hexdigest()!=SHA:raise ValueError('Pinned bridge source changed')
    with SOURCE.open('rb') as stream:
        elf=ELFFile(stream)
        segment=next(s for s in elf.iter_segments() if s['p_type']=='PT_LOAD' and s['p_flags']==5)
        if not segment['p_vaddr']+segment['p_memsz']<=CAVE<CAVE+128<=(segment['p_vaddr']+segment['p_memsz']+4095)&~4095:
            raise ValueError('Trial area is not executable-segment page padding')
        if any(s['sh_flags']&2 and s['sh_addr']<CAVE+128 and s['sh_addr']+s['sh_size']>CAVE for s in elf.iter_sections()):
            raise ValueError('Trial area overlaps an allocated ELF section')
    original=data[ENTRY:ENTRY+32];padding=data[CAVE:CAVE+128]
    if padding!=bytes(128):
        raise ValueError('Trial area is not the reviewed zero-filled file padding')
    if original.hex()!='554889e54889f84889f74889d64889ca4d89c24d89c84c8b4d100f055dc36690':
        raise ValueError('Native syscall wrapper changed')
    stub=trial_stub(original);control=execution_control(original,stub)
    patch=b'\xe9'+struct.pack('<i',CAVE-(ENTRY+5))+b'\x90\x90'
    def array(name,value):return 'static const unsigned char '+name+'['+str(len(value))+']={'+','.join(hex(v) for v in value)+'};\n'
    header=f'#define INITIAL_MAP_ENTRY 0x{ENTRY:x}UL\n#define INITIAL_MAP_CAVE 0x{CAVE:x}UL\n'
    header+=array('initial_map_original',original)+array('initial_map_padding',padding)
    header+=array('initial_map_stub',stub)+array('initial_map_jump',patch)
    (STAGE/'initial_map32_signature.h').write_text(header,encoding='ascii')
    source=ROOT/'scripts/ac_trial_initial_map32.c';target=STAGE/'af-trial-initial-map32'
    subprocess.run([str(ZIG),'cc','-target','x86_64-linux-musl','-O2','-nostdlib','-static',
                    '-ffreestanding','-fno-builtin','-fno-stack-protector','-Wl,-e,_start',
                    '-I'+str(STAGE),str(source),'-o',str(target)],check=True,timeout=90)
    report={'experimental':True,'default_startup_changed':False,'library_sha256':SHA,
            'entry_rva':hex(ENTRY),'stub_rva':hex(CAVE),'stub_bytes':len(stub),'entry_bytes':len(patch),
            'selected_request':{'syscall':9,'addr':0,'length':0x6a00000,'prot':0,'flags':0x22,'fd':-1,'offset':0},
            'trial_flags':0x62,'control':control,'binary_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
            'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
            'common_source_sha256':hashlib.sha256((ROOT/'scripts/ac_mem_probe.c').read_bytes()).hexdigest(),
            'header_sha256':hashlib.sha256(header.encode('ascii')).hexdigest(),
            'original_disk_library_changed':False,'scope':'private COW pages in one stopped owned game process',
            'runtime_success_not_established':True,
            'reference':'https://man7.org/linux/man-pages/man2/mmap.2.html'}
    dest=ROOT/'artifacts/local-game/initial-map32-build-20261128.json'
    dest.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print(json.dumps({'build':str(dest),'execution_cases':control['cases'],'stub_bytes':len(stub)}))


if __name__=='__main__':main()
