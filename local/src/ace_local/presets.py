"""Original MySet save and equip requests for independent local profiles."""
from copy import deepcopy

from .equipment import pearl_wire, select
from .profile import MY_SET_AREAS, MY_SET_SLOT_MAX, LocalPreset, integer


SAVE = 'FishingReqUserMySetSave'
EQUIP = 'FishingReqUserMySetEquip'
SELECT_MAP = 'FishingReqUserMySetSelectMap'


def wire(profile):
    def indexed(values):
        return {str(i): value for i, value in enumerate(values, 1)}

    entries = []
    for preset in sorted(profile.equipment_presets, key=lambda row: row.no):
        entries.append({
            'no': preset.no, 'rid': preset.rid, 'name': preset.name,
            'rod_uid': preset.rod_uid, 'reel_uid': preset.reel_uid,
            'lure_id': preset.lure_id, 'line_id': preset.line_id, 'badge_uid': preset.badge_uid,
            'booster_id_list': indexed(preset.booster_ids),
            'rod_pearl_uid_list': indexed(preset.rod_pearls),
            'reel_pearl_uid_list': indexed(preset.reel_pearls),
            'user_skill_id_list': indexed(preset.skills),
        })
    return {'list': entries, 'last_index': profile.last_equipment_preset, 'slot_max': MY_SET_SLOT_MAX}


def _reward(profile, preset, socket_ids=()):
    return {'result': {'code': 100, 'message': ''}, 'res': {
        'user_set': {'no': preset.no, 'rid': preset.rid},
        'updated_socket_list': [pearl_wire(profile, pearl) for pearl in profile.pearls
                                if pearl.uid in socket_ids],
    }}


def _available_by_template(items, template, preferred=0):
    item = items.get(preferred)
    if item and item.template_id == template:
        return preferred
    return next((item.uid for item in items.values() if item.template_id == template), 0)


def areas_wire(profile):
    return {area: profile.equipment_preset_areas.get(area, 0) for area in MY_SET_AREAS}


def _select_areas(profile, request, cached):
    if cached is None:
        rid = integer(request.get('my_set_rid'), 'preset record ID', bits=32, minimum=1)
        no = integer(request.get('my_set_no'), 'preset slot', bits=32)
        if not any(preset.no == no and preset.rid == rid for preset in profile.equipment_presets):
            raise ValueError('The selected local preset does not match the slot')
        requested = request.get('map_id_list')
        if not isinstance(requested, list) or len(requested) > len(MY_SET_AREAS):
            raise ValueError('Expected a list of preset areas')
        masks = {}
        for entry in requested:
            if not isinstance(entry, dict) or len(entry) != 1:
                raise ValueError('Expected one region per preset area entry')
            area, selected = next(iter(entry.items()))
            if area not in MY_SET_AREAS or area in masks or type(selected) is not int or selected not in {0, 1}:
                raise ValueError('Invalid preset area flag')
            masks[area] = selected
        areas = {area: other for area, other in profile.equipment_preset_areas.items() if other != rid}
        areas.update({area: rid for area, selected in masks.items() if selected})
        profile.equipment_preset_areas = areas
    return {'result': {'code': 100, 'message': ''}, 'res': {'my_set_map': areas_wire(profile)}}


