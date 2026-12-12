"""Compare the two exported turn GLBs using the posed backbone and its motion."""
import hashlib
import json
import numpy as np
import ac_turn_sample as turn


def unit(vectors):
    return vectors / np.linalg.norm(vectors, axis=-1, keepdims=True)


def yaw(planar_vectors):
    return np.rad2deg(np.unwrap(np.arctan2(-planar_vectors[:, 0], -planar_vectors[:, 1])))


def clip_mesh(document, binary, clip_name, ts):
    nodes = document["nodes"]
    mesh_node, = [node for node in nodes if "mesh" in node]
    primitive, = document["meshes"][mesh_node["mesh"]]["primitives"]
    skin = document["skins"][mesh_node["skin"]]
    defaults = tuple(np.array([node.get(key, default) for node in nodes])
                     for key, default in [("translation", [0, 0, 0]), ("rotation", [0, 0, 0, 1]),
                                          ("scale", [1, 1, 1])])
    animation = next((clip for clip in document["animations"] if clip["name"] == clip_name), None)
    pose = (turn.sample_swim(list(turn.track_data(document, binary, animation)), ts) if animation else {})
    world = turn.pose_world(pose, turn.hierarchy(nodes), defaults, len(ts))
    inverse_bind = turn.array(document, binary, skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
    matrices = np.stack([world[i] for i in skin["joints"]], axis=1) @ inverse_bind
    attrs = primitive["attributes"]
    vertices = turn.array(document, binary, attrs["POSITION"])
    weights = turn.array(document, binary, attrs["WEIGHTS_0"])
    weights /= weights.sum(axis=1, keepdims=True)
    joints = turn.array(document, binary, attrs["JOINTS_0"]).astype(int)
    result = np.zeros((len(ts), len(vertices), 3))
    for slot in range(weights.shape[1]):
        index = np.where(weights[:, slot] > 0, joints[:, slot], 0)
        m = matrices[:, index]
        deformed = np.einsum("tvij,vj->tvi", m[:, :, :3, :3], vertices) + m[:, :, :3, 3]
        result += deformed * weights[None, :, slot, None]
    assert np.isfinite(result).all()
    root = next((world[i] for i, node in enumerate(nodes) if node["name"] == "CustomTurnRoot"), None)
    return result, root, primitive


def edge_stretch(vertices, neutral, edges, body_length):
    rest = np.linalg.norm(neutral[edges[:, 0]] - neutral[edges[:, 1]], axis=1)
    keep = rest > body_length * .001
    rest, edges = rest[keep], edges[keep]
    length = np.linalg.norm(vertices[:, edges[:, 0]] - vertices[:, edges[:, 1]], axis=2)
    # Positive for either stretching or pinching, with equal changes on a log scale.
    strain = np.abs(np.log(np.maximum(1e-9, length / rest)))
    peak_frame_p95 = np.quantile(strain, .95, axis=1)
    return {"edges": len(edges), "worstFrameP95DeviationPercent": float(np.expm1(peak_frame_p95.max()) * 100)}


def measure_model(path):
    raw = path.read_bytes()
    document, binary = turn.read_glb(raw)
    nodes = document["nodes"]
    ids = {node["name"]: index for index, node in enumerate(nodes)}
    spine = [ids["Bone_spine_%02d" % i] for i in range(1, 5)]
    defaults = tuple(np.array([node.get(key, default) for node in nodes])
                     for key, default in [("translation", [0, 0, 0]), ("rotation", [0, 0, 0, 1]),
                                          ("scale", [1, 1, 1])])
    result = {}
    for clip in document["animations"]:
        if clip["name"] not in turn.TURN_NAMES:
            continue
        tracks = list(turn.track_data(document, binary, clip))
        duration = float(max(track[3][-1] for track in tracks))
        ts = np.linspace(0, duration, 481)
        pose = turn.sample_swim(tracks, ts)
        world = turn.pose_world(pose, turn.hierarchy(nodes), defaults, len(ts))
        points = np.stack([world[i][:, :3, 3] for i in spine], axis=1)
        center = np.einsum("tnd,n->td", points, [.26, .40, .25, .09])
        velocity = np.gradient(center[:, [0, 2]], ts, axis=0)
        front = unit((points[:, 0] - points[:, 1])[:, [0, 2]])
        slip = np.rad2deg(np.arccos(np.clip(np.sum(unit(velocity) * front, axis=1), -1, 1)))
        speed = np.linalg.norm(velocity, axis=1)
        front_yaw = yaw(front)
        tail_heading = unit(world[spine[-1]][:, [0, 2], 0])
        relative_tail = (yaw(tail_heading) - front_yaw + 180) % 360 - 180
        result[clip["name"]] = {
            "sampleCount": len(ts),
            "actualForebodyHeadingDeltaDeg": float(front_yaw[-1] - front_yaw[0]),
            "maxSlipDeg": float(slip.max()),
            "maxForebodyYawRateDegPerSec": float(np.abs(np.gradient(front_yaw, ts)).max()),
            "durationSeconds": duration,
            "rmsSlipDeg": float(np.sqrt(np.mean(slip ** 2))),
            "p95SlipDeg": float(np.quantile(slip, .95)),
            "peakSpeedOverEarlyMin": float(speed.max() / speed[:len(ts) // 2].min()),
            "terminalSpeedOverPeak": float(speed[-1] / speed.max()),
            "peakAccelerationTimeSec": float(ts[np.gradient(speed, ts).argmax()]),
            "tailRelativeYawDegAt30to70Pct": [float(relative_tail[round(p * (len(ts) - 1))])
                                            for p in (.30, .40, .50, .60, .70)],
        }
    return {"sha256": hashlib.sha256(raw).hexdigest(), "clips": result}


def main():
    filename = "斑马鱼_自制左右转.glb"
    old_path = turn.LOG / "v2_final" / filename
    new_path = turn.PACK / "turn-sample" / filename
    before = measure_model(old_path)
    after = measure_model(new_path)
    ndoc, nbin = turn.read_glb(new_path.read_bytes())
    odoc, obin = turn.read_glb(old_path.read_bytes())
    source = turn.PACK / "fish" / (turn.MODEL + ".glb")
    sdoc, sbin = turn.read_glb(source.read_bytes())
    swim = next(clip for clip in sdoc["animations"] if clip["name"] == "ani_swim")
    source_tracks = list(turn.track_data(sdoc, sbin, swim))
    cycle = max(track[3][-1] for track in source_tracks)
    neutral, _, primitive = clip_mesh(sdoc, sbin, None, np.array([0.]))
    triangles = turn.array(sdoc, sbin, primitive["indices"]).astype(int).reshape(-1, 3)
    edges = np.unique(np.sort(triangles[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1), axis=0)
    length = np.ptp(neutral[0, :, 2])
    for name in turn.TURN_NAMES:
        old, new = before["clips"][name], after["clips"][name]
        new_animation = next(clip for clip in ndoc["animations"] if clip["name"] == name)
        local_tracks = [track for track in turn.track_data(ndoc, nbin, new_animation)
                        if ndoc["nodes"][track[0]]["name"] != "CustomTurnRoot"]
        assert len(local_tracks) == len(source_tracks)
        for original, looped in zip(source_tracks, local_tracks):
            assert looped[:3] == original[:3]
            count = len(original[3])
            assert np.array_equal(looped[4][:count], original[4])
            assert np.array_equal(looped[4][count:], original[4][1:])
            assert np.allclose(looped[3][count:] - cycle, original[3][1:], atol=2e-7)
        ts = np.linspace(0, 2 * cycle, 161)
        skin, root, _ = clip_mesh(ndoc, nbin, name, ts)
        native, _, _ = clip_mesh(sdoc, sbin, "ani_swim", np.mod(ts, cycle))
        old_skin, _, _ = clip_mesh(odoc, obin, name, np.linspace(0, cycle, 161))
        restored = (skin - root[:, None, :3, 3]) @ root[:, :3, :3]
        new["maxExtraDeformationInBodyLengths"] = float(np.linalg.norm(restored - native, axis=2).max() / length)
        new["mesh"] = edge_stretch(skin, neutral[0], edges, length)
        old["mesh"] = edge_stretch(old_skin, neutral[0], edges, length)
        assert new["maxExtraDeformationInBodyLengths"] < 2e-6
        assert abs(abs(new["actualForebodyHeadingDeltaDeg"]) - 90) < .01
        assert new["maxSlipDeg"] < 5
        assert new["maxForebodyYawRateDegPerSec"] < old["maxForebodyYawRateDegPerSec"]
        assert new["mesh"]["worstFrameP95DeviationPercent"] < old["mesh"]["worstFrameP95DeviationPercent"]
    report = {"before": before, "after": after,
              "method": "481 frames per clip read from exported GLBs. Project weighted four-joint center "
                        "and foremost actual spine segment onto XZ. Compare finite-difference travel "
                        "direction with that spine-segment tangent."}
    qa = turn.BASE / "glb_verify/turn_20261115/v3"
    qa.mkdir(parents=True, exist_ok=True)
    (qa / "kinematics_checks.json").write_text(json.dumps(report, indent=2), "utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
