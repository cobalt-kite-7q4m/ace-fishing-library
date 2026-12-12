"""Payloads verified against original native JSON readers and writers.

These are payload objects, not the game's encrypted HTTP/binary envelope.
Aquarium wire records use the original native readers/writers. Friend and
badge initialization remains incomplete.
"""
from .profile import LocalProfile, LocalItem, integer

REQUEST_SESSION = 81
RESPONSE_SESSION = 82
REQUEST_LOGIN = 45
RESPONSE_LOGIN = 46


def item_payload(item: LocalItem):
    item.validate()
    return {'m1': item.template_id, 'm2': item.count, 'm3': item.attributes,
            'm4': item.uid, 'm5': item.upgrade, 'm6': [], 'm7': [],
            'm8': item.locked, 'm9': item.evolution_grade,
            'm10': item.failure_count, 'm11': item.extra_attributes}


def session_payload(client_id='LOCAL_CLIENT', wait_seconds=180, return_code=100):
    if not isinstance(client_id, str) or not 1 <= len(client_id) <= 128:
        raise ValueError('Expected a local client identifier')
    integer(wait_seconds, 'wait_seconds', bits=32)
    integer(return_code, 'return_code', bits=32, minimum=-(1 << 31))
    return {'m1': return_code, 'm4': '', 'm5': '', 'm6': client_id, 'm7': wait_seconds}


def login_payload(profile: LocalProfile, return_code=100):
    profile.validate()
    integer(return_code, 'return_code', bits=32, minimum=-(1 << 31))
    return {'m1': return_code, 'm2': profile.cash,
            'm15': [a.wire(profile.aquarium_fish) for a in profile.aquariums],
            'm16': profile.main_aquarium_id, 'm17': profile.gold,
            'm18': profile.experience, 'm19': profile.user_uid,
            'm25': [item_payload(item) for item in profile.items],
            'm26': profile.gacha_ticket, 'm31': profile.gacha_gold_ticket,
            'm32': profile.gacha_cash_ticket, 'm37': False, 'm38': [],
            'm39': False, 'm40': [], 'm41': False}
