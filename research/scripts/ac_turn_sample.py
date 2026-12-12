"""Audit catalogue clips and bake custom turning clips for the original ZebraDanio rig."""
from collections import Counter, defaultdict
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import sys

import numpy as np
from _ac_motion_bounds import array, bounds, interpolate, local_matrices

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parents[1]
PACK = BASE / "packs/acefishing"
LOG = Path("D:/GameRip/acefishing/logs/turn_20261115")
MODEL = "feb_fi_0309_01"
TURN_NAMES = ("custom_turn_left", "custom_turn_right")


def read_glb(raw):
    size, kind = struct.unpack_from("<I4s", raw, 12)
    assert kind == b"JSON" and raw[:4] == b"glTF"
    assert struct.unpack_from("<4s", raw, 24 + size)[0] == b"BIN\x00"
    return json.loads(raw[20:20 + size]), raw[28 + size:]


def write_glb(document, binary):
    body = json.dumps(document, separators=(",", ":")).encode()
    body += b" " * (-len(body) % 4)
    return (struct.pack("<4sII", b"glTF", 2, 28 + len(body) + len(binary)) +
            struct.pack("<I4s", len(body), b"JSON") + body +
            struct.pack("<I4s", len(binary), b"BIN\x00") + binary)


def track_data(document, binary, animation):
    for channel in animation["channels"]:
        sampler = animation["samplers"][channel["sampler"]]
        target = channel["target"]
        yield (target["node"], target["path"], sampler.get("interpolation", "LINEAR"),
               array(document, binary, sampler["input"]).ravel(),
               array(document, binary, sampler["output"]))


def audit_library():
    catalog = json.loads((PACK / "catalog.json").read_text("utf-8"))
    signatures = defaultdict(list)
    track_sets = Counter()
    turn_names = []
    total = 0
    for row in catalog:
        model = row["name"]
        rosters = read_glb((PACK / "fish" / (model + ".glb")).read_bytes())
        document, binary = rosters
        animations = document.get("animations", [])
        total += len(animations)
        track_sets.update([tuple(sorted(a["name"] for a in animations))])
        for animation in animations:
            name = animation.get("name", "")
            if re.search(r"turn|yaw|bank|steer|left|right|rotate", name, re.I):
                turn_names.append([model, name])
            if name.lower() != "ani_swim":
                continue
            items = []
            for node, prop, mode, time, value in track_data(document, binary, animation):
                # Compare exact exported key data for each target, independent of GLB layout.
                node_name = document["nodes"][node]["name"]
                if node_name.lower().startswith("feb_fi_"):
                    node_name = "(fish prefab root)"
                items.append((node_name, prop, mode, time.astype("<f4").tobytes(),
                              value.astype("<f4").tobytes()))
            digest = hashlib.sha256()
            for node, prop, mode, time, values in sorted(items):
                for piece in [node.encode(), prop.encode(), mode.encode(), time, values]:
                    digest.update(struct.pack("<I", len(piece)))
                    digest.update(piece)
            signatures[digest.hexdigest()].append(model)
    repeats = sorted((v for v in signatures.values() if len(v) > 1), key=lambda g: (-len(g), g[0]))
    report = {
        "models": len(catalog), "exportedClips": total,
        "rosters": [{"names": list(k), "models": n} for k, n in track_sets.most_common()],
        "turnLikeNames": turn_names,
        "swimModels": sum(map(len, signatures.values())), "exactSwimSignatures": len(signatures),
        "repeatedSwimGroups": len(repeats), "modelsInRepeatedGroups": sum(map(len, repeats)),
        "largestRepeatedGroups": repeats[:8], "swimGroupsBySignature": signatures,
        "scope": "Exact exported sampler data and target names with prefab root name normalized. "
                 "Equal keys do not prove the original asset object is shared. Different keys can still share a gait."
    }
    (LOG / "library_audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps({k: v for k, v in report.items() if k not in ("swimGroupsBySignature", "rosters")},
                     ensure_ascii=False), flush=True)


def axis_angle(axis, angle):
    angle = np.asarray(angle)
    vector = np.sin(angle[..., None] / 2) * axis
    return np.concatenate((vector, np.cos(angle[..., None] / 2)), axis=-1)


