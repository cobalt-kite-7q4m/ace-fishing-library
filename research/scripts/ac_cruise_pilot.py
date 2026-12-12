"""Bake the showcase swim, braking and dolphin dive pilots from local source rigs."""
import argparse
import copy
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation

from ac_turn_library import get_rig, mesh_bounds, original_gait, sampled_bounds
from ac_turn_maneuvers import UP, append_turn, swimming_wave, unit
from ac_turn_sample import PACK, add_accessor, integrate_samples, pose_world, pulse, read_glb, sample_swim, track_data, write_glb

OUT = PACK / "turn-sample/cruise"
SHOTS = {
    "feb_fi_0309_01": ("巡游、滑行与补拍", "cruise"),
    "feb_Fi_0651_01": ("展鳍刹停与重新起游", "brake"),
    "feb_fi_0298_01": ("上下尾拍、滑行与升潜", "dive"),
}
MOTION = "custom_cruise_pilot"


def curve(u, stops):
    x, y = np.asarray(stops).T
    return PchipInterpolator(x, y)(u)


def plan(kind, times):
    u = times / times[-1]
    burst = pulse(u, .08, .23, .27, .39)
    coast = pulse(u, .27, .42, .50, .61)
    boost = pulse(u, .53, .64, .68, .75)
    turn = np.deg2rad(19) * pulse(u, .42, .73, 1., 1.1)
    amplitude = .72 + .26 * burst - .56 * coast + .25 * boost
    tempo = .90 + .29 * burst - .34 * coast + .20 * boost
    speed = curve(u, [(0,.26),(.09,.30),(.27,.57),(.43,.34),(.53,.22),(.66,.42),(.84,.32),(1,.26)])
    pitch = np.zeros_like(u)
    braking = np.zeros_like(u)
    marks = [[0, "巡游"], [.08, "摆尾提速"], [.29, "滑行"], [.53, "补拍与缓转"]]
    if kind == "brake":
        settle = pulse(u,.48,.68,.81,.93)
        braking = pulse(u,.48,.60,.68,.80)
        amplitude = .70 + .26 * burst - .53 * settle
        tempo = .88 + .27 * burst - .35 * settle
        speed = curve(u, [(0,.24),(.27,.51),(.48,.36),(.69,0),(.81,0),(.95,.40),(1,.35)])
        turn = np.deg2rad(9) * pulse(u,.13,.47,1.,1.1)
        marks = [[0, "巡游"], [.08, "摆尾提速"], [.48, "展鳍减速"], [.69, "短暂停位"], [.81, "重新起游"]]
    elif kind == "dive":
        angle = curve(u, [(0,0),(.21,-10),(.42,-6),(.53,0),(.73,9),(.91,5),(1,0)])
        pitch = np.deg2rad(angle)
        turn *= .45
        marks = [[0, "上下尾拍"], [.15, "下潜"], [.32, "减少尾拍并滑行"], [.53, "补拍上升"], [.91, "恢复水平"]]
    return amplitude, tempo, speed, turn, pitch, braking, marks


def reduce_gait(tracks, phases, amplitude):
    native = sample_swim(tracks, phases)
    pose = {}
    for node, prop, _, _, keys in tracks:
        values = native[node, prop]
        if prop == "rotation":
            neutral = Rotation.from_quat(keys[:-1]).mean()
            relative = (neutral.inv() * Rotation.from_quat(values)).as_rotvec()
            pose[node, prop] = (neutral * Rotation.from_rotvec(relative * amplitude[:, None])).as_quat()
        else:
            neutral = keys[:-1].mean(axis=0)
            pose[node, prop] = neutral + (values - neutral) * amplitude[:, None]
    return pose


def spread_fins(source, pose, world, parents, fore, braking):
    by_name = {node.get("name"): i for i, node in enumerate(source["nodes"])}
    spread = []
    for side, sign in (("L", -1.), ("R", 1.)):
        joint, tip = (by_name[f"Bone_{side}_fin_{i:02}"] for i in (1, 2))
        outward = sign * unit(np.cross(fore, UP))
        ray = unit(world[tip][:, :3, 3] - world[joint][:, :3, 3])
        # Rotate toward the flank, using the native fin ray and its own parent basis.
        align = np.arccos(np.clip(np.sum(ray * outward, axis=1), -1, 1))
        axis_world = unit(np.cross(ray, outward))
        parent_basis = world[parents[joint]][:, :3, :3]
        axis_local = unit(np.linalg.solve(parent_basis, axis_world[..., None])[..., 0])
        angle = np.minimum(align * .45, np.deg2rad(20)) * braking
        correction = Rotation.from_rotvec(angle[:, None] * axis_local)
        key = (joint, "rotation")
        pose[key] = (correction * Rotation.from_quat(pose[key])).as_quat()
        spread.append([source["nodes"][joint]["name"], float(np.degrees(angle.max()))])
    return spread


