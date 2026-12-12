"""Restore only proven native jump/splash translations. Default is read-only.

--apply: backup -> write original samples -> reread/bitwise verification.
The source backup must agree with the untouched v8 export and time layouts.
No axis is removed and no height/distance multiplier is applied.
"""
from pathlib import Path
import hashlib
import json
import shutil
import struct
import sys
import numpy as np

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parents[1]
FISH = BASE / "packs/acefishing/fish"
ORIGINAL = BASE / "fish_bak_rootmotion"
V8 = Path("D:/GameRip/acefishing/build/fish_glb_v8")
LOG = Path("D:/GameRip/acefishing/logs/fx_jump_20261028")
BACKUP = LOG / "before_native_motion"
APPLY = "--apply" in sys.argv


def load(p):
    data = bytearray(p.read_bytes())
    n = struct.unpack_from("<I", data, 12)[0]
    return data, json.loads(data[20:20+n]), 28+n


def view(j,b,bo,ai):
    a=j["accessors"][ai]; v=j["bufferViews"][a["bufferView"]]
    n={"SCALAR":1,"VEC3":3,"VEC4":4}[a["type"]]
    assert a["componentType"]==5126
    return np.ndarray((a["count"],n),dtype="<f4",buffer=b,
        offset=bo+v.get("byteOffset",0)+a.get("byteOffset",0),strides=(v.get("byteStride",n*4),4))


def tracks(j,b,bo):
    out={}
    for anim in j.get("animations",[]):
        if not any(k in anim.get("name","").lower() for k in ("jump","splash")): continue
        for c in anim["channels"]:
            if c["target"]["path"]!="translation":continue
            s=anim["samplers"][c["sampler"]]
            key=(anim["name"],j["nodes"][c["target"]["node"]].get("name",""))
            assert key not in out, key
            out[key]=(view(j,b,bo,s["input"]).ravel(),view(j,b,bo,s["output"]))
    return out


def main():
    LOG.mkdir(exist_ok=True,parents=True)
    records=[]; errors=[]
    for path in sorted(FISH.glob("*.glb")):
        p=ORIGINAL/path.name; q=V8/path.name
        if not p.exists():continue
        b,j,bo=load(path); old,j0,bo0=load(p)
        native=tracks(j0,old,bo0)
        if q.exists():
            qb,qj,qbo=load(q)
            original=tracks(qj,qb,qbo)
        else:original={}
        current=tracks(j,b,bo)
        edits=[]
        for key,(times,vals) in current.items():
            if key not in native:continue
            nt,nv=native[key]
            if vals.shape!=nv.shape or times.shape!=nt.shape or not np.array_equal(times,nt):
                errors.append((path.name,key,"time/shape mismatch"));continue
            if np.array_equal(vals,nv):continue
            if key not in original or not np.array_equal(original[key][0],nt) or not np.array_equal(original[key][1],nv):
                errors.append((path.name,key,"native backup does not agree with v8"));continue
            edits.append((key,vals,nv.copy()))
        if not edits:continue
        sha=hashlib.sha256(b).hexdigest()
        if APPLY:
            BACKUP.mkdir(exist_ok=True,parents=True)
            dest=BACKUP/path.name
            if dest.exists():
                assert hashlib.sha256(dest.read_bytes()).hexdigest()==sha, "Backup already exists with a different file: "+str(dest)
            else:shutil.copy2(path,dest)
        for key,vals,nv in edits: vals[:]=nv
        if APPLY:
            path.write_bytes(b)
            actual,j1,bo1=load(path)
            assert actual==b and j1==j
            after=tracks(j1,actual,bo1)
            for key,_,nv in edits: assert np.array_equal(after[key][1],nv), (path.name,key)
        records.append({"file":path.name,"sha256_before":sha,"sha256_after":hashlib.sha256(b).hexdigest(),
                        "channels":[list(key) for key,_,_ in edits],"reread_verified":APPLY})
    result={"applied":APPLY,"models":len(records),"channels":sum(len(r["channels"]) for r in records),
            "errors":errors,"records":records}
    (LOG/("native_motion_restore.json" if APPLY else "native_motion_plan.json")).write_text(
        json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="records"},ensure_ascii=False,indent=2))
    assert not errors, errors[:5]


if __name__=="__main__":main()
