from dataclasses import replace

import numpy as np
import pytest

from ace_lab.control import ActionProposal, Controller
from ace_lab.model import Detection, Frame, GameState


class Backend:
    def __init__(self):
        self.calls = []
        self.package = "game.test"
        self.check_hook = lambda: None

    def foreground_package(self):
        self.check_hook()
        return self.package

    def _gesture(self, *args):
        self.calls.append(args)


@pytest.fixture
def rig():
    backend, clock = Backend(), [10.1]
    controller = Controller(backend, package="game.test", clock=lambda: clock[0])
    frame = Frame(np.zeros((20, 40, 3), np.uint8), b"", 10, 10.01, 10.02, "test")
    controller.observe(frame, Detection(GameState.READY, 1, "test"))
    plan = ActionProposal("rules", frame.frame_id, controller.epoch, GameState.READY, "tap", .5, .5)
    return controller, backend, clock, frame, plan


def test_default_is_dry_run(rig):
    controller, backend, _, _, plan = rig
    assert controller.execute(plan)["status"] == "dry_run"
    assert backend.calls == []


@pytest.mark.parametrize("configured,armed", [(True, False), (False, True), (False, False)])
def test_both_switches_are_required(rig, configured, armed):
    _, backend, clock, frame, plan = rig
    controller = Controller(backend, package="game.test", configured_input=configured, armed=armed, clock=lambda: clock[0])
    controller.observe(frame, Detection(GameState.READY, 1, "test"))
    assert controller.execute(plan)["status"] == "dry_run"
    assert backend.calls == []


def test_real_action_requires_new_observation_and_coordinates_are_bounded(rig):
    controller, backend, _, _, plan = rig
    controller.live = True
    result = controller.execute(replace(plan, x=1, y=1))
    assert result["status"] == "executed"
    assert backend.calls[0][1:3] == (39, 19)
    assert controller.execute(plan)["status"] == "rejected"
    assert len(backend.calls) == 1


@pytest.mark.parametrize("change", [
    {"x": float("nan")}, {"x": float("inf")}, {"x": -.1}, {"x": True},
    {"duration_ms": 1001}, {"duration_ms": True}, {"kind": "shell"},
    {"requires_confirmation": True}, {"requires_confirmation": "false"},
    {"actor": "ai"}, {"frame_id": "older"}, {"epoch": -1},
    {"expected_state": GameState.FIGHT}, {"kind": "swipe"}, {"end_x": .7},
])
def test_invalid_intents_never_reach_device(rig, change):
    controller, backend, _, _, plan = rig
    controller.live = True
    assert controller.execute(replace(plan, **change))["status"] == "rejected"
    assert backend.calls == []


def test_slow_foreground_check_can_expire_a_plan(rig):
    controller, backend, clock, _, plan = rig
    controller.live = True
    backend.check_hook = lambda: clock.__setitem__(0, 20)
    assert controller.execute(plan)["status"] == "rejected"
    assert controller.paused
    assert backend.calls == []


def test_different_foreground_is_blocked(rig):
    controller, backend, _, _, plan = rig
    controller.live = True
    backend.package = "other.app"
    assert controller.execute(plan)["status"] == "rejected"
    assert controller.paused
    assert backend.calls == []


def test_expired_frame_is_blocked(rig):
    controller, backend, clock, _, plan = rig
    clock[0] = 12
    assert controller.execute(plan)["status"] == "rejected"
    assert backend.calls == []


def test_ai_lease_is_revoked_when_fight_is_observed(rig):
    controller, backend, _, frame, _ = rig
    popup = replace(frame, started=10.01, frame_id="popup")
    controller.observe(popup, Detection(GameState.POPUP, 1, "popup"))
    epoch = controller.delegate_ai()
    plan = ActionProposal("ai", "popup", epoch, GameState.POPUP, "tap", .5, .5)
    fight = replace(frame, started=10.02, frame_id="fight")
    controller.observe(fight, Detection(GameState.FIGHT, 1, "fight"))
    assert controller.owner == "combat"
    assert controller.epoch > epoch
    assert controller.execute(plan)["status"] == "rejected"
    assert backend.calls == []
    with pytest.raises(ValueError):
        controller.delegate_ai()


def test_old_observation_cannot_restore_a_lease(rig):
    controller, _, _, frame, plan = rig
    controller.pause("offline")
    controller.observe(frame, Detection(GameState.READY, 1, "old"))
    assert controller.paused
    assert controller.execute(plan)["status"] == "rejected"


def test_newer_frame_invalidates_previous_plan_even_if_state_is_same(rig):
    controller, _, _, frame, plan = rig
    controller.observe(replace(frame, started=10.05, frame_id="new"), Detection(GameState.READY, 1, "new"))
    assert controller.execute(plan)["status"] == "rejected"


def test_partial_input_error_pauses_without_retry(rig):
    controller, backend, _, _, plan = rig
    controller.live = True
    def fail(*args):
        raise RuntimeError("transport failed")
    backend._gesture = fail
    with pytest.raises(RuntimeError):
        controller.execute(plan)
    assert controller.paused
    assert controller.execute(plan)["status"] == "rejected"


def test_untrusted_ai_payload_cannot_request_combat():
    data = {"actor": "ai", "frame_id": "x", "epoch": 1, "expected_state": "FIGHT", "kind": "tap", "x": .5, "y": .5, "requires_confirmation": False}
    with pytest.raises(ValueError):
        ActionProposal.from_dict(data)
