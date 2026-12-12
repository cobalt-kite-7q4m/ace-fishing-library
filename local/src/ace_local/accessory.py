"""Original accessory stat tables and measured 10.3.1 combat wire units."""
from copy import deepcopy
import json
from pathlib import Path

from .profile import LocalAccessory, integer


STAT_TYPES = {1: 'critical_damage', 2: 'critical_chance', 3: 'hit_rate', 4: 'stamina'}
ADVANCED_MATERIAL_BOX = 'PB_1001_02'
ADVANCED_BOX_START_TIER = 106


class AccessoryValues:
    def __init__(self, paths):
        self.levels, self.tiers = {}, {}
        for path in paths:
            tables = json.loads(Path(path).read_text(encoding='utf-8-sig'))
            self.levels.update({int(row['m1']): row for row in tables.get('AccessoryData', [])})
            self.tiers.update({int(row['m19']): row for row in tables.get('ItemAccData', [])})

    def upgrade(self, profile, request):
        """Process ordinary accessory growth with free resources in local play."""
        accessory = deepcopy(profile.accessory) if profile.accessory else LocalAccessory()
        api = request['api']
        if api == 'FishingReqUpgradeAccLevel':
            # level_status in the request is the current tier. The response
            # carries the new absolute tier for the native status setter.
            current = integer(request.get('level_status'), 'current breakthrough tier', bits=32, minimum=1)
            if current > accessory.status_level or current + 1 not in self.tiers:
                raise ValueError('Accessory breakthrough does not match an available next tier')
            accessory.status_level = max(accessory.status_level, current + 1)
            fields = {'level_status': accessory.status_level, 'pre_warn_msg': '', 'item_material_list': []}
        else:
            stat = integer(request.get('stat_type'), 'accessory ability type', bits=32, minimum=1)
            if stat not in STAT_TYPES:
                raise ValueError('Unknown accessory ability')
            name = STAT_TYPES[stat]
            actual = getattr(accessory, name)
            if api == 'FishingReqUpgradeUserStatus':
                target = integer(request.get('next_grade'), 'target accessory grade', bits=32, minimum=1)
                if target > actual + 1:
                    raise ValueError('Single accessory upgrade must advance one grade')
            else:
                current = integer(request.get('cur_grade'), 'current accessory grade', bits=32, minimum=1)
                count = integer(request.get('upgrade_count'), 'accessory upgrade count', bits=32, minimum=1)
                target = current + count
                if current != actual and target > actual:
                    raise ValueError('Accessory batch does not match the saved ability grade')
            setattr(accessory, name, max(actual, target))
            fields = {'gold': profile.gold, 'pearl_flour': profile.pearl_flour,
                      'user_status_grade': accessory.wire(profile.user_uid)}
            if api == 'FishingReqUpgradeUserStatusMulti':
                fields['left_count'] = 0
        self.combat(accessory)
        profile.accessory = accessory
        return {'result': {'code': 100, 'message': ''}, 'res': fields}

    def combat(self, accessory):
        if accessory is None:
            return None
        accessory.validate()
        tier = self.tiers[accessory.status_level]
        bonus = int(tier['m21'])
        values = {}
        # Native InGamePanel.OnGUI 0x2454930 explicitly compares server
        # values against StatusInfo.GetAccessoryValue(type, true, 0):
        # stamina is raw; the other three are multiplied by 10,000 for UI.
        for field, column in (('critical_damage', 'm2'), ('critical_chance', 'm3'),
                              ('hit_rate', 'm4'), ('stamina', 'm5')):
            level = getattr(accessory, field)
            if level > int(tier['m6']):
                raise ValueError('Accessory ability exceeds its breakthrough tier')
            row = self.levels[level + bonus]
            values[field] = float(row[column]) / (1 if field == 'stamina' else 10000)
        return values
