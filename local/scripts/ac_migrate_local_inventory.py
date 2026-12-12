"""Back up and remove legacy starter duplicates in the stopped owned clone."""
from dataclasses import asdict
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import sys

import psutil
import ac_capture_lab_runtime as capture

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from ace_local import inventory,shop
from ace_local.profile import LocalProfile


def main():
    capture.select_memu_compat('compat')
    if capture.pids():raise RuntimeError('Stop the owned game before offline inventory migration')
    area=(capture.DEST/'local-environment-compat').resolve()
    folder=Path(json.loads((area/'latest-run.json').read_text(encoding='utf8'))['folder']).resolve()
    if not folder.is_relative_to(area):raise ValueError('Unexpected owned run path')
    trial=json.loads((folder/'trial.json').read_text(encoding='utf8'))
    if trial.get('created_by_this_task') is not True or trial.get('instance_index')!=1 or trial.get('upstream') is not None:
        raise ValueError('Independent run ownership mismatch')
    path=Path(trial['service_profile_path']).resolve()
    if not path.is_relative_to((ROOT/'artifacts/local-game').resolve()) or path.suffix!='.json':
        raise ValueError('Unexpected independent profile path')
    server=(ROOT/'scripts/ac_local_backend_server.py').resolve()
    for process in psutil.process_iter(['cmdline']):
        try:
            args=process.info['cmdline'] or []
            if not any(Path(arg).resolve()==server for arg in args if arg.endswith('ac_local_backend_server.py')):continue
            if '--profile-path' in args and Path(args[args.index('--profile-path')+1]).resolve()==path:
                raise RuntimeError('The profile still has a live backend writer; wait for its owned shutdown')
        except (psutil.NoSuchProcess,psutil.AccessDenied):continue
    before=path.read_bytes()
    source=json.loads((folder/'local-bootstrap-config.json').read_text(encoding='utf8'))
    phone_cache=Path('D:/GameRip/acefishing/src/phone')
    definitions=shop.load_items(source.get('item_table_paths',
                               [str(phone_cache/'data2_plain.txt'),str(phone_cache/'data3_plain.txt')]))
    candidate=LocalProfile.load(path)
    old_equipment=dict(candidate.equipment)
    removed=inventory.remove_pristine_starter_copies(candidate,definitions)
    digest=hashlib.sha256(before).hexdigest()
    output=ROOT/'artifacts/local-game/inventory-migrations';output.mkdir(exist_ok=True)
    stem=path.stem+'-'+digest[:12]
    backup=None
    if removed:
        backup=output/(stem+'.before.json')
        if backup.exists():
            if backup.read_bytes()!=before:raise ValueError('Inventory backup hash mismatch')
        else:
            with backup.open('xb') as target:target.write(before)
        if path.read_bytes()!=before:raise RuntimeError('Profile changed during migration preflight')
        candidate.save(path)
    result={'utc':datetime.now(timezone.utc).isoformat(),'profile':str(path),'source_run':str(folder),
            'before_sha256':digest,'after_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
            'backup':str(backup) if backup else None,'removed':[asdict(item) for item in removed],
            'equipment_before':old_equipment,'equipment_after':candidate.equipment,
            'gold':candidate.gold,'cash':candidate.cash,'experience':candidate.experience,
            'caught_count':candidate.caught_count,'next_item_uid':candidate.next_item_uid,
            'game_stopped_verified':True,'backend_writer_absent_verified':True}
    report=output/(stem+'.result.json');report.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps({'report':str(report),'removed_uids':[item.uid for item in removed],
                      'items_remaining':len(candidate.items),'backup_saved':backup is not None}))


if __name__=='__main__':main()
