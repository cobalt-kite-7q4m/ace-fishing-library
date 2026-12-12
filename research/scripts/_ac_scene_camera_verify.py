"""Check fixed-position yaw, real pointer controls, touch, reset and mode switching."""
import asyncio,hashlib,json,math,sys
from pathlib import Path
from playwright.async_api import async_playwright
from ac_scene_inventory import BASE,OUT,write_json

sys.stdout.reconfigure(encoding='utf-8')
QA=BASE/'glb_verify/scene_camera_20261029';QA.mkdir(parents=True,exist_ok=True)
LOG=Path('D:/GameRip/acefishing/logs/scene_camera_20261029')
PRODUCT=OUT/'assembled'


async def pose(page):
    return await page.locator('#mv').evaluate("""el=>{const s=el[Object.getOwnPropertySymbols(el).find(k=>k.description==='scene')],V=s.camera.position.constructor;return{...window.sceneEnvironment.diagnostics.camera,position:s.camera.position.toArray(),world:s.camera.getWorldPosition(new V()).toArray(),direction:s.camera.getWorldDirection(new V()).toArray(),rightY:s.camera.matrixWorld.elements[1],actualFov:s.camera.fov,controls:el.cameraControls};}""")


def check_pose(p,yaw,source):
    assert p['mode']=='manual' and abs(p['yawDegrees']-yaw)<1e-8,p
    assert p['position']==source['position'] and p['world']==source['position'],p
    assert p['actualFov']==source['fov'] and abs(p['rightY'])<1e-8,p
    a=yaw*math.pi/180;x=source['eulerUnity'][0]*math.pi/180
    expected=[math.sin(a)*math.cos(x),-math.sin(x),-math.cos(a)*math.cos(x)]
    assert max(abs(v-e) for v,e in zip(p['direction'],expected))<1e-7,(p,expected)


async def touch_drag(cdp,x,y,dx,dy):
    await cdp.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[{'x':x,'y':y}]})
    for fraction in [.25,.5,.75,1]:
        await cdp.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[{'x':x+dx*fraction,'y':y+dy*fraction}]})
        await asyncio.sleep(.03)
    await cdp.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})


