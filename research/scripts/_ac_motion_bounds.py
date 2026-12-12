"""Measure actual skinned jump/splash geometry for a fixed whole-trajectory camera.

No animation samples or game motion parameters are changed. Camera metadata is
explicitly a web-viewer framing calculation, not a claim about the game's camera.
"""
from pathlib import Path
import json
import struct
import sys
import numpy as np

sys.stdout.reconfigure(encoding="utf-8")
BASE=Path(__file__).resolve().parents[1]
PACK=BASE/"packs/acefishing"
LOG=Path("D:/GameRip/acefishing/logs/fx_jump_20261028")
COMP={5120:np.int8,5121:np.uint8,5122:np.int16,5123:np.uint16,5125:np.uint32,5126:np.float32}
DIM={"SCALAR":1,"VEC2":2,"VEC3":3,"VEC4":4,"MAT4":16}


def array(j,b,ai):
    a=j["accessors"][ai];v=j["bufferViews"][a["bufferView"]];n=DIM[a["type"]]
    dt=np.dtype(COMP[a["componentType"]]).newbyteorder('<')
    x=np.ndarray((a["count"],n),dtype=dt,buffer=b,offset=v.get("byteOffset",0)+a.get("byteOffset",0),
                 strides=(v.get("byteStride",n*dt.itemsize),dt.itemsize)).astype(np.float64)
    if a.get("normalized") and a["componentType"]!=5126:
        x/=np.iinfo(dt).max
    return x


def interpolate(times,values,ts,rotation=False):
    if len(times)==1:return np.broadcast_to(values[0],(len(ts),values.shape[1])).copy()
    hi=np.searchsorted(times,ts,side="right").clip(1,len(times)-1);lo=hi-1
    k=((ts-times[lo])/np.maximum(1e-12,times[hi]-times[lo])).clip(0,1)[:,None]
    a,b=values[lo].copy(),values[hi].copy()
    if not rotation:return a+(b-a)*k
    dot=(a*b).sum(axis=1,keepdims=True)
    b=np.where(dot<0,-b,b);dot=np.abs(dot).clip(-1,1)
    theta=np.arccos(dot);den=np.sin(theta)
    safe=np.maximum(den,1e-12)
    out=np.where(dot>.9995,a+(b-a)*k,(np.sin((1-k)*theta)*a+np.sin(k*theta)*b)/safe)
    return out/np.maximum(np.linalg.norm(out,axis=1,keepdims=True),1e-12)


def local_matrices(t,q,s):
    out=np.zeros((*t.shape[:2],4,4));out[...,3,3]=1
    x,y,z,w=np.moveaxis(q,-1,0)
    out[...,0,0]=1-2*(y*y+z*z);out[...,0,1]=2*(x*y-z*w);out[...,0,2]=2*(x*z+y*w)
    out[...,1,0]=2*(x*y+z*w);out[...,1,1]=1-2*(x*x+z*z);out[...,1,2]=2*(y*z-x*w)
    out[...,2,0]=2*(x*z-y*w);out[...,2,1]=2*(y*z+x*w);out[...,2,2]=1-2*(x*x+y*y)
    out[...,:3,:3]*=s[...,None,:];out[...,:3,3]=t
    return out


