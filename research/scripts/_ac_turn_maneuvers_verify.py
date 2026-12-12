"""Read back the multi-angle pilot and render fixed-camera comparisons."""
import hashlib
import json

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.spatial.transform import Rotation

from ac_turn_library import original_gait
from ac_turn_maneuvers import MAKO, OUT, UP, unit
from ac_turn_sample import BASE, PACK, array, hierarchy, pose_world, read_glb, sample_swim, track_data
from _ac_render_turn_check import base_texture, draw_mesh
from _ac_turn_kinematics_audit import clip_mesh


QA = BASE / "glb_verify/turn_20261115/maneuvers"


def verify(model, doc, binary, profile):
    original, original_binary = read_glb((PACK / "fish" / (model + ".glb")).read_bytes())
    assert binary.startswith(original_binary) and doc["nodes"][:-1] == original["nodes"], model
    assert doc["animations"][:len(original["animations"])] == original["animations"], model
    for key in ("meshes", "materials", "textures", "images", "skins"):
        assert doc.get(key) == original.get(key), (model, key)
    _, period, native = original_gait(original, original_binary)
    root = len(doc["nodes"]) - 1
    assert doc["nodes"][root]["name"] == "CustomTurnRoot"
    parents = hierarchy(doc["nodes"])
    defaults = tuple(np.asarray([node.get(k, d) for node in doc["nodes"]]) for k, d in
                     [("translation", [0, 0, 0]), ("rotation", [0, 0, 0, 1]), ("scale", [1, 1, 1])])
    names = [node["name"] for node in doc["nodes"]]
    indices = [names.index(name) for name in profile["spine"]]
    weights = np.exp(-.5 * ((np.linspace(0, 1, len(indices)) - .30) / .28) ** 2)
    weights /= weights.sum()
    existing = {animation["name"] for animation in original["animations"]}
    additions = [animation for animation in doc["animations"] if animation["name"] not in existing]
    assert {animation["name"] for animation in additions} == profile["clips"].keys() - {profile["sourceClip"]}
    body_length = profile["bodyLength"]
    result = {}
    for animation in additions:
        name = animation["name"]
        quick = name.endswith("_quick")
        clip = profile["clips"][name]
        tracks = list(track_data(doc, binary, animation))
        pose_tracks = [item for item in tracks if item[0] != root]
        assert len(pose_tracks) == len(native), (model, name)
        for a, b in zip(native, pose_tracks):
            assert a[:3] == b[:3]
            if quick and a[0] in indices[1:-1] and a[1] == "rotation":
                native_rotation = sample_swim([a], b[3])[(a[0], "rotation")]
                extra = Rotation.from_quat(b[4]) * Rotation.from_quat(native_rotation).inv()
                degrees = np.degrees(extra.magnitude())
                expected = 4 if a[0] == indices[1] else 5
                assert abs(degrees.max() - expected) < .001 and max(degrees[0], degrees[-1]) < .001
                continue
            n = len(a[3])
            assert len(b[3]) == n + (n - 1) * (clip["cycles"] - 1)
            assert np.array_equal(a[3], b[3][:n]) and np.array_equal(a[4], b[4][:n]), (model, name)
            for cycle in range(1, clip["cycles"]):
                lo = n + (cycle - 1) * (n - 1)
                hi = lo + n - 1
                assert np.allclose(a[3][1:] + period * cycle, b[3][lo:hi], atol=5e-7, rtol=0)
                assert np.array_equal(a[4][1:], b[4][lo:hi]), (model, name, cycle)
        roots = {item[1]: item for item in tracks if item[0] == root}
        assert set(roots) == {"translation", "rotation"} and np.array_equal(roots["translation"][3], roots["rotation"][3])
        time = roots["rotation"][3].astype(float)
        assert np.all(np.diff(time) > 0) and len(time) == len(clip["pathXZ"])
        assert abs(time[-1] - clip["duration"]) < 4e-7
        motion = Rotation.from_quat(roots["rotation"][4])
        yaw = np.rad2deg(2 * np.arctan2(motion.as_quat()[:, 1], motion.as_quat()[:, 3]))
        entry = time <= (.09 if quick else .12) * time[-1]
        exit_run = time >= (.89 if quick else .88) * time[-1]
        assert np.allclose(yaw[entry], 0, atol=.001) and np.allclose(yaw[exit_run], clip["headingDegrees"], atol=.001)
        tilt = np.degrees(np.arccos(np.clip(motion.apply(UP)[:, 1], -1, 1)))
        expected_bank = profile["style"] == "cetacean" and abs(clip["headingDegrees"]) == 60
        assert 5 < tilt.max() < 7.01 if expected_bank else tilt.max() < .001, (model, name, tilt.max())
        world = pose_world(sample_swim(tracks, time), parents, defaults, len(time))
        line = np.stack([world[i][:, :3, 3] for i in indices], axis=1)
        center = np.einsum("tnd,n->td", line, weights)
        fore = line[:, 0] - line[:, 1]
        fore[:, 1] = 0
        tangents = np.gradient(center, time, axis=0)
        slip = np.degrees(np.arccos(np.clip(np.sum(unit(fore) * unit(tangents), axis=1), -1, 1)))
        error = np.max(np.linalg.norm(center[:, [0, 2]] - clip["pathXZ"], axis=1))
        assert error < max(4e-7, body_length * 3e-5) and slip.max() < 5.0, (model, name)
        speeds = np.linalg.norm(tangents, axis=1) / body_length
        assert np.min(speeds) > .70 and abs(speeds[0] - speeds[-1]) < .015
        result[name] = {
            "degrees": round(float(yaw[-1]), 4), "maxBodyTiltDeg": round(float(tilt.max()), 4),
            "maxSlipDeg": round(float(slip.max()), 4), "minimumSpeedLengthsPerSecond": round(float(speeds.min()), 4),
            "distanceBodyLengths": round(float(np.linalg.norm(np.diff(center, axis=0), axis=1).sum() / body_length), 4),
            "nativeCycles": clip["cycles"], "samples": len(time),
        }
        if quick:
            source_world = pose_world(sample_swim(native, time), parents, defaults, len(time))
            reference = np.stack([source_world[i][:, :3, 3] for i in indices], axis=1)
            lengths = np.linalg.norm(np.diff(line, axis=1), axis=2)
            original_lengths = np.linalg.norm(np.diff(reference, axis=1), axis=2)
            bone_error = np.max(np.abs(lengths - original_lengths)) / body_length
            assert bone_error < 5e-6, (model, name, bone_error)
            trans = roots["translation"][4]
            local_tail = motion.inv().apply(line[:, -1] - trans)
            ahead = unit(reference[:, 0] - reference[:, 1])
            inward = np.sign(clip["headingDegrees"]) * unit(np.cross(UP, ahead))
            inside = np.sum((local_tail - reference[:, -1]) * inward, axis=1) / body_length
            assert inside.max() > .01 and np.min(inside) > -.001, (model, name, inside.min(), inside.max())
            peak_yaw = np.max(np.abs(np.gradient(yaw, time)))
            assert peak_yaw < 130
            result[name].update(boneLengthErrorBodyLengths=float(bone_error),
                                inwardTailShiftBodyLengths=float(inside.max()), peakWrapperYawDegSec=float(peak_yaw))
            sample_times = np.linspace(0, time[-1], 25)
            before, _, primitive = clip_mesh(original, original_binary, profile["sourceClip"], sample_times)
            after, _, _ = clip_mesh(doc, binary, name, sample_times)
            triangles = array(doc, binary, primitive["indices"]).astype(int).reshape(-1, 3)
            edges = np.unique(np.sort(np.concatenate([triangles[:, [0, 1]], triangles[:, [1, 2]],
                                                      triangles[:, [2, 0]]]), axis=1), axis=0)
            edge_change = np.abs(np.linalg.norm(after[:, edges[:, 1]] - after[:, edges[:, 0]], axis=2)
                                 - np.linalg.norm(before[:, edges[:, 1]] - before[:, edges[:, 0]], axis=2))
            max_deformation = edge_change.max() / body_length
            assert max_deformation < .028, (model, name, max_deformation)
            result[name]["maxEdgeChangeBodyLengths"] = float(max_deformation)
    if model == MAKO:
        for side in ("left", "right"):
            normal = result[f"custom_turn_{side}_60"]
            fast = result[f"custom_turn_{side}_60_quick"]
            assert fast["distanceBodyLengths"] < .60 * normal["distanceBodyLengths"]
    return result


