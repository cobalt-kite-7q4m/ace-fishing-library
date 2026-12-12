import pytest
from ace_local.backend import LocalBackend
from ace_local.profile import LocalProfile


def test_local_resource_updates_persist_and_invalid_batch_preserves_save(tmp_path):
    path=tmp_path/'profile.json'
    backend=LocalBackend(path,{'LOCAL_BAIT'},'123','456')
    expected={'gold':(1<<53)+7,'cash':999999,'gacha_ticket':9999}
    assert backend.set_resources(expected)==expected
    reopened=LocalBackend(path,{'LOCAL_BAIT'},'123','456')
    assert reopened.profile.gold==expected['gold']
    assert reopened.profile.cash==expected['cash']
    assert reopened.profile.gacha_ticket==9999
    before=path.read_bytes()
    for values in ({'gold':42,'cash':-1},{'cash':True},{'cash':1<<31},{'user_uid':123},{}):
        with pytest.raises(ValueError):backend.set_resources(values)
        assert path.read_bytes()==before
        assert LocalProfile.load(path).gold==expected['gold']
