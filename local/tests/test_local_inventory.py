import pytest
import os
from pathlib import Path
import subprocess
import sys

from ace_local.backend import LocalBackend,login_wire_fields
from ace_local.inventory import wire_sizes,remove_pristine_starter_copies
from ace_local.profile import LocalProfile,LocalItem
from ace_local.rules import Ruleset


def test_login_supplies_original_inventory_reader_fields_and_preserves_items(tmp_path):
    game=LocalBackend(tmp_path/'profile.json',{'Ro_0002_01'},'123','456',
                      rules=Ruleset(inventory_slots=300))
    game.grant('Ro_0002_01',1)
    uid=game.profile.items[0].uid
    reply=game.dispatch({'api':'FishingReqLogin'})['res']
    assert {k:reply[k] for k in ('slot_size','socket_slot_size','socket_slot_size_max',
                                'badge_slot_size','badge_slot_size_max')}==dict.fromkeys(
        ('slot_size','socket_slot_size','socket_slot_size_max','badge_slot_size','badge_slot_size_max'),300)
    assert reply['item_list'][0]['item_uid']==uid
    assert reply['material_slot_size_max']==50
    assert len(game.profile.items)==1


def test_old_inventory_always_fits_a_lower_configured_capacity_without_mutation():
    profile=LocalProfile(items=[LocalItem('Ro_0002_01',i+1) for i in range(210)],next_item_uid=211)
    before=profile.__dict__.copy()
    sizes=wire_sizes(profile,25)
    assert sizes['slot_size']==225
    assert sizes['socket_slot_size']==25
    assert profile.__dict__==before
    assert login_wire_fields(profile)['slot_size']==225


@pytest.mark.parametrize('value',[True,25.0,0,24,10001,'200'])
def test_invalid_capacity_does_not_build_a_rules_snapshot(value):
    with pytest.raises(ValueError,match='inventory_slots'):Ruleset(inventory_slots=value)


def test_inventory_capacity_is_part_of_the_reproducible_rules_snapshot():
    rules=Ruleset(inventory_slots=400)
    assert Ruleset.from_mapping(rules.to_mapping()).info()==rules.info()
    assert rules.info()['sha256']!=Ruleset(inventory_slots=200).info()['sha256']


def test_offline_tools_can_import_shop_first_in_a_fresh_process():
    source=Path(__file__).resolve().parents[1]/'src'
    result=subprocess.run([sys.executable,'-c',
        "from ace_local import shop; from ace_local.profile import LocalProfile,LocalItem; "
        "p=LocalProfile(items=[LocalItem('Ro_0002_01',1)],next_item_uid=2); "
        "assert shop.owned_item(p,1).template_id=='Ro_0002_01'; print('ok')"],
        env={**os.environ,'PYTHONPATH':str(source)},capture_output=True,text=True,timeout=15)
    assert result.returncode==0,result.stderr
    assert result.stdout.strip()=='ok'


def test_pristine_legacy_copies_migrate_once_without_changing_strong_gear_or_resources():
    profile=LocalProfile(gold=123,experience=43,next_item_uid=5,
        items=[LocalItem('Ro_0001_01',1),LocalItem('Re_0001_01',2),
               LocalItem('Ro_0031_01',3,90),LocalItem('Re_0031_01',4,90)],
        equipment={'equip_rod_uid':1,'equip_reel_uid':4})
    definitions={id:('ItemRodData' if id.startswith('Ro') else 'ItemReelData',{'m30':0,'m36':0})
                 for id in ('Ro_0001_01','Re_0001_01')}
    assert [i.uid for i in remove_pristine_starter_copies(profile,definitions)]==[1,2]
    assert [i.uid for i in profile.items]==[3,4]
    assert profile.equipment=={'equip_rod_uid':0,'equip_reel_uid':4}
    assert (profile.gold,profile.experience,profile.next_item_uid)==(123,43,5)
    assert not remove_pristine_starter_copies(profile,definitions)


@pytest.mark.parametrize('change',[{'attributes':'B_10/'},{'locked':True},{'upgrade':1},
                                 {'extra_attributes':'R_10/'},{'count':90}])
def test_modified_starter_items_are_not_legacy_duplicates(change):
    item=LocalItem('Ro_0001_01',1,**change)
    profile=LocalProfile(items=[item],next_item_uid=2)
    definitions={'Ro_0001_01':('ItemRodData',{'m30':0,'m36':0})}
    assert remove_pristine_starter_copies(profile,definitions)==[]
    assert profile.items==[item]
