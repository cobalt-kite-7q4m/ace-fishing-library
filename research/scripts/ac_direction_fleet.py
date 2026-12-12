"""Calibrate gallery direction profiles from original swim tracks and reviewed turn samples."""
import argparse
import hashlib
import json
import os
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

# Each worker handles one small rig at a time.
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
import numpy as np

from ac_turn_sample import PACK, pose_world, read_glb, sample_swim, track_data
from ac_turn_library import Deferred, get_rig
from ac_turn_maneuvers import unit
from ac_turn_refine import INDIVIDUAL, source_tracks
from ac_turn_fleet import axis_spans

FLEET = PACK / "turn-sample/fleet"
CRUISE = PACK / "turn-sample/cruise"
PILOTS = {"feb_fi_0309_01", "feb_Fi_0651_01", "feb_fi_0298_01"}

# These source mesh identities and limb chains require a separate gait review.
# Gallery translations alone can be misleading (e.g. Atlantic FanFish, 0475).
SPECIAL_MESHES = {
    "Rodhocetus": ("cetacean", "Rodhocetus 原网格，鲸类需独立适配"),
    **{name: ("marine_reptile", f"{name} 原网格，海生爬行动物需独立适配")
       for name in ("Ophthalmosaurus", "Mixosaurus", "temnodontosaurus", "Cymbospondylus",
                    "Qianichthyosaurus", "Shonisaurus", "Halisaurus", "Giant Mosasaur")},
    **{name: ("limbs", f"{name} 原骨架含成对 Leg 骨链，需核对游姿与肢体协同")
       for name in ("Crab Fish", "Dragon Fish", "Dafdae Lungfish", "Jania Lungfish")},
}


def read(path):
    return json.loads(path.read_text("utf-8"))


