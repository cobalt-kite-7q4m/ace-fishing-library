"""Keep this task's independent local identities out of official transports.

This prevents accidental cross-connection; it makes no anti-detection claim.
"""


def reject_local_identity(header, value=None):
    if header.device_id.startswith('LOCAL_'):
        raise ValueError('Independent local identities cannot be forwarded upstream')
    if value is None:
        return
    api = value.get('api')
    if isinstance(api, str) and api.lower().startswith('local_'):
        raise ValueError('Independent local APIs cannot be forwarded upstream')
    for key in ('hub_id', 'HubID', 'duid', 'unique_client_id'):
        field = value.get(key)
        if isinstance(field, str) and (field.startswith(('ACE_LOCAL_', 'LOCAL_')) or field == 'LOCAL_CLIENT'):
            raise ValueError('Independent local identities cannot be forwarded upstream')
    if value.get('hub_uid') == 1031 or str(value.get('hub_uid', '')).strip() == '1031':
        raise ValueError('Independent local identities cannot be forwarded upstream')
