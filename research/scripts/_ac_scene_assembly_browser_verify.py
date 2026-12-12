"""Exercise native camera placement, water atlases, boats and conditional scenery."""
import asyncio,json,sys
from pathlib import Path
from playwright.async_api import async_playwright
from ac_scene_inventory import BASE,write_json

sys.stdout.reconfigure(encoding='utf-8')
QA=BASE/'glb_verify/scene_restore_20261029';LOG=Path('D:/GameRip/acefishing/logs/scene_restore_20261029')


async def main():
    errors=[];models=[];report={'status':'running','pageErrors':errors,'models':models}
    async with async_playwright() as p:
        browser=await p.chromium.launch(args=['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
        page=await browser.new_page(viewport={'width':1440,'height':1100});page.on('pageerror',lambda e:errors.append(str(e)))
        for name in ['M_0001_01','M_0002_01','M_0003_01','M_0013_03','M_0014_01','M_8100_07','M_9100_07','M_9100_08']:
            await page.goto('http://127.0.0.1:8791/scenes/assembled/index.html?qa='+name+'#'+name)
            await page.wait_for_function('window.sceneEnvironment && window.sceneData',timeout=60000)
            await page.wait_for_timeout(500)
            before=await page.evaluate('window.sceneEnvironment.diagnostics');await page.wait_for_timeout(300);after=await page.evaluate('window.sceneEnvironment.diagnostics')
            assert after['waterFrame']>before['waterFrame'] and after['boat'],(name,before,after)
            view=await page.locator('#mv').evaluate('''el=>{const s=el[Object.getOwnPropertySymbols(el).find(x=>x.description==='scene')];return {cam:s.camera.position.toArray(),root:s.model.matrixWorld.elements.slice(12,15),fov:s.camera.fov,animations:el.availableAnimations,paused:el.paused}}''')
            assert view['cam']==[0,4,0] and view['root']==[0,0,0] and view['fov']==60,(name,view)
            models.append({'name':name,'diagnostics':after,'view':view})
            if name in ['M_0014_01','M_8100_07']:await page.screenshot(path=str(QA/(name+'_assembled.png')))
            if name=='M_0014_01':
                await page.locator('#boatView').click();await page.wait_for_timeout(300);assert not (await page.evaluate('window.sceneEnvironment.diagnostics'))['nativeCamera']
                await page.screenshot(path=str(QA/'M_0014_01_boat.png'))
                await page.locator('#native').click();await page.wait_for_timeout(200)
                await page.locator('#pause').click();await page.wait_for_timeout(200);a=await page.evaluate('window.sceneEnvironment.diagnostics');await page.wait_for_timeout(400);b=await page.evaluate('window.sceneEnvironment.diagnostics')
                assert a['time']==b['time'];await page.locator('#pause').click()
                await page.locator('#sky').select_option('tex_night_000');await page.wait_for_timeout(300)
                sky=await page.locator('#mv').evaluate('''el=>{const s=el[Object.getOwnPropertySymbols(el).find(x=>x.description==='scene')];let im=null;s.model.traverse(n=>{if(n.material?.name==='mtr_skyblue001')im=(n.material.uniforms?.sourceMap?.value||n.material.map).image});return {width:im.width,height:im.height,source:im.src}}''')
                assert 'tex_night_000' in sky['source'] and sky['width']>0;report['sky']=sky
                await page.locator('#orbit').click();await page.wait_for_timeout(250);assert await page.locator('#mv').evaluate('el=>el.cameraControls')
                await page.locator('#native').click();await page.wait_for_timeout(250)
            if name=='M_8100_07':
                variants=[]
                for value in ['feb_pyramid_01','feb_pyramid_02','feb_pyramid_03']:
                    await page.locator('#variant').select_option(value);await page.wait_for_timeout(550)
                    diag=await page.evaluate('window.sceneEnvironment.diagnostics');assert diag['variant']==value and diag['activeParticles']>0
                    visible=await page.locator('#mv').evaluate('''el=>{const s=el[Object.getOwnPropertySymbols(el).find(x=>x.description==='scene')];return ['feb_pyramid_01','feb_pyramid_02','feb_pyramid_03'].map(name=>({name,visible:s.model.getObjectByName(name).visible}))}''')
                    assert [x['name'] for x in visible if x['visible']]==[value]
                    variants.append({'group':value,'diagnostics':diag})
                    await page.screenshot(path=str(QA/(value+'.png')))
                report['mirageVariants']=variants
            print(name,'passed',flush=True)
        await page.set_viewport_size({'width':390,'height':844});await page.wait_for_timeout(250)
        assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        await page.screenshot(path=str(QA/'assembled_mobile.png'),full_page=True)
        await browser.close()
    assert not errors,errors
    report['status']='passed';report['scope']='Browser operation and source parameter checks, not a real-device visual equivalence claim.'
    write_json(QA/'browser_checks.json',report);write_json(LOG/'browser_checks.json',report)
    print(json.dumps({'status':'passed','models':len(models),'variantGroups':len(report['mirageVariants']),'pageErrors':errors},indent=2))


if __name__=='__main__':asyncio.run(main())
