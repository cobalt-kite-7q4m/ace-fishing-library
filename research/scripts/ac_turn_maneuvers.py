"""Export multi-angle fish turns and a distinct vertical-tail gait pilot."""
import hashlib
import json

import numpy as np
from scipy.spatial.transform import Rotation

from ac_turn_library import add_gait, get_rig, mesh_bounds, original_gait, publish_glb, repeat_gait, sampled_bounds
from ac_turn_sample import (LOG, PACK, TURN_NAMES, add_accessor, integrate_samples,
                            pose_world, pulse, read_glb, sample_swim, write_glb)

OUT = PACK / "turn-sample/maneuvers"
AUDIT = LOG / "maneuvers"
MAKO = "feb_fi_0286_01"
MODELS = {
    "feb_fi_0309_01": "fish",
    "feb_fi_0002_01": "fish",
    "feb_fi_0298_01": "cetacean",
    "feb_fi_0460_01": "cetacean",
    MAKO: "fish",
}
ANGLES = {"fish": (30, 60, 90), "cetacean": (30, 60)}
UP = np.array([0.0, 1.0, 0.0])


def unit(vector):
    return vector / np.linalg.norm(vector, axis=-1, keepdims=True)


def plan_turn(times, fore, backbone, swing, length, period, angle, side, style,
              quick=False, response_seconds=None, bank_degrees=None, phase_steering=True,
              turn_window=None, travel_gain=1., correct_end_heading=False):
    u = times / times[-1]
    cetacean = style == "cetacean"
    window = turn_window or ((.10, .30, .62, .88) if quick else (.13, .34, .64, .86))
    envelope = pulse(u, *window)
    length_per_cycle = 1.42 if cetacean else 1.18
    speed = travel_gain * length_per_cycle * length / period * (1 + .08 * envelope * np.abs(swing))
    steering = envelope if cetacean or not phase_steering else envelope * (1 + .16 * np.maximum(0, -side * swing))
    yaw = integrate_samples(steering, times[-1])
    root_degrees = side * angle
    if correct_end_heading:
        native = np.unwrap(np.arctan2(-fore[:, 0], -fore[:, 2]))
        end_delta = float(np.degrees(native[-1] - native[0]))
        assert abs(end_delta) < 5
        root_degrees -= end_delta
    yaw *= np.deg2rad(root_degrees) / yaw[-1]
    # Shoulder-centred banking. Small cetacean turns also serve as the level comparison.
    if bank_degrees is None:
        bank_degrees = (10 if quick else 7) if cetacean and angle == 60 else 0
    bank = -side * np.deg2rad(bank_degrees) * envelope if bank_degrees else np.zeros_like(u)
    attitude = Rotation.from_rotvec(yaw[:, None] * UP) * Rotation.from_rotvec(bank[:, None] * fore)
    r = attitude.as_matrix()
    heading = attitude.apply(fore)
    heading[:, 1] = 0
    heading = unit(heading)
    course = heading.copy()
    response = response_seconds if response_seconds is not None else (.014 if quick else .023)
    gain = 1 - np.exp(-float(times[1] - times[0]) / response)
    for i in range(1, len(times)):
        course[i] = unit(course[i-1] + gain * (heading[i] - course[i-1]))
    weights = np.exp(-.5 * ((np.linspace(0, 1, backbone.shape[1]) - .30) / .28) ** 2)
    center = np.einsum("tnd,n->td", backbone, weights / weights.sum())
    path = center[0] + integrate_samples(course * speed[:, None], times[-1])
    translation = path - attitude.apply(center)
    rotated_spine = np.einsum("tij,tkj->tki", r, backbone) + translation[:, None]
    tangent = unit(np.gradient(path, times, axis=0))
    max_slip = np.degrees(np.arccos(np.clip(np.sum(heading * tangent, axis=1), -1, 1))).max()
    distance = np.linalg.norm(np.diff(path, axis=0), axis=1).sum() / length
    side_distance = (path[-1] - path[0]) @ np.cross(UP, heading[0]) / length
    assert max_slip < 5.0 and side * side_distance > .22
    assert np.allclose(yaw[u <= .09], 0) and np.allclose(yaw[u >= .92], np.deg2rad(root_degrees))
    report = {
        "maxSlipDeg": round(float(max_slip), 4),
        "distanceBodyLengths": round(float(distance), 4),
        "maxBankDeg": round(float(np.degrees(np.abs(bank).max())), 4),
    }
    if correct_end_heading:
        report["rootDegrees"] = root_degrees
        report["rootPeakYawDegSec"] = float(np.degrees(np.max(np.abs(np.gradient(yaw, times)))))
    return attitude.as_quat(), translation, r, path, rotated_spine, report


