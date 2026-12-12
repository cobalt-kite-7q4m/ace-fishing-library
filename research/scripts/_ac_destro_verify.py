"""德斯特罗回归：原始粒子、Canvas 翻转、动画挂点、多角度实拍。

Run with the project's Python: _ac_destro_verify.py before|after
Reports go to D:/GameRip/acefishing/logs/destro_20261028/.
This script does not modify source bundles, models or particle definitions.
"""
import asyncio
import json
import pathlib
import struct
import sys

import UnityPy
from playwright.async_api import async_playwright

sys.stdout.reconfigure(encoding="utf-8")
BASE = pathlib.Path(__file__).resolve().parents[1]
PACK = BASE / "packs/acefishing"
LOG = pathlib.Path("D:/GameRip/acefishing/logs/destro_20261028")
OUT = BASE / "glb_verify/destro_20261028"
PHASE = sys.argv[1] if len(sys.argv) > 1 else "before"
LOG.mkdir(exist_ok=True, parents=True)
OUT.mkdir(exist_ok=True, parents=True)


def source_data():
    src = pathlib.Path("D:/GameRip/acefishing/src/phone/files_all/files/patch_asset_2021357_1/tex_0660_0661.unity3d")
    env = UnityPy.load(str(src))
    names = {o.path_id: o.read().m_Name for o in env.objects if o.type.name == "GameObject"}
    raw = []
    for o in env.objects:
        if o.type.name != "ParticleSystem":
            continue
        d = o.read_typetree()
        raw.append({"go": names[d["m_GameObject"]["m_PathID"]],
                    **{k: d.get(k) for k in ("moveWithTransform", "scalingMode", "simulationSpeed")},
                    "startSize": d["InitialModule"]["startSize"],
                    "startSizeY": d["InitialModule"]["startSizeY"],
                    "size3D": d["InitialModule"].get("size3D"),
                    "startSpeed": d["InitialModule"]["startSpeed"],
                    "sizeOverLife": d["SizeModule"]["curve"],
                    "UVModule": d.get("UVModule")})
    b = (PACK / "fish/feb_Fi_0661_01.glb").read_bytes()
    n = struct.unpack_from("<I", b, 12)[0]
    gltf = json.loads(b[20:20+n])
    return {"source": str(src), "particles": raw, "nodes": gltf["nodes"]}


PROBE = r"""() => {
 const mv=document.querySelector('model-viewer'), S=window.__FXS;
 const sg=mv[Object.getOwnPropertySymbols(mv).find(s=>s.description==='scene')];
 const graph=[]; sg.model.traverse(o=>graph.push({name:o.name,type:o.type,parent:o.parent?.name}));
 const match=(name)=>name.replace(/[\s_]+/g,'').toLowerCase();
 const emitters=S.emitters.map(em=>{
  let node=sg.model,i=0;
  while(i<em.def.chain.length){const c=node.children.find(c=>match(c.name)===match(em.def.chain[i].name)); if(!c)break; node=c;i++;}
  if(window.__FX.binding){const b=window.__FX.binding(sg.model,em.def.chain);node=b.node;i=b.matched;}
  const M=window.__FX.resolve(sg.model,em.def.chain);
  return {go:em.def.go, matched:i,total:em.def.chain.length,anchor:M.slice(12,15),
          scale:[Math.hypot(...M.slice(0,3)),Math.hypot(...M.slice(4,7)),Math.hypot(...M.slice(8,11))],
          simSpace:em.def.simSpace??null,scalingMode:em.def.scalingMode??null,
          particleCount:em.parts.length,drawn:S.drawn};
 });
 const source=document.createElement('canvas');source.width=2;source.height=2;
 const g=source.getContext('2d');g.fillStyle='#ff0000';g.fillRect(0,0,2,1);g.fillStyle='#0000ff';g.fillRect(0,1,2,1);
 const get=(flip)=>{const c=document.createElement('canvas');c.width=2;c.height=2;const d=c.getContext('2d');
   if(flip){d.translate(0,2);d.scale(1,-1);d.drawImage(source,0,0,2,2);}
   else d.drawImage(source,0,2,2,-2);
   return Array.from(d.getImageData(0,0,1,1).data);};
 return {graph,emitters,negativeHeightTop:get(false),transformFlipTop:get(true),
         src:mv.getAttribute('src'),animations:mv.availableAnimations,
         canvas:{w:S.canvas?.width,h:S.canvas?.height},fish:S.fish};
}"""


