"""Reuse sanitized normal-login game responses as an independent local save."""
from datetime import datetime,timezone
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from ace_local.profile import LocalProfile,LocalItem
from ace_local.catalog import existing_catalog


def main():
    parser=argparse.ArgumentParser();parser.add_argument('reference',type=Path);args=parser.parse_args()
    reference=args.reference.resolve()
    if not reference.is_relative_to((ROOT/'artifacts').resolve()):raise ValueError('Expected an owned reference folder')
    incoming=json.loads((reference/'FishingReqLogin.json').read_text(encoding='utf8'))
    if incoming['result']['code']!=100:raise ValueError('Original reference login did not succeed')
    wire=incoming['res']
    target=ROOT/'artifacts/local-game';target.mkdir(exist_ok=True)
    path=target/'local-profile.json'
    if path.exists():raise RuntimeError('An independent local save already exists; inspect before importing again')
    profile=LocalProfile(user_uid=int(wire['user_uid']),gold=int(wire['gold']),cash=int(wire['cash']),
        experience=int(wire['exp']),main_aquarium_id=wire['main_aqua_id'],
        gacha_ticket=int(wire.get('gacha_ticket',0)),gacha_gold_ticket=int(wire.get('gacha_gold_ticket',0)),gacha_cash_ticket=int(wire.get('gacha_cash_ticket',0)))
    for item in wire['item_list']:
        profile.items.append(LocalItem(template_id=item['item_id'],uid=int(item['item_uid']),count=int(item['item_count']),
            attributes=item.get('item_attr',''),upgrade=int(item.get('item_upgrade',0)),extra_attributes=item.get('extra_attr','')))
    profile.next_item_uid=max((item.uid for item in profile.items),default=0)+1
    source=Path(r'D:\GameRip\acefishing\src\phone')
    catalog,_=existing_catalog([source/'data2_plain.txt',source/'data3_plain.txt'])
    profile.grant('Ba_0001_01',9999,catalog)
    profile.save(path)
    copied=target/'reference.private';copied.mkdir(exist_ok=True)
    hashes={}
    for file in reference.glob('*.json'):
        shutil.copyfile(file,copied/file.name);hashes[file.name]=hashlib.sha256(file.read_bytes()).hexdigest()
    report={'utc':datetime.now(timezone.utc).isoformat(),'source':'Sanitized normal original-client initialization responses',
            'source_files':hashes,'local_item_instances':len(profile.items),'local_bait_template':'Ba_0001_01','local_bait_quantity':9999,
            'original_gear_attributes_preserved':True,'local_persistence_verified':LocalProfile.load(path)==profile,
            'official_resource_data_written':False,'android_inventory_display_verified':False}
    (target/'seed-report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'seeded':True,'item_instances':len(profile.items),'bait_quantity':9999,'official_resources_modified':False}))


if __name__=='__main__':main()