def check_fin_spread(source, before, after, fore, braking):
    by_name = {node.get("name"): i for i, node in enumerate(source["nodes"])}
    frame = int(np.argmax(braking))
    flank = unit(np.cross(fore[frame], UP))
    result = []
    for side, sign in (("L", -1.), ("R", 1.)):
        joint, tip = (by_name[f"Bone_{side}_fin_{i:02}"] for i in (1, 2))
        dot = []
        for pose in (before, after):
            ray = unit(pose[tip][frame, :3, 3] - pose[joint][frame, :3, 3])
            dot.append(float(ray @ flank * sign))
        assert dot[1] - dot[0] > .10
        result.append([side, *dot])
    return result


def bake(raw, kind):
    source, native = read_glb(raw)
    _, period, tracks = original_gait(source, native)
    rig = {}
    defaults, parents, spine, _, rear, length = get_rig(source, native, rig)
    times = np.linspace(0, period * 6, 481)
    amplitude, tempo, speed, yaw, pitch, braking, marks = plan(kind, times)
    phases = np.mod(integrate_samples(tempo, times[-1]), period)
    pose = reduce_gait(tracks, phases, amplitude)
    world = pose_world(pose, parents, defaults, len(times))
    style = "cetacean" if kind == "dive" else "fish"
    midline, fore, _, swing = swimming_wave(world, spine, rear, times, style)
    spread = []
    fin_alignment = []
    if kind == "brake":
        before = world
        spread = spread_fins(source, pose, world, parents, fore, braking)
        world = pose_world(pose, parents, defaults, len(times))
        fin_alignment = check_fin_spread(source, before, world, fore, braking)

    flat_fore = fore.copy()
    flat_fore[:, 1] = 0
    flat_fore = unit(flat_fore)
    attitude = Rotation.from_rotvec(yaw[:, None] * UP)
    # Pitch about the actual model's side axis. Leave the native vertical tail swing in place.
    attitude = attitude * Rotation.from_rotvec(pitch[:, None] * unit(np.cross(flat_fore, UP)))
    forward = attitude.apply(flat_fore)
    if kind != "dive":
        forward[:, 1] = 0
    forward = unit(forward)
    course = forward.copy()
    gain = 1 - np.exp(-(times[1] - times[0]) / .034)
    for i in range(1, len(times)):
        course[i] = unit(course[i - 1] + gain * (forward[i] - course[i - 1]))

    # Tail effort ripples through the velocity envelope after the stroke.
    effort = np.abs(swing)
    for i in range(1, len(times)):
        effort[i] = .83 * effort[i - 1] + .17 * effort[i]
    velocity = length * speed * (1 + .12 * effort * amplitude)
    weights = np.exp(-.5 * ((np.linspace(0, 1, len(spine)) - .28) / .28) ** 2)
    shoulder = np.einsum("tnd,n->td", midline, weights / weights.sum())
    path = shoulder[0] + integrate_samples(course * velocity[:, None], times[-1])
    translation = path - attitude.apply(shoulder)

    doc = copy.deepcopy(source)
    binary = bytearray(native)
    scene = doc["scenes"][doc.get("scene", 0)]
    root = len(doc["nodes"])
    doc["nodes"].append({"name": "CustomCruiseRoot", "children": scene["nodes"]})
    scene["nodes"] = [root]
    doc["asset"].setdefault("extras", {})["customMotion"] = "Ace Fishing gallery swim pilot"
    inputs = add_accessor(doc, binary, times, "SCALAR", limits=True)
    channels, samplers = [], []
    for (node, prop), values in pose.items():
        index = add_accessor(doc, binary, values, "VEC4" if prop == "rotation" else "VEC3")
        channels.append({"sampler": len(samplers), "target": {"node": node, "path": prop}})
        samplers.append({"input": inputs, "output": index, "interpolation": "LINEAR"})
    append_turn(doc, binary, root, channels, samplers, inputs, MOTION, attitude.as_quat(), translation)
    doc["buffers"][0]["byteLength"] = len(binary)
    result = write_glb(doc, binary)

    reread, actual = read_glb(result)
    assert reread["animations"][:-1] == source["animations"]
    assert reread["nodes"][:-1] == source["nodes"] and actual[:len(native)] == native
    _, _, _, saved_times, saved_movement = next(
        row for row in track_data(reread, actual, reread["animations"][-1])
        if row[:2] == (root, "translation")
    )
    assert np.allclose(saved_times, times, atol=1e-6)
    assert np.allclose(saved_movement, translation, atol=1e-6)
    new_world = pose_world(
        sample_swim(list(track_data(reread, actual, reread["animations"][-1])), times),
        dict(parents) | {i: root for i in source["scenes"][source.get("scene", 0)]["nodes"]},
        [list(group) + [value] for group, value in zip(defaults, ([0,0,0],[0,0,0,1],[1,1,1]))],
        len(times),
    )
    saved_midline = np.stack([new_world[i][:, :3, 3] for i in spine], axis=1)
    saved_path = np.einsum("tnd,n->td", saved_midline, weights / weights.sum())
    assert np.allclose(saved_path, path, atol=2e-6)
    used = velocity > .02 * length
    direction = unit(np.gradient(saved_path, times, axis=0)[used])
    heading_error = np.degrees(np.arccos(np.clip(np.sum(forward[used] * direction, axis=1), -1, 1))).max()
    assert heading_error < 6
    assert np.ptp(path[:, 1]) > .08 * length if kind == "dive" else np.ptp(path[:, 1]) < 1e-8
    if kind == "brake":
        assert np.max(velocity[(times / times[-1] >= .70) & (times / times[-1] <= .80)]) < .001
    # Evaluate geometry on the serialized animation, including the rigged fins.
    native_world = pose_world(sample_swim(tracks, np.linspace(0, period, 81)), parents, defaults, 81)
    native_box = sampled_bounds(mesh_bounds(source, native, native_world))
    box = sampled_bounds(mesh_bounds(reread, actual, new_world))
    profile = {
        "duration": float(times[-1]), "bounds": box, "nativeBounds": native_box,
        "phases": marks, "bodyLength": length, "spine": rig["spineNodes"],
        "distanceBodyLengths": float(np.linalg.norm(np.diff(path, axis=0), axis=1).sum()/length),
        "depthBodyLengths": float(np.ptp(path[:, 1])/length),
        "maxSlipDeg": float(heading_error), "peakSpeedBodyLengthsSec": float(velocity.max()/length),
        "finSpreadDeg": spread, "finLateralAlignment": fin_alignment,
        "nativeSha256": hashlib.sha256(raw).hexdigest(),
        "sampleSha256": hashlib.sha256(result).hexdigest(),
    }
    return result, profile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", required=True, type=Path)
    options = parser.parse_args()
    catalog = {row["name"]: row["cn"] for row in json.loads((PACK / "catalog.json").read_text("utf-8"))}
    OUT.mkdir(exist_ok=True)
    options.log.mkdir(parents=True, exist_ok=True)
    rows = []
    for fish, (title, kind) in SHOTS.items():
        raw = (PACK / "fish" / (fish + ".glb")).read_bytes()
        sample, profile = bake(raw, kind)
        target = OUT / (fish + ".glb")
        if target.exists():
            (options.log / (fish + ".before.glb")).write_bytes(target.read_bytes())
        pending = target.with_suffix(".tmp")
        pending.write_bytes(sample)
        assert pending.read_bytes() == sample
        pending.replace(target)
        rows.append({"id": fish, "name": catalog[fish], "title": title, **profile})
        print(fish, catalog[fish], {key: profile[key] for key in ("maxSlipDeg", "depthBodyLengths", "finSpreadDeg")}, flush=True)
    data = json.dumps({"animation": MOTION, "models": rows}, ensure_ascii=False, indent=2) + "\n"
    manifest = OUT / "index.json"
    pending = manifest.with_suffix(".tmp")
    pending.write_text(data, encoding="utf-8")
    pending.replace(manifest)
    (options.log / "motion_metrics.json").write_text(data, encoding="utf-8")


if __name__ == "__main__":
    main()

