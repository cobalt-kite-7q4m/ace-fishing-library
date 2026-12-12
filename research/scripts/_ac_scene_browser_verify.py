"""Exercise the local resource collection, including representative GLBs and downloads."""
import asyncio
import json
from pathlib import Path
import sys
from urllib.parse import quote

from playwright.async_api import async_playwright
from ac_scene_inventory import BASE,OUT,LOG,write_json

sys.stdout.reconfigure(encoding='utf-8')


async def main():
    qa=BASE/'glb_verify/scenes_20261029';qa.mkdir(parents=True,exist_ok=True)
    errors=[];report={'status':'running','pageErrors':errors,'models':[],'downloads':[]}
    models=[('M_0001','M_0001_01'),('M_0007','M_0007_01'),('M_0014','M_0014_03'),
        ('M_1004','M_1004_01'),('M_9100','M_9100_08'),('M_0001','Bo_0001_01'),
        ('M_0009','Bo_0009_03'),('M_0012','Bo_0012_05')]
    async with async_playwright() as p:
        browser=await p.chromium.launch(args=['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
        page=await browser.new_page(viewport={'width':1440,'height':1000})
        page.on('pageerror',lambda ex:errors.append(str(ex)))
        for i,(bundle,name) in enumerate(models):
            key=bundle+'.unity3d/'+name
            await page.goto('http://127.0.0.1:8791/scenes/index.html?qa='+str(i)+'#'+quote(key))
            await page.wait_for_function("name=>{const el=document.querySelector('#model');return el.loaded && (el.getAttribute('src')||'').endsWith('/'+name+'.glb')}",arg=name,timeout=60000)
            result=await page.locator('#model').evaluate('(el)=>({src:el.getAttribute("src"),visible:el.modelIsVisible,loaded:el.loaded})')
            assert result['src'].endswith('/'+name+'.glb') and result['visible'] and result['loaded'],result
            assert not await page.locator('#loadStatus').inner_text()
            report['models'].append({'name':name,**result})
            if i in (0,2,7):
                await page.wait_for_timeout(700)
                await page.screenshot(path=str(qa/(name+'.png')))
            print(name,'browser loaded',flush=True)
        await page.locator('#mode').select_option('texture')
        assert await page.locator('#count').inner_text()=='606 项'
        await page.locator('#group').select_option('Sky.unity3d')
        assert await page.locator('#count').inner_text()=='11 项'
        await page.wait_for_function("document.querySelector('#image').complete && document.querySelector('#image').naturalWidth>0")
        report['texturePreview']=await page.locator('#image').evaluate('(el)=>({width:el.naturalWidth,height:el.naturalHeight,src:el.getAttribute("src")})')
        await page.screenshot(path=str(qa/'sky_texture.png'))
        await page.locator('#search').fill('tex_day_001')
        assert await page.locator('#count').inner_text()=='1 项'
        await page.locator('#search').fill('');await page.locator('#group').select_option('')
        await page.locator('#mode').select_option('audio')
        assert await page.locator('#count').inner_text()=='8 项'
        await page.wait_for_function("document.querySelector('#audio').readyState>=1")
        report['audioPreview']=await page.locator('#audio').evaluate('(el)=>({duration:el.duration,src:el.getAttribute("src")})')
        assert report['audioPreview']['duration']>0
        await page.locator('#mode').select_option('bundle')
        assert await page.locator('#count').inner_text()=='51 项'
        await page.set_viewport_size({'width':390,'height':844})
        await page.locator('#mode').select_option('scene');await page.locator('#group').select_option('M_0001.unity3d')
        assert await page.locator('#count').inner_text()=='4 项'
        await page.wait_for_function("document.querySelector('#model').loaded")
        await page.wait_for_timeout(800)
        assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        await page.screenshot(path=str(qa/'mobile.png'))
        for relative in ['scenes/index.html','scenes/catalog.json','scenes/README.md','scenes/file_manifest.json',
                'scenes/acefishing-scenes.zip','scenes/glb/M_0001/M_0001_01.glb',
                'scenes/source/M_0001.unity3d','_lib/model-viewer.min.js']:
            response=await page.request.head('http://127.0.0.1:8791/'+relative)
            assert response.status==200,(relative,response.status)
            assert 'no-store' in response.headers.get('cache-control','')
            report['downloads'].append({'file':relative,'status':response.status})
        home=await page.request.get('http://127.0.0.1:8791/index.html')
        assert 'href="scenes/index.html"' in await home.text()
        await browser.close()
    assert not errors,errors
    report['status']='passed'
    report['scope']='Browser operation and asset loading only; static prefab inspection, not real-device visual equivalence.'
    write_json(qa/'browser_checks.json',report);write_json(LOG/'browser_checks.json',report)
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':asyncio.run(main())
