"""Fit the reviewed maneuver styles to the original Ace Fishing gallery."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

from ac_turn_library import (Deferred, add_gait, get_rig, mesh_bounds, original_gait, publish_glb,
                             repeat_gait, sampled_bounds, skinned_sections)
from ac_turn_maneuvers import (UP, append_turn, apply_spine_bend, motion_profile, plan_turn,
                              swimming_wave, unit)
from ac_turn_sample import LOG, PACK, TURN_NAMES, add_accessor, array, pose_world, pulse, read_glb, sample_swim, track_data, write_glb


OUT = PACK / "turn-sample/fleet"
AUDIT = LOG / "fleet"
CETACEANS = {f"feb_fi_{number}_01" for number in
             ("0169", "0298", "0391", "0404", "0459", "0460", "0474", "0487", "0488", "0494",
              "0497", "0498", "0506", "0507", "0508", "0694", "0701")}
SPECIAL = {"long_body", "paired_fins", "flatfish"}
# Hecate needs the trajectory keys aligned to the corners in its source swim curves.
SOURCE_GRID_RESOLUTION = {"feb_fi_0576_01": 2}
GUIDE = {
    "upright": "需按竖直体轴与鳍节奏另做",
    "paired_fins": "需核对翼鳍与独立体轴",
    "flatfish": "需按贴底姿态与侧卧体轴另做",
    "long_body": "需按长体骨链单独标定",
    "other_locomotion": "需核对四肢、腕足或独立推进部位",
    "non_fish": "原目录中的其他对象",
    "fx": "需在含原挂点和粒子的环境里检验",
    "loop": "原游动接缝或时序需单独处理",
    "timing": "原游动周期需独立配速",
    "root_motion": "原游动位移或前身摆动较大",
    "missing_swim": "缺可用的原游动片段",
    "rig": "骨链或朝向需单独核定",
    "motion": "游线与身体朝向未通过核验",
    "quick_rig": "有多角度宽弧，快弯需单独做骨骼适配",
    "quick_pose": "有多角度宽弧，快弯姿态与网格需单独打磨",
    "quick_special": "有专用宽弧，快弯需单独设计推进方式",
}


def check(condition, reason, detail):
    if not condition:
        raise Deferred(reason, detail)


def route(style, times, world, spine, rear, length, period, angle, side, quick, response_seconds=None, single=False):
    if style in SPECIAL or style == "neutral":
        backbone = np.stack([world[i][:, :3, 3] for i in spine], axis=1)
        fore = unit(backbone[:, 0] - backbone[:, 1])
        swing = np.zeros_like(times)
    else:
        backbone, fore, _, swing = swimming_wave(world, spine, rear, times, style)
    try:
        return plan_turn(times, fore, backbone, swing, length, period, angle, side, style,
                         quick=quick, response_seconds=response_seconds, correct_end_heading=single,
                         turn_window=(.10, .25, .75, .90) if single else None)
    except AssertionError as exc:
        raise Deferred("motion", f"{style} {angle}°: path or heading unsuitable") from exc


def axis_spans(world, spine, rear_axis):
    fore = unit(world[spine[0]][:, :3, 3] - world[spine[1]][:, :3, 3])
    rear = unit(world[spine[-1]][:, :3, :3] @ rear_axis)
    right = unit(np.cross(fore, UP))
    dorsal = np.cross(right, fore)
    forward, lateral, vertical = (np.sum(rear * axis, axis=1) for axis in (fore, right, dorsal))
    yaw = np.unwrap(np.arctan2(lateral, forward))
    pitch = np.arctan2(vertical, np.hypot(forward, lateral))
    return fore, dorsal, np.degrees(np.ptp(yaw)), np.degrees(np.ptp(pitch))


def select_style(model, prior, yaw, pitch):
    if model.casefold() in CETACEANS:
        return "cetacean" if pitch >= 1.20 * yaw and pitch > 10 else "neutral"
    if prior in SPECIAL:
        return prior
    return "fish" if yaw >= 1.20 * pitch and 3 <= yaw <= 110 else "neutral"


def edge_change(source, native, base, bent, length):
    peak = 0.
    base_parts = skinned_sections(source, native, base)
    bent_parts = skinned_sections(source, native, bent)
    for (primitive, before), (_, after) in zip(base_parts, bent_parts, strict=True):
        check("indices" in primitive and primitive.get("mode", 4) == 4, "quick_rig", "unsupported triangle topology")
        triangles = array(source, native, primitive["indices"]).astype(int).reshape(-1, 3)
        pairs = np.concatenate([triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]]])
        edges = np.unique(np.sort(pairs, axis=1), axis=0)
        native_len = np.linalg.norm(before[:, edges[:, 1]] - before[:, edges[:, 0]], axis=2)
        bent_len = np.linalg.norm(after[:, edges[:, 1]] - after[:, edges[:, 0]], axis=2)
        peak = max(peak, float(np.max(np.abs(native_len - bent_len)) / length))
    return peak


def cycle_samples(tracks, fallback, resolution):
    if resolution == 1:
        return fallback
    # Subdivide a native uniform grid so a source key corner is kept at a root key.
    native = max((track[3] for track in tracks), key=len)
    steps = len(native) - 1
    positions = np.concatenate([track[3] / native[-1] * steps for track in tracks])
    if np.allclose(positions, np.rint(positions), atol=1e-4, rtol=0):
        return steps * max(resolution, (fallback + steps - 1) // steps)
    return fallback * resolution


def quick_variants(style, source, native, tracks, period, defaults, parents, spine, rear, length, yaw, regular,
                   resolution, *, bend_gain=1., short_rig=False):
    check(style in {"fish", "cetacean"}, "quick_special", "independent propulsion profile")
    cycles = 1 if style == "fish" and period >= 1. else 2
    t = np.linspace(0, cycles * period, cycles * cycle_samples(tracks, 72, resolution) + 1)
    repeated = list(repeat_gait(tracks, period, cycles))
    native_pose = sample_swim(repeated, t)
    world = pose_world(native_pose, parents, defaults, len(t))
    variants = []
    response = .006 if resolution > 1 else None
    for logical, side in zip(TURN_NAMES, (1, -1)):
        changed = {}
        peak_edge = 0.
        posed, swing_world = world, world
        if style == "fish":
            check(len(spine) >= (3 if short_rig else 4) and yaw >= (8 if short_rig else 12), "quick_rig",
                  "requires controllable intermediate spine joints and a measured tail sweep")
            selected = list(dict.fromkeys([spine[1], spine[len(spine) // 2]]))
            check(all((j, "rotation") in native_pose for j in selected), "quick_rig", "missing middle spine rotation tracks")
            _, dorsal, _, _ = axis_spans(world, spine, rear)
            amount = min(9., .22 * yaw) * bend_gain
            u = t / t[-1]
            pulses = (4 / 9 * amount * pulse(u, .15, .40, .54, .76),
                      5 / 9 * amount * pulse(u, .24, .48, .61, .86))
            bend = apply_spine_bend(native_pose, world, parents, dorsal, selected, pulses, side)
            changed = {joint: bend[joint, "rotation"] for joint in selected}
            posed = pose_world(bend, parents, defaults, len(t))
            before = np.stack([world[j][:, :3, 3] for j in spine], axis=1)
            after = np.stack([posed[j][:, :3, 3] for j in spine], axis=1)
            original_lengths = np.linalg.norm(np.diff(before, axis=1), axis=-1)
            new_lengths = np.linalg.norm(np.diff(after, axis=1), axis=-1)
            check(np.max(np.abs(original_lengths - new_lengths)) < 5e-5 * length,
                  "quick_pose", "spine segment length changes under the edited pose")
            direction = side * unit(np.cross(UP, before[:, 0] - before[:, 1]))
            shift = np.sum((after[:, -1] - before[:, -1]) * direction, axis=1) / length
            check(shift.max() > .002 and shift.min() > -.004, "quick_pose", "no clear inward tail displacement")
            samples = np.rint(np.linspace(.25, .73, 7) * (len(t) - 1)).astype(int)
            peak_edge = edge_change(source, native, {j: w[samples] for j, w in world.items()},
                                    {j: w[samples] for j, w in posed.items()}, length)
            check(peak_edge < .007, "quick_pose", f"local mesh edge changes by {peak_edge:.5f} body lengths")
        if style == "fish":
            backbone = np.stack([posed[i][:, :3, 3] for i in spine], axis=1)
            fore = unit(backbone[:, 0] - backbone[:, 1])
            _, _, _, steering = swimming_wave(swing_world, spine, rear, t, style)
            try:
                motion = plan_turn(t, fore, backbone, steering, length, period, 60, side, style,
                                   quick=True, response_seconds=response)
            except AssertionError as exc:
                raise Deferred("quick_pose", "fast path did not pass trajectory checks") from exc
        else:
            try:
                motion = route(style, t, posed, spine, rear, length, period, 60, side, True, response)
            except Deferred as exc:
                raise Deferred("quick_pose", exc.detail) from exc
        name = logical + "_60_quick"
        motion[-1]["maxEdgeChangeBodyLengths"] = round(peak_edge, 6)
        check(motion[-1]["distanceBodyLengths"] < .78 * regular[logical + "_60"]["distanceBodyLengths"],
              "quick_pose", "quick path is not shorter than the wide turn")
        variants.append((name, t, cycles, 60 * side, motion, changed, .12 * length if changed else 0.))
    return variants


def verify_serialized(raw, source, native, profile, overrides, original, period):
    doc, binary = read_glb(raw)
    assert binary.startswith(native) and doc["nodes"][:-1] == source["nodes"]
    assert doc["animations"][:len(source["animations"])] == source["animations"]
    for key in ("meshes", "materials", "textures", "images", "skins"):
        assert doc.get(key) == source.get(key)
    root = len(doc["nodes"]) - 1
    for animation in doc["animations"][len(source["animations"]):]:
        name = animation["name"]
        item = profile["clips"][name]
        tracks = list(track_data(doc, binary, animation))
        roots = {p: (t, v) for n, p, _, t, v in tracks if n == root}
        assert set(roots) == {"translation", "rotation"}
        t, q = roots["rotation"]
        assert len(t) == len(item["pathXZ"]) and np.all(np.diff(t) > 0)
        assert np.array_equal(t, roots["translation"][0])
        assert np.isfinite(q).all() and np.isfinite(roots["translation"][1]).all()
        end = np.degrees(2 * np.arctan2(q[-1, 1], q[-1, 3]))
        assert abs(end - item.get("rootDegrees", item["headingDegrees"])) < .001
        assert abs(t[-1] - item["duration"]) < 5e-7
        local = [track for track in tracks if track[0] != root]
        assert len(local) == len(original)
        for expected, actual in zip(repeat_gait(original, period, item["cycles"]), local):
            assert expected[:3] == actual[:3]
            edited = overrides[name].get(expected[0]) if expected[1] == "rotation" else None
            if edited is None:
                assert np.array_equal(actual[3], expected[3].astype(np.float32))
                assert np.array_equal(actual[4], expected[4].astype(np.float32))
            else:
                assert np.array_equal(actual[3], t) and np.array_equal(actual[4], edited.astype(np.float32))
                assert np.isfinite(actual[4]).all()
    assert len(doc["animations"]) - len(source["animations"]) == len(profile["clips"]) - 1


def bake(raw, model, prior, audit, resolution=1, *, prepared=None, quick_builder=quick_variants,
         retain_angles=(), landmarks=None, single=False):
    source, native = read_glb(raw)
    clip, period, tracks = prepared[:3] if prepared else original_gait(source, native)
    calibration = None
    if landmarks and landmarks.get("use_swim_pose"):
        calibration = sample_swim(prepared[3] if prepared else tracks, np.array([0.]))
    defaults, parents, spine, axis, rear, length = get_rig(
        source, native, audit, max_spines=12 if prior == "long_body" else 7,
        landmarks=landmarks, calibration=calibration)
    initial = np.linspace(0, period, 55)
    world = pose_world(sample_swim(tracks, initial), parents, defaults, len(initial))
    fore, _, yaw, pitch = axis_spans(world, spine, rear)
    planar = fore.copy()
    planar[:, 1] = 0
    check(np.linalg.norm(planar, axis=1).min() > .60 and np.min(unit(planar) @ axis) > .77,
          "root_motion", "unsteady horizontal forebody alignment")
    path_range = np.ptp(world[spine[1]][:, :3, 3], axis=0)
    check(np.linalg.norm(path_range) < .30 * length, "root_motion", "large anterior motion")
    style = select_style(model, prior, yaw, pitch)
    audit.update(style=style, periodSeconds=period, yawSpan=round(float(yaw), 3), pitchSpan=round(float(pitch), 3))
    box = mesh_bounds(source, native, world)
    # Whole-cycle skin bounds keep each camera fit valid for the complete repeated gait.
    low, high = box["min"].min(axis=0), box["max"].max(axis=0)
    document, binary = read_glb(raw)
    binary = bytearray(binary)
    scene = document["scenes"][document.get("scene", 0)]
    root = len(document["nodes"])
    document["nodes"].append({"name": "CustomTurnRoot", "children": scene["nodes"]})
    scene["nodes"] = [root]
    document["asset"].setdefault("extras", {})["customMotion"] = "Ace Fishing gallery steering library"
    source_box = {"min": low[None], "max": high[None]}
    if prepared and prepared[3] is not tracks:
        raw_pose = pose_world(sample_swim(prepared[3], initial), parents, defaults, len(initial))
        source_box = mesh_bounds(source, native, raw_pose)
    clips = {clip: {"bounds": sampled_bounds(source_box), "duration": period}}
    variants = []
    response = .006 if resolution > 1 else None
    desired_angles = (30, 60, 90) if style in {"fish", "neutral"} and not single else (30, 60)
    desired_angles = sorted(set(desired_angles) | set(retain_angles))
    angles = []
    regular = {}
    for degrees in desired_angles:
        cycles = 2 if degrees == 30 or (degrees == 60 and style != "cetacean") else 3
        if period < 1.:
            cycles += 1
        if single:
            cycles = 1
        t = np.linspace(0, cycles * period, cycles * cycle_samples(tracks, 55, resolution) + 1)
        repeated = list(repeat_gait(tracks, period, cycles))
        poses = pose_world(sample_swim(repeated, t), parents, defaults, len(t))
        try:
            pair = [(f"{logical}_{degrees}", t, cycles, side * degrees,
                     route(style, t, poses, spine, rear, length, period, degrees, side, False, response, single), {}, 0.)
                    for logical, side in zip(TURN_NAMES, (1, -1))]
        except Deferred:
            if prepared:
                continue
            raise
        angles.append(degrees)
        variants.extend(pair)
        regular.update({item[0]: item[4][-1] for item in pair})
    check(angles, "motion", "neither side of a full angle pair was suitable")
    note = None
    try:
        check(60 in angles, "quick_pose", "60° wide reference did not pass")
        variants += quick_builder(style, source, native, tracks, period, defaults, parents,
                                  spine, rear, length, yaw, regular, resolution)
    except Deferred as exc:
        note = (exc.reason if exc.reason.startswith("quick_") else "quick_pose", exc.detail)
    blocks, time_accessors = {}, {}
    overrides, metrics = {}, {}
    for name, t, cycles, degrees, result, edited, pad in variants:
        q, move, r, path, line, report = result
        if cycles not in blocks:
            blocks[cycles] = add_gait(tracks, period, document, binary, cycles)
        channels, original_samplers = blocks[cycles]
        if len(t) not in time_accessors:
            time_accessors[len(t)] = add_accessor(document, binary, t, "SCALAR", limits=True)
        time_index = time_accessors[len(t)]
        samplers = list(original_samplers)
        for channel in channels:
            target = channel["target"]
            if target["path"] == "rotation" and target["node"] in edited:
                output = add_accessor(document, binary, edited[target["node"]], "VEC4")
                slot = channel["sampler"]
                samplers[slot] = dict(samplers[slot], input=time_index, output=output)
        append_turn(document, binary, root, channels, samplers, time_index, name, q, move)
        bounds = {"min": np.broadcast_to(low - pad - .015 * length, (len(t), 3)),
                  "max": np.broadcast_to(high + pad + .015 * length, (len(t), 3))}
        clips[name] = motion_profile(bounds, r, move, path, line, t, cycles, degrees)
        if "rootDegrees" in report:
            clips[name]["rootDegrees"] = report["rootDegrees"]
        overrides[name] = edited
        metrics[name] = report
    document["buffers"][0]["byteLength"] = len(binary)
    result = write_glb(document, binary)
    profile = {"sourceModel": model, "sourceClip": clip, "style": style, "angles": angles,
               "quickAngles": [60] if note is None else [], "bodyLength": length,
               "spine": audit["spineNodes"], "clips": clips}
    if prepared:
        profile["gaitTreatment"] = "source_once" if single else "seam_blend" if prepared[3] is not tracks else "source"
        if note is None:
            authored_spine = any(bool(edited) for name, edited in overrides.items() if name.endswith("_quick"))
            quick = metrics["custom_turn_left_60_quick"]
            profile["quickTreatment"] = quick.get(
                "quickTreatment", "spine" if authored_spine else "bank" if style == "cetacean" else "native")
    verify_serialized(result, source, native, profile, overrides, tracks, period)
    return result, profile, metrics, note


def write_json(path, data):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), "utf-8")
    temp.replace(path)


def build_record(task):
    row, old, publish, resolution = task
    model = row["name"]
    label = row["cn"]
    reason = old.get("reason")
    audit = {"model": model, "name": label, "prior": old["status"], "priorReason": reason}
    model_row = None
    try:
        if old["status"] == "deferred" and reason not in SPECIAL and model.casefold() not in CETACEANS:
            raise Deferred(reason, old.get("detail", "prior source audit retained"))
        raw = (PACK / "fish" / (model + ".glb")).read_bytes()
        audit["sourceSha256"] = hashlib.sha256(raw).hexdigest()
        if old.get("sourceSha256"):
            assert audit["sourceSha256"] == old["sourceSha256"], model
        result, profile, metrics, note = bake(raw, model, reason, audit, resolution)
        sha = hashlib.sha256(result).hexdigest()
        audit.update(status="quick" if note is None else "wide", clips=metrics, sha256=sha, resolution=resolution)
        model_row = {"id": model, "name": label, "style": profile["style"],
                     "angles": profile["angles"], "quickAngles": profile["quickAngles"], "sha256": sha}
        if publish:
            publish_glb(OUT / (model + ".glb"), result)
            write_json(OUT / (model + ".json"), profile)
        if note:
            reason, detail = note
            audit.update(reason=reason, detail=detail)
    except Deferred as exc:
        audit.update(status="legacy" if old["status"] != "deferred" else "deferred",
                     reason=exc.reason, detail=exc.detail)
    pending = {"id": model, "name": label, "reason": audit["reason"]} if "reason" in audit else None
    return model_row, pending, audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--pilot", type=int, help="Audit only this many models without publishing")
    scope.add_argument("--repair", type=Path, help="Rebuild only model IDs listed in a JSON issue report")
    parser.add_argument("--resolution", type=int, default=1, help="Multiplier for trajectory key sampling")
    parser.add_argument("--workers", type=int, default=3, help="Number of independent export workers")
    options = parser.parse_args()
    if options.resolution < 1:
        parser.error("--resolution must be positive")
    AUDIT.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    records = json.loads((PACK / "catalog.json").read_text("utf-8"))
    old_file = LOG / "library/full_audit.jsonl"
    before = {r["model"]: r for r in map(json.loads, old_file.read_text("utf-8").splitlines())}
    prior_pilot = json.loads((PACK / "turn-sample/maneuvers/index.json").read_text("utf-8"))
    pilot_models = {row["id"] for row in prior_pilot["models"]}
    catalog_ids = {row["name"] for row in records}
    assert catalog_ids == before.keys() and len(catalog_ids) == len(records)
    if options.pilot:
        candidates = [r for r in records if r["name"] in pilot_models or r["name"].casefold() in CETACEANS
                      or before[r["name"]].get("reason") in SPECIAL]
        selected = {r["name"] for r in candidates}
        records = candidates + [r for r in records if r["name"] not in selected]
        records = records[:options.pilot]
    model_cache, pending_cache, audit_cache = {}, {}, {}
    if options.repair:
        targets = set(json.loads(options.repair.read_text("utf-8")))
        archived = json.loads((OUT / "index.json").read_text("utf-8"))
        model_cache = {row["id"]: row for row in archived["models"]}
        pending_cache = {row["id"]: row for row in archived["pending"]}
        audit_cache = {r["model"]: r for r in map(json.loads, (AUDIT / "full_audit.jsonl").read_text("utf-8").splitlines())}
        assert targets <= model_cache.keys() and audit_cache.keys() == catalog_ids
    else:
        targets = {row["name"] for row in records}
    models, pending, audits = [], [], []
    tasks = [(row, before[row["name"]], not options.pilot,
              max(options.resolution, SOURCE_GRID_RESOLUTION.get(row["name"].casefold(), 1)))
             for row in records if row["name"] in targets]
    with ProcessPoolExecutor(max_workers=options.workers) as pool:
        results = pool.map(build_record, tasks, chunksize=3)
        for row in records:
            key = row["name"]
            if key in targets:
                model, delayed, audit = next(results)
                if options.repair and not model:
                    raise SystemExit(f"Targeted repair did not produce a model for {key}: {audit}")
            else:
                model, delayed, audit = model_cache.get(key), pending_cache.get(key), audit_cache[key]
            if model:
                models.append(model)
            if delayed:
                pending.append(delayed)
            audits.append(audit)
            if len(audits) % 50 == 0:
                print(len(audits), len(models), dict(Counter(a["status"] for a in audits)), flush=True)
    statuses = dict(Counter(a["status"] for a in audits))
    styles = dict(Counter(m["style"] for m in models))
    counts = dict(Counter(row["reason"] for row in pending))
    overview = {
        "checked": len(audits), "models": models, "pending": pending, "guide": GUIDE,
        "statuses": statuses, "styles": styles, "counts": counts,
    }
    if not options.pilot:
        write_json(OUT / "index.json", overview)
    report = AUDIT / ("pilot.jsonl" if options.pilot else "full_audit.jsonl")
    report.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in audits), "utf-8")
    print(json.dumps({key: overview[key] for key in ("checked", "statuses", "styles", "counts")}, ensure_ascii=False))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
