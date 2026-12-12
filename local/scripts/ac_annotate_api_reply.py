"""Find concrete SendRequest -> SendAfter -> MoveNext entries for API names."""
import argparse
import sys
import bisect
from capstone import Cs,CS_ARCH_ARM64,CS_MODE_ARM
from ac_native_metadata import NativeMetadata


def main():
    parser=argparse.ArgumentParser();parser.add_argument('apis',nargs='+');parser.add_argument('--report-name',default='annotated-selected-api-replies.json');args=parser.parse_args()
    native=NativeMetadata();cs=Cs(CS_ARCH_ARM64,CS_MODE_ARM)
    methods=native.methods
    starts=sorted({m['native_rva'] for m in methods.values() if m.get('native_rva')})
    def calls(start,limit):
        next_index=bisect.bisect_right(starts,start)
        end=min(start+limit,starts[next_index]) if next_index<len(starts) else start+limit
        for ins in cs.disasm(native.image[start:end],start):
            if ins.mnemonic in {'bl','b'} and ins.op_str.startswith('#0x'):
                yield from native.methods_at(int(ins.op_str[1:],16))
    rvas=[];resolved={}
    for api in args.apis:
        for m in methods.values():
            if native.types[m['type_id']]['name']!='PhpManager' or m['name']!='SendRequest' or not m['parameter_count']:continue
            param=native.db.execute('select native_type_index from parameters where id=?',(m['parameter_start'],)).fetchone()
            if native.pointer_type_name(native.type_pointer(param['native_type_index']))!=api:continue
            wrappers=[target['id'] for target in calls(m['native_rva'],0x180) if target.get('id') and methods[target['id']]['name']=='SendAfter']
            for mid in wrappers[:1]:
                for target in calls(methods[mid]['native_rva'],0x100):
                    ctor=methods.get(target.get('id'))
                    if ctor and ctor['name']=='.ctor':
                        body=next((item for item in methods.values() if item['type_id']==ctor['type_id'] and item['name']=='MoveNext'),None)
                        if body:rvas.append(hex(body['native_rva']));resolved[api]=hex(body['native_rva'])
            break
        if api not in resolved:
            # Some SendRequest methods perform long validation before calling
            # the coroutine wrapper. Resolve the typed SendAfter overload
            # directly instead of assuming its call is within 0x180 bytes.
            for m in methods.values():
                if native.types[m['type_id']]['name']!='PhpManager' or m['name']!='SendAfter' or not m['parameter_count']:continue
                param=native.db.execute('select native_type_index from parameters where id=?',(m['parameter_start'],)).fetchone()
                if native.pointer_type_name(native.type_pointer(param['native_type_index']))!=api:continue
                for target in calls(m['native_rva'],0x180):
                    ctor=methods.get(target.get('id'))
                    if ctor and ctor['name']=='.ctor':
                        body=next((item for item in methods.values() if item['type_id']==ctor['type_id'] and item['name']=='MoveNext'),None)
                        if body:rvas.append(hex(body['native_rva']));resolved[api]=hex(body['native_rva'])
                if api in resolved:break
        if api not in resolved:
            # Newer APIs use AFRequest<T,K> implementations instead of the
            # legacy PhpManager coroutine overloads. Their response parsers
            # live in Module.AFProtocol namespaces with the same API name.
            modern=[m for m in methods.values() if native.types[m['type_id']]['name']==api
                    and native.types[m['type_id']]['namespace'].startswith('Module.AFProtocol')
                    and m['name'] in {'SetResponse','OnRequestSuccess'} and m.get('native_rva')]
            if modern:
                entries=[hex(m['native_rva']) for m in modern];rvas.extend(entries);resolved[api]=entries
        if api not in resolved:raise ValueError('Concrete response parser not resolved: '+api)
    print(resolved)
    import ac_annotate_resource_native as annotator
    sys.argv=['annotate','--rvas',','.join(rvas),'--report-name',args.report_name];annotator.main()


if __name__=='__main__':main()
