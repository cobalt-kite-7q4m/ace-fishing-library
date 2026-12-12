"""Explicit optional API handlers; unregistered APIs remain unimplemented."""
from copy import deepcopy
from dataclasses import dataclass
import re
from types import MappingProxyType
from typing import Callable
from .initialization import empty_initial_states

UNHANDLED = object()


@dataclass(frozen=True)
class Service:
    api: str
    handler: Callable
    purpose: str
    evidence: str = 'local-design'

    def __post_init__(self):
        if not isinstance(self.api, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,99}', self.api):
            raise ValueError('Invalid optional API name')
        if not callable(self.handler) or not isinstance(self.purpose, str) or not self.purpose:
            raise ValueError('Optional API needs a callable and a purpose')
        if len(self.purpose) > 512 or not isinstance(self.evidence, str) or len(self.evidence) > 512:
            raise ValueError('Optional API metadata exceeds the supported range')


class Services:
    def __init__(self, entries=()):
        routes = {}
        for service in entries:
            if service.api in routes:
                raise ValueError('Duplicate optional API: ' + service.api)
            routes[service.api] = service
        self._routes = MappingProxyType(routes)

    def dispatch(self, request, backend):
        service = self._routes.get(request['api'])
        if service is None:
            return UNHANDLED
        reply = service.handler(request, backend)
        if not isinstance(reply, dict):
            raise ValueError('Optional API must return a response object: ' + service.api)
        return reply

    def manifest(self):
        return [{'api': service.api, 'purpose': service.purpose, 'evidence': service.evidence}
                for _, service in sorted(self._routes.items())]


def static_reply(payload):
    def handle(request, backend):
        return deepcopy(payload)
    return handle


def default_services(extra=()):
    telemetry = {'code': 100, 'data': {}}
    success = {'result': {'code': 100, 'message': ''}, 'res': {}}
    return Services((
        Service('send_log', static_reply(telemetry), 'local telemetry acknowledgment'),
        Service('download_log', static_reply(telemetry), 'local download acknowledgment'),
        Service('check_live', static_reply({'code': 100, 'data': {'need_check': False, 'is_live': True}}),
                'local session liveness', 'SReqCheckLive reader 0x46a5368'),
        Service('FishingReqCompBaseInfo', static_reply(success),
                'mandatory initialization with competitive modes absent', 'TypeDef 1879: return code only'),
        Service('FishingReqFriendV4GetList', static_reply({
            'result': {'code': 100, 'message': ''}, 'res': {'need_sync': True, 'friend_list': []}}),
                'complete empty standalone friend sync', 'd__262.MoveNext 0x13f80a8'),
        Service('FishingReqAppGuardValidation', static_reply(success),
                'standalone periodic session acknowledgment', 'd__689.MoveNext 0x174e334: return code only'),
        *(Service(api, static_reply({'result': {'code': 100, 'message': ''}, 'res': fields}),
                  purpose, evidence) for api, fields, purpose, evidence in empty_initial_states()),
        *extra,
    ))