def hierarchy(nodes):
    parents = {j: i for i, n in enumerate(nodes) for j in n.get("children", [])}
    return parents


def smooth01(x):
    x = np.clip(x, 0, 1)
    return x ** 3 * (10 + x * (-15 + 6 * x))


def pulse(u, start, peak, release, end):
    return smooth01((u - start) / (peak - start)) * (1 - smooth01((u - release) / (end - release)))


def add_accessor(document, binary, values, kind, limits=False):
    values = np.asarray(values, dtype="<f4")
    assert np.isfinite(values).all()
    buffer_view = len(document["bufferViews"])
    document["bufferViews"].append({"buffer": 0, "byteOffset": len(binary), "byteLength": values.nbytes})
    binary.extend(values.tobytes())
    index = len(document["accessors"])
    accessor = {"bufferView": buffer_view, "componentType": 5126, "count": len(values), "type": kind}
    if limits:
        accessor.update(min=[float(values.min())], max=[float(values.max())])
    document["accessors"].append(accessor)
    return index


def pose_world(pose, parents, defaults, count):
    properties = ("translation", "rotation", "scale")
    values = [np.stack([np.broadcast_to(pose.get((i, prop), row), (count, len(row)))
                        for i, row in enumerate(default)], axis=1)
              for prop, default in zip(properties, defaults)]
    local = local_matrices(*values)
    world = {}
    def transform(node):
        if node not in world:
            parent = parents.get(node)
            world[node] = local[:, node] if parent is None else transform(parent) @ local[:, node]
        return world[node]
    for index in range(local.shape[1]):
        transform(index)
    return world


def sample_swim(tracks, phase):
    result = {}
    for node, prop, mode, times, values in tracks:
        assert mode == "LINEAR"
        result[node, prop] = interpolate(times, values, phase, prop == "rotation")
    return result


def integrate_samples(values, seconds):
    steps = (values[:-1] + values[1:]) * (.5 * seconds / (len(values) - 1))
    return np.concatenate((np.zeros_like(values[:1]), np.cumsum(steps, axis=0)))


def two_native_cycles(tracks, duration, document, binary):
    """Reuse each local key and interpolant. The original cycle closes at the seam."""
    channels, samplers, looped = [], [], []
    for node, prop, interpolation, time, values in tracks:
        assert interpolation == "LINEAR" and time[0] == 0 and time[-1] == duration
        assert np.allclose(values[0], values[-1], atol=2e-7)
        loop_time = np.concatenate((time, duration + time[1:]))
        loop_value = np.concatenate((values, values[1:]))
        time_idx = add_accessor(document, binary, loop_time, "SCALAR", limits=True)
        value_idx = add_accessor(document, binary, loop_value, "VEC4" if prop == "rotation" else "VEC3")
        channels.append({"sampler": len(samplers), "target": {"node": node, "path": prop}})
        samplers.append({"input": time_idx, "output": value_idx, "interpolation": interpolation})
        looped.append((node, prop, interpolation, loop_time, loop_value))
    return channels, samplers, looped