def render(profile, doc, binary, label, frame_count=33, width=270, height=230, *, quick=False, top=False):
    angles = profile["angles"]
    path = np.asarray(profile["clips"][f"custom_turn_left_{angles[0]}"]["pathXZ"])
    dx, dz = path[1] - path[0]
    front = unit(np.array([dx, 0., dz]))
    right = np.cross(front, UP)
    # The diagonal camera shows progress and vertical tail beats.
    axis_up = .8146 * UP + .58 * unit(front + right)
    towards = unit(np.cross(right - front, axis_up))
    axis_right = unit(np.cross(axis_up, towards))
    axes = np.stack((right, front, UP) if top else (axis_right, axis_up, towards), axis=1)
    if quick:
        labels = {"bank": "内倾快转", "fins": "原鳍节奏快转", "long_tail": "长体摆尾快转",
                  "native_tail": "原尾摆快转", "bottom": "原体轴快转", "native": "原游姿快转"}
        mode = profile.get("quickTreatment", "bank" if profile["style"] == "cetacean" else "spine")
        treatment = "60° " + labels.get(mode, "轻侧弯快转")
        entries = [("custom_turn_left_60", "60° 宽弧"), ("custom_turn_left_60_quick", treatment)]
        common_time = np.linspace(0, profile["clips"][entries[0][0]]["duration"], frame_count)
    else:
        entries = [(f"custom_turn_left_{angle}", f"左转 {angle}°") for angle in angles]
    projections = []
    for name, _ in entries:
        duration = profile["clips"][name]["duration"]
        time = np.minimum(common_time, duration) if quick else np.linspace(0, duration, frame_count)
        vertices, _, primitive = clip_mesh(doc, binary, name, time)
        projections.append(vertices @ axes)
    faces = array(doc, binary, primitive["indices"]).astype(int).reshape(-1, 3)
    uv = array(doc, binary, primitive["attributes"]["TEXCOORD_0"])
    texture = base_texture(doc, binary, primitive)
    common_extent = np.max([np.ptp(p[..., :2], axis=(0, 1)) for p in projections], axis=0)
    zoom = min((width - 42) / common_extent[0], (height - 68) / common_extent[1])
    backgrounds = []
    font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 17)
    for (_, title), projection in zip(entries, projections):
        xy = projection[..., :2]
        center = (xy.min(axis=(0, 1)) + xy.max(axis=(0, 1))) / 2
        xy[:] = (xy - center) * [zoom, -zoom] + [width / 2, height / 2 + 12]
        assert np.min(xy) > 0 and np.max(xy[:, :, 0]) < width and np.max(xy[:, :, 1]) < height
        panel = Image.new("RGB", (width, height), "#10202b")
        draw = ImageDraw.Draw(panel)
        draw.text((12, 9), f"{label} · {title}", fill="#e2eef6", font=font)
        for x in range(12, width, 25):
            for y in range(36, height, 25):
                draw.point((x, y), fill="#496576")
        backgrounds.append(panel)
    frames, visible = [], []
    for index in range(frame_count):
        strips = []
        for proj, panel in zip(projections, backgrounds):
            pixels = np.array(panel)
            visible.append(draw_mesh(pixels, proj[index], faces, uv, texture))
            strips.append(pixels)
        frames.append(np.concatenate(strips, axis=1))
    assert min(visible) > 70, (label, min(visible))
    return frames, min(visible)


