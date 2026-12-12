"""Serve only ZIP members on an isolated local origin and check its scene runtime."""
import asyncio
import hashlib
import http.server
import json
import mimetypes
from pathlib import Path
import sys
import threading
from urllib.parse import unquote, urlsplit
import zipfile

from playwright.async_api import async_playwright
from ac_scene_inventory import BASE, OUT, write_json

sys.stdout.reconfigure(encoding='utf-8')
QA = BASE / 'glb_verify/scene_restore_20261029'
LOG = Path('D:/GameRip/acefishing/logs/scene_restore_20261029')


async def main():
    package = OUT / 'acefishing-scenes.zip'
    sha = hashlib.sha256(package.read_bytes()).hexdigest()
    assert sha == (OUT / 'package.sha256').read_text('utf-8').split()[0]
    errors, bad_responses, failed_requests, models = [], [], [], []
    with zipfile.ZipFile(package) as archive:
        manifest = json.loads(archive.read('scenes/file_manifest.json'))
        assert manifest == json.loads((OUT / 'file_manifest.json').read_text('utf-8'))
        support = json.loads(archive.read('scenes/package_support.json'))
        names = set(archive.namelist())
        assert names == {'scenes/' + n for n in [*manifest, 'file_manifest.json']} | set(support['zipRootEntries'])
        for root, scene_copy in support['zipRootEntries'].items():
            raw = archive.read(root)
            assert raw == archive.read('scenes/' + scene_copy)
            assert hashlib.sha256(raw).hexdigest() == manifest[scene_copy]['sha256']
        assert 'scenes/assembled/index.html' in archive.read('index.html').decode('utf-8')
        launcher = archive.read('start_scene.bat').decode('ascii')
        assert 'py -3 -c' in launcher and '8792' in launcher and 'cd /d "%~dp0"' in launcher

        class Handler(http.server.BaseHTTPRequestHandler):
            def send_member(self, head=False):
                name = unquote(urlsplit(self.path).path).lstrip('/') or 'index.html'
                if name not in names:
                    self.send_error(404)
                    return
                body = archive.read(name)
                content_type = {'.js': 'text/javascript', '.glb': 'model/gltf-binary'}.get(Path(name).suffix)
                content_type = content_type or mimetypes.guess_type(name)[0] or 'application/octet-stream'
                self.send_response(200)
                self.send_header('Content-Type', content_type)
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                if not head:
                    self.wfile.write(body)

            def do_GET(self):
                self.send_member()

            def do_HEAD(self):
                self.send_member(True)

            def log_message(self, *_):
                pass

        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        origin = 'http://127.0.0.1:' + str(server.server_port)
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(args=['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
                page = await browser.new_page(viewport={'width':1440, 'height':1100})
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.on('response', lambda r: bad_responses.append({'url':r.url, 'status':r.status}) if r.status >= 400 and not r.url.endswith('/favicon.ico') else None)
                page.on('requestfailed', lambda r: failed_requests.append({'url':r.url, 'failure':r.failure}))
                await page.goto(origin + '/')
                await page.wait_for_function('window.sceneEnvironment && window.sceneData', timeout=60000)
                await page.wait_for_load_state('networkidle')
                assert urlsplit(page.url).path == '/scenes/assembled/index.html'
                for name in ['M_0014_01', 'M_8100_07', 'M_0013_03', 'M_0012_02']:
                    if not page.url.endswith('#' + name):
                        await page.goto(origin + '/scenes/assembled/index.html?zipqa=' + name + '#' + name)
                        await page.wait_for_function('window.sceneEnvironment && window.sceneData?.name==='+json.dumps(name), timeout=60000)
                    await page.wait_for_load_state('networkidle')
                    before = await page.evaluate('window.sceneEnvironment.diagnostics')
                    await page.wait_for_timeout(350)
                    after = await page.evaluate('window.sceneEnvironment.diagnostics')
                    assert after['boat'] and after['waterFrame'] > before['waterFrame'], (name, before, after)
                    if name == 'M_0013_03':
                        await page.wait_for_timeout(800)
                        order=await page.locator('#mv').evaluate("""el=>{const s=el[Object.getOwnPropertySymbols(el).find(k=>k.description==='scene')];const layer=name=>s.getObjectByName('acefishing_scene_particle_'+window.sceneData.emitters.findIndex(e=>e.name===name));const a=layer('Glow 1'),b=layer('Glow (1)');return {front:a?.renderOrder,back:b?.renderOrder,visible:a?.visible&&b?.visible};}""")
                        assert order['visible'] and order['front']>order['back'],order
                        after['zipCloudLayerOrder']=order
                    if name == 'M_0012_02':
                        await page.locator('#yaw').focus();await page.locator('#yaw').press('End')
                        await page.wait_for_timeout(100)
                        camera=await page.locator('#mv').evaluate("""el=>{const s=el[Object.getOwnPropertySymbols(el).find(k=>k.description==='scene')];return{...window.sceneEnvironment.diagnostics.camera,position:s.camera.position.toArray(),actualFov:s.camera.fov};}""")
                        assert camera['mode']=='manual' and camera['yawDegrees']==camera['limits']['max']
                        assert camera['position']==[0,4,0] and camera['actualFov']==60,camera
                        await page.locator('#centerView').click()
                        assert await page.evaluate('window.sceneEnvironment.diagnostics.camera.yawDegrees')==0
                        after['zipManualCamera']=camera
                    models.append({'name':name, 'diagnostics':after})
                    if name == 'M_0014_01':
                        await page.screenshot(path=str(QA / 'standalone_zip.png'))
                    print(name, 'ZIP-only runtime passed', flush=True)
                await page.wait_for_load_state('networkidle')
                await browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
    assert not errors and not bad_responses and not failed_requests, (errors, bad_responses, failed_requests)
    report = {'status':'passed', 'packageSha256':sha, 'manifestFiles':len(manifest),
              'zipEntries':len(names), 'rootSupportFiles':len(support['zipRootEntries']),
              'pageErrors':errors, 'badResponses':bad_responses, 'failedRequests':failed_requests,
              'models':models, 'scope':'All runtime files served only from the ZIP on an isolated origin. Launcher contents checked; Windows shell launcher not executed. Not a real-device visual equivalence claim.'}
    write_json(QA / 'zip_checks.json', report)
    write_json(LOG / 'zip_checks.json', report)
    print(json.dumps({k:report[k] for k in ['status','packageSha256','manifestFiles','zipEntries','rootSupportFiles','pageErrors']}, indent=2))


if __name__ == '__main__':
    asyncio.run(main())
