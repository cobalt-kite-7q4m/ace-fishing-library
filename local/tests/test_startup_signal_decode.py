import json
from pathlib import Path
import struct
import sys

import pytest


@pytest.fixture
def signal_trace(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    import ac_trace_local_startup_signal
    return ac_trace_local_startup_signal


def record(pid=7990, tid=8383):
    # RAW payload includes the kernel's alignment padding before user registers.
    payload = struct.pack('<QQI', tid, 11, 0)
    body = struct.pack('<IIQI', pid, tid, 123456, len(payload)) + payload
    body += struct.pack('<Q17Q', 2, *range(17)) + struct.pack('<Q', 0)
    return struct.pack('<IHH', 9, 0, len(body)+8) + body


def encoded(data):
    return (json.dumps({'record_hex': data.hex()})+'\n').encode()


def test_signal_sample_preserves_owner_and_registers(signal_trace):
    rows, errors = signal_trace.decode(encoded(record()), {
        'caller': {'offset': 0, 'size': 8}, 'signal': {'offset': 8, 'size': 8}}, 7990, 8383)
    assert not errors and len(rows) == 1
    assert rows[0]['fields'] == {'caller': hex(8383), 'signal': '0xb'}
    assert rows[0]['registers']['rip'] == '0x8'


@pytest.mark.parametrize('pid,tid', [(7991, 8383), (7990, 8384)])
def test_foreign_process_or_thread_sample_is_rejected(signal_trace, pid, tid):
    with pytest.raises(ValueError, match='owner'):
        signal_trace.decode(encoded(record(pid, tid)), {}, 7990, 8383)


def test_truncated_complete_record_is_not_accepted(signal_trace):
    with pytest.raises(ValueError, match='Truncated'):
        signal_trace.decode(encoded(record()[:-1]), {}, 7990, 8383)


def test_bounded_stop_records_partial_final_output(signal_trace):
    rows, errors = signal_trace.decode(encoded(record()) + b'{"record_hex":"abc', {}, 7990, 8383)
    assert len(rows) == 1 and errors == [{'interrupted_final_line_bytes': 18}]


def test_kernel_loss_is_counted_without_fabricating_observations(signal_trace):
    lost = struct.pack('<IHHQQ', 2, 0, 24, 1, 27)
    rows, errors = signal_trace.decode(encoded(lost)+encoded(record()), {}, 7990, 8383)
    assert len(rows) == 1 and errors == [{'kernel_lost_samples': 27}]


@pytest.mark.parametrize('changed', [
    {'instance_index': 2}, {'upstream': 'https://official.example'},
    {'game_pid': 7991}, {'created_by_this_task': False},
])
def test_invalid_local_trial_cannot_install_kernel_probe(signal_trace, monkeypatch, tmp_path, changed):
    area = tmp_path/'local-environment-compat'
    run = area/'run-owned'
    run.mkdir(parents=True)
    (area/'latest-run.json').write_text(json.dumps({'folder': str(run)}), encoding='utf8')
    trial = {'created_by_this_task': True, 'instance_index': 1, 'upstream': None, 'game_pid': 7990}
    (run/'trial.json').write_text(json.dumps({**trial, **changed}), encoding='utf8')
    monkeypatch.setattr(signal_trace.capture, 'DEST', tmp_path)
    monkeypatch.setattr(signal_trace.capture, 'select_memu_compat', lambda profile: None)
    monkeypatch.setattr(signal_trace.capture, 'pids', lambda: [7990])
    monkeypatch.setattr(signal_trace.capture, 'shell', lambda *a: pytest.fail('No kernel probe before ownership'))
    monkeypatch.setattr(sys, 'argv', ['trace', '--pid', '7990', '--tid', '8383'])
    with pytest.raises(ValueError, match='ownership'):
        signal_trace.main()