def transact(profile, request, cached=None):
    if request['api'] == SELECT_MAP:
        return _select_areas(profile, request, cached)
    no = integer(request.get('no'), 'preset slot', bits=32)
    if no >= MY_SET_SLOT_MAX:
        raise ValueError('Preset slot is outside the original range')
    preset = next((row for row in profile.equipment_presets if row.no == no), None)
    if cached is not None and preset is not None:
        socket_ids = {row['socket_item_uid'] for row in cached['res']['updated_socket_list']}
        return _reward(profile, preset, socket_ids)

    candidate = deepcopy(profile)
    active = {item.uid: item for item in candidate.items if item.count > 0}
    pearls = {pearl.uid for pearl in candidate.pearls}

    if request['api'] == SAVE:
        rid = preset.rid if preset else max((p.rid for p in candidate.equipment_presets), default=0) + 1
        preset = LocalPreset(
            no=no, rid=rid, name=request.get('name', ''),
            rod_uid=request.get('rod_uid', -1), reel_uid=request.get('reel_uid', -4),
            line_id=request.get('line_id', 'Li_0001_01'), lure_id=request.get('lure_id', 'Ba_0001_01'),
            badge_uid=request.get('badge_uid', 0),
            booster_ids=[request.get(f'booster_id_{i}', '') for i in range(1, 7)],
            rod_pearls=[request.get(f'rod_pearl_uid_{i}', 0) for i in range(1, 4)],
            reel_pearls=[request.get(f'reel_pearl_uid_{i}', 0) for i in range(1, 4)],
            skills=[request.get(f'user_skill_id_{i}', 0) for i in range(1, 3)],
        )
        preset.validate()
        for uid, prefix in ((preset.rod_uid, 'Ro_'), (preset.reel_uid, 'Re_'), (preset.badge_uid, '')):
            if uid > 0 and (uid not in active or not active[uid].template_id.startswith(prefix)):
                raise ValueError('Preset references unavailable equipment')
        required = [t for t in (preset.line_id, preset.lure_id, *preset.booster_ids)
                    if t not in {'', 'Li_0001_01', 'Ba_0001_01', 'bs_0000_01'}]
        if not set(required).issubset(item.template_id for item in active.values()):
            raise ValueError('Preset references unavailable consumables')
        wanted = [uid for uid in preset.rod_pearls + preset.reel_pearls if uid > 0]
        if not set(wanted).issubset(pearls) or len(wanted) != len(set(wanted)):
            raise ValueError('Preset references unavailable or repeated pearls')
        if (preset.rod_uid <= 0 and any(uid > 0 for uid in preset.rod_pearls)
                or preset.reel_uid <= 0 and any(uid > 0 for uid in preset.reel_pearls)):
            raise ValueError('A virtual tackle slot cannot hold a pearl')
        candidate.equipment_presets = [row for row in candidate.equipment_presets if row.no != no]
        candidate.equipment_presets.append(preset)
        reply = _reward(candidate, preset)
    else:
        if preset is None:
            raise ValueError('The selected local preset is empty')
        placed = {'equip_rod_uid': preset.rod_uid if preset.rod_uid in active else 0,
                  'equip_reel_uid': preset.reel_uid if preset.reel_uid in active else 0,
                  'equip_badge_uid': preset.badge_uid if preset.badge_uid in active else 0}
        for slot, ident in (('line', preset.line_id), ('lure', preset.lure_id)):
            preferred = request.get(f'{slot}_uid', 0)
            if type(preferred) is not int:
                raise ValueError('Invalid equipped stack UID')
            placed[f'equip_{slot}_uid'] = _available_by_template(active, ident, preferred)
        for i, ident in enumerate(preset.booster_ids, 1):
            placed[f'equip_booster{i}_uid'] = _available_by_template(active, ident)
        select(candidate, placed)
        sockets = {gear: [uid for uid in wanted if uid in pearls]
                   for gear, wanted in ((placed['equip_rod_uid'], preset.rod_pearls),
                                        (placed['equip_reel_uid'], preset.reel_pearls)) if gear}
        moving = {uid for wanted in sockets.values() for uid in wanted}
        changed = set()
        for item in candidate.items:
            previous = item.socket_uids
            if item.uid in sockets:
                item.socket_uids = sockets[item.uid] + [uid for uid in previous[3:] if uid not in moving]
            else:
                item.socket_uids = [uid for uid in previous if uid not in moving]
            if item.socket_uids != previous:
                changed.update(previous)
                changed.update(item.socket_uids)
        candidate.last_equipment_preset = no
        reply = _reward(candidate, preset, changed)

    candidate.validate()
    profile.__dict__.update(candidate.__dict__)
    return reply