def main():
    QA.mkdir(parents=True, exist_ok=True)
    index = json.loads((OUT / "index.json").read_text("utf-8"))
    report, pictures = {}, {"fish": [], "cetacean": []}
    for row in index["models"]:
        model = row["id"]
        raw = (OUT / (model + ".glb")).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == row["sha256"], model
        profile = json.loads((OUT / (model + ".json")).read_text("utf-8"))
        doc, binary = read_glb(raw)
        metrics = verify(model, doc, binary, profile)
        if model == MAKO:
            sky, sky_pixels = render(profile, doc, binary, "俯视", 41, 335, 238, quick=True, top=True)
            side, side_pixels = render(profile, doc, binary, "斜视", 41, 335, 238, quick=True)
            pictures["mako"] = [[np.concatenate((a, b), axis=0) for a, b in zip(sky, side)]]
            min_pixels = min(sky_pixels, side_pixels)
        else:
            frames, min_pixels = render(profile, doc, binary, row["name"])
            pictures[row["style"]].append(frames)
        report[model] = {"sha256": row["sha256"], "motions": metrics, "renderedLeftTurns": row["angles"],
                         "minimumCoveredPixels": min_pixels}
        print(model, len(metrics), min_pixels, flush=True)
    for style, name in [("fish", "普通鱼多角度"), ("cetacean", "鲸豚平转与内倾"), ("mako", "灰鲭鲨宽弧与轻侧弯快转")]:
        frames = [Image.fromarray(np.concatenate(frame, axis=0)) for frame in zip(*pictures[style])]
        gif = QA / (name + ".gif")
        pace = [60, 70, 70, 70] * 10 if style == "mako" else [115] * 32
        frames[0].save(gif, append_images=frames[1:], save_all=True, duration=pace + [550], loop=0)
        with Image.open(gif) as image:
            assert image.n_frames == len(frames) == len(pace) + 1
        frames[10 if style == "mako" else 18].save(QA / (name + "_中间帧.png"))
    (QA / "verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8")


if __name__ == "__main__":
    main()