def write(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n", "utf-8")
    tmp.replace(path)


def require(ok, reason, detail):
    if not ok:
        raise Deferred(reason, detail)


def measure(spec):
    fish = spec["id"]
    profile = read(FLEET / (fish + ".json"))
    raw = (PACK / "fish" / (fish + ".glb")).read_bytes()
    source, blob = read_glb(raw)
    swim, period, tracks = source_tracks(source, blob)
    hints = INDIVIDUAL.get(fish.lower(), {})
    calibration = sample_swim(tracks, np.array([0.])) if hints.get("use_swim_pose") else None
    defaults, parents, spine, _, rear, length = get_rig(source, blob, {}, landmarks=hints, calibration=calibration)
    names = [n["name"] for n in source["nodes"]]
    require([names[i] for i in spine] == profile["spine"] and abs(profile["bodyLength"] - length) < 1e-4 * length,
            "rig", "source rig or mesh extent differs from reviewed turn sample")
    treatment = profile.get("gaitTreatment") or "source"
    play_asset, play_clip, omit_root = "source", swim, None
    if treatment == "source_once":
        raise Deferred("loop", "single-pass turn; continuous source cycle requires an individually verified seam")
    if treatment == "seam_blend":
        exported, extra = read_glb((FLEET / (fish + ".glb")).read_bytes())
        owned = exported["scenes"][exported.get("scene", 0)]["nodes"]
        require(len(owned) == 1 and exported["nodes"][owned[0]]["name"] == "CustomTurnRoot",
                "rig", "unknown external motion root")
        omit_root = "CustomTurnRoot"
        play_clip = "custom_turn_left_60"
        play_asset = "fleet"
        turn = next(a for a in exported["animations"] if a["name"] == play_clip)
        tracks = [t for t in track_data(exported, extra, turn) if t[0] != owned[0]]
        expected = {(t[0], t[1]) for t in source_tracks(source, blob)[2]}
        require(expected == {(t[0], t[1]) for t in tracks}, "rig", "unmatched corrected local source channels")
    # Check every playback channel at the join. The multi-cycle corrected asset
    # starts with a complete repaired source period.
    for _, prop, _, _, vals in tracks:
        begin, end = vals[0], vals[-1]
        if prop == "rotation" and end @ begin < 0:
            end = -end
        require(np.allclose(begin, end, atol=.00031 if prop == "rotation" else .000055, rtol=0),
                "loop", f"unclosed playback {prop} channel")
    times = np.linspace(0, period, 241)
    poses = pose_world(sample_swim(tracks, times), parents, defaults, len(times))
    front, _, yaw, pitch = axis_spans(poses, spine, rear)
    flat = front.mean(axis=0)
    flat[1] = 0
    require(np.linalg.norm(flat) > .5 and np.isfinite([yaw,pitch]).all(),
            "motion", "inconsistent planar bearing or nonfinite angular excursion")
    heading = unit(flat)
    # Prefer the terminal tail control; use the next animated posterior joint
    # if the endpoint has no rotation keys or has only a constant rotation.
    rotations = {idx:v for idx,prop,_,_,v in tracks if prop == "rotation"}
    driver = next((i for i in reversed(spine) if i in rotations and
                   np.ptp(np.abs(rotations[i] @ rotations[i][0])) > 1e-7), None)
    require(driver is not None, "motion", "no animated rotation on forward spinal chain")
    align = np.degrees(np.arccos(np.clip(front @ heading, -1, 1)))
    return {
        "id": fish, "name":spec["name"], "style":spec["style"],
        "forward":heading.round(9).tolist(), "up":[0,1,0], "bodyLength":float(length),
        "spine":[names[i] for i in spine], "tailBone":names[driver], "sourceClip":swim,
        "period":round(period,7), "tailRange":[round(float(yaw),5),round(float(pitch),5)],
        "gaitTreatment":treatment, "asset":play_asset, "playClip":play_clip, "omitRoot":omit_root,
        "nativeSha256":hashlib.sha256(raw).hexdigest(), "frontAngleP95":round(float(np.quantile(align,.95)),5),
        "frontAngleMax":round(float(align.max()),5),
    }


def worker(spec):
    try:
        return True, measure(spec)
    except Deferred as exc:
        return False, {**{k:spec[k] for k in ("id","name","style")}, "reason":exc.reason, "detail":str(exc)}


def stage(catalog, idx, log, jobs):
    by_id = {row["id"]:row for row in idx["models"]}
    previous = {row["id"]:row for row in idx["pending"]}
    pending, candidates = [], []
    for entry in catalog:
        fish = entry["name"]
        spec = by_id.get(fish)
        if spec and (spec["style"] == "fish" or fish in PILOTS):
            candidates.append(spec)
            continue
        reason = spec["style"] if spec else previous[fish]["reason"]
        detail = idx["guide"].get(reason, "此游姿需独立标定")
        pending.append({"id":fish,"name":entry["cn"],"style":spec["style"] if spec else "pending",
                        "reason":reason, "detail":detail})
    good = []
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for num, (ok, row) in enumerate(pool.map(worker, candidates, chunksize=4), 1):
            (good if ok else pending).append(row)
            if num % 100 == 0:
                print(f"{num}/{len(candidates)}, calibrated {len(good)}", flush=True)
    write(log/"calibration.json",{"models":good,"pending":pending})
    print("measured",len(good),"pending",len(pending),flush=True)


def assemble(catalog, log):
    from ac_direction_motion import calibrate_motion
    stage = read(log/"calibration.json")
    by_id = {r["name"]:r for r in catalog}
    ready = []
    for row in stage["models"]:
        assert row["id"] in by_id
        special = SPECIAL_MESHES.get(by_id[row["id"]]["mesh"])
        if row["id"] == "feb_fi_0768_01" and row["tailRange"][1] >= 50:
            special = ("multiaxis", "源尾轴的俯仰行程超过 50°，需独立核对多轴游姿")
        if special and row["id"] not in PILOTS:
            reason, detail = special
            stage["pending"].append({k:row[k] for k in ("id","name","style","tailRange","nativeSha256")}
                                    | {"reason":reason,"detail":detail})
            continue
        ready.append(row)
        prior = read(FLEET / (row["id"]+".json"))
        row["motion"] = calibrate_motion(prior)
    stage["models"] = ready
    order = {f["name"]:i for i,f in enumerate(catalog)}
    for rows in stage.values():
        rows.sort(key=lambda r:order[r["id"]])
    members = [r["id"] for group in stage.values() for r in group]
    assert len(members) == len(set(members)) == len(catalog) and set(members) == set(order)
    result = {"checked":len(catalog),**stage,"counts":dict(Counter(r["reason"] for r in stage["pending"]))}
    write(CRUISE/"fleet-profiles.json",result)
    print("published",len(result["models"]),result["counts"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log",type=Path,required=True)
    parser.add_argument("--jobs",type=int,default=4)
    parser.add_argument("--step",choices=["stage","publish","all"],default="all")
    options=parser.parse_args()
    options.log.mkdir(exist_ok=True,parents=True)
    # Import the game's sorting tables only in the parent process.
    from ac_display_order import sort_key
    catalog=sorted(read(PACK/"catalog.json"),key=sort_key)
    if options.step in ("stage","all"):
        stage(catalog,read(FLEET/"index.json"),options.log,options.jobs)
    if options.step in ("publish","all"):
        assemble(catalog,options.log)
