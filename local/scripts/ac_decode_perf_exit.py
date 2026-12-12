"""Decode owned perf exit samples and resolve code addresses against saved maps."""
import argparse
import json
from pathlib import Path
import struct

def mappings(path):
    result=[]
    for line in path.read_text(encoding='utf-8').splitlines():
        words=line.split(None,5)
        if len(words)<5:continue
        start,end=(int(x,16) for x in words[0].split('-'))
        result.append({'start':start,'end':end,'permissions':words[1],'file_offset':int(words[2],16),'path':words[5] if len(words)>5 else ''})
    return result

def resolve(address,entries):
    found=next((x for x in entries if x['start']<=address<x['end']),None)
    if found is None:return None
    return {'address':hex(address),'path':found['path'],'permissions':found['permissions'],
            'file_offset':hex(address-found['start']+found['file_offset'])}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('folder',type=Path);args=parser.parse_args()
    reports=[]
    for path in sorted(list(args.folder.glob('perf-exit-*.private.jsonl'))+list(args.folder.glob('perf-abort-*.private.jsonl'))):
        pid=int(path.name.split('-')[2].split('.')[0]);entries=mappings(args.folder/f'maps-{pid}.private.txt')
        rows=[]
        for line in path.read_text(encoding='utf-8',errors='replace').splitlines():
            if not line.startswith('{'):continue
            item=json.loads(line)
            if 'record_hex' not in item:rows.append(item);continue
            data=bytes.fromhex(item['record_hex']);kind,misc,length=struct.unpack_from('<IHH',data)
            if len(data)!=length:raise ValueError('Perf record length mismatch')
            if kind!=9:rows.append({'other_perf_record_type':kind,'bytes':length});continue
            tgid,tid,timestamp,abi=struct.unpack_from('<IIQQ',data,8)
            row={'tgid':tgid,'tid':tid,'timestamp_ns':timestamp,'register_abi':abi,'sample_context':misc&7}
            if abi==2:
                regs=struct.unpack_from('<9Q',data,32)
                size=struct.unpack_from('<Q',data,104)[0]
                if size>2048 or 112+size>len(data):raise ValueError('Unexpected stack sample size')
                stack=data[112:112+size];dynamic=struct.unpack_from('<Q',data,112+size)[0] if size else 0
                row.update({'instruction_pointer':hex(regs[8]),'stack_pointer':hex(regs[7]),
                    'frame_pointer':hex(regs[6]),'instruction_location':resolve(regs[8],entries),'stack_bytes_captured':dynamic})
                if path.name.startswith('perf-abort-'):
                    row.update({'tgkill_target_group':regs[5],'tgkill_target_tid':regs[4],'signal_register':regs[3]})
                else:row['exit_code_register']=regs[5]
                row['mapped_stack_words']=[{'byte_offset':i,'location':resolved} for i in range(0,min(dynamic,len(stack))-7,8)
                    if (resolved:=resolve(struct.unpack_from('<Q',stack,i)[0],entries)) and 'x' in resolved['permissions']]
            rows.append(row)
        reports.append({'pid':pid,'event':'sigabrt_tgkill' if path.name.startswith('perf-abort-') else 'exit_group','source':str(path),'records':rows})
    result={'scope':'Exit-group and optional SIGABRT tgkill samples; module matches do not establish the full causal caller chain.',
            'processes':reports,'guest_login_verified':False}
    output=args.folder/'perf-exit-decoded.json';output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,indent=2))

if __name__=='__main__':main()