async def main():
    report = {"phase": PHASE, "source": source_data(), "views": [], "errors": []}
    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--use-gl=angle", "--enable-unsafe-swiftshader"])
        pg = await browser.new_page(viewport={"width": 900, "height": 700}, device_scale_factor=1)
        if PHASE == "before":
            await pg.route("**/_lib/fx/booster.js*", lambda route: route.fulfill(path=str(LOG / "backup/booster.js"), content_type="text/javascript"))
            await pg.route("**/fx.json", lambda route: route.fulfill(path=str(LOG / "backup/fx.json"), content_type="application/json"))
        await pg.add_init_script("let seed=661;Math.random=()=>((seed=(1664525*seed+1013904223)>>>0)/4294967296);")
        pg.on("pageerror", lambda e: report["errors"].append(str(e)))
        for th in (90, 40, 140):
            url = f"http://127.0.0.1:8791/_fxtest.html?glb=feb_Fi_0661_01.glb&th={th}&ph=78&rad=105"
            await pg.goto(url, wait_until="load")
            await pg.wait_for_function("window.READY===true && window.__FXS?.emitters.length===4", timeout=30000)
            await pg.wait_for_timeout(1200)
            state = await pg.evaluate(PROBE)
            shot = OUT / f"{PHASE}_{th}.png"
            await pg.screenshot(path=str(shot))
            report["views"].append({"angle": th, "screenshot": str(shot), **state})
        # Follow the exact animation samples; compare speed-zero particles to current emitter origin.
        report["motion"] = await pg.evaluate(r"""async () => {
          const mv=document.querySelector('model-viewer'), S=window.__FXS;
          const sg=mv[Object.getOwnPropertySymbols(mv).find(s=>s.description==='scene')];
          mv.animationName='ani_jump';mv.pause();
          const samples=[];
          for(const t of [0,0.3,0.6,0.9]) {
            mv.currentTime=t; await new Promise(r=>setTimeout(r,120));
            const em=S.emitters.find(x=>x.def.go==='01');
            const M=window.__FX.resolve(sg.model,em.def.chain), origin=M.slice(12,15);
            const distances=em.parts.map(p=>Math.hypot(...(p.world||p.p).map((v,i)=>v-origin[i])));
            samples.push({t,origin,maxWorldPositionDistance:Math.max(0,...distances),simSpace:em.def.simSpace??null});
          }
          return samples;
        }""")
        # Exercise the actual renderer with an asymmetric 2x2 texture, not a copied implementation.
        await pg.goto("http://127.0.0.1:8791/_fxtest.html?glb=feb_Fi_0661_01.glb&th=90&ph=78&rad=105&fxbloom=0", wait_until="load")
        await pg.wait_for_function("window.READY===true && window.__FXS?.emitters.length===4", timeout=30000)
        report["renderedUV"] = await pg.evaluate(r"""async () => {
          const mv=document.querySelector('model-viewer'), S=window.__FXS;
          const sg=mv[Object.getOwnPropertySymbols(mv).find(s=>s.description==='scene')];
          const em=S.emitters.find(x=>x.def.go==='01');S.emitters=[em];em.rate=0;
          em.def={...em.def,sizeCurve:null,colorLife:null,sheet:null};em.alpha0=1;
          const tex=document.createElement('canvas');tex.width=2;tex.height=2;const g=tex.getContext('2d');
          g.fillStyle='red';g.fillRect(0,0,2,1);g.fillStyle='blue';g.fillRect(0,1,2,1);em.tints=[tex];
          const M=window.__FX.resolve(sg.model,em.def.chain), O=M.slice(12,15);
          em.parts=[{age:0,life:1e6,p:em.def.simSpace===0?[0,0,0]:O.slice(),v:[0,0,0],size:0.4,sizeY:0.6,tint:0}];
          await new Promise(r=>setTimeout(r,100));
          const cam=sg.camera;cam.updateMatrixWorld();
          const V=cam.matrixWorldInverse.elements,P=cam.projectionMatrix.elements;
          const project=(p)=>{
            const q=[0,1,2,3].map(row=>V[row]*p[0]+V[row+4]*p[1]+V[row+8]*p[2]+V[row+12]);
            const r=[0,1,2,3].map(row=>P[row]*q[0]+P[row+4]*q[1]+P[row+8]*q[2]+P[row+12]*q[3]);
            return [(r[0]/r[3]*0.5+0.5)*S.canvas.width,(0.5-r[1]/r[3]*0.5)*S.canvas.height];
          };
          const scaled=em.def.scalingMode!==undefined;
          const sy=Math.hypot(M[4],M[5],M[6]);
          const h=scaled?0.6*sy:0.4*0.6;
          const read=(t)=>{const a=project(O.map((v,i)=>v+M[4+i]/sy*h*t));
             return Array.from(S.ctx.getImageData(Math.round(a[0]),Math.round(a[1]),1,1).data);};
          return {rootQuarter:read(0.25),tipQuarter:read(0.75),independentY:scaled,
                  sizeRatio:em.parts[0].sizeY/em.parts[0].size};
        }""")
        report["math"] = await pg.evaluate(r"""() => {
          if(!window.__FX.tint)return null;
          const c=document.createElement('canvas');c.width=1;c.height=1;
          c.src='synthetic-gray-128';const g=c.getContext('2d');g.fillStyle='rgb(128,128,128)';g.fillRect(0,0,1,1);
          const tinted=window.__FX.tint(c,[1,1,1]);
          const out=document.createElement('canvas');out.width=1;out.height=1;const d=out.getContext('2d');
          d.fillStyle='black';d.fillRect(0,0,1,1);d.globalCompositeOperation='lighter';d.drawImage(tinted,0,0);
          return {additiveGray:Array.from(d.getImageData(0,0,1,1).data),
                  sizeQuarter:window.__FX.curve([[0,1,0,0],[1,0,0,0]],0.25)};
        }""")
        if PHASE == "after":
            report["smoke"] = []
            names = ["feb_Fi_0660_01", *json.loads((PACK / "fx.json").read_text("utf-8")).keys()]
            for name in names:
                await pg.goto(f"http://127.0.0.1:8791/_fxtest.html?glb={name}.glb&th=90&ph=78&rad=150", wait_until="load")
                await pg.wait_for_function("window.READY===true", timeout=30000)
                await pg.wait_for_timeout(700)
                state = await pg.evaluate("({name:__FXS.fish,emitters:__FXS.emitters.length,drawn:__FXS.drawn,parts:__FXS.emitters.reduce((n,e)=>n+e.parts.length,0)})")
                shot = OUT / f"smoke_{name}.png"
                await pg.screenshot(path=str(shot))
                report["smoke"].append({"model": name, "screenshot": str(shot), **state})
                print(f"smoke {name}: {state}", flush=True)
            await pg.goto("http://127.0.0.1:8791/pages/m0012.html?q=德斯特罗", wait_until="load")
            await pg.wait_for_function("window.__FXS?.fish==='feb_Fi_0661_01' && document.querySelector('model-viewer')?.loaded", timeout=30000)
            await pg.wait_for_timeout(800)
            await pg.screenshot(path=str(OUT / "德斯特罗_图鉴页_修复后.png"))
        await browser.close()
    fn = LOG / f"verify_{PHASE}.json"
    fn.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"report": str(fn), "errors": report["errors"],
                      "canvas_test": {k: report["views"][0][k] for k in ("negativeHeightTop", "transformFlipTop")},
                      "emitters": report["views"][0]["emitters"], "motion": report["motion"],
                      "renderedUV": report["renderedUV"], "math": report["math"]}, ensure_ascii=False, indent=2))
    if PHASE == "after":
        assert not report["errors"], report["errors"]
        assert all(e["matched"] == 3 for e in report["views"][0]["emitters"]), "Animated Dummy root was not resolved"
        assert all(e["simSpace"] == 0 and e["scalingMode"] == 0 for e in report["views"][0]["emitters"])
        assert max(m["maxWorldPositionDistance"] for m in report["motion"]) < 1e-5, "Speed-zero flames detached from nozzle"
        a, b = report["motion"][0]["origin"], report["motion"][2]["origin"]
        assert sum((x-y)**2 for x, y in zip(a, b)) > 1e-4, "No animated anchor movement was exercised"
        uv = report["renderedUV"]
        assert uv["rootQuarter"][2] > uv["rootQuarter"][0], "Image bottom did not reach nozzle/root"
        assert uv["tipQuarter"][0] > uv["tipQuarter"][2], "Image top did not reach flame tip"
        assert abs(report["math"]["additiveGray"][0] - 128) <= 1, "Additive texture brightness was multiplied twice"
        assert abs(report["math"]["sizeQuarter"] - 0.84375) < 1e-9, "Original Hermite tangents were lost"
        assert report["smoke"][0]["emitters"] == 0, "0660 incorrectly gained 0661's fire"
        assert all(x["emitters"] > 0 and x["parts"] > 0 for x in report["smoke"][1:]), "A particle fish failed to attach"
        print("PASS: animated binding, Local simulation, inherited scale, actual-renderer UV flip")


asyncio.run(main())
