"""Render the reviewed ZebraDanio GLB with a fixed orthographic view for playback QA."""
import io
import hashlib
import json
import numpy as np
from PIL import Image, ImageDraw, ImageFont

import ac_turn_sample as turn
from _ac_turn_kinematics_audit import clip_mesh


def base_texture(document, binary, primitive):
    material = document["materials"][primitive["material"]]
    texture_id = material["pbrMetallicRoughness"]["baseColorTexture"]["index"]
    image_id = document["textures"][texture_id]["source"]
    view = document["bufferViews"][document["images"][image_id]["bufferView"]]
    start = view.get("byteOffset", 0)
    with Image.open(io.BytesIO(binary[start:start + view["byteLength"]])) as source:
        return np.array(source.convert("RGBA"))


def draw_mesh(frame, screen, faces, uv, texture):
    depth = np.full(frame.shape[:2], -np.inf)
    height, width = frame.shape[:2]
    for face in faces:
        p = screen[face]
        x0, y0 = np.maximum(np.floor(p[:, :2].min(axis=0)).astype(int), 0)
        x1, y1 = np.minimum(np.ceil(p[:, :2].max(axis=0)).astype(int), [width - 1, height - 1])
        if x1 < x0 or y1 < y0:
            continue
        p0, p1, p2 = p
        a, b = p1[:2] - p0[:2], p2[:2] - p0[:2]
        det = a[0] * b[1] - a[1] * b[0]
        if abs(det) < 1e-5:
            continue
        x = np.arange(x0, x1 + 1)[None, :] + .5 - p0[0]
        y = np.arange(y0, y1 + 1)[:, None] + .5 - p0[1]
        s = (x * b[1] - y * b[0]) / det
        t = (a[0] * y - a[1] * x) / det
        z = p0[2] + s * (p1[2] - p0[2]) + t * (p2[2] - p0[2])
        region = np.s_[y0:y1 + 1, x0:x1 + 1]
        buffer = depth[region]
        mask = (s >= 0) & (t >= 0) & (s + t <= 1) & (z > buffer)
        if not np.any(mask):
            continue
        u0, u1, u2 = uv[face]
        texels = u0 + s[mask, None] * (u1 - u0) + t[mask, None] * (u2 - u0)
        th, tw = texture.shape[:2]
        pos = (texels * [tw, th]).astype(int).clip(0, [tw - 1, th - 1])
        rgba = texture[pos[:, 1], pos[:, 0]]
        yy, xx = np.nonzero(mask)
        opaque = rgba[:, 3] > 100
        yy, xx = yy[opaque], xx[opaque]
        buffer[yy, xx] = z[yy, xx]
        frame[region][yy, xx] = rgba[opaque, :3]
    return int(np.isfinite(depth).sum())


def main():
    qa = turn.BASE / "glb_verify/turn_20261115/v3"
    model_dir = turn.PACK / "turn-sample"
    profile = json.loads((model_dir / "sample.json").read_text("utf-8"))
    raw = (model_dir / "斑马鱼_自制左右转.glb").read_bytes()
    doc, binary = turn.read_glb(raw)
    ts = np.linspace(0, profile["duration"], 65)
    pane_width, pane_height = 360, 320
    projections = []
    # Fixed slightly oblique top view. The camera does not track the fish.
    right = np.array([1., 0., 0.])
    up = np.array([0., .31, -.95073656])
    up /= np.linalg.norm(up)
    towards = np.cross(right, up)
    axes = np.stack((right, up, towards), axis=1)
    for name in turn.TURN_NAMES:
        positions, _, primitive = clip_mesh(doc, binary, name, ts)
        projected = positions @ axes
        projections.append(projected)
    faces = turn.array(doc, binary, primitive["indices"]).astype(int).reshape(-1, 3)
    uv = turn.array(doc, binary, primitive["attributes"]["TEXCOORD_0"])
    texture = base_texture(doc, binary, primitive)
    spans = [np.ptp(points[:, :, :2], axis=(0, 1)) for points in projections]
    sizing = min((pane_width - 72) / max(s[0] for s in spans),
                 (pane_height - 106) / max(s[1] for s in spans))
    for projected in projections:
        xy = projected[:, :, :2]
        center = (xy.min(axis=(0, 1)) + xy.max(axis=(0, 1))) / 2
        xy[:] = (xy - center) * [sizing, -sizing] + [pane_width / 2, pane_height / 2 + 12]

    background = Image.new("RGB", (pane_width * 2, pane_height), "#0f1e2b")
    draw = ImageDraw.Draw(background)
    font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 19)
    for x in range(16, background.width, 24):
        for y in range(54, background.height - 24, 24):
            draw.point((x, y), fill="#506a7b")
    draw.line((pane_width, 0, pane_width, pane_height), fill="#314858", width=1)
    draw.text((18, 15), "左转 90°", fill="#dceaf2", font=font)
    draw.text((pane_width + 18, 15), "右转 90°", fill="#dceaf2", font=font)
    frames = []
    coverage = []
    for index in range(len(ts)):
        panes = [np.array(background.crop((i * pane_width, 0, (i + 1) * pane_width, pane_height)))
                 for i in range(2)]
        pixels = [draw_mesh(pane, points[index], faces, uv, texture) for pane, points in zip(panes, projections)]
        coverage.extend(pixels)
        frames.append(Image.fromarray(np.concatenate(panes, axis=1)))
    assert min(coverage) > 250
    target = qa / "宽弧左右转.gif"
    frames[0].save(target, save_all=True, append_images=frames[1:], loop=0, optimize=False,
                   duration=[40] * (len(frames) - 1) + [500])
    with Image.open(target) as saved:
        assert saved.n_frames == len(ts)
    frames[32].save(qa / "wide_mid.png")
    report = {"frames": len(ts), "minCoveredPixels": min(coverage), "output": str(target),
              "modelSha256": hashlib.sha256(raw).hexdigest(), "renderedClips": list(turn.TURN_NAMES),
              "camera": "fixed orthographic view, common scale"}
    (qa / "render_checks.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
