"""Audit M13-3 source cloud colors and verify transparent bias with real pixels."""
import asyncio,hashlib,io,json,shutil,sys
from pathlib import Path
from PIL import Image
from playwright.async_api import async_playwright
from ac_scene_inventory import BASE,OUT,write_json

sys.stdout.reconfigure(encoding='utf-8')
QA=BASE/'glb_verify/scene_redfog_20261029';QA.mkdir(parents=True,exist_ok=True)
LOG=Path('D:/GameRip/acefishing/logs/scene_redfog_20261029');LOG.mkdir(parents=True,exist_ok=True)
PRODUCT=OUT/'assembled'


def source_audit():
    raw=json.loads((OUT/'raw/M_0013.json').read_text('utf-8'))
    objects={str(o['id']):o for o in raw['objects']}
    data=json.loads((PRODUCT/'data/M_0013_03.json').read_text('utf-8'))
    systems={str(o['tree']['m_GameObject']['m_PathID']):o for o in raw['objects'] if o['type']=='ParticleSystem'}
    transforms={str(o['tree']['m_GameObject']['m_PathID']):o for o in raw['objects'] if o['type']=='Transform'}
    rows=[]
    for e in data['emitters']:
        gid=str(e['renderer']['m_GameObject']['m_PathID']);src=systems[gid]
        assert e['particle']==src['tree'],e['path']
        chain=[];t=transforms[gid]
        while t:
            go=objects[str(t['tree']['m_GameObject']['m_PathID'])]
            chain.append({'id':go['id'],'name':go['tree']['m_Name'],'active':go['tree']['m_IsActive']})
            t=objects.get(str(t['tree']['m_Father']['m_PathID']))
        assert all(g['active'] for g in chain),chain
        if '/feb_Cloud_Dark/' not in e['path']:continue
        p=PRODUCT/e['texture'];ini=e['particle']['InitialModule'];gradient=e['particle']['ColorModule'].get('gradient',{}).get('maxGradient',{})
        rows.append({'path':e['path'],'sourceParticleSystemId':src['id'],'activeChain':chain,
            'startColor':ini['startColor']['maxColor'],'colorModule':e['particle']['ColorModule'],
            'sortingFudge':e['renderer']['m_SortingFudge'],'sourceShader':e['shader'],'texture':e['texture'],
            'textureSha256':hashlib.sha256(p.read_bytes()).hexdigest(),
            'firstColorKeyProductRGB':[ini['startColor']['maxColor'][k]*gradient.get('key0',{}).get(k,1) for k in ['r','g','b']]})
    shader=OUT/'shaders/M_0013/Mobile_Particles_Alpha Blended__4286312126772125146__9.glsl.txt'
    text=shader.read_text('utf-8')
    assert 'SV_Target0 = u_xlat16_0 * vs_COLOR0;' in text and '_TintColor' not in text
    glow=next(r for r in rows if r['path'].endswith('/Glow (1)'))
    assert glow['startColor']['b']>glow['startColor']['r']>glow['startColor']['g']
    assert glow['firstColorKeyProductRGB'][0]>glow['firstColorKeyProductRGB'][2]*4
    return {'scene':data['name'],'raw':'../../../raw/M_0013.json','emitters':rows,
        'shader':str(shader.relative_to(OUT)),'shaderSha256':hashlib.sha256(shader.read_bytes()).hexdigest(),
        'interpretation':'The acquired active source cloud group contains violet and warm glow colors. This proves the assets/parameters, not full device visual equivalence.',
        'sortingReference':'https://docs.unity3d.com/es/current/ScriptReference/ParticleSystemRenderer-sortingFudge.html',
        'sortingRule':'Lower (negative) source bias brings a system in front; larger Three.js renderOrder draws later.'}


async def ready(page):
    await page.goto('http://127.0.0.1:8791/scenes/assembled/index.html?redfogQA=20261029d#M_0013_03')
    await page.wait_for_function("window.sceneEnvironment && window.sceneData?.name==='M_0013_03'",timeout=60000)
    await page.locator('#cycle').select_option('1')
    await page.evaluate('window.__sceneQATime=4000')
    await page.wait_for_function('window.sceneEnvironment.diagnostics.time===4')
    await page.wait_for_timeout(250)


