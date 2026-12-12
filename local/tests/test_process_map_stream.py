from pathlib import Path
import pytest


def test_owned_map_snapshot_uses_one_raw_stream_and_retains_paths(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_capture_lab_runtime as capture
    raw=(b'00010000-00012000 r--p 00000000 00:00 0 /data/app/test/base.apk\n'
         b'00020000-00024000 rw-p 00001000 00:00 0 [anon:dalvik-large object space]\n')
    calls=[]
    def command(*args, **kwargs):
        calls.append((args,kwargs));return raw
    monkeypatch.setattr(capture,'command',command)
    text, entries=capture.maps(1234)
    assert text.encode()==raw
    assert calls==[(('exec-out','su','-c','cat /proc/1234/maps'),{'timeout':15})]
    assert entries[1]=={'start':0x20000,'end':0x24000,'permissions':'rw-p','offset':0x1000,
                        'path':'[anon:dalvik-large object space]'}


@pytest.mark.parametrize('size',[0,10*1048576+1],ids=['empty','too-large'])
def test_unexpected_map_size_fails_without_extra_guest_commands(monkeypatch,size):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_capture_lab_runtime as capture
    data=b'x'*size
    monkeypatch.setattr(capture,'command',lambda *args,**kwargs:data)
    with pytest.raises(ValueError,match='snapshot length'):
        capture.maps(1234)
