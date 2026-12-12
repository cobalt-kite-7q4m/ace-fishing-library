"""Adapt the turn library's remaining models from their own gait and rig."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import sys

import numpy as np
from scipy.spatial.transform import Rotation

import _ac_turn_fleet_verify as verifier
from ac_turn_fleet import (GUIDE, OUT, SOURCE_GRID_RESOLUTION, SPECIAL, axis_spans, bake, check,
                           cycle_samples, edge_change, quick_variants, write_json)
from ac_turn_library import Deferred, get_rig, original_gait, publish_glb, repeat_gait, skinned_sections
from ac_turn_maneuvers import UP, plan_turn, swimming_wave, unit
from ac_turn_sample import BASE, LOG, PACK, TURN_NAMES, pose_world, read_glb, sample_swim, track_data


WORK = LOG / "fleet_completion"
STAGING = WORK / "staging"
BASE_CASES = {"loop", "motion", "timing", "rig", "missing_swim"}
INDIVIDUAL = {
    **{f"feb_fi_{number}": {"style": "flatfish", "use_swim_pose": True} for number in
       ("0113_01", "0114_01", "0114_02", "0114_03", "0115_01", "0115_02", "0115_03")},
    **{f"feb_fi_{number}_01": {"style": "paired_fins", "use_swim_pose": True, "head_from_mesh": True}
       for number in ("0270", "0285", "0456", "0470")},
    **{f"feb_fi_{number}_01": {"style": "long_body", "use_swim_pose": True}
       for number in ("0483", "0500", "0540")},
    "feb_fi_0023_01": {"chain": ["Bone03", "Bone04", "Bone05", "Bone06"], "use_swim_pose": True},
    "feb_fi_0222_01": {"use_swim_pose": True},
    "feb_fi_0431_01": {"short_chain": True, "use_swim_pose": True},
    "feb_fi_0432_01": {"chain": ["Bone_spine_01", "Bone_spine_02"], "short_chain": True, "use_swim_pose": True},
    "feb_fi_0479_01": {"chain": ["Bone_ spilne_01", "Bone_ spinle_02", "Bone_ spilne_03", "Bone_ spilne_04"],
                       "use_swim_pose": True},
    "feb_fi_0514_01": {"unweighted_parent": True, "use_swim_pose": True},
    "feb_fi_0827_01": {"chain": [f"Bone_spiine_{i:02}" for i in range(1, 7)], "use_swim_pose": True},
    "feb_fi_0312_01": {"ease_seam": True},
    "feb_fi_0541_01": {"ease_seam": True},
    **{f"feb_fi_{number}_01": {"use_swim_pose": True} for number in ("0172", "0369", "0792", "0818")},
    **{f"feb_fi_{number}_01": {"style": "long_body", "use_swim_pose": True} for number in ("0423", "0555")},
    "feb_fi_0785_01": {"source_object": "msh_Ball"},
}
ONCE = {"feb_fi_0312_01", "feb_fi_0456_01", "feb_fi_0470_01", "feb_fi_0483_01"}


def source_tracks(source, binary):
    clips = [clip for clip in source.get("animations", []) if clip["name"].casefold() == "ani_swim"]
    check(len(clips) == 1, "missing_swim", "no one-to-one source swim clip")
    tracks = list(track_data(source, binary, clips[0]))
    keys = [(node, prop) for node, prop, *_ in tracks]
    check(bool(tracks) and len(keys) == len(set(keys)), "loop", "absent or duplicate source tracks")
    for _, prop, mode, t, value in tracks:
        check(mode == "LINEAR" and prop in {"translation", "rotation", "scale"}
              and t[0] >= 0 and np.all(np.diff(t) > 0) and np.isfinite(value).all(),
              "loop", "source channels need a separate sampler")
    duration = float(max(t[-1] for _, _, _, t, _ in tracks))
    check(.60 <= duration <= 3.40, "timing", f"source clip duration {duration:.3f} seconds")
    return clips[0]["name"], duration, tracks


def compare_mesh(source, binary, a, b, length):
    delta = np.concatenate([
        np.linalg.norm(before - after, axis=2) / length
        for (_, before), (_, after) in zip(skinned_sections(source, binary, a),
                                          skinned_sections(source, binary, b), strict=True)
    ], axis=1)
    return float(delta.max()), float(np.quantile(delta, .95, axis=1).max())


def join_tracks(tracks, period, width, ease_seam=False):
    sample = min(period / 144, .012)
    t = np.linspace(0, period, cycle_samples(tracks, 120, 3) + 1)
    phase_time = t.copy()
    if ease_seam:
        margin = .065 * period
        for distance, out in ((t, phase_time), (period - t, None)):
            near = distance < margin
            u = distance[near] / margin
            eased = margin * u**2 * (2 - u)
            phase_time[near] = eased if out is not None else period - eased
    native = sample_swim(tracks, phase_time)
    ends = sample_swim(tracks, np.array([0., sample, period - sample, period]))
    phase = np.clip((t / period - (1 - width)) / width, 0, 1)
    shape = (phase**2 * (3 - 2 * phase))[:, None]
    derivative = (period * width * phase**2 * (phase - 1))[:, None]
    if ease_seam:
        derivative[:] = 0
    joined = []
    for node, prop, mode, _, _ in tracks:
        key = node, prop
        start, next_value, before_end, end = ends[key]
        values = native[key]
        if prop == "rotation":
            first, next_rot, last_prev, last = Rotation.from_quat(ends[key])
            target_prev = (next_rot * first.inv()).inv() * first
            delta = (first * last.inv()).as_rotvec()
            near_delta = (target_prev * last_prev.inv()).as_rotvec()
            correction = shape * delta + derivative * ((delta - near_delta) / sample)
            check(np.linalg.norm(correction, axis=1).max() < np.deg2rad(20),
                  "loop", "requires more than a short pose bridge on a source joint")
            values = (Rotation.from_rotvec(correction) * Rotation.from_quat(values)).as_quat()
        else:
            delta = start - end
            near_delta = 2 * start - next_value - before_end
            correction = shape * delta + derivative * ((delta - near_delta) / sample)
            if prop == "scale":
                check(np.max(np.abs(correction) / np.maximum(np.abs(values), 1e-4)) < .025,
                      "loop", "seam needs an appreciable local scale change")
            values = values + correction
        values[-1] = values[0]
        joined.append((node, prop, mode, t, values))
    return joined


def prepared_gait(source, binary, prior, record, hints, single):
    if single:
        name, period, original = source_tracks(source, binary)
        check(1. <= period <= 3.4, "timing", "single-cycle turn has insufficient source time")
        record["gaitPreparation"] = "source_once"
        return name, period, original, original
    try:
        clip, period, raw = original_gait(source, binary)
        return clip, period, raw, raw
    except Deferred as exc:
        if exc.reason not in {"loop", "timing"}:
            raise
    name, period, raw = source_tracks(source, binary)
    closed = all(t[0] == 0 and t[-1] == period and np.allclose(
        values[0], -values[-1] if prop == "rotation" and values[0] @ values[-1] < 0 else values[-1],
        atol=5e-5 if prop == "translation" else 3e-4, rtol=0)
        for _, prop, _, t, values in raw)
    if closed:
        record["gaitPreparation"] = "source_timing"
        return name, period, raw, raw

    calibration = sample_swim(raw, np.array([0.])) if hints.get("use_swim_pose") else None
    defaults, parents, _, _, _, length = get_rig(
        source, binary, {}, max_spines=12 if prior == "long_body" else 7,
        landmarks=hints, calibration=calibration)
    ends = pose_world(sample_swim(raw, np.array([0., period])), parents, defaults, 2)
    peak, pct = compare_mesh(source, binary, {j: v[:1] for j, v in ends.items()},
                             {j: v[1:] for j, v in ends.items()}, length)
    record.update(sourceSeamMaxBodyLengths=round(peak, 6), sourceSeamP95BodyLengths=round(pct, 6))
    check(peak < .10 and pct < .050, "loop", "seam endpoints differ too much in the skinned source")
    last_problem = None
    widths = [(.23, False), (.32, False)]
    if hints.get("ease_seam") and peak < .02:
        widths.append((.18, True))
    for width, ease_seam in widths:
        try:
            corrected = join_tracks(raw, period, width, ease_seam)
            times = np.linspace(period * (1 - width), period, 13)
            if ease_seam:
                times = np.r_[np.linspace(0, .065 * period, 5), times]
            plain = pose_world(sample_swim(raw, times), parents, defaults, len(times))
            edited = pose_world(sample_swim(corrected, times), parents, defaults, len(times))
            shifted, pct = compare_mesh(source, binary, plain, edited, length)
            stretch = edge_change(source, binary, plain, edited, length)
            check(shifted < .11 and pct < .060 and stretch < .007,
                  "loop", f"seam bridge deforms the source skin ({shifted:.4f}, {stretch:.4f} body lengths)")
            record.update(gaitPreparation="seam_blend", seamFraction=width,
                          seamMethod="eased_source_boundary" if ease_seam else "position_and_velocity",
                          seamBlendMaxBodyLengths=round(shifted, 6), seamEdgeChangeBodyLengths=round(stretch, 6))
            return name, period, corrected, raw
        except Deferred as exc:
            last_problem = exc
    raise last_problem


def paired_fin_drive(source, world, pose, fore, times, length):
    names = {node["name"].casefold(): i for i, node in enumerate(source["nodes"])}
    left, right = (names.get("bone_" + side + "_fin_01") for side in ("l", "r"))
    if left is None or right is None or any((j, "rotation") not in pose for j in (left, right)):
        return None
    lateral = unit(np.cross(fore, UP))
    offset = world[right][:, :3, 3] - world[left][:, :3, 3]
    if np.median(np.abs(np.sum(offset * lateral, axis=1))) < .045 * length:
        return None
    speed = np.zeros_like(times)
    for j in (left, right):
        rotation = Rotation.from_quat(pose[j, "rotation"])
        increments = (rotation[1:] * rotation[:-1].inv()).magnitude()
        speed += np.r_[increments[0], increments]
    if float(speed.max()) < .002:
        return None
    return speed / speed.max(), [source["nodes"][j]["name"] for j in (left, right)]


def native_quick(style, source, tracks, period, defaults, parents, spine, rear, length, regular, resolution, single=False):
    cycles = 2 if not single and (period < 1. or style == "cetacean") else 1
    times = np.linspace(0, cycles * period, cycles * cycle_samples(tracks, 80, resolution) + 1)
    pose = sample_swim(repeat_gait(tracks, period, cycles), times)
    world = pose_world(pose, parents, defaults, len(times))
    _, _, yaw, pitch = axis_spans(world, spine, rear)
    backbone, fore, _, swing = swimming_wave(world, spine, rear, times, "cetacean" if pitch > yaw else "fish")
    treatment = {"flatfish": "bottom", "long_body": "long_tail", "paired_fins": "native_tail",
                 "cetacean": "bank"}.get(style, "native")
    bank, fins = (8. if style == "cetacean" else 0.), None
    if style == "paired_fins":
        measured = paired_fin_drive(source, world, pose, fore, times, length)
        if measured:
            swing, fins = measured
            treatment, bank = "fins", 5.
    if max(pitch, yaw) < 3. and fins is None:
        swing = np.zeros_like(times)
    variants = []
    for logical, side in zip(TURN_NAMES, (1, -1)):
        try:
            motion = plan_turn(times, fore, backbone, swing, length, period, 60, side, style,
                               quick=True, response_seconds=.006 if resolution > 1 else .014,
                               bank_degrees=bank, phase_steering=fins is None and style in {"fish", "long_body"},
                               correct_end_heading=single, travel_gain=.72 if single else 1.,
                               turn_window=(.16, .32, .54, .73) if single else None)
        except AssertionError as exc:
            raise Deferred("quick_pose", "native-pose quick turn could not follow the course") from exc
        check(motion[-1]["distanceBodyLengths"] < .78 * regular[logical + "_60"]["distanceBodyLengths"],
              "quick_pose", "shorter native-pose turn did not pass the travel limit")
        if single:
            speed = motion[-1]["rootPeakYawDegSec"]
            wide_speed = regular[logical + "_60"]["rootPeakYawDegSec"]
            check(1.20 * wide_speed < speed < 150, "quick_pose", "single-cycle yaw rate did not pass")
        motion[-1].update(quickTreatment=treatment, addedSpineTracks=0)
        if fins:
            motion[-1]["driveBones"] = fins
        variants.append((logical + "_60_quick", times, cycles, 60 * side, motion, {}, 0.))
    return variants


def choose_quick(style, source, native, tracks, period, defaults, parents, spine, rear, length, yaw, regular, resolution):
    if style in {"fish", "cetacean"}:
        trials = [(1., False), (.58, True), (.33, True)] if style == "fish" else [(1., False)]
        for gain, shorter_rig in trials:
            try:
                variants = quick_variants(style, source, native, tracks, period, defaults, parents, spine,
                                          rear, length, yaw, regular, resolution, bend_gain=gain, short_rig=shorter_rig)
                for _, _, _, _, motion, edited, _ in variants:
                    motion[-1].update(addedSpineTracks=len(edited), bendGain=gain)
                return variants
            except Deferred:
                pass
    return native_quick(style, source, tracks, period, defaults, parents, spine, rear, length, regular, resolution)


def single_quick(style, source, native, tracks, period, defaults, parents, spine, rear, length, yaw, regular, resolution):
    return native_quick(style, source, tracks, period, defaults, parents, spine, rear, length, regular, resolution,
                        single=True)


def source_style(row):
    for tag in (row.get("style"), row.get("priorReason")):
        if tag in SPECIAL:
            return tag
    return row.get("priorReason")


def stage_one(task):
    row, historic, individual, single = task
    model = row["model"]
    hints = INDIVIDUAL.get(model.casefold(), {}) if individual else {}
    if row["status"] == "deferred" and row["reason"] not in BASE_CASES and not hints:
        return model, None, None, {"status": "specific", "reason": row["reason"], "detail": row.get("detail")}
    record = {"model": model, "name": row["name"], "previousStatus": row["status"], "previousReason": row.get("reason")}
    raw = (PACK / "fish" / (model + ".glb")).read_bytes()
    record["sourceSha256"] = hashlib.sha256(raw).hexdigest()
    if row.get("sourceSha256"):
        assert record["sourceSha256"] == row["sourceSha256"], model
    source, binary = read_glb(raw)
    if hints.get("source_object"):
        assert any(n["name"] == hints["source_object"] for n in source["nodes"])
        assert len({joint for skin in source["skins"] for joint in skin["joints"]}) == 1
        return model, None, None, dict(record, status="specific", reason="non_fish",
                                       detail="source mesh Ball with one skinned joint")
    style = hints.get("style") or source_style(row)
    if hints:
        record["individualCalibration"] = hints
    verifier.OUT = STAGING
    try:
        gait = prepared_gait(source, binary, style, record, hints, single)
        default_grid = SOURCE_GRID_RESOLUTION.get(model.casefold(), 1)
        grids = (2, 3) if single or gait[2] is not gait[3] else (default_grid, max(default_grid, 2))
        issue = {}
        for resolution in dict.fromkeys(grids):
            try:
                data, profile, clips, note = bake(raw, model, style, record, resolution, prepared=gait,
                                                  quick_builder=single_quick if single else choose_quick,
                                                  retain_angles=historic["angles"] if historic else (),
                                                  landmarks=hints, single=single)
            except Deferred as exc:
                issue[resolution] = {"stage": exc.reason, "detail": exc.detail}
                continue
            if historic and (not profile["quickAngles"] or not set(historic["angles"]) <= set(profile["angles"])):
                issue[resolution] = {"stage": "quick_pose", "detail": note[1] if note else "incomplete previous angle set"}
                continue
            digest = hashlib.sha256(data).hexdigest()
            (STAGING / (model + ".glb")).write_bytes(data)
            write_json(STAGING / (model + ".json"), profile)
            info = {"id": model, "name": row["name"], "style": profile["style"], "angles": profile["angles"],
                    "quickAngles": profile["quickAngles"], "sha256": digest}
            try:
                _, verified, problems = verifier.verify_model(info)
            except AssertionError as exc:
                issue[resolution] = {"stage": "readback", "detail": str(exc)}
                continue
            if not problems:
                record.update(status="quick" if profile["quickAngles"] else "wide", clips=clips, resolution=resolution,
                              sha256=digest, quickTreatment=profile.get("quickTreatment"), gaitTreatment=profile["gaitTreatment"])
                if note:
                    record.update(reason=note[0], detail=note[1])
                if issue:
                    record["earlierAttempts"] = issue
                return model, info, verified, record
            issue[resolution] = problems
        return model, None, None, dict(record, status="needs_review", reason="motion", detail=issue)
    except Deferred as exc:
        return model, None, None, dict(record, status="needs_review", reason=exc.reason, detail=exc.detail)


def publish_ready():
    previous = json.loads((WORK / "index_before.json").read_text("utf-8"))
    manifest = json.loads((WORK / "index_ready.json").read_text("utf-8"))
    report = json.loads((WORK / "verification_ready.json").read_text("utf-8"))
    updated = json.loads((WORK / "updated_models.json").read_text("utf-8"))
    actual = json.loads((OUT / "index.json").read_text("utf-8"))
    assert actual == previous or actual == manifest, "published fleet changed outside this continuation"
    by_id = {row["id"]: row for row in manifest["models"]}
    assert len(by_id) == report["models"] and set(by_id) == report["verified"].keys()
    assert set(updated) <= by_id.keys() and all(model.isascii() and model.replace("_", "").isalnum() for model in updated)
    backup = WORK / "previous_model_files"
    backup.mkdir(exist_ok=True)
    for model in updated:
        data = (STAGING / (model + ".glb")).read_bytes()
        meta = json.loads((STAGING / (model + ".json")).read_text("utf-8"))
        assert hashlib.sha256(data).hexdigest() == by_id[model]["sha256"]
        assert meta["sourceModel"] == model and set(meta["clips"]) - {meta["sourceClip"]} == report["verified"][model].keys()
        for suffix in (".glb", ".json"):
            old, saved = OUT / (model + suffix), backup / (model + suffix)
            if old.exists() and not saved.exists() and actual == previous:
                saved.write_bytes(old.read_bytes())
    for model in updated:
        publish_glb(OUT / (model + ".glb"), (STAGING / (model + ".glb")).read_bytes())
        write_json(OUT / (model + ".json"), json.loads((STAGING / (model + ".json")).read_text("utf-8")))
    qa = BASE / "glb_verify/turn_20261115/fleet"
    write_json(qa / "verification.json", report)
    write_json(OUT / "index.json", manifest)
    print(f"Published {len(updated)} renewed derivatives, {report['models']} models and {report['clips']} clips total")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--publish", action="store_true", help="Publish the previously verified staged models")
    parser.add_argument("--individual", action="store_true", help="Continue staged results with source-specific landmarks")
    parser.add_argument("--single", action="store_true", help="Try one native sequence for the four measured long-join cases")
    args = parser.parse_args()
    if args.publish:
        publish_ready()
        return
    STAGING.mkdir(parents=True, exist_ok=True)
    delta = args.individual or args.single
    previous = json.loads((WORK / ("index_ready.json" if delta else "index_before.json")).read_text("utf-8"))
    models = {r["id"]: r for r in previous["models"]}
    pending = {r["id"]: r for r in previous["pending"]}
    audit_path = WORK / ("full_audit.jsonl" if delta else "audit_before.jsonl")
    audit = {r["model"]: r for r in map(json.loads, audit_path.read_text("utf-8").splitlines())}
    prior_checks = json.loads((WORK / ("verification_ready.json" if delta else "verification_before.json")).read_text("utf-8"))
    verified = prior_checks["verified"]
    remaining = list(pending)
    if delta:
        remaining = [model for model in remaining if model.casefold() in (ONCE if args.single else INDIVIDUAL)]
    if args.limit:
        ordinary = [i for i in remaining if audit[i]["reason"] in {"loop", "timing", "motion"}][:args.limit]
        special = [i for i in remaining if audit[i].get("style") in SPECIAL and audit[i]["status"] == "wide"]
        remaining = list(dict.fromkeys(ordinary + special[:8]))
    tasks = [(audit[model], models.get(model), delta, args.single) for model in remaining]
    work, updated = [], []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for index, (model, info, checks, report) in enumerate(pool.map(stage_one, tasks, chunksize=2), 1):
            work.append({"model": model, **report})
            if info:
                models[model], verified[model] = info, checks
                audit[model] = dict(report, priorReason=audit[model].get("priorReason"))
                updated.append(model)
                if info["quickAngles"]:
                    pending.pop(model, None)
                else:
                    pending[model] = {"id": model, "name": info["name"], "reason": report.get("reason", "quick_pose")}
            elif report.get("reason") in GUIDE:
                audit[model]["continuation"] = report
                if model not in models:
                    pending[model]["reason"] = report["reason"]
            if index % 30 == 0:
                print(index, "reviewed, staged", len(updated), flush=True)

    tag = "single" if args.single else "individual" if args.individual else "pilot" if args.limit else "continuation"
    (WORK / (tag + "_audit.jsonl")).write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in work), "utf-8")
    statuses = dict(Counter(r["status"] for r in audit.values()))
    summary = {"reviewed": len(work), "updated": len(updated), "statuses": statuses, "models": len(models),
               "clips": sum(len(v) for v in verified.values()),
               "maxSlipDeg": max(row["maxSlipDeg"] for clips in verified.values() for row in clips.values())}
    if not args.limit:
        manifest = {
            "checked": len(audit), "models": [models[key] for key in audit if key in models],
            "pending": [pending[key] for key in audit if key in pending], "guide": GUIDE,
            "statuses": statuses, "styles": dict(Counter(m["style"] for m in models.values())),
            "counts": dict(Counter(row["reason"] for row in pending.values())),
        }
        assert set(models) | set(pending) == set(audit) and set(verified) == set(models)
        report = {"models": summary["models"], "clips": summary["clips"], "maxSlipDeg": summary["maxSlipDeg"],
                  "examples": prior_checks["examples"], "verified": verified}
        write_json(WORK / "index_ready.json", manifest)
        write_json(WORK / "verification_ready.json", report)
        earlier = json.loads((WORK / "updated_models.json").read_text("utf-8")) if delta else []
        write_json(WORK / "updated_models.json", list(dict.fromkeys(earlier + updated)))
        (WORK / "full_audit.jsonl").write_text(
            "".join(json.dumps(audit[key], ensure_ascii=False) + "\n" for key in audit), "utf-8")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