def bounds(j,b,anim=None):
    nodes=j["nodes"];n=len(nodes)
    ts=np.array([0.])
    if anim:
        tt=np.unique(np.concatenate([array(j,b,s["input"]).ravel() for s in anim["samplers"]]))
        ts=np.unique(np.concatenate((tt,(tt[:-1]+tt[1:])/2)))
    t=np.broadcast_to(np.array([x.get("translation",[0,0,0]) for x in nodes]),(len(ts),n,3)).copy()
    q=np.broadcast_to(np.array([x.get("rotation",[0,0,0,1]) for x in nodes]),(len(ts),n,4)).copy()
    s=np.broadcast_to(np.array([x.get("scale",[1,1,1]) for x in nodes]),(len(ts),n,3)).copy()
    if anim:
        for ch in anim["channels"]:
            smp=anim["samplers"][ch["sampler"]]
            assert smp.get("interpolation","LINEAR")=="LINEAR"
            vals=interpolate(array(j,b,smp["input"]).ravel(),array(j,b,smp["output"]),ts,ch["target"]["path"]=="rotation")
            target={"translation":t,"rotation":q,"scale":s}[ch["target"]["path"]]
            target[:,ch["target"]["node"]]=vals
    local=local_matrices(t,q,s)
    parent=[-1]*n
    for i,node in enumerate(nodes):
        if "matrix" in node:local[:,i]=np.array(node["matrix"]).reshape(4,4).T
        for c in node.get("children",[]):parent[c]=i
    world=[None]*n
    def at(i):
        if world[i] is None:world[i]=local[:,i] if parent[i]<0 else at(parent[i])@local[:,i]
        return world[i]
    for i in range(n):at(i)
    lows=[];highs=[]
    for ni,node in enumerate(nodes):
        if "mesh" not in node:continue
        for prim in j["meshes"][node["mesh"]]["primitives"]:
            attrs=prim["attributes"];p=array(j,b,attrs["POSITION"])
            if "skin" not in node:
                out=np.einsum('tij,vj->tvi',world[ni][:,:3,:3],p)+world[ni][:,None,:3,3]
            else:
                skin=j["skins"][node["skin"]]
                ibm=array(j,b,skin["inverseBindMatrices"]).reshape(-1,4,4).transpose(0,2,1)
                matrices=np.stack([world[x] for x in skin["joints"]],axis=1)@ibm
                joints=array(j,b,attrs["JOINTS_0"]).astype(int)
                weights=array(j,b,attrs["WEIGHTS_0"])
                weights/=np.maximum(weights.sum(axis=1,keepdims=True),1e-12)
                out=np.zeros((len(ts),len(p),3))
                for slot in range(joints.shape[1]):
                    js=np.where(weights[:,slot]>0,joints[:,slot],0)
                    m=matrices[:,js]
                    out+=(np.einsum('tvij,vj->tvi',m[:,:,:3,:3],p)+m[:,:,:3,3])*weights[None,:,slot,None]
            assert np.isfinite(out).all()
            lows.append(out.min(axis=1));highs.append(out.max(axis=1))
    lo=np.min(lows,axis=(0,1));hi=np.max(highs,axis=(0,1));center=(lo+hi)/2
    # The union AABB's half diagonal encloses all sampled poses in every viewing direction.
    return {"min":lo.round(7).tolist(),"max":hi.round(7).tolist(),"center":center.round(7).tolist(),
            "radius":float(np.linalg.norm(hi-lo)/2),"duration":float(ts[-1]),"samples":len(ts)}


def main():
    result={};errors=[]
    for count,path in enumerate(sorted((PACK/"fish").glob("*.glb")),1):
        try:
            raw=path.read_bytes();n=struct.unpack_from("<I",raw,12)[0];j=json.loads(raw[20:20+n]);b=raw[28+n:]
            clips={a["name"]:bounds(j,b,a) for a in j.get("animations",[]) if any(x in a.get("name","").lower() for x in ("jump","splash"))}
            if clips:result[path.stem]={"rest":bounds(j,b),"clips":clips}
        except Exception as e:errors.append({"model":path.stem,"error":str(e)})
        if count%100==0:print("measured",count,"models",flush=True)
    assert not errors,errors
    (PACK/"motion.json").write_text(json.dumps(result,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    report={"models":len(result),"clips":sum(len(v["clips"]) for v in result.values()),"errors":errors,
            "basis":"actual skinned vertices at original keys and interval midpoints; fixed whole-trajectory union bounds; web camera metadata"}
    (LOG/"motion_bounds_report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=="__main__":main()
