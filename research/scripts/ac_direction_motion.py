"""Calibrate a steering profile from one model's existing gallery turn trajectories."""
import numpy as np


# Retain the individually reviewed continuous-swimming pilots, including their
# measured cruise speeds and the original root-quaternion turn calibrations.
_PILOTS = {
    "feb_fi_0309_01": (.371, .637, .904, 1.455, .13),
    "feb_fi_0651_01": (.297, .635, .905, 1.430, .10),
    "feb_fi_0298_01": (.374, 1.557, 1.101, .741, .20),
}


def _trajectory(profile, name):
    clip = profile["clips"][name]
    path = np.asarray(clip["pathXZ"], dtype=float)
    spine = np.asarray(clip["midlineXZ"], dtype=float)
    if path.ndim != 2 or path.shape[1] != 2 or spine.ndim != 3 or spine.shape[1] < 2:
        raise ValueError("Missing planar torso path or forebody samples: " + name)
    if spine.shape[0] != len(path) or len(path) < 9 or spine.shape[2] != 2:
        raise ValueError("Different trajectory and skeleton sampling: " + name)
    duration, length = float(clip["duration"]), float(profile["bodyLength"])
    if not (duration > 0 and length > 0):
        raise ValueError("Invalid turn duration or model length: " + name)
    dt = duration / (len(path) - 1)
    speed = np.linalg.norm(np.diff(path, axis=0), axis=1) / (dt * length)
    front = spine[:, 0] - spine[:, 1]
    if np.min(np.linalg.norm(front, axis=1)) <= 1e-8 * length:
        raise ValueError("Coincident forebody landmarks: " + name)
    yaw = np.unwrap(np.arctan2(front[:, 0], front[:, 1]))
    if not np.isfinite(speed).all() or not np.isfinite(yaw).all():
        raise ValueError("Non-finite turn trajectory: " + name)
    return duration, speed, yaw - yaw[0]


def calibrate_motion(fleet_profile, doc=None, binary=None):
    """Consume the already-decoded per-fish JSON. Mesh/GLB data need no second read."""
    length = float(fleet_profile["bodyLength"])
    quick = [_trajectory(fleet_profile, f"custom_turn_{side}_60_quick") for side in ("left", "right")]
    wide = [_trajectory(fleet_profile, f"custom_turn_{side}_60") for side in ("left", "right")]
    duration, left_speed, left_yaw = quick[0]
    right_duration, right_speed, right_yaw = quick[1]
    if not np.isclose(duration, right_duration) or len(left_yaw) != len(right_yaw):
        raise ValueError("The quick-turn pair must share its gait phase and time basis")

    # Removing their shared native forebody yaw reveals the turn the two
    # clips add in opposite directions. Never differentiate a single beating tail.
    steering_yaw = .5 * (left_yaw - right_yaw)
    if not .80 <= abs(steering_yaw[-1]) <= 1.30:
        raise ValueError("Expected opposing sixty-degree maneuvers")
    rate = np.abs(np.diff(steering_yaw)) * len(left_speed) / duration
    peak = float(np.quantile(rate, .98))
    turning = (rate >= .85 * np.quantile(rate, .95)) & (rate > .02)
    if not turning.any() or not length > 0:
        raise ValueError("No measurable curved segment")
    turn_speed = (left_speed + right_speed) * .5
    radius = float(np.median(turn_speed[turning] / rate[turning]))
    # A relaxed preview swims at 45% of its own broad-turn entry speed.
    # This factor and the bank angle are authored, not original game values.
    entry = np.concatenate([speed[:max(2, len(speed)//10)] for _, speed, _ in wide])
    cruise = min(float(np.median(entry)) * .45, float(np.median(turn_speed[turning])))
    derived = (cruise, radius, float(np.median(turn_speed[turning])), peak, .13)
    if any(not np.isfinite(number) or number <= 0 for number in derived):
        raise ValueError("Invalid measured steering profile")
    values = _PILOTS.get(fleet_profile["sourceModel"].lower(), derived)
    return dict(zip(("cruise", "radius", "turnSpeed", "maxTurn", "bankLimit"),
                    (round(number, 7) for number in values)))
