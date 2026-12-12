"""Fit source-gait wide turns to compatible Ace Fishing rigs and record every decision."""
import argparse
from collections import Counter
import copy
import hashlib
import json
from pathlib import Path
import re
import sys

import numpy as np
from ac_turn_sample import (
    LOG, MODEL, PACK, TURN_NAMES, add_accessor, array, axis_angle, hierarchy, integrate_samples,
    local_matrices, pose_world, pulse, read_glb, sample_swim, smooth01, track_data, write_glb,
)

OUT = PACK / "turn-sample/library"
AUDIT = LOG / "library"
SPINE = re.compile(r"^(?:bone[ _-]*)?spine[ _-]*(\d+)$", re.I)
SPECIAL = [
    ("upright", r"海马|海龙|草海龙|seahorse|sea[ _-]?horse|seadragon"),
    ("paired_fins", r"鳐|魟|鲼|stingray|manta[ _-]?ray|skate|guitarfish|sawfish"),
    ("flatfish", r"比目鱼|鲽|鳎|flounder|halibut|flatfish|tonguesole"),
    ("other_locomotion", r"蝾螈|龟|鳄|鱿鱼|章鱼|水母|海星|axolotl|salamander|turtle|crocodile|squid|octopus|tentacle"),
    ("long_body", r"鳗|黄鳝|moray|electric[ _-]?eel|garden[ _-]?eel"),
    ("non_fish", r"罐头|洋酒瓶|玩具熊|旅行箱|水壶|珍珠贝壳|rudolph|santaclaus"),
]
GUIDE = {
    "upright": "保留竖直姿态与卷尾，单独规划航向",
    "paired_fins": "按左右翼鳍的动作节奏制作转向",
    "flatfish": "按侧卧体轴与贴底运动制作",
    "other_locomotion": "按四肢、腕足或其他推进结构单独处理",
    "long_body": "沿更长的躯干分配转弯曲率，单独核对",
    "non_fish": "非本轮鱼类动作对象",
    "fx": "独立预览需先验证特效挂点随转向",
    "missing_swim": "缺可用原版游动片段",
    "rig": "手工标定身体前后轴及骨链",
    "loop": "先核对循环接缝或原动作的时序",
    "root_motion": "需单独处理原游动的位移或推进",
    "timing": "按原动作节奏单独设计转向时长",
    "motion": "转向轨迹未通过自动核验，需单独打磨",
    "readback": "生成文件未通过回读核验",
}


class Deferred(Exception):
    def __init__(self, reason, detail):
        super().__init__(detail)
        self.reason, self.detail = reason, detail


def require(condition, reason, detail):
    if not condition:
        raise Deferred(reason, detail)


