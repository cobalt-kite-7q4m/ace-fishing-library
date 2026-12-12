"""Read already-recovered current-version native code for scene evidence.

Never modifies the other code-analysis project or the game. Annotations use its
verified metadata helper; raw instructions are retained beside the labels.
"""
import bisect
import hashlib
import json
import re
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0,'D:/钓鱼发烧友脚本/scripts')
from ac_native_metadata import NativeMetadata,BASE as NATIVE_BASE
from capstone import Cs,CS_ARCH_ARM64,CS_MODE_ARM,CS_OP_IMM,CS_OP_REG,CS_OP_MEM

OUT=Path(next((a.split('=',1)[1] for a in sys.argv[1:] if a.startswith('--out=')),
    'D:/GameRip/acefishing/logs/scene_restore_20261029/native'))
OUT.mkdir(parents=True,exist_ok=True)
sys.stdout.reconfigure(encoding='utf-8')


def main():
    native=NativeMetadata()
    starts=[r[0] for r in native.db.execute('SELECT native_rva FROM methods WHERE native_rva IS NOT NULL UNION SELECT native_rva FROM generic_methods ORDER BY native_rva')]
    wanted={'InGameProc':['LoadingInGameCamera','LoadCamera','LoadingWaterReq','<LoadingWaterReq>b__106_0','<LoadingWaterReq>b__106_1',
        'LoadingMap01','LoadingMap02','LoadingMap03','LoadingMap04','LoadingMap05','LoadingMap06','SetBoat','<SetBoat>b__139_0','SetSky','SetDynamicObject','SetEnvScript','SetFarObject','SetLight'],
        'DeepSeaGameProc':['LoadingWaterReq','<LoadingWaterReq>b__112_0','<LoadingWaterReq>b__112_1','LoadingMap01','LoadingMap02','LoadingMap03','LoadingMap04','LoadingMap05','LoadingMap06','SetBoat','<SetBoat>b__145_0','SetSky','SetDynamicObject','SetDayNightCycle'],
        'DayNightMapObject':['Init','UpdateDayObject','UpdateNightObject','UpdateAllDayObjectVt'],
        'MapLoader':['LoadMap','LoadMapAfter','LoadBoat','LoadBoatAfter']}
    if '--only' in sys.argv:wanted={}
    methods=[]
    for cls,names in wanted.items():
        for name in names:
            matches=native.db.execute('SELECT m.*,t.name AS class_name FROM methods m JOIN types t ON m.type_id=t.id WHERE t.name=? AND m.name=?',(cls,name)).fetchall()
            methods.extend(dict(r) for r in matches if r['native_rva'])
    # Extra exact names can be passed after inspecting the first evidence batch.
    for qual in sys.argv[1:]:
        if qual.startswith('--'):continue
        cls,name=(qual.split('..',1)[0],'.'+qual.split('..',1)[1]) if '..' in qual else qual.rsplit('.',1)
        methods.extend(dict(r) for r in native.db.execute('SELECT m.*,t.name AS class_name FROM methods m JOIN types t ON m.type_id=t.id WHERE t.name=? AND m.name=?',(cls,name)) if r['native_rva'])
    cs=Cs(CS_ARCH_ARM64,CS_MODE_ARM);cs.detail=True
    def reg(r):
        name=cs.reg_name(r)
        return 'x'+name[1:] if name.startswith('w') and name[1:].isdigit() else name
    reports=[]
    for method in methods:
        start=method['native_rva'];idx=bisect.bisect_left(starts,start);end=starts[idx+1]
        constants={};lines=[];usages=[];calls=[]
        for ins in cs.disasm(native.image[start:end],start):
            op=ins.operands;assigned={};comment=[]
            if ins.mnemonic in ('adrp','adr') and len(op)==2 and op[1].type==CS_OP_IMM:assigned[reg(op[0].reg)]=NATIVE_BASE+op[1].imm
            elif ins.mnemonic=='add' and len(op)==3 and op[2].type==CS_OP_IMM:
                val=constants.get(reg(op[1].reg))
                if val is not None:assigned[reg(op[0].reg)]=val+op[2].imm
            elif ins.mnemonic=='mov' and len(op)==2:
                val=op[1].imm if op[1].type==CS_OP_IMM else constants.get(reg(op[1].reg)) if op[1].type==CS_OP_REG else None
                if val is not None:assigned[reg(op[0].reg)]=val
            elif ins.mnemonic=='ldr' and len(op)==2 and op[1].type==CS_OP_MEM and not op[1].mem.index:
                val=constants.get(reg(op[1].mem.base))
                if val is not None:
                    addr=val+op[1].mem.disp
                    try:
                        assigned[reg(op[0].reg)]=native.read(addr,'<I' if cs.reg_name(op[0].reg).startswith('w') else '<Q')[0]
                        u=native.slot(addr);shown=repr(u['string']) if 'string' in u else u.get('name','')
                        comment.append(shown);usages.append({'site':hex(ins.address),**u})
                    except (ValueError,KeyError,UnicodeDecodeError):pass
            if ins.mnemonic in ('b','bl') and op and op[0].type==CS_OP_IMM:
                names=native.methods_at(op[0].imm)
                if names:calls.append({'site':hex(ins.address),'target':hex(op[0].imm),'methods':names});comment.extend(x['name'] for x in names[:4])
            line=f'{ins.address:08x} {ins.mnemonic:8} {ins.op_str}'
            if comment:line+=' ; '+' | '.join(comment)
            lines.append(line)
            for r in ins.regs_access()[1]:constants.pop(reg(r),None)
            if ins.mnemonic in ('bl','blr'):
                for n in range(19):constants.pop('x'+str(n),None)
            constants.update(assigned)
        filename=re.sub(r'[<>:"/\\|?*]','_',method['class_name']+'__'+method['name'])
        path=OUT/(filename+'__'+format(start,'x')+'.asm.txt')
        path.write_text('; Current acquired 10.3.1 native instructions; metadata labels from recovered input.\n'+'\n'.join(lines)+'\n','utf-8')
        reports.append({'class':method['class_name'],'name':method['name'],'start':hex(start),'end':hex(end),
            'strings':sorted({u['string'] for u in usages if 'string' in u}),'usages':usages,'calls':calls,'disassembly':str(path)})
    existing=json.loads((OUT/'scene_methods.json').read_text('utf-8')) if (OUT/'scene_methods.json').exists() else []
    merged={(r['class'],r['name'],r['start']):r for r in existing+reports}
    (OUT/'scene_methods.json').write_text(json.dumps(list(merged.values()),ensure_ascii=False,indent=1),'utf-8')
    for r in reports:print(r['class']+'.'+r['name'],r['start'],r['strings'])


if __name__=='__main__':main()