async def main():
    source=json.loads((PRODUCT/'camera.json').read_text('utf-8'));lo=source['manualYaw']['min'];hi=source['manualYaw']['max']
    checked=[PRODUCT/n for n in ['index.html','runtime.js','camera.js','camera.json','lighting.js','particles.js','particle-math.js','particle-renderer.js']]
    hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in checked}
    assert -5.1<lo<0<hi<5.1
    scenes=[json.loads(p.read_text('utf-8')) for p in (PRODUCT/'data').glob('*.json')]
    assert len(scenes)==73 and all(s['nativeCamera']=={'position':[0,4,0],'eulerUnity':[30,0,0],'fov':60} for s in scenes)
    report={'status':'running','pageErrors':[],'codeHashes':hashes,'models':[]}
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(args=['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
        page=await browser.new_page(viewport={'width':1440,'height':1100},has_touch=True)
        page.on('pageerror',lambda e:report['pageErrors'].append(str(e)))
        page.on('console',lambda m:report['pageErrors'].append(m.text) if m.type=='error' else None)
        await page.goto('http://127.0.0.1:8791/scenes/assembled/index.html?v=20261029e#M_0012_02')
        await page.wait_for_function("window.sceneEnvironment && window.sceneData?.name==='M_0012_02'",timeout=60000)
        await page.locator('#cycle').select_option('1')
        check_pose(await pose(page),0,source)
        await page.screenshot(path=str(QA/'center.png'))
        for key,expected,label in [('End',hi,'right'),('Home',lo,'left')]:
            await page.locator('#yaw').focus();await page.locator('#yaw').press(key);await page.wait_for_timeout(100)
            state=await pose(page);check_pose(state,expected,source)
            assert ('右' if expected>0 else '左') in await page.locator('#yawValue').inner_text()
            await page.screenshot(path=str(QA/(label+'.png')));report[label]=state
        await page.locator('#centerView').click();check_pose(await pose(page),0,source)
        box=await page.locator('#mv').bounding_box();x=box['x']+box['width']/2;y=box['y']+box['height']/2
        await page.mouse.move(x,y);await page.mouse.down();await page.mouse.move(x+120,y,steps=8);await page.mouse.up();await page.wait_for_timeout(100)
        drag=await pose(page);assert drag['yawDegrees']<-.5,drag;check_pose(drag,drag['yawDegrees'],source);report['mouseDrag']=drag
        await page.locator('#centerView').click();await page.locator('#pause').click()
        time=await page.evaluate('window.sceneEnvironment.diagnostics.time')
        await page.locator('#yaw').focus();await page.locator('#yaw').press('End');await page.wait_for_timeout(100)
        check_pose(await pose(page),hi,source);assert time==await page.evaluate('window.sceneEnvironment.diagnostics.time')
        report['cameraWhilePaused']=True
        await page.locator('#orbit').click();state=await pose(page);assert state['mode']=='orbit' and state['controls']
        await page.mouse.move(x,y);await page.mouse.down();await page.mouse.move(x+70,y,steps=5);await page.mouse.up()
        assert (await pose(page))['mode']=='orbit'
        await page.locator('#boatView').click();assert (await pose(page))['mode']=='boat'
        await page.locator('#yaw').focus();await page.locator('#yaw').press('Home');check_pose(await pose(page),lo,source)
        await page.locator('#native').click();check_pose(await pose(page),0,source)
        invalid=await page.evaluate('({accepted:window.sceneEnvironment.setYaw(NaN),yaw:window.sceneEnvironment.diagnostics.camera.yawDegrees})')
        assert invalid=={'accepted':False,'yaw':0}
        await page.evaluate('window.sceneEnvironment.setYaw(10000)');check_pose(await pose(page),hi,source)
        await page.evaluate('window.sceneEnvironment.setYaw(-10000)');check_pose(await pose(page),lo,source)
        for name in ['M_0013_03','M_8100_07','M_0014_01','M_9100_08']:
            await page.evaluate('(name)=>location.hash=name',name)
            await page.wait_for_function('window.sceneEnvironment && window.sceneData?.name==='+json.dumps(name),timeout=60000)
            check_pose(await pose(page),0,source)
            for key,expected in [('End',hi),('Home',lo)]:
                await page.locator('#yaw').focus();await page.locator('#yaw').press(key);await page.wait_for_timeout(80);check_pose(await pose(page),expected,source)
            report['models'].append(name);print(name,'yaw passed',flush=True)
        await page.set_viewport_size({'width':390,'height':844})
        await page.locator('#centerView').click();await page.locator('#mv').scroll_into_view_if_needed();await page.wait_for_timeout(100)
        assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        box=await page.locator('#mv').bounding_box();x=box['x']+box['width']/2;y=max(140,min(650,box['y']+box['height']/2))
        cdp=await page.context.new_cdp_session(page)
        await cdp.send('Emulation.setTouchEmulationEnabled',{'enabled':True})
        await touch_drag(cdp,x,y,90,0);await page.wait_for_timeout(100)
        touch=await pose(page);assert touch['yawDegrees']<-.5,touch;check_pose(touch,touch['yawDegrees'],source)
        await page.locator('#centerView').click();await page.locator('#mv').scroll_into_view_if_needed()
        box=await page.locator('#mv').bounding_box();y=max(140,min(650,box['y']+box['height']/2))
        scroll_before=await page.evaluate('scrollY')
        await touch_drag(cdp,x,y,0,-80);await page.wait_for_timeout(150);check_pose(await pose(page),0,source)
        scroll_after=await page.evaluate('scrollY')
        assert scroll_after-scroll_before>10,(scroll_before,scroll_after)
        assert not await page.locator('#mv').evaluate("el=>el.classList.contains('dragging')")
        report['touchDrag']=touch;report['verticalGestureKeepsYaw']=True;report['verticalScrollPixels']=scroll_after-scroll_before
        await page.screenshot(path=str(QA/'mobile.png'),full_page=True)
        await browser.close()
    assert not report['pageErrors'],report['pageErrors']
    assert hashes=={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in checked}
    report['status']='passed';report['models'].insert(0,'M_0012_02');report['scope']='Manual fixed-position yaw and real controls; source tracking stops are not asserted to be hard clamps, and automatic fishing behavior is not simulated.'
    write_json(QA/'checks.json',report);write_json(LOG/'checks.json',report)
    print(json.dumps({'status':'passed','models':len(report['models']),'touch':True,'pageErrors':report['pageErrors']},indent=1))


if __name__=='__main__':asyncio.run(main())