def get_rig(document, binary, record, max_spines=7, *, landmarks=None, calibration=None):
    nodes = document["nodes"]
    names = [n.get("name", "") for n in nodes]
    props = ("translation", "rotation", "scale")
    values = ([0, 0, 0], [0, 0, 0, 1], [1, 1, 1])
    defaults = tuple(np.asarray([node.get(k, v) for node in nodes]) for k, v in zip(props, values))
    landmarks = landmarks or {}
    if "chain" in landmarks:
        require(all(names.count(name) == 1 for name in landmarks["chain"]), "rig", "calibrated chain names are absent or ambiguous")
        named = [(index, names.index(name)) for index, name in enumerate(landmarks["chain"], 1)]
    else:
        named = sorted((int(m[1]), i) for i, name in enumerate(names) if (m := SPINE.fullmatch(name)))
    if len(named) > max_spines:
        raise Deferred("long_body", f"{len(named)} named spine joints")
    minimum = 2 if landmarks.get("short_chain") else 3
    require(minimum <= len(named) <= max_spines, "rig", f"{len(named)} unambiguous numbered spine joints")
    require([n for n, _ in named] == list(range(1, len(named) + 1)), "rig", "nonconsecutive spine numbering")
    spine = [i for _, i in named]
    parents = hierarchy(nodes)
    require(all(parents.get(b) == a for a, b in zip(spine, spine[1:])), "rig", "numbered chain is reversed or noncontiguous")
    heads = [i for i, name in enumerate(names) if re.fullmatch(r"(?:bone[ _-]+)?head(?:[ _-]+01)?", name, re.I)]
    if landmarks.get("head_from_mesh"):
        require(not heads, "rig", "expected a rig without a separate head marker")
        heads = [spine[0]]
    require(len(heads) == 1, "rig", "head marker missing or ambiguous")
    require(not any("matrix" in node for node in nodes), "rig", "static matrix outside supported TRS")
    mesh_nodes = [node for node in nodes if "mesh" in node]
    require(bool(mesh_nodes) and all("skin" in node for node in mesh_nodes), "rig", "unskinned or mixed mesh")
    joint_ids = {j for node in mesh_nodes for j in document["skins"][node["skin"]]["joints"]}
    visible_spine = spine[1:] if landmarks.get("unweighted_parent") else spine
    require(set(visible_spine).issubset(joint_ids), "rig", "spine is outside displayed mesh skin")

    rest = pose_world(calibration or {}, parents, defaults, 1)
    marks = np.stack([rest[i][0, :3, 3] for i in spine])
    chord = marks[0] - marks[-1]
    require(np.linalg.norm(chord) > 1e-5, "rig", "collapsed spine")
    require(abs(chord[1]) / np.linalg.norm(chord) < .57, "rig", "upright or steeply angled body")
    heading = chord.copy()
    heading[1] = 0
    heading /= np.linalg.norm(heading)
    links = marks[:-1] - marks[1:]
    require(np.min(links @ heading) > .014 * np.linalg.norm(chord), "rig", "nonmonotone numbered spine")
    require(np.dot(rest[heads[0]][0, :3, 3] - marks[1], heading) > .03 * np.linalg.norm(chord),
            "rig", "the head does not confirm the front of the numbered chain")
    # Determine which local tail axis points into the body in this rig.
    tail_axis = np.linalg.solve(rest[spine[-1]][0, :3, :3], links[-1])
    tail_axis /= np.linalg.norm(tail_axis)
    static = mesh_bounds(document, binary, rest)
    length = float(np.abs(heading) @ (static["max"][0] - static["min"][0]))
    if landmarks.get("head_from_mesh"):
        nose = max(float(np.max(vertices[0] @ heading)) for _, vertices in skinned_sections(document, binary, rest))
        require(0 <= nose - float(marks[0] @ heading) < .32 * length,
                "rig", "leading spine landmark does not lie near the visible head")
        record["headMarkerOrigin"] = "leading spine confirmed against the skinned outline"
    if calibration:
        record["calibrationPose"] = "source ani_swim at time zero"
    coverage = np.linalg.norm(chord) / length
    if landmarks.get("short_chain"):
        record["spineCoverage"] = float(coverage)
    require((.12 if landmarks.get("short_chain") else .25) <= coverage <= 1.05,
            "rig", "spine does not cover a usable part of the visible fish")
    record["spineNodes"] = [names[i] for i in spine]
    record["headNode"] = names[heads[0]]
    record["bodyLength"] = length
    return defaults, parents, spine, heading, tail_axis, length


