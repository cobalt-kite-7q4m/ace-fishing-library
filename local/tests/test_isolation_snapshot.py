import json
from pathlib import Path

import pytest


@pytest.mark.parametrize('foreign_rule',[False,True])
def test_verified_snapshot_needs_no_guest_write(monkeypatch,tmp_path,foreign_rule):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_isolate_local_client as isolation
    capture=isolation.capture
    monkeypatch.setattr(isolation,'__file__',str(tmp_path/'scripts/ac_isolate_local_client.py'))
    meta=tmp_path/'.cache/emulator-analysis/memu-instance.json'
    meta.parent.mkdir(parents=True)
    meta.write_text(json.dumps({'guest_marker_rotation_pending':False}))
    monkeypatch.setattr(capture,'DEST',tmp_path/'runtime')
    monkeypatch.setattr(capture,'MEMU_INDEX',1)
    monkeypatch.setattr(capture,'MEMU_NAME','AceFishing-Compat')
    selects=[]
    monkeypatch.setattr(capture,'select_memu_compat',selects.append)
    reads=[]
    def read(expression):
        reads.append(expression)
        if expression.startswith('pm list packages'):
            return 'package:'+capture.PACKAGE+' uid:10066'
        binary='ip6tables' if 'ip6tables' in expression else 'iptables'
        chain='AFACELOCAL_10066'
        destination='::1/128' if binary=='ip6tables' else '127.0.0.0/8'
        rows=[f'-N {chain}',f'-A {chain} -d {destination} -j RETURN',
              f'-A {chain} -p tcp -m tcp --sport 5555 -j RETURN',
              *isolation.local_control_rules('compat',binary,chain),
              f'-A {chain} -j REJECT', '-P OUTPUT ACCEPT',f'-A OUTPUT -j {chain}']
        if foreign_rule:rows.insert(2,f'-A {chain} -d 1.2.3.4 -j RETURN')
        return '\n'.join(rows)
    monkeypatch.setattr(capture,'read_shell',read)
    def write(expression):raise AssertionError('Complete/tampered snapshots must not issue guest writes')
    monkeypatch.setattr(capture,'shell',write)
    if foreign_rule:
        with pytest.raises(RuntimeError,match='differs'):isolation.enforce('compat')
        assert len(reads)==2
    else:
        report=isolation.enforce('compat')
        assert all(r['verified'] for r in report['rules'])
        assert len(reads)==3
        assert selects==['compat','compat']
