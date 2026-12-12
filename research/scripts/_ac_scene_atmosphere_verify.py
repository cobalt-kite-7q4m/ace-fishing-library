"""Check source atmosphere states, transparent passes and continuous Mirage frames."""
import asyncio,hashlib,json,math,sys
from pathlib import Path
from playwright.async_api import async_playwright
from ac_scene_inventory import BASE,OUT,write_json

sys.stdout.reconfigure(encoding='utf-8')
QA=BASE/'glb_verify/scene_atmosphere_20261029';QA.mkdir(parents=True,exist_ok=True)
LOG=Path('D:/GameRip/acefishing/logs/scene_atmosphere_20261029')


async def main():
    report={'status':'running','pageErrors':[],'models':[],'continuousVariants':[]}
    checked_files=[OUT/'assembled'/n for n in ['index.html','runtime.js','camera.js','camera.json','lighting.js','particles.js','particle-math.js','particle-renderer.js']]
    report['codeHashes']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in checked_files}
    def no_constant(value):raise ValueError('Non-JSON source literal '+value)
    rows=[json.loads(p.read_text('utf-8'),parse_constant=no_constant) for p in (OUT/'assembled/data').glob('*.json')]
    source=json.loads((OUT/'assembled/atmosphere.json').read_text('utf-8'))
    assert len(rows)==73 and sum(len(r['emitters']) for r in rows)==132
    standard=[e for r in rows for e in r['emitters'] if e['shader']=='Particles/Standard Unlit']
    assert len(standard)==15 and all(e['shaderPassIndex']==2 for e in standard)
    assert all(e['pass']['src']==e['materialFloats']['_SrcBlend'] and e['pass']['dst']==e['materialFloats']['_DstBlend'] for e in standard)
    assert source['mainLight']['intensities']==[1.7000000476837158,4,7]
    assert source['colorSpace']==0 and source['cycle']['ends']==[1200,1210,2400,2410,3590,3600]
    assert len(json.loads((OUT/'assembled/water-meshes.json').read_text('utf-8')))==5
    report['source']={'scenes':73,'emitters':132,'standardMainPasses':len(standard),'waterMeshes':5,'colorSpace':'Gamma'}
    async with async_playwright() as p:
        browser=await p.chromium.launch(args=['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
        page=await browser.new_page(viewport={'width':1440,'height':1100})
        page.on('pageerror',lambda e:report['pageErrors'].append(str(e)))
        page.on('console',lambda m:report['pageErrors'].append(m.text) if m.type=='error' else None)
        try:
            for name in ['M_0001_01','M_0003_01','M_0004_03','M_0012_05','M_0013_03','M_0014_01','M_6100_07','M_9100_07','M_9100_08','M_8100_07']:
                await page.goto('http://127.0.0.1:8791/scenes/assembled/index.html?atmosphereQA='+name+'#'+name)
                await page.wait_for_function('window.sceneEnvironment && window.sceneData?.name==='+json.dumps(name),timeout=60000)
                await page.wait_for_timeout(700)
                before=await page.evaluate('window.sceneEnvironment.diagnostics');await page.wait_for_timeout(300);after=await page.evaluate('window.sceneEnvironment.diagnostics')
                assert after['time']>before['time'] and after['waterFrame']>before['waterFrame'],(name,report['pageErrors'])
                assert after['boat'] and not report['pageErrors'],(name,report['pageErrors'])
                if name in ['M_0013_03','M_6100_07']:
                    mesh_paths={e['path'] for r in rows if r['name']==name for e in r['emitters'] if e['mesh']}
                    assert mesh_paths and any(e['path'] in mesh_paths and e['rendered'] for e in after['emitters'])
                report['models'].append({'name':name,'activeParticles':after['activeParticles'],'phase':after['atmosphere']['phase'],'shaderRoles':after['atmosphere']['shaderRoles']})
                if name in ['M_0013_03','M_6100_07','M_0014_01']:await page.screenshot(path=str(QA/(name+'.png')))
                print(name,'passed',flush=True)
            for variant in ['feb_pyramid_01','feb_pyramid_02','feb_pyramid_03']:
                await page.locator('#variant').select_option(variant);await page.wait_for_timeout(400)
                continuity=await page.evaluate('''async()=>{const paths=window.sceneData.emitters.filter(e=>e.variant===window.sceneEnvironment.diagnostics.variant&&e.particle.InitialModule.maxNumParticles===1&&e.name.startsWith('pyramid_')).map(e=>e.path),samples=[];const start=performance.now();await new Promise(resolve=>{function collect(){const d=window.sceneEnvironment.diagnostics;samples.push(d.emitters.filter(e=>paths.includes(e.path)).map(e=>({path:e.path,alive:e.alive,center:e.centers?.[0]})));if(performance.now()-start>=3200)resolve();else requestAnimationFrame(collect);}collect();});return{paths,samples};}''')
                assert len(continuity['samples'])>10 and continuity['paths']
                bounds=[]
                for path in continuity['paths']:
                    samples=[next(e for e in row if e['path']==path) for row in continuity['samples']]
                    assert all(e['alive']==1 and e['center'] and all(math.isfinite(v) for v in e['center']) for e in samples),(variant,path,samples)
                    span=[max(e['center'][i] for e in samples)-min(e['center'][i] for e in samples) for i in range(3)]
                    assert span[0]<1e-5 and span[2]<1e-5,(variant,path,span)
                    bounds.append({'path':path,'spanXYZ':span,'aliveAlwaysOne':True})
                report['continuousVariants'].append({'group':variant,'frames':len(continuity['samples']),'durationMs':3200,'pyramids':bounds})
                await page.screenshot(path=str(QA/(variant+'.png')))
            await page.goto('http://127.0.0.1:8791/scenes/assembled/index.html?daynightQA#M_0001_01')
            await page.wait_for_function("window.sceneEnvironment && window.sceneData?.name==='M_0001_01'",timeout=60000)
            phases=[]
            for value,index,mesh in [('1',0,0),('5',1,2),('9',2,4)]:
                await page.locator('#cycle').select_option(value);await page.wait_for_timeout(150)
                d=await page.evaluate('window.sceneEnvironment.diagnostics.atmosphere')
                assert d['light']['color']==source['mainLight']['colors'][index] and d['light']['intensity']==source['mainLight']['intensities'][index]
                assert d['waterMesh']==mesh
                await page.screenshot(path=str(QA/('phase_'+value+'.png')))
                phases.append(d)
            await page.locator('#cycle').select_option('3');await page.wait_for_timeout(5200)
            middle=await page.evaluate('window.sceneEnvironment.diagnostics.atmosphere')
            assert .4<middle['phase']['t']<.7,middle
            actual=await page.locator('#mv').evaluate('''el=>{const s=el[Object.getOwnPropertySymbols(el).find(k=>k.description==='scene')];let v=null;s.model.traverse(n=>{if(n.material?.userData?.sceneShaderRole==='water')v={color:n.material.uniforms.sourceColor.value,intensity:n.material.uniforms.sourceIntensity.value,uv:Array.from(n.geometry.attributes.uv.array),offset:n.material.uniforms.sourceOffset.value}});v.expected=window.sceneEnvironment.diagnostics.atmosphere.light;return v;}''')
            assert actual['color']==actual['expected']['color'][:3] and actual['intensity']==actual['expected']['intensity']
            ratio=1/4
            assert min(actual['uv'])>=-1e-6 and max(actual['uv'])<=ratio+1e-6
            await page.wait_for_timeout(5000);end=await page.evaluate('window.sceneEnvironment.diagnostics.atmosphere')
            assert end['phase']['state']==5 and end['phase']['t']==0 and end['light']['color']==source['mainLight']['colors'][1]
            report['phases']=phases;report['transition']={'middle':middle,'end':end,'waterUniformsMatch':True}
            await page.locator('#pause').click();a=await page.evaluate('window.sceneEnvironment.diagnostics.time');await page.wait_for_timeout(250);b=await page.evaluate('window.sceneEnvironment.diagnostics.time');assert a==b
            await page.set_viewport_size({'width':390,'height':844});assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth');await page.screenshot(path=str(QA/'mobile.png'),full_page=True)
        finally:
            await browser.close()
    assert not report['pageErrors'],report['pageErrors']
    assert report['codeHashes']=={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in checked_files},'Product code changed during checks'
    report['status']='passed';report['scope']='Source numerical bindings and browser continuous frames. Native engine Noise/Trail, ambient SH and full device visual equality remain unverified.'
    write_json(QA/'checks.json',report);write_json(LOG/'checks.json',report)
    print(json.dumps({'status':'passed','models':len(report['models']),'continuousVariants':len(report['continuousVariants']),'pageErrors':report['pageErrors']},indent=1))


if __name__=='__main__':asyncio.run(main())