def skinned_sections(document, binary, world):
    for node in document["nodes"]:
        if "mesh" not in node:
            continue
        skin = document["skins"][node["skin"]]
        inverse = array(document, binary, skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
        matrices = np.stack([world[i] for i in skin["joints"]], axis=1) @ inverse
        for section in document["meshes"][node["mesh"]]["primitives"]:
            attr = section["attributes"]
            pos = array(document, binary, attr["POSITION"])
            joints = array(document, binary, attr["JOINTS_0"]).astype(int)
            weights = array(document, binary, attr["WEIGHTS_0"])
            require(np.min(weights.sum(axis=1)) > 0, "rig", "mesh contains unweighted vertices")
            weights /= weights.sum(axis=1, keepdims=True)
            posed = np.zeros((len(matrices), len(pos), 3))
            for slot in range(weights.shape[1]):
                joint = np.where(weights[:, slot] > 0, joints[:, slot], 0)
                w = matrices[:, joint]
                posed += (np.einsum("tvij,vj->tvi", w[:, :, :3, :3], pos) + w[:, :, :3, 3]) * weights[None, :, slot, None]
            require(np.isfinite(posed).all(), "rig", "non-finite mesh deformation")
            yield section, posed


def mesh_bounds(document, binary, world):
    low, high = [], []
    for _, posed in skinned_sections(document, binary, world):
        low.append(posed.min(axis=1))
        high.append(posed.max(axis=1))
    return {"min": np.min(low, axis=0), "max": np.max(high, axis=0)}


def sampled_bounds(box, rotation=None, translation=None):
    low, high = box["min"], box["max"]
    if rotation is not None:
        options = np.array([[x, y, z] for x in range(2) for y in range(2) for z in range(2)], dtype=bool)
        corners = np.where(options[None], high[:, None], low[:, None])
        points = np.einsum("tij,tkj->tki", rotation, corners) + translation[:, None]
        low, high = points.min(axis=(0, 1)), points.max(axis=(0, 1))
    else:
        low, high = low.min(axis=0), high.max(axis=0)
    return {"min": low.round(7).tolist(), "max": high.round(7).tolist(),
            "center": ((low + high) / 2).round(7).tolist(), "radius": float(np.linalg.norm(high - low) / 2)}


def original_gait(source, binary):
    swimming = [c for c in source.get("animations", []) if c["name"].lower() == "ani_swim"]
    require(len(swimming) == 1, "missing_swim", "one unambiguous ani_swim is required")
    tracks = list(track_data(source, binary, swimming[0]))
    keys = [(node, prop) for node, prop, _, _, _ in tracks]
    require(len(keys) == len(set(keys)) and all(prop in {"scale", "translation", "rotation"} for _, prop in keys),
            "loop", "unsupported or repeated source channels")
    require(bool(tracks), "loop", "no native keys")
    duration = float(max(row[3][-1] for row in tracks))
    require(1.0 <= duration <= 2.5, "timing", f"native cycle {duration:.3f} seconds")
    for _, prop, mode, time, values in tracks:
        require(mode == "LINEAR" and time[0] == 0 and time[-1] == duration
                and np.isfinite(values).all() and np.all(np.diff(time) > 0),
                "loop", "nonlinear tracks, invalid values or unequal source time ranges")
        start, end = values[0], values[-1]
        if prop == "rotation" and np.dot(start, end) < 0:
            end = -end
        tolerance = 5e-5 if prop == "translation" else 3e-4
        require(np.allclose(start, end, rtol=0, atol=tolerance), "loop", f"open {prop} channel at native seam")
    return swimming[0]["name"], duration, tracks


def repeat_gait(tracks, duration, cycles):
    for node, prop, mode, time, values in tracks:
        times = np.concatenate([time] + [cycle * duration + time[1:] for cycle in range(1, cycles)])
        loop = np.concatenate([values] + [values[1:]] * (cycles - 1))
        yield node, prop, mode, times, loop


def add_gait(tracks, duration, document, binary, cycles=2):
    channels, samplers = [], []
    for node, prop, mode, times, loop in repeat_gait(tracks, duration, cycles):
        inputs = add_accessor(document, binary, times, "SCALAR", limits=True)
        outputs = add_accessor(document, binary, loop, "VEC4" if prop == "rotation" else "VEC3")
        channels.append({"sampler": len(samplers), "target": {"node": node, "path": prop}})
        samplers.append({"input": inputs, "output": outputs, "interpolation": mode})
    return channels, samplers


def bake_fish(raw, row, record):
    source, old_bin = read_glb(raw)
    swim_name, cycle, tracks = original_gait(source, old_bin)
    defaults, parents, spine, axis, tail_axis, length = get_rig(source, old_bin, record)
    times = np.linspace(0, 2 * cycle, 121)
    phases = times / times[-1]
    gait = pose_world(sample_swim(tracks, np.mod(times, cycle)), parents, defaults, len(times))
    backbone = np.stack([gait[i][:, :3, 3] for i in spine], axis=1)
    progress = np.linspace(0, 1, len(spine))
    weights = np.exp(-.5 * ((progress - .34) / .28) ** 2)
    center = np.einsum("tnd,n->td", backbone, weights / weights.sum())
    center_span = np.linalg.norm(np.ptp(center, axis=0)) / length
    require(center_span < .30, "root_motion", f"native torso span {center_span:.3f} body lengths")
    front = backbone[:, 0] - backbone[:, 1]
    front[:, 1] = 0
    require(np.min(np.linalg.norm(front, axis=1)) > .012 * length, "motion", "front segment folds vertically")
    front /= np.linalg.norm(front, axis=1, keepdims=True)
    require(np.min(front @ axis) > .78, "root_motion", "native forebody swings more than 39 degrees from its rest axis")
    tail = gait[spine[-1]][:, :3, :3] @ tail_axis
    tail[:, 1] = 0
    up = np.array([0., 1., 0.])
    tail_angle = np.unwrap(np.arctan2(np.cross(front, tail)[:, 1], np.sum(front * tail, axis=1)))
    require(np.deg2rad(2.) < np.ptp(tail_angle) < np.deg2rad(110.), "motion", "weak or extreme tail sweep")
    swing = np.gradient(tail_angle, times)
    swing /= np.abs(swing).max()
    box = mesh_bounds(source, old_bin, gait)
    envelope = pulse(phases, .08, .27, .68, .89)
    speed = (.96 - .12 * pulse(phases, .02, .11, .15, .27) + .19 * envelope
             + .09 * np.abs(swing) * envelope - .17 * smooth01((phases - .75) / .25))
    # Similar path extent across models, even when their original beat durations differ.
    speed *= 2.6666667 / times[-1]
    document, binary = copy.deepcopy(source), bytearray(old_bin)
    channels, samplers = add_gait(tracks, cycle, document, binary)
    time_index = add_accessor(document, binary, times, "SCALAR", limits=True)
    scene = document["scenes"][document.get("scene", 0)]
    root = len(document["nodes"])
    document["nodes"].append({"name": "CustomTurnRoot", "children": scene["nodes"]})
    scene["nodes"] = [root]
    clips = {swim_name: {"bounds": sampled_bounds(box)}}
    for name, side in zip(TURN_NAMES, (1, -1)):
        turn = integrate_samples(envelope * (.72 + .28 * np.maximum(0, -side * swing)), times[-1])
        q = axis_angle(up, side * np.deg2rad(90) * turn / turn[-1])
        r = local_matrices(np.zeros((len(times), 1, 3)), q[:, None], np.ones((len(times), 1, 3)))[:, 0, :3, :3]
        facing = (r @ front[:, :, None])[:, :, 0]
        course = facing.copy()
        gain = 1 - np.exp(-(times[1] - times[0]) / .023)
        for i in range(1, len(times)):
            course[i] = course[i-1] + gain * (facing[i] - course[i-1])
            course[i] /= np.linalg.norm(course[i])
        path = center[0] + integrate_samples(course * speed[:, None] * length, times[-1])
        translation = path - (r @ center[:, :, None])[:, :, 0]
        velocity = np.gradient(path, times, axis=0)
        direction = velocity / np.linalg.norm(velocity, axis=1, keepdims=True)
        slip = np.rad2deg(np.arccos(np.clip(np.sum(facing * direction, axis=1), -1, 1)))
        heading = np.unwrap(np.arctan2(-facing[:, 0], -facing[:, 2]))
        turn_rate = np.rad2deg(np.max(np.abs(np.gradient(heading, times))))
        require(slip.max() < 5.0 and turn_rate < 145, "motion",
                f"{name}: max sideways heading {slip.max():.2f}°, yaw rate {turn_rate:.1f}°/s")
        lateral = float((path[-1] - path[0]) @ np.cross(up, facing[0]))
        require(side * lateral > length * .45, "motion", f"{name}: travel does not confirm requested side")
        animation = {"name": name, "extras": {"provenance": "Custom wide turn with two unedited native swim cycles"},
                     "channels": list(channels), "samplers": list(samplers)}
        for prop, values in (("translation", translation), ("rotation", q)):
            value_index = add_accessor(document, binary, values, "VEC3" if prop == "translation" else "VEC4")
            animation["channels"].append({"sampler": len(animation["samplers"]), "target": {"node": root, "path": prop}})
            animation["samplers"].append({"input": time_index, "output": value_index, "interpolation": "LINEAR"})
        document["animations"].append(animation)
        midline = np.einsum("tij,tkj->tki", r, backbone) + translation[:, None]
        clips[name] = {"bounds": sampled_bounds(box, r, translation), "headingDegrees": side * 90,
                       "startWorld": path[0].tolist(), "endWorld": path[-1].tolist(),
                       "pathXZ": path[:, [0, 2]].round(7).tolist(),
                       "midlineXZ": midline[:, :, [0, 2]].round(7).tolist()}
        record.setdefault("motion", {})[name] = {"maxSlipDeg": round(float(slip.max()), 3),
            "maxHeadingRateDegSec": round(float(turn_rate), 2), "sideDisplacementBodyLengths": round(lateral / length, 3)}
    document["buffers"][0]["byteLength"] = len(binary)
    document["asset"].setdefault("extras", {})["customMotion"] = "Ace Fishing wide-arc turn supplements"
    baked = write_glb(document, binary)
    verify(baked, source, old_bin, tracks, cycle, root)
    record.update(cycleSeconds=cycle, nativeTorsoSpan=round(float(center_span), 4), localTracks=len(tracks))
    return baked, {"sourceModel": row["name"], "sourceClip": swim_name, "duration": cycle * 2,
                   "revision": "native-gait-wide-arc-library", "clips": clips}


def verify(baked, source, old_bin, tracks, cycle, root):
    doc, binary = read_glb(baked)
    require(binary.startswith(old_bin) and doc["animations"][:-2] == source["animations"]
            and doc["nodes"][:-1] == source["nodes"], "readback", "source payload, nodes or actions changed")
    for key in ("meshes", "materials", "textures", "images", "skins"):
        require(doc.get(key) == source.get(key), "readback", f"{key} changed")
    for animation in doc["animations"][-2:]:
        local = [t for t in track_data(doc, binary, animation) if t[0] != root]
        require(len(local) == len(tracks), "readback", "source channel count changed")
        for old, new in zip(tracks, local):
            n = len(old[3])
            require(old[:3] == new[:3] and np.array_equal(new[3][:n], old[3])
                    and np.allclose(new[3][n:] - cycle, old[3][1:], atol=4e-7)
                    and np.array_equal(new[4][:n], old[4]) and np.array_equal(new[4][n:], old[4][1:]),
                    "readback", "local key values or cycle cadence changed")


def publish_glb(target, data):
    if target.exists():
        old = target.read_bytes()
        if old == data:
            return
        backup = AUDIT / "backup" / (target.stem + "_" + hashlib.sha256(old).hexdigest()[:12] + ".glb")
        backup.parent.mkdir(exist_ok=True)
        if not backup.exists():
            backup.write_bytes(old)
    tmp = target.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(target)
    assert target.read_bytes() == data, target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=None, help="Audit a prefix without publishing files")
    args = parser.parse_args()
    AUDIT.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    catalog = json.loads((PACK / "catalog.json").read_text("utf-8"))
    fx = {k.casefold() for k in json.loads((PACK / "fx.json").read_text("utf-8"))}
    report, entries, pending = [], [], []
    for row in catalog[:args.limit]:
        model = row["name"]
        item = {"model": model, "label": row["cn"], "mesh": row["mesh"]}
        try:
            if model == MODEL:
                item.update(status="reference", reason="existing checked prototype")
                report.append(item)
                continue
            if model.casefold() in fx:
                raise Deferred("fx", "listed in the original gallery's effect data")
            for kind, pattern in SPECIAL:
                if re.search(pattern, row["cn"] + " " + row["mesh"], re.I):
                    raise Deferred(kind, "catalog/mesh group selected for separate treatment")
            raw = (PACK / "fish" / (model + ".glb")).read_bytes()
            item["sourceSha256"] = hashlib.sha256(raw).hexdigest()
            baked, data = bake_fish(raw, row, item)
            digest = hashlib.sha256(baked).hexdigest()
            item.update(status="ready", resultSha256=digest, bytes=len(baked))
            if args.limit is None:
                publish_glb(OUT / (model + ".glb"), baked)
                (OUT / (model + ".json")).write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), "utf-8")
            entries.append({"id": model, "name": row["cn"], "swim": data["sourceClip"], "sha256": digest,
                            "duration": round(data["duration"], 4)})
        except Deferred as exc:
            item.update(status="deferred", reason=exc.reason, detail=exc.detail)
            pending.append({"id": model, "name": row["cn"], "reason": exc.reason})
        except (KeyError, ValueError, IndexError, np.linalg.LinAlgError) as exc:
            item.update(status="deferred", reason="rig", detail=f"{type(exc).__name__}: {exc}")
            pending.append({"id": model, "name": row["cn"], "reason": "rig"})
        report.append(item)
        if len(report) % 50 == 0:
            print(len(report), "scanned,", len(entries), "passed", flush=True)
    stats = dict(Counter(row.get("reason", "ready") for row in report))
    suffix = "pilot" if args.limit is not None else "full"
    (AUDIT / (suffix + "_audit.jsonl")).write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in report), "utf-8")
    overview = {"examined": len(report), "published": len(entries), "deferred": len(pending),
                "guide": GUIDE, "counts": stats, "models": entries, "pending": pending}
    if args.limit is None:
        (OUT / "index.json").write_text(json.dumps(overview, ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps({k: v for k, v in overview.items() if k not in {"models", "pending", "guide"}}, ensure_ascii=False))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
