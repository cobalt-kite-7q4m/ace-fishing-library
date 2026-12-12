"""Read the published turn keys and render fixed-camera motion comparisons."""
import argparse
import hashlib
import json

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from ac_turn_sample import BASE, TURN_NAMES, array, hierarchy, pose_world, read_glb, sample_swim, track_data
from ac_turn_library import AUDIT, OUT
from _ac_render_turn_check import base_texture, draw_mesh
from _ac_turn_kinematics_audit import clip_mesh


def verify_motion(model, row, sidecar, doc, binary):
    nodes = doc["nodes"]
    parents = hierarchy(nodes)
    defaults = tuple(np.array([node.get(key, default) for node in nodes])
                     for key, default in [("translation", [0, 0, 0]), ("rotation", [0, 0, 0, 1]),
                                          ("scale", [1, 1, 1])])
    spine = [next(i for i, node in enumerate(nodes) if node["name"] == name) for name in row["spineNodes"]]
    weights = np.exp(-.5 * ((np.linspace(0, 1, len(spine)) - .34) / .28) ** 2)
    weights /= weights.sum()
    root = len(nodes) - 1
    assert nodes[root]["name"] == "CustomTurnRoot", model
    metrics = {}
    for name, side in zip(TURN_NAMES, (1, -1)):
        clip = next(clip for clip in doc["animations"] if clip["name"] == name)
        tracks = list(track_data(doc, binary, clip))
        root_tracks = {track[1]: track for track in tracks if track[0] == root}
        assert set(root_tracks) == {"translation", "rotation"}, model
        t = root_tracks["translation"][3]
        assert len(t) == 121 and np.all(np.diff(t) > 0) and t[-1] == sidecar["duration"], model
        q = root_tracks["rotation"][4]
        angle = np.rad2deg(2 * np.arctan2(q[:, 1], q[:, 3]))
        assert abs(angle[0]) < .001 and abs(angle[-1] - side * 90) < .001, model
        assert np.min(np.diff(side * angle)) >= -1e-4, model
        world = pose_world(sample_swim(tracks, t), parents, defaults, len(t))
        positions = np.stack([world[i][:, :3, 3] for i in spine], axis=1)
        center = np.einsum("tnd,n->td", positions, weights)
        expected = sidecar["clips"][name]["pathXZ"]
        path_error = np.max(np.linalg.norm(center[:, [0, 2]] - expected, axis=1))
        assert path_error < max(3e-7, 5e-5 * row["bodyLength"]), (model, name, path_error)
        tangent = np.gradient(center, t.astype(float), axis=0)
        front = positions[:, 0] - positions[:, 1]
        front[:, 1] = 0
        cos = np.sum(front * tangent, axis=1) / (np.linalg.norm(front, axis=1) * np.linalg.norm(tangent, axis=1))
        slip = float(np.rad2deg(np.arccos(np.clip(cos, -1, 1))).max())
        assert slip < 5.1, (model, name, slip)
        metrics[name] = {"maxSlipDeg": round(slip, 4), "pathErrorWorldUnits": float(path_error)}
    return metrics


def render_sample(model, label, sidecar, doc, binary, frame_count, width, height):
    points = np.asarray(sidecar["clips"][TURN_NAMES[0]]["pathXZ"])
    dx, dz = points[1] - points[0]
    forward = np.array([dx, 0., dz])
    forward /= np.linalg.norm(forward)
    zenith = np.array([0., 1., 0.])
    right = np.cross(forward, zenith)
    up = .95 * forward + .31225 * zenith
    axes = np.stack((right, up, np.cross(right, up)), axis=1)
    frames = np.linspace(0, sidecar["duration"], frame_count)
    projections = []
    for clip in TURN_NAMES:
        vertices, _, primitive = clip_mesh(doc, binary, clip, frames)
        projections.append(vertices @ axes)
    uv = array(doc, binary, primitive["attributes"]["TEXCOORD_0"])
    faces = array(doc, binary, primitive["indices"]).astype(int).reshape(-1, 3)
    texture = base_texture(doc, binary, primitive)
    extent = np.max([np.ptp(p[:, :, :2], axis=(0, 1)) for p in projections], axis=0)
    scale = min((width - 44) / extent[0], (height - 65) / extent[1])
    for points in projections:
        xy = points[:, :, :2]
        center = (xy.min(axis=(0, 1)) + xy.max(axis=(0, 1))) / 2
        xy[:] = (xy - center) * [scale, -scale] + [width / 2, height / 2 + 13]
        assert np.min(xy) > 0 and np.max(xy[:, :, 0]) < width and np.max(xy[:, :, 1]) < height, model
    bg = Image.new("RGB", (width, height), "#101e2b")
    draw = ImageDraw.Draw(bg)
    font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 17)
    draw.text((12, 8), label, fill="#e7f4f7", font=font)
    for x in range(14, width, 22):
        for y in range(37, height, 22):
            draw.point((x, y), fill="#4b6577")
    tiles, coverage = [], []
    for frame in range(frame_count):
        row = []
        for points in projections:
            pane = np.array(bg)
            coverage.append(draw_mesh(pane, points[frame], faces, uv, texture))
            row.append(pane)
        tiles.append(np.concatenate(row, axis=1))
    assert min(coverage) > 90, (model, min(coverage))
    return tiles, min(coverage)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("examples", nargs="+", help="Representative single-mesh models for the visual comparison")
    args = parser.parse_args()
    library = json.loads((OUT / "index.json").read_text("utf-8"))
    reports = {r["model"]: r for r in map(json.loads, (AUDIT / "full_audit.jsonl").read_text("utf-8").splitlines())}
    checks, specimens = {}, {}
    frame_count = 37
    for entry in library["models"]:
        model = entry["id"]
        raw = (OUT / (model + ".glb")).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == entry["sha256"] == reports[model]["resultSha256"], model
        sidecar = json.loads((OUT / (model + ".json")).read_text("utf-8"))
        doc, binary = read_glb(raw)
        checks[model] = verify_motion(model, reports[model], sidecar, doc, binary)
        if model in args.examples:
            pictures, minimum = render_sample(model, entry["name"], sidecar, doc, binary, frame_count, 275, 218)
            specimens[model] = {"frames": pictures, "minPixels": minimum, "name": entry["name"]}
    assert set(specimens) == set(args.examples)
    qa = BASE / "glb_verify/turn_20261115/library"
    qa.mkdir(exist_ok=True, parents=True)
    header = Image.new("RGB", (550, 40), "#142a38")
    draw = ImageDraw.Draw(header)
    font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 19)
    draw.text((12, 8), "宽弧左转", fill="#d9f1ed", font=font)
    draw.text((287, 8), "宽弧右转", fill="#d9f1ed", font=font)
    images = [Image.fromarray(np.concatenate([np.array(header)] +
              [specimens[model]["frames"][i] for model in args.examples], axis=0)) for i in range(frame_count)]
    picture = qa / "宽弧转向对照.gif"
    images[0].save(picture, save_all=True, append_images=images[1:], loop=0, optimize=False,
                   duration=[100] * (len(images) - 1) + [500])
    with Image.open(picture) as image:
        assert image.n_frames == frame_count
    images[len(images) // 2].save(qa / "中间帧.png")
    result = {
        "modelsChecked": len(checks), "clipsChecked": len(checks) * 2,
        "maxSlipDeg": max(motion["maxSlipDeg"] for row in checks.values() for motion in row.values()),
        "framesPerExample": frame_count, "byModel": checks,
        "examples": {model: {key: value for key, value in data.items() if key != "frames"}
                     for model, data in specimens.items()},
    }
    (qa / "verification.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "byModel"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
