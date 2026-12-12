"""Independently read exported maneuvers and render representative fixed views."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json

import numpy as np
from PIL import Image

from ac_turn_fleet import AUDIT, OUT
from ac_turn_maneuvers import unit
from ac_turn_sample import BASE, hierarchy, pose_world, read_glb, sample_swim, track_data
from _ac_turn_maneuvers_verify import render


QA = BASE / "glb_verify/turn_20261115/fleet"


def verify_model(row):
    model = row["id"]
    raw = (OUT / (model + ".glb")).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == row["sha256"], model
    doc, binary = read_glb(raw)
    profile = json.loads((OUT / (model + ".json")).read_text("utf-8"))
    nodes = doc["nodes"]
    names = [node["name"] for node in nodes]
    spine = [names.index(name) for name in profile["spine"]]
    root = names.index("CustomTurnRoot")
    parents = hierarchy(nodes)
    defaults = tuple(np.asarray([node.get(k, d) for node in nodes]) for k, d in
                     [("translation", [0, 0, 0]), ("rotation", [0, 0, 0, 1]), ("scale", [1, 1, 1])])
    weight = np.exp(-.5 * ((np.linspace(0, 1, len(spine)) - .30) / .28) ** 2)
    weight /= weight.sum()
    expected = {name for name in profile["clips"] if name != profile["sourceClip"]}
    added = [c for c in doc["animations"] if c["name"] in expected]
    assert {c["name"] for c in added} == expected
    motions, problems = {}, {}
    for clip in added:
        name = clip["name"]
        meta = profile["clips"][name]
        tracks = list(track_data(doc, binary, clip))
        root_time = next(t for i, key, _, t, vals in tracks if i == root and key == "rotation").astype(float)
        idx = np.rint(np.linspace(0, len(root_time) - 1, 29)).astype(int)
        timer = root_time[idx]
        bump = .28 * np.min(np.diff(root_time))
        before = np.maximum(timer - bump, 0.)
        after = np.minimum(timer + bump, root_time[-1])
        all_times = np.r_[timer, before, after]
        world = pose_world(sample_swim(tracks, all_times), parents, defaults, len(all_times))
        points = np.stack([world[j][:, :3, 3] for j in spine], axis=1)
        shoulder = np.einsum("tnd,n->td", points, weight)
        at, lo, hi = np.split(shoulder, 3)
        discrepancy = np.linalg.norm(at[:, [0, 2]] - np.asarray(meta["pathXZ"])[idx], axis=1)
        assert discrepancy.max() < max(5e-5 * profile["bodyLength"], 5e-7), (model, name, discrepancy.max())
        facing = points[:len(timer), 0] - points[:len(timer), 1]
        facing[:, 1] = 0
        velocity = (hi - lo) / (after - before)[:, None]
        slip = np.degrees(np.arccos(np.clip(np.sum(unit(facing) * unit(velocity), axis=1), -1., 1.)))
        speeds = np.linalg.norm(velocity, axis=1) / profile["bodyLength"]
        heading = np.degrees(np.unwrap(np.arctan2(-facing[:, 0], -facing[:, 2])))
        turn = float(heading[-1] - heading[0])
        assert abs(turn - meta["headingDegrees"]) < .15, (model, name, turn)
        if speeds.min() <= .35 or slip.max() >= 8:
            problems[name] = {"time": float(timer[slip.argmax()]), "minSpeed": float(speeds.min()),
                              "maxSlipDeg": float(slip.max())}
        motions[name] = {"maxSlipDeg": round(float(slip.max()), 5), "headingDeltaDeg": round(turn, 5),
                         "minSpeedBodyLengthsPerSecond": round(float(speeds.min()), 5),
                         "maxPathError": float(discrepancy.max())}
    return model, motions, problems


def compare_examples(manifest):
    by_id = {row["id"]: row for row in manifest["models"]}
    examples = [
        (by_id["feb_fi_0286_01"], "灰鲭鲨快弯", True),
        (by_id["feb_fi_0404_01"], "长江海豚内倾快弯", True),
    ]
    for row in manifest["models"]:
        if row["style"] not in {"paired_fins", "long_body", "flatfish"}:
            continue
        doc, _ = read_glb((OUT / (row["id"] + ".glb")).read_bytes())
        mesh_nodes = [n for n in doc["nodes"] if "mesh" in n]
        if len(mesh_nodes) == 1 and len(doc["meshes"][mesh_nodes[0]["mesh"]]["primitives"]) == 1:
            examples.append((row, "特殊骨架宽弧", False))
            break
    result = {}
    for row, title, quick in examples:
        model = row["id"]
        profile = json.loads((OUT / (model + ".json")).read_text("utf-8"))
        doc, binary = read_glb((OUT / (model + ".glb")).read_bytes())
        frames, coverage = render(profile, doc, binary, row["name"], 41, 345, 250, quick=quick, top=True)
        images = [Image.fromarray(frame) for frame in frames]
        # Compare routes on the same timeline within each quick-turn GIF.
        duration = profile["clips"]["custom_turn_left_60"]["duration"] if quick else 2.8
        times = np.rint(np.linspace(0, duration * 100, len(images))).astype(int)
        gif = QA / (title + ".gif")
        images[0].save(gif, append_images=images[1:], save_all=True,
                       duration=[10 * int(t) for t in np.diff(times)] + [500], loop=0)
        with Image.open(gif) as saved:
            assert saved.n_frames == len(images)
        images[10].save(QA / (title + "_中间帧.png"))
        result[model] = {"name": row["name"], "image": gif.name, "minimumCoveredPixels": coverage}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    QA.mkdir(exist_ok=True, parents=True)
    manifest = json.loads((OUT / "index.json").read_text("utf-8"))
    verified, problems = {}, {}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for index, (model, motions, failed) in enumerate(pool.map(verify_model, manifest["models"], chunksize=4), 1):
            verified[model] = motions
            if failed:
                problems[model] = failed
            if index % 100 == 0:
                print("Read back", index, flush=True)
    (AUDIT / "interpolation_issues.json").write_text(json.dumps(problems, ensure_ascii=False, indent=2), "utf-8")
    if problems:
        raise SystemExit(f"{len(problems)} models failed the inter-key motion check. See interpolation_issues.json")
    examples = compare_examples(manifest)
    summary = {"models": len(verified), "clips": sum(len(m) for m in verified.values()),
               "maxSlipDeg": max(m["maxSlipDeg"] for row in verified.values() for m in row.values()),
               "examples": examples}
    result = dict(summary, verified=verified)
    for path in (QA / "verification.json", AUDIT / "verification.json"):
        path.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