def append_turn(document, binary, root, channels, samplers, time_index, name, q, trans):
    extra_channels, extra_samplers = [], []
    for prop, values, accessor in (("translation", trans, "VEC3"), ("rotation", q, "VEC4")):
        output = add_accessor(document, binary, values, accessor)
        extra_channels.append({"sampler": len(samplers) + len(extra_samplers),
                               "target": {"node": root, "path": prop}})
        extra_samplers.append({"input": time_index, "output": output, "interpolation": "LINEAR"})
    document["animations"].append({"name": name, "channels": channels + extra_channels,
                                    "samplers": samplers + extra_samplers})


def motion_profile(box, r, trans, path, midline, times, cycles, degrees):
    return {
        "bounds": sampled_bounds(box, r, trans), "duration": float(times[-1]), "cycles": cycles,
        "headingDegrees": degrees, "startWorld": path[0].tolist(),
        "pathXZ": path[:, [0, 2]].round(7).tolist(),
        "midlineXZ": midline[:, :, [0, 2]].round(7).tolist(),
    }


def swimming_wave(world, spine, rear_axis, times, style):
    backbone = np.stack([world[i][:, :3, 3] for i in spine], axis=1)
    fore = unit(backbone[:, 0] - backbone[:, 1])
    rear = unit(world[spine[-1]][:, :3, :3] @ rear_axis)
    right = unit(np.cross(fore, UP))
    normal = np.cross(right, fore)
    along, lateral, vertical = (np.sum(rear * axis, axis=1) for axis in (fore, right, normal))
    wave = (np.arctan2(vertical, np.hypot(along, lateral)) if style == "cetacean"
            else np.unwrap(np.arctan2(lateral, along)))
    swing = np.gradient(wave, times)
    peak = np.abs(swing).max()
    if peak > 1e-9:
        swing /= peak
    return backbone, fore, normal, swing


def apply_spine_bend(original_pose, world, parents, dorsal, selected, pulses, side):
    pose = dict(original_pose)
    for joint, delta in zip(selected, pulses):
        parent_matrix = world[parents[joint]][:, :3, :3]
        axis = unit(np.linalg.solve(parent_matrix, dorsal[..., None])[..., 0])
        correction = Rotation.from_rotvec(-side * np.deg2rad(delta)[:, None] * axis)
        pose[joint, "rotation"] = (correction * Rotation.from_quat(original_pose[joint, "rotation"])).as_quat()
    return pose


def add_mako_quick(document, binary, source, native, root, tracks, period, defaults, parents, spine, rear_axis, length):
    """Curve the two middle spine joints from shoulder to tail, leaving the tail stroke on its native cadence."""
    times = np.linspace(0, period, 121)
    u = times / period
    native_pose = sample_swim(tracks, times)
    native_world = pose_world(native_pose, parents, defaults, len(times))
    _, _, dorsal, swing = swimming_wave(native_world, spine, rear_axis, times, "fish")
    selected = spine[1:-1]
    assert len(selected) == 2
    pulses = (4 * pulse(u, .15, .40, .54, .76), 5 * pulse(u, .24, .48, .61, .86))
    time_index = add_accessor(document, binary, times, "SCALAR", limits=True)
    original_channels, samplers = add_gait(tracks, period, document, binary, cycles=1)
    profiles, metrics = {}, {}
    for logical, side in zip(TURN_NAMES, (1, -1)):
        bent_pose = apply_spine_bend(native_pose, native_world, parents, dorsal, selected, pulses, side)

        gait = pose_world(bent_pose, parents, defaults, len(times))
        backbone = np.stack([gait[j][:, :3, 3] for j in spine], axis=1)
        fore = unit(backbone[:, 0] - backbone[:, 1])
        q, trans, r, path, midline, report = plan_turn(
            times, fore, backbone, swing, length, period, 60, side, "fish", quick=True)
        current_samplers = [dict(sampler) for sampler in samplers]
        for channel in original_channels:
            node, prop = channel["target"]["node"], channel["target"]["path"]
            if node in selected and prop == "rotation":
                values = add_accessor(document, binary, bent_pose[node, prop], "VEC4")
                current_samplers[channel["sampler"]].update(input=time_index, output=values)
        clip = logical + "_60_quick"
        append_turn(document, binary, root, original_channels, current_samplers, time_index, clip, q, trans)
        shape = mesh_bounds(source, native, gait)
        profiles[clip] = motion_profile(shape, r, trans, path, midline, times, 1, 60 * side)
        report["targetBendDeg"] = float(np.max(pulses[0] + pulses[1]))
        metrics[clip] = report
    return profiles, metrics


