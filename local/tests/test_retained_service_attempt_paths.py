from pathlib import Path

import pytest


@pytest.mark.parametrize('previous_native',[False,True])
def test_resume_preserves_failed_attempt_and_log(monkeypatch,tmp_path,previous_native):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    from ac_start_local_client_trial import native_startup_attempt_paths
    old_log=tmp_path/'startup.private.txt'
    old_log.write_bytes(b'original startup error')
    if previous_native:
        prior=tmp_path/'native-startup'
        prior.mkdir()
        (prior/'result.json').write_bytes(b'{"failed":true}')
    native,log=native_startup_attempt_paths(tmp_path)
    native.mkdir()
    with log.open('xb') as output:output.write(b'next attempt')
    assert old_log.read_bytes()==b'original startup error'
    if previous_native:assert (prior/'result.json').read_bytes()==b'{"failed":true}'
    another,next_log=native_startup_attempt_paths(tmp_path)
    assert another!=native and next_log!=log
    assert not another.exists() and not next_log.exists()
