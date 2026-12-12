"""Restrict the owned local clone to loopback plus its existing ADB transport.

This emulator kernel lacks xt_owner. Rules therefore affect the entire owned
clone, preserving ADB and, for compat only, its observed MVD reply to the NAT host.
The source clone, other instances and host networking are unchanged.
"""
from datetime import datetime,timezone
import json
from pathlib import Path
import re
import secrets
import ac_capture_lab_runtime as capture


def local_control_rules(profile, binary, chain):
    """Only the owned compat guest's observed MVD replies to its NAT host."""
    if profile not in {'compat','local'} or binary not in {'iptables','ip6tables'}:
        raise ValueError('Unknown local control policy scope')
    if profile == 'compat' and binary == 'iptables':
        return [f'-A {chain} -d 10.0.2.2/32 -p tcp -m tcp --sport 21505 -j RETURN']
    return []


def enforce(profile='local'):
    if profile not in {'local', 'compat'}:raise ValueError('Unknown owned emulator profile')
    capture.select_memu_compat(profile)
    expected=(2,'AceFishing-Local') if profile=='local' else (1,'AceFishing-Compat')
    if (capture.MEMU_INDEX,capture.MEMU_NAME)!=expected:raise RuntimeError('Local clone identity mismatch')
    package=capture.read_shell('pm list packages -U '+capture.PACKAGE)
    match=re.fullmatch(r'package:'+re.escape(capture.PACKAGE)+r' uid:(\d+)',package.strip())
    if match is None:raise RuntimeError('Cannot pin the game UID in the local clone')
    uid=int(match[1])
    if not 10000<=uid<20000:raise RuntimeError('Unexpected application UID')
    report={'utc':datetime.now(timezone.utc).isoformat(),'instance_index':capture.MEMU_INDEX,'instance_name':capture.MEMU_NAME,'game_uid':uid,'scope':'entire_owned_clone_except_existing_adb_transport','phone_used':False,'source_instance_changed':profile=='compat','rules':[]}
    chain='AFACELOCAL_'+str(uid)
    for binary,destination in [('iptables','127.0.0.0/8'),('ip6tables','::1/128')]:
        # Readback proves the exact private chain. Never flush another chain.
        snapshot=capture.read_shell(f"su -c '{binary} -S {chain} 2>/dev/null; {binary} -S OUTPUT'")
        rows=[r.strip() for r in snapshot.splitlines() if r.strip()]
        present='\n'.join(r for r in rows if r.startswith((f'-N {chain}',f'-A {chain} ')))
        output='\n'.join(r for r in rows if r.startswith(('-P OUTPUT ', '-A OUTPUT ')))
        expected_accept=f'-A {chain} -d {destination} -j RETURN'
        expected_reject=f'-A {chain} -j REJECT'
        expected_adb=f'-A {chain} -p tcp -m tcp --sport 5555 -j RETURN'
        expected_control=local_control_rules(profile,binary,chain)
        if present:
            rows=[r.strip() for r in present.splitlines() if r.strip()]
            allowed=[f'-N {chain}',expected_accept,expected_adb,*expected_control]
            if any(r not in allowed and not r.startswith(expected_reject) for r in rows):raise RuntimeError('Existing local isolation chain differs from its task-owned rules')
            if expected_accept not in rows or not any(r.startswith(expected_reject) for r in rows):raise RuntimeError('Incomplete existing local isolation chain')
            # The usual case needs one snapshot per family. A complete chain
            # with the first OUTPUT hook is already enforced; no writes follow.
            output_rules=[r for r in output.splitlines() if r.startswith('-A OUTPUT ')]
            if (expected_adb in rows and all(r in rows for r in expected_control)
                    and output_rules[:1]==[f'-A OUTPUT -j {chain}']):
                report['rules'].append({'family':binary,'loopback':destination,'adb_tcp_source_port':5555,
                                       'nat_control_reply_rules':expected_control,'verified':True})
                continue
        else:
            capture.shell(f"su -c '{binary} -N {chain} && {binary} -A {chain} -d {destination} -j RETURN && {binary} -A {chain} -j REJECT'")
        chain_rules=capture.read_shell(f"su -c '{binary} -S {chain}'")
        if expected_adb not in chain_rules:
            capture.shell(f"su -c '{binary} -I {chain} 2 -p tcp --sport 5555 -j RETURN'")
        for rule in expected_control:
            if rule not in capture.read_shell(f"su -c '{binary} -S {chain}'").splitlines():
                capture.shell(f"su -c '{binary} -I {chain} 3 {rule.split(' ',2)[2]}'")
        hook=f'-j {chain}'
        output=capture.read_shell(f"su -c '{binary} -S OUTPUT'")
        if not any(r.strip()==f'-A OUTPUT {hook}' for r in output.splitlines()):
            capture.shell(f"su -c '{binary} -I OUTPUT 1 {hook}'")
        checked=capture.read_shell(f"su -c '{binary} -S {chain}; {binary} -S OUTPUT'")
        if expected_accept not in checked or expected_adb not in checked or not expected_reject in checked or f'-A OUTPUT {hook}' not in checked:raise RuntimeError('Local isolation readback failed')
        if any(rule not in checked.splitlines() for rule in expected_control):raise RuntimeError('Local control reply isolation readback failed')
        report['rules'].append({'family':binary,'loopback':destination,'adb_tcp_source_port':5555,
                               'nat_control_reply_rules':expected_control,'verified':True})
    metadata_path=Path(__file__).resolve().parents[1]/'.cache/emulator-analysis'/('memu-local-instance.json' if profile=='local' else 'memu-instance.json')
    metadata=json.loads(metadata_path.read_text())
    if metadata.get('guest_marker_rotation_pending'):
        token='ace-local-'+secrets.token_hex(24)
        guest='/data/local/tmp/acefishing-fast-probe/lab-identity'
        capture.shell(f"su -c 'umask 077; printf %s {token} >{guest}'")
        if capture.shell(f"su -c 'cat {guest}'")!=token:raise RuntimeError('New local identity marker readback failed')
        metadata['owned_guest_identity_token']=token;metadata['guest_marker_rotation_pending']=False
        metadata_path.write_text(json.dumps(metadata,indent=2)+'\n')
    capture.select_memu_compat(profile)
    path=capture.DEST/('local-environment' if profile=='local' else 'local-environment-compat')/'isolation.json';path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(report,indent=2)+'\n')
    return report


if __name__=='__main__':
    report=enforce()
    print(json.dumps({'instance':report['instance_name'],'game_uid':report['game_uid'],'ipv4_and_ipv6_isolated':True}))