def bake(raw, model, style):
    source, native = read_glb(raw)
    document, binary = read_glb(raw)
    binary = bytearray(binary)
    name, period, tracks = original_gait(source, native)
    record = {}
    defaults, parents, spine, _, rear_axis, length = get_rig(source, native, record)
    times = np.linspace(0, period, 81)
    world = pose_world(sample_swim(tracks, times), parents, defaults, len(times))
    clips = {name: {"bounds": sampled_bounds(mesh_bounds(source, native, world))}}
    root = len(document["nodes"])
    scene = document["scenes"][document.get("scene", 0)]
    document["nodes"].append({"name": "CustomTurnRoot", "children": scene["nodes"]})
    scene["nodes"] = [root]
    document["asset"].setdefault("extras", {})["customMotion"] = "Ace Fishing gallery maneuver pilot"
    changes = {}
    angles = (60,) if model == MAKO else ANGLES[style]
    for angle in angles:
        cycles = 2 if angle == 30 or (angle == 60 and style == "fish") else 3
        times = np.linspace(0, cycles * period, cycles * 80 + 1)
        gait = pose_world(sample_swim(repeat_gait(tracks, period, cycles), times), parents, defaults, len(times))
        backbone, fore, _, swing = swimming_wave(gait, spine, rear_axis, times, style)
        box = mesh_bounds(source, native, gait)
        channels, samplers = add_gait(tracks, period, document, binary, cycles)
        time_index = add_accessor(document, binary, times, "SCALAR", limits=True)
        for logical, side in zip(TURN_NAMES, (1, -1)):
            q, trans, r, path, midline, metrics = plan_turn(
                times, fore, backbone, swing, length, period, angle, side, style)
            clip = f"{logical}_{angle}"
            append_turn(document, binary, root, channels, samplers, time_index, clip, q, trans)
            clips[clip] = motion_profile(box, r, trans, path, midline, times, cycles, side * angle)
            changes[clip] = metrics
    if model == MAKO:
        quick, report = add_mako_quick(document, binary, source, native, root, tracks,
                                      period, defaults, parents, spine, rear_axis, length)
        clips.update(quick)
        changes.update(report)
    document["buffers"][0]["byteLength"] = len(binary)
    raw_out = write_glb(document, binary)
    return raw_out, {"sourceModel": model, "sourceClip": name, "style": style, "angles": angles,
                     "spine": record["spineNodes"], "bodyLength": length, "clips": clips}, changes


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    AUDIT.mkdir(parents=True, exist_ok=True)
    rows = {row["name"]: row for row in json.loads((PACK / "catalog.json").read_text("utf-8"))}
    manifest, audit = [], {}
    for model, style in MODELS.items():
        raw = (PACK / "fish" / (model + ".glb")).read_bytes()
        output, profile, report = bake(raw, model, style)
        digest = hashlib.sha256(output).hexdigest()
        publish_glb(OUT / (model + ".glb"), output)
        (OUT / (model + ".json")).write_text(json.dumps(profile, ensure_ascii=False, separators=(",", ":")), "utf-8")
        manifest.append({"id": model, "name": rows[model]["cn"], "style": style,
                         "angles": profile["angles"], "sha256": digest})
        audit[model] = {"sourceSha256": hashlib.sha256(raw).hexdigest(), "outputSha256": digest, "clips": report}
        print(model, rows[model]["cn"], len(report), "maneuvers", flush=True)
    (OUT / "index.json").write_text(json.dumps({"models": manifest}, ensure_ascii=False, indent=2), "utf-8")
    (AUDIT / "build_with_mako.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), "utf-8")


if __name__ == "__main__":
    main()