async def main():
    proof=source_audit();write_json(LOG/'source.json',proof)
    files=[PRODUCT/n for n in ['index.html','runtime.js','camera.js','camera.json','lighting.js','particles.js','particle-math.js','particle-renderer.js']]
    hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    report={'status':'running','pageErrors':[],'codeHashes':hashes}
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(args=['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
        async def new_page():
            page=await browser.new_page(viewport={'width':1440,'height':1100})
            page.on('pageerror',lambda e:report['pageErrors'].append(str(e)))
            page.on('console',lambda m:report['pageErrors'].append(m.text) if m.type=='error' else None)
            await page.add_init_script("""window.__sceneQATime=0;const nativeRAF=requestAnimationFrame.bind(window);window.requestAnimationFrame=fn=>nativeRAF(()=>fn(window.__sceneQATime));Object.defineProperty(performance,'now',{value:()=>window.__sceneQATime});""")
            return page
        page=await new_page()
        renderer=(PRODUCT/'particle-renderer.js').read_text('utf-8')
        # Reconstruct only the former bias sign in an isolated test browser.
        old=renderer.replace('view.z-(first.sortingFudge||0)','view.z+(first.sortingFudge||0)')
        assert old!=renderer
        async def former(route):await route.fulfill(status=200,content_type='text/javascript',headers={'cache-control':'no-store'},body=old)
        await page.route('**/particle-renderer.js',former)
        await ready(page);await page.screenshot(path=str(QA/'M_0013_03_before.png'))
        await page.close()
        page=await new_page()
        await ready(page);await page.screenshot(path=str(QA/'M_0013_03_after.png'))
        rows=await page.locator('#mv').evaluate("""el=>{const s=el[Object.getOwnPropertySymbols(el).find(k=>k.description==='scene')];return window.sceneData.emitters.map((e,i)=>{const n=s.getObjectByName('acefishing_scene_particle_'+i);return{path:e.path,bias:e.renderer.m_SortingFudge,order:n?.renderOrder,visible:n?.visible};});}""")
        front=next(r for r in rows if r['path'].endswith('/Glow 1'))
        back=next(r for r in rows if r['path'].endswith('/Glow (1)'))
        assert front['visible'] and back['visible'] and front['order']>back['order'],rows
        report['sourceLayerOrder']=rows
        # Put two alpha cards at the same distance. Verify actual RGB pixels,
        # including swapping the source biases without changing the colors.
        await page.evaluate("""async()=>{window.sceneEnvironment.dispose();const mv=document.querySelector('#mv'),s=mv[Object.getOwnPropertySymbols(mv).find(k=>k.description==='scene')];s.model.visible=false;mv.style.background='#000';const {particleRenderer}=await import('./particle-renderer.js');window.pixelBackend=particleRenderer(s);const c=document.createElement('canvas');c.width=c.height=2;c.getContext('2d').fillStyle='#fff';c.getContext('2d').fillRect(0,0,2,2);const V=s.camera.position.constructor,m=s.camera.matrixWorld.elements,center=s.camera.position.clone().addScaledVector(s.camera.getWorldDirection(new V()),5);const common={world:center.toArray(),axisX:m.slice(0,3),axisY:m.slice(4,7),sprite:c,sourceColor:[1,1,1],shader:'Mobile/Particles/Alpha Blended',pass:{src:5,dst:10,op:0,zTest:4,zWrite:0,cull:0},renderQueue:3000,sampler:{filter:0,wrapU:1,wrapV:1},sheet:[1,1],frame:0};window.pixelCards=[{...common,emitterId:1000,color:[.8,0,0,.5],sortingFudge:-1},{...common,emitterId:1001,color:[0,0,.8,.5],sortingFudge:1}];window.pixelBackend.update(window.pixelCards);}""")
        pixels=[]
        for swap in [False,True]:
            if swap:await page.evaluate('window.pixelCards.forEach(c=>c.sortingFudge=-c.sortingFudge);window.pixelBackend.update(window.pixelCards)')
            await page.wait_for_timeout(200)
            screenshot=await page.locator('#mv').screenshot()
            im=Image.open(io.BytesIO(screenshot)).convert('RGB');rgb=im.getpixel((im.width//2,im.height//2));pixels.append(rgb)
            im.save(QA/('bias_blue_front.png' if swap else 'bias_red_front.png'))
        assert pixels[0][0]>pixels[0][2]*1.5 and pixels[1][2]>pixels[1][0]*1.5,pixels
        report['gpuBiasPixels']={'redNegativeBias':pixels[0],'blueNegativeBias':pixels[1]}
        await browser.close()
    assert not report['pageErrors'],report['pageErrors']
    assert hashes=={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    report['status']='passed';report['scope']='Original active M13-3 cloud colors and real GPU transparent-bias direction. Full Unity sort-key construction and device appearance remain unverified.'
    write_json(QA/'checks.json',report);write_json(LOG/'checks.json',report)
    dest=PRODUCT/'evidence/redfog';dest.mkdir(parents=True,exist_ok=True)
    write_json(dest/'source.json',proof);write_json(dest/'checks.json',report)
    print(json.dumps({'status':'passed','sourceCloudChildren':len(proof['emitters']),'gpuPixels':report['gpuBiasPixels'],'pageErrors':report['pageErrors']},indent=1))


if __name__=='__main__':asyncio.run(main())
