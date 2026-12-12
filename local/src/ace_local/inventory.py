"""Inventory capacities supplied through the original login reader.

The client declares SlotSizeMin=25 / SlotSizeMax=200 and reads the five
slot-size fields below. Local play starts at 200 and can be configured.
Existing inventory always fits: capacity rounds up in groups of 25 without
changing, removing or granting items. Materials retain their separate limit.
"""
from .profile import integer

MIN_SLOTS=25
DEFAULT_SLOTS=200
MAX_CONFIGURED_SLOTS=10000
VIRTUAL_STARTER_TEMPLATES={'Ro_0001_01':'equip_rod_uid','Re_0001_01':'equip_reel_uid'}


def owned_item(profile,uid):
    """Shared owned-item lookup, independent of shop/equipment import order."""
    integer(uid,'owned item UID',minimum=1)
    item=next((row for row in profile.items if row.uid==uid),None)
    if item is None:raise ValueError('The local item does not exist')
    return item


def validate_slots(value):
    if type(value) is not int or not MIN_SLOTS<=value<=MAX_CONFIGURED_SLOTS:
        raise ValueError('inventory_slots: expected an integer in 25..10000')
    return value


def wire_sizes(profile,base=DEFAULT_SLOTS):
    base=validate_slots(base)
    # The native client includes virtual starter tackle in its item lists.
    # Count all real rows conservatively so an imported profile cannot be
    # displayed over capacity when it also contains bait or material rows.
    gear=max(base,((len(profile.items)+4+24)//25)*25)
    pearls=max(base,((len(profile.pearls)+24)//25)*25)
    return {'slot_size':gear,'socket_slot_size':pearls,'socket_slot_size_max':pearls,
            'badge_slot_size':gear,'badge_slot_size_max':gear}


def remove_pristine_starter_copies(profile,definitions):
    """Explicit offline migration; caller owns backup and atomic persistence.

    Remove only the old local initializer's plain, zero-star, unlimited-wear
    copies. Upgraded, locked, optioned, socketed or preset-referenced gear is
    retained. Callers must stop the game and service before using this helper.
    Native virtual tackle uses slot value zero in the independent save.
    """
    if profile.current_cast and profile.current_cast.status in {'fighting','landed'}:
        raise ValueError('Settle the active cast before migrating starter equipment')
    referenced={uid for preset in profile.equipment_presets for uid in (preset.rod_uid,preset.reel_uid)}
    removed=[]
    for item in profile.items:
        slot=VIRTUAL_STARTER_TEMPLATES.get(item.template_id)
        definition=definitions.get(item.template_id,(None,{}))[1]
        if (slot and definition.get('m30')==0 and definition.get('m36')==0
                and item.count==1 and not item.attributes and not item.extra_attributes
                and not item.upgrade and not item.locked and not item.evolution_grade
                and not item.failure_count and not item.socket_uids and not item.option_reset_misses
                and item.uid not in referenced):
            removed.append(item)
            if profile.equipment.get(slot)==item.uid:profile.equipment[slot]=0
    removed_uids={item.uid for item in removed}
    profile.items=[item for item in profile.items if item.uid not in removed_uids]
    profile.validate()
    return removed
