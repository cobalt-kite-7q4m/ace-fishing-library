"""Read-only static audit of direct branches to selected original exit routes.

Results identify candidate callers, not observed execution or root causes.
"""
import bisect
import hashlib
import json
from pathlib import Path
import sqlite3
import struct
from datetime import datetime,timezone
from ac_inspect_proxy_dex import OUT

def main():
    folder=OUT/'exit-route-audit-20261029';folder.mkdir(exist_ok=True)
    db=sqlite3.connect('file:'+str(OUT/'current-version-metadata-index/metadata.sqlite')+'?mode=ro',uri=True)
    db.row_factory=sqlite3.Row
    rows=[dict(x) for x in db.execute('select m.id,m.type_id,m.name,m.native_rva,t.namespace,t.name as type_name from methods m join types t on t.id=m.type_id where m.native_rva is not null order by m.native_rva')]
    starts=[x['native_rva'] for x in rows]
    selected=[x for x in rows if (x['type_name']=='PhpManager' and x['name'] in {'AppQuit','AppQuitAfter'})
        or (x['type_name']=='PluginManager' and x['name'] in {'AppGuard_onDetected','AppGuard_onCallback','AppGuard_onEvent','AppGuard_AppQuit_After'})]
    targets={x['native_rva']:x for x in selected};calls={value:[] for value in targets}
    path=OUT/'emulated-game-library/libil2cpp.virtual-memory.bin';image=path.read_bytes()
    for index,(word,) in enumerate(struct.iter_unpack('<I',image[:len(image)//4*4])):
        if word&0x7c000000!=0x14000000:continue
        offset=word&0x3ffffff
        if offset&0x2000000:offset-=0x4000000
        site=index*4;target=site+offset*4
        if target not in targets:continue
        owner=bisect.bisect_right(starts,site)-1
        calls[target].append({'site_rva':hex(site),'opcode':'bl' if word&0x80000000 else 'b',
            'nearest_owner':rows[owner] if owner>=0 else None,'offset_within_owner':site-starts[owner] if owner>=0 else None})
    report={'updated_utc':datetime.now(timezone.utc).isoformat(),'game_version':'10.3.1',
        'scope':'Candidate direct ARM64 B/BL callers in the restored image, cross-indexed to verified method entries. Indirect calls and actual execution are not covered.',
        'input_image_sha256':hashlib.sha256(image).hexdigest(),
        'routes':[{'target':entry,'target_rva':hex(value),'candidate_callers':calls[value]} for value,entry in targets.items()],
        'game_process_started':False,'phone_used':False,'apk_or_save_modified':False}
    (folder/'direct-exit-routes.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=True,indent=2))

if __name__=='__main__':main()
