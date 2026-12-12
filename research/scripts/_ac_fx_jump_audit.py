"""Read-only native particle pass and GLB root-motion audit. No game parameter edits."""
import collections
import json
from pathlib import Path
import struct
import sys
import numpy as np
import UnityPy

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parents[1]
PACK = BASE / "packs/acefishing"
LOG = Path("D:/GameRip/acefishing/logs/fx_jump_20261028")
SRC = Path("D:/GameRip/acefishing/src/phone/files_all/files/patch_asset_2021357_1")
LOG.mkdir(parents=True, exist_ok=True)


def save(name, data):
    # Tag non-finite source floats instead of writing invalid JSON literals.
    text = json.dumps(data, ensure_ascii=False, default=str)
    value = json.loads(text, parse_constant=lambda v: {"$float": v})
    (LOG / name).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def fx_audit():
    fx = json.loads((PACK / "fx.json").read_text("utf-8"))
    result = []
    for bundle in sorted(set(x["bundle"] for x in fx.values())):
        env = UnityPy.load(str(SRC / bundle))
        names = {o.path_id: o.read().m_Name for o in env.objects if o.type.name == "GameObject"}
        renderer = {}
        for o in env.objects:
            if o.type.name != "ParticleSystemRenderer":
                continue
            r = o.read()
            mats = []
            for ptr in r.m_Materials:
                m = ptr.read()
                shader = m.m_Shader.read_typetree().get("m_ParsedForm", {})
                passes = []
                for sub in shader.get("m_SubShaders", []):
                    for p in sub.get("m_Passes", []):
                        state = p.get("m_State", {})
                        passes.append({k: state.get(k) for k in ("rtBlend0", "zTest", "zWrite", "culling")})
                mats.append({"name": m.m_Name, "shader": shader.get("m_Name"), "passes": passes,
                             "properties": ptr.read_typetree().get("m_SavedProperties")})
            rd = o.read_typetree()
            renderer[r.m_GameObject.path_id] = {"renderer": {k: rd.get(k) for k in
                ("m_RenderMode", "m_RenderAlignment", "m_Pivot", "m_Mesh", "m_Mesh1", "m_MeshCount", "m_Enabled")}, "materials": mats}
        for o in env.objects:
            if o.type.name != "ParticleSystem":
                continue
            d = o.read_typetree()
            go = d["m_GameObject"]["m_PathID"]
            result.append({"bundle": bundle, "go": names[go], "path_id": o.path_id,
                           **renderer.get(go, {}), "particle": d})
        print("audited", bundle, flush=True)
    save("fx_native_audit.json", result)
    summary = collections.Counter()
    meshes = collections.Counter()
    for r in result:
        meshes[str(r["renderer"].get("m_Mesh"))] += 1
        for m in r.get("materials", []):
            for p in m["passes"][:1]:
                b = p.get("rtBlend0") or {}
                summary[str((m["shader"], (b.get("srcBlend") or {}).get("val"), (b.get("destBlend") or {}).get("val"),
                             (p.get("zTest") or {}).get("val"), (p.get("zWrite") or {}).get("val"),
                             (p.get("culling") or {}).get("val")))] += 1
    print(json.dumps({"emitters": len(result), "shader_passes": summary, "meshes": meshes}, ensure_ascii=False, indent=2))


def load(p):
    data = p.read_bytes()
    n = struct.unpack_from("<I", data, 12)[0]
    return json.loads(data[20:20+n]), data[28+n:]


def acc(j, b, i):
    a = j["accessors"][i]
    v = j["bufferViews"][a["bufferView"]]
    n = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[a["type"]]
    return np.ndarray((a["count"], n), dtype="<f4", buffer=b,
        offset=v.get("byteOffset", 0)+a.get("byteOffset", 0), strides=(v.get("byteStride", n*4),4)).copy()


def tracks(j, b):
    out = {}
    for a in j.get("animations", []):
        for c in a["channels"]:
            if c["target"]["path"] != "translation":
                continue
            s = a["samplers"][c["sampler"]]
            key = (a["name"], j["nodes"][c["target"]["node"]].get("name", ""))
            out[key] = (acc(j,b,s["input"]).ravel(), acc(j,b,s["output"]))
    return out


def jump_audit():
    records = []
    for path in sorted((PACK / "fish").glob("*.glb")):
        j,b = load(path)
        current = tracks(j,b)
        backup = BASE / "fish_bak_rootmotion" / path.name
        source = Path("D:/GameRip/acefishing/build/fish_glb_v8") / path.name
        bt = tracks(*load(backup)) if backup.exists() else {}
        st = tracks(*load(source)) if source.exists() else {}
        for key, (times, values) in current.items():
            if not any(k in key[0].lower() for k in ("jump", "splash")):
                continue
            t,v = bt.get(key, (None,None))
            ts,vs = st.get(key, (None,None))
            match = t is not None and t.shape == times.shape and np.max(abs(times-t)) < 1e-6 and v.shape == values.shape
            source_agrees = match and ts is not None and vs.shape == v.shape and np.max(abs(v-vs)) < 1e-5
            records.append({"model": path.stem, "clip": key[0], "node": key[1], "duration": float(times[-1]),
                "current_span": np.ptp(values,axis=0).tolist(), "current_end_delta": (values[-1]-values[0]).tolist(),
                "backup_span": np.ptp(v,axis=0).tolist() if match else None,
                "backup_end_delta": (v[-1]-v[0]).tolist() if match else None,
                "max_diff": float(np.max(abs(values-v))) if match else None,
                "layout_times_match": bool(match), "backup_agrees_export_v8": bool(source_agrees)})
    save("jump_root_audit.json", records)
    changed = [r for r in records if (r["max_diff"] or 0) > 1e-6]
    print(json.dumps({"tracks": len(records), "models_with_jump_splash": len(set(r["model"] for r in records)),
        "changed_tracks": len(changed), "changed_models": len(set(r["model"] for r in changed)),
        "changed_and_source_agrees": sum(r["backup_agrees_export_v8"] for r in changed),
        "missing_backup_tracks": sum(not r["layout_times_match"] for r in records), "samples": changed[:3]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    (fx_audit if sys.argv[1] == "fx" else jump_audit)()
