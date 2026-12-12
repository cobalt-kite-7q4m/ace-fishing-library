# -*- coding: utf-8 -*-
"""用无头 Chromium + model-viewer 实拍若干条鱼，验证浏览器里贴图是否正常。"""
import asyncio
import os
import sys

from playwright.async_api import async_playwright

PKG = r"C:\Users\LOCAL_USER\Desktop\ai大学习\blender一号基地！\_game_assets\packs\acefishing"
OUT = r"D:\GameRip\acefishing\notes\diag"
NAMES = ["feb_fi_0002_01", "feb_fi_0004_01", "feb_fi_0014_01", "feb_fi_0133_01"]

HTML = """<!doctype html><html><head><meta charset="utf-8">
<style>html,body{margin:0;background:#111;display:flex}</style>
<script type="module" src="./_lib/model-viewer.min.js"></script>
</head><body>
%s
</body></html>"""

BOX = """<model-viewer src="./fish/%s.glb" camera-orbit="90deg 78deg 1.2m"
  exposure="1" shadow-intensity="0" style="width:420px;height:420px;background:#111">
</model-viewer>"""


async def main():
    page_html = HTML % "".join(BOX % n for n in NAMES)
    tmp = os.path.join(PKG, "_shot.html")
    open(tmp, "w", encoding="utf-8").write(page_html)
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--use-gl=angle", "--use-angle=swiftshader",
                                          "--enable-unsafe-swiftshader"])
        pg = await b.new_page(viewport={"width": 420 * len(NAMES), "height": 440})
        await pg.goto("file:///" + tmp.replace("\\", "/"))
        await pg.wait_for_timeout(6000)
        out = os.path.join(OUT, "browser_check.png")
        await pg.screenshot(path=out)
        print("截图", out)
        await b.close()


if __name__ == "__main__":
    asyncio.run(main())
