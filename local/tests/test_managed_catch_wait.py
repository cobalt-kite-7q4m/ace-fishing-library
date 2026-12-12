import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from ac_verify_local_managed_catch import cast_never_started


def test_bounded_wait_for_modal_that_leaves_native_state_ready():
    ready = [{'state_known': 1, 'state': 3}] * 10
    assert cast_never_started(12, ready, 93, 93)
    assert not cast_never_started(11, ready, 93, 93)
    assert not cast_never_started(12, ready[:9], 93, 93)
    assert not cast_never_started(12, ready, 93, 94)


def test_unknown_or_transitioning_native_state_is_not_a_failed_start():
    ready = [{'state_known': 1, 'state': 3}] * 10
    assert not cast_never_started(12, ready + [{'state_known': 0, 'state': 3}], 93, 93)
    assert not cast_never_started(12, ready + [{'state_known': 1, 'state': 4}], 93, 93)
