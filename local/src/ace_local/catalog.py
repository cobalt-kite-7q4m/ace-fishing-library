"""Read item IDs from already imported content; no downloads or phone access."""
import hashlib
import json
from pathlib import Path
import re


def existing_catalog(paths):
    templates, sources = {}, []
    for value in paths:
        path = Path(value)
        data = path.read_bytes()
        tables = json.loads(data.decode('utf-8-sig'))
        for name, rows in tables.items():
            if not re.fullmatch(r'Item[A-Za-z]+Data', name) or not isinstance(rows, list):
                continue
            for row in rows:
                key = row.get('m2') if isinstance(row, dict) else None
                if isinstance(key, str) and re.match(r'^[A-Za-z]{2}_\d', key):
                    templates.setdefault(key, set()).add(name)
        sources.append({'path': str(path), 'sha256': hashlib.sha256(data).hexdigest()})
    return templates, sources