def bake_turn(source, original_binary, sample_dir):
    document = copy.deepcopy(source)
    binary = bytearray(original_binary)
    assert len(binary) % 4 == 0
    nodes = document["nodes"]
    rest = bounds(source, original_binary)
    swim = next(a for a in source["animations"] if a["name"] == "ani_swim")
    tracks = list(track_data(source, original_binary, swim))
    duration = max(times[-1] for _, _, _, times, _ in tracks)
    assert duration > 0.5
    bone = {n["name"]: i for i, n in enumerate(nodes) if n["name"].startswith("Bone_")}
    parents = hierarchy(nodes)
    qrest = np.array([n.get("rotation", [0, 0, 0, 1]) for n in nodes])
    trest = np.array([n.get("translation", [0, 0, 0]) for n in nodes])
    srest = np.array([n.get("scale", [1, 1, 1]) for n in nodes])
    assert not any("matrix" in n for n in nodes)
    mats = local_matrices(trest[None, ...], qrest[None, ...], srest[None, ...])[0]

    def world_matrix(n):
        return world_matrix(parents[n]) @ mats[n] if n in parents else mats[n]

    # Take the forward axis and approximate body length from the supplied rig and mesh.
    head = world_matrix(bone["Bone_head"])[:3, 3]
    tail = world_matrix(bone["Bone_spine_04"])[:3, 3]
    forward = head - tail
    forward[1] = 0
    forward /= np.linalg.norm(forward)
    up = np.array([0., 1., 0.])
    length = float(np.dot(np.abs(forward), np.subtract(rest["max"], rest["min"])))
    spine = [bone["Bone_spine_%02d" % i] for i in range(1, 5)]
    defaults = (trest, qrest, srest)
    gait_channels, gait_samplers, gait_tracks = two_native_cycles(tracks, duration, document, binary)
    seconds = float(duration) * 2
    ts = np.linspace(0, seconds, math.ceil(seconds * 90) + 1)
    u = ts / seconds
    world = pose_world(sample_swim(gait_tracks, ts), parents, defaults, len(ts))
    body = np.stack([world[n][:, :3, 3] for n in spine], axis=1)
    center = np.einsum("tnd,n->td", body, [.26, .40, .25, .09])
    forebody = body[:, 0] - body[:, 1]
    forebody[:, 1] = 0
    forebody /= np.linalg.norm(forebody, axis=1, keepdims=True)
    tail_axis = world[spine[-1]][:, :3, 0].copy()
    tail_axis[:, 1] = 0
    tail_yaw = np.unwrap(np.arctan2(np.cross(forebody, tail_axis)[:, 1],
                                    np.sum(forebody * tail_axis, axis=1)))
    swing = np.gradient(tail_yaw, ts)
    swing /= np.abs(swing).max()
    steering_envelope = pulse(u, .08, .27, .68, .89)
    speed = (.96 - .12 * pulse(u, .02, .11, .15, .27)
             + .19 * steering_envelope + .09 * np.abs(swing) * steering_envelope
             - .17 * smooth01((u - .75) / .25))
    time_index = add_accessor(document, binary, ts, "SCALAR", limits=True)

    # One wrapper moves the mesh and skeleton together. Original actions keep identity here.
    scene = document["scenes"][document.get("scene", 0)]
    root = len(nodes)
    nodes.append({"name": "CustomTurnRoot", "children": scene["nodes"]})
    scene["nodes"] = [root]
    result = {}
    for name, side in zip(TURN_NAMES, (1, -1)):
        # Distribute yaw across two tail cycles. A stroke on the turn side can
        # quicken steering, while the broad envelope prevents an on-axis spin.
        steering = steering_envelope * (.72 + .28 * np.maximum(0, -side * swing))
        integrated_yaw = integrate_samples(steering, seconds)
        yaw = side * np.deg2rad(90) * integrated_yaw / integrated_yaw[-1]
        rotation = axis_angle(up, yaw)
        root_matrices = local_matrices(np.zeros((len(ts), 1, 3)), rotation[:, None],
                                       np.ones((len(ts), 1, 3)))[:, 0, :3, :3]
        facing = (root_matrices @ forebody[:, :, None])[:, :, 0]
        course = facing.copy()
        dt = ts[1] - ts[0]
        for i in range(1, len(ts)):
            course[i] = course[i - 1] + (facing[i] - course[i - 1]) * (1 - np.exp(-dt / .023))
            course[i] /= np.linalg.norm(course[i])
        path = center[0] + integrate_samples(course * speed[:, None] * length, seconds)
        translation = path - (root_matrices @ center[:, :, None])[:, :, 0]
        slip = np.rad2deg(np.arccos(np.clip(np.sum(course * facing, axis=1), -1, 1)))
        assert speed.max() > 1.15 * speed[0] and speed[-1] < .85 * speed.max()
        assert np.rad2deg(np.abs(np.gradient(yaw, ts))).max() < 85
        assert slip.max() < 5
        midline = (root_matrices[:, None] @ body[..., None])[..., 0] + translation[:, None]

        animation = {"name": name, "extras": {"provenance": "Two original ani_swim cycles with a custom world path",
                                               "designRevision": "native-gait-wide-arc"},
                     "channels": list(gait_channels), "samplers": list(gait_samplers)}
        for prop, values in (("translation", translation), ("rotation", rotation)):
            index = add_accessor(document, binary, values, "VEC4" if prop == "rotation" else "VEC3")
            animation["channels"].append({"sampler": len(animation["samplers"]), "target": {"node": root, "path": prop}})
            animation["samplers"].append({"input": time_index, "output": index, "interpolation": "LINEAR"})
        document["animations"].append(animation)
        result[name] = {"bounds": bounds(document, binary, animation), "headingDegrees": side * 90,
                        "distanceBodyLengths": float(np.linalg.norm(np.diff(path, axis=0), axis=-1).sum() / length),
                        "initialForward": facing[0].tolist(), "startWorld": path[0].tolist(),
                        "endWorld": path[-1].tolist(), "pathXZ": path[:, [0, 2]].round(6).tolist(),
                        "midlineXZ": midline[:, :, [0, 2]].round(6).tolist(),
                        "motionChecks": {"tangentSlipMaxDegrees": float(slip.max()),
                            "speedInitialBodyLengthsPerSec": float(speed[0]),
                            "speedMinBodyLengthsPerSec": float(speed.min()),
                            "speedPeakBodyLengthsPerSec": float(speed.max()),
                            "peakSpeedPhase": float(u[speed.argmax()]),
                            "speedEndBodyLengthsPerSec": float(speed[-1]),
                            "maxRootYawRateDegreesPerSec": float(np.rad2deg(np.abs(np.gradient(yaw, ts))).max()),
                            "peakTurnPhase": float(u[steering.argmax()])}}

    document["buffers"][0]["byteLength"] = len(binary)
    document["asset"].setdefault("extras", {})["customMotion"] = "ZebraDanio left and right turns"
    raw = write_glb(document, binary)
    output = sample_dir / "斑马鱼_自制左右转.glb"
    if output.exists() and output.read_bytes() != raw:
        old = output.read_bytes()
        backup = LOG / ("turn_" + hashlib.sha256(old).hexdigest()[:12] + ".glb")
        if not backup.exists():
            backup.write_bytes(old)
    output.write_bytes(raw)
    saved = output.read_bytes()
    written, saved_bin = read_glb(saved)
    assert saved == raw and saved_bin.startswith(original_binary)
    assert written["animations"][:-2] == source["animations"]
    for field in ("materials", "meshes", "skins", "images", "textures"):
        assert written.get(field) == source.get(field), field
    assert written["nodes"][:-1] == source["nodes"]
    left, right = result.values()
    direction = np.cross(up, left["initialForward"])
    start = np.array(left["startWorld"])
    left_end = np.array(left["endWorld"]) - start
    right_end = np.array(right["endWorld"]) - start
    assert np.dot(left_end, direction) > 0 > np.dot(right_end, direction)
    assert all(np.linalg.norm(end) > .65 * length for end in (left_end, right_end))
    result["ani_swim"] = {"bounds": bounds(document, binary, swim)}
    return {"sourceModel": MODEL, "sourceClip": "ani_swim", "duration": seconds,
            "sha256": hashlib.sha256(raw).hexdigest(), "originalClips": [a["name"] for a in source["animations"]],
            "customClips": list(TURN_NAMES), "clips": result,
            "size": len(raw), "revision": "native-gait-wide-arc", "nativeCycleSeconds": float(duration),
            "originalPoseCycles": 2, "seams": "two exact native local track cycles with their original key times"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--audit-only", action="store_true")
    mode.add_argument("--sample-only", action="store_true")
    args = parser.parse_args()
    LOG.mkdir(parents=True, exist_ok=True)
    if not args.sample_only:
        audit_library()
    if args.audit_only:
        return
    sample_dir = PACK / "turn-sample"
    sample_dir.mkdir(exist_ok=True)
    source_path = PACK / "fish" / (MODEL + ".glb")
    raw = source_path.read_bytes()
    result = bake_turn(*read_glb(raw), sample_dir)
    result["sourceSha256"] = hashlib.sha256(raw).hexdigest()
    assert raw == source_path.read_bytes()
    (sample_dir / "sample.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "clips"}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
