"""Rescan Ace Fishing delivery files and refresh its existing inventory/checksums.

Keeps the handoff table columns unchanged. Run after progress/memory edits.
"""
from datetime import datetime, timedelta, timezone
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import ac_display_order as display_order

sys.stdout.reconfigure(encoding="utf-8")

BASE = Path(__file__).resolve().parents[1]
PACK = BASE / "packs/acefishing"
ARCH = Path("C:/Users/LOCAL_USER/Desktop/ai大学习/钓鱼游戏资源收集/04_钓鱼发烧友")
SOURCE = Path("D:/GameRip/acefishing")
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--date', default=datetime.now(timezone(timedelta(hours=8))).date().isoformat(),
                    help='Delivery date in Asia/Taipei, YYYY-MM-DD')
args=parser.parse_args()
RUN_DATE=datetime.strptime(args.date,'%Y-%m-%d').date().isoformat()
VERIFY=ARCH/'核验记录'
VERIFY.mkdir(exist_ok=True)
SNAP=VERIFY/('资源核验_'+RUN_DATE+'.json')


def files(path, pattern="*"):
    return sorted(p for p in path.glob(pattern) if p.is_file())


catalog = json.loads((PACK / "catalog.json").read_text(encoding="utf-8"))
fx = json.loads((PACK / "fx.json").read_text(encoding="utf-8"))
models = files(PACK / "fish", "*.glb")
seeds=sorted([*VERIFY.glob('资源核验_*.json'),*ARCH.glob('资源核验_*.json')],key=lambda p:p.name)
seed=SNAP if SNAP.exists() else seeds[-1]
snapshot = json.loads(seed.read_text(encoding="utf-8"))
snapshot["generated_at"] = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
snapshot['delivery_date']=RUN_DATE
snapshot['verification']={'script':str(Path(__file__).resolve()),'arguments':['--date',RUN_DATE],
                          'records_directory':str(VERIFY),'historical_snapshots':'preserved; current date written separately'}
readme=ARCH/'README.md'
if readme.exists():snapshot['project_readme']={'path':str(readme),'bytes':readme.stat().st_size,
    'sha256':hashlib.sha256(readme.read_bytes()).hexdigest()}
ws = snapshot["workspace"]
ws.update(root=str(BASE.parent), project_root=str(BASE), models_glb=len(models),
          models_size_mb=round(sum(p.stat().st_size for p in models) / 1024**2, 1),
          pages_html=[p.name for p in files(PACK / "pages", "*.html")],
          catalog_entries=len(catalog), fx_fish=len(fx),
          fx_emitters=sum(len(v["emitters"]) for v in fx.values()),
          fx_textures=len(files(PACK / "_lib/fx", "*.png")),
          npc_portraits=len(files(PACK / "npc", "*.png")),
          verify_images=len(files(BASE / "glb_verify")),
          scripts_total=len(files(BASE / "scripts", "*.py")),
          scripts_ac=len(files(BASE / "scripts", "ac_*.py")),
          docs_ace=[p.name for p in files(BASE / "docs", "acefishing*.md")],
          research=[p.name for p in files(BASE / "research", "*.md")],
          stamps=len(files(BASE / "stamps", "*.png")))
for name in ("packs/acefishing/_lib/model-viewer.min.js", "packs/acefishing/_lib/fx/depth.js",
             "packs/acefishing/_lib/motion.js", "packs/acefishing/motion.json",
             "packs/acefishing/_fxverify.html", "docs/acefishing_跳跃与水花核对_20261028.md",
             "packs/acefishing/size-ranks.json", "packs/acefishing/_lib/size-ranks.js",
             "docs/acefishing_鱼长评级与世界纪录_20261028.md",
             "packs/acefishing/stamps.html", "packs/acefishing/stamps.json",
             "packs/acefishing/_lib/stamp/acefishing-stamps.zip",
             "scripts/ac_stamp_gallery.py", "docs/acefishing_印章与遗留核对_20261029.md",
             "docs/acefishing_黑色蝾螈与CLEAR_20261029.md",
             "glb_verify/black_clear_20261029/checks.json",
             "scripts/ac_display_order.py", "scripts/ac_fish_names_md.py",
             "docs/acefishing_动画切换排序与三语名单_20261029.md",
             "docs/钓鱼发烧友_鱼名清单_中英韩.md",
             "glb_verify/trilingual_order_20261029/motion_regression.json",
             "glb_verify/trilingual_order_20261029/production_checks.json"):
    snapshot["key_files"].setdefault(name,{})
for name in snapshot["key_files"]:
    p = BASE / name
    snapshot["key_files"][name] = {"bytes": p.stat().st_size,
                                    "md5": hashlib.md5(p.read_bytes()).hexdigest()}
snapshot["source"].update(root=str(SOURCE),
    patch46_fish_bundles=len(files(SOURCE / "src/patch46/patch46_fish", "*.unity3d")),
    phone_patch_asset_bundles=len(files(SOURCE / "src/phone/files_all/files/patch_asset_2021357_1", "*.unity3d")),
    build_glb=sum(1 for p in (SOURCE / "build").rglob("*.glb") if p.is_file()),
    notes_glb=sum(1 for p in (SOURCE / "notes").rglob("*.glb") if p.is_file()),
    data_plain=(SOURCE / "src/phone/data_plain.txt").is_file())

missing = [r["name"] for r in catalog if not (PACK / "fish" / (r["name"] + ".glb")).is_file()]
assert not missing, missing
assert len(models) == len(catalog) == 816
assert len(fx) == 9 and ws["fx_emitters"] == 80 and "feb_Fi_0660_01" not in fx
versioned = [p for p in files(PACK / "pages", "*.html") if "booster.js?v=20261028f" in p.read_text(encoding="utf-8")]
assert len(versioned) == 16, [p.name for p in versioned]
assert all('motion.js?v=20261029a' in p.read_text(encoding='utf-8') for p in versioned)
assert hashlib.md5((PACK/'catalog.json').read_bytes()).hexdigest()=='8100f904a1c33457b263e212ea98f158'
assert hashlib.md5((PACK/'鱼类清单.csv').read_bytes()).hexdigest()=='c9f5bd9134e0f8fbec907ef14b20d339'
assert hashlib.md5((PACK/'_lib/fx/booster.js').read_bytes()).hexdigest()=='106bb4b0ce019fef3de3a0ab0d138ec0'
assert all(r['stamp']=='boss' for r in catalog if r['kind']=='裂缝Boss')
assert next(r['cn'] for r in catalog if r['name']=='feb_fi_0505_01')=='冰岛鱼神'
motion=json.loads((PACK/'motion.json').read_text('utf-8'))
assert len(motion)==815
size_ranks=json.loads((PACK/'size-ranks.json').read_text('utf-8'))
assert all('size-ranks.js?v=20261028c' in p.read_text('utf-8') for p in versioned)
assert all(a[0] in size_ranks['fish'] for r in catalog for a in r['app'])
valid_size_models=sum(any(size_ranks['profiles'][size_ranks['fish'][a[0]]]['status']=='valid' for a in r['app']) for r in catalog)
assert valid_size_models==804
snapshot['size_ranks']={'fish_ids':len(size_ranks['fish']),'valid_models':valid_size_models,
    'profiles':len(size_ranks['profiles']),'interpretation':'legacy-code reference; current client mapping pending',
    'higher_ranks':'pending','world_records':'pending; user cannot connect device now'}
stamps=json.loads((PACK/'stamps.json').read_text('utf-8'))
assert len(stamps['items'])==12
for r in stamps['items']:
    assert hashlib.sha256((PACK/r['file']).read_bytes()).hexdigest()==r['sha256']
assert sum(r['star']>=4 for r in catalog)==394
identity={'隐藏鱼':'hidden','野生鱼':'wild','世界鱼':'worldfish','狂暴':'secret','裂缝Boss':'boss'}
for r in catalog:
    assert r['stamp']==('boss' if r['boss'] else identity.get(r['kind'],'') or ('special' if r['star']>=4 else ''))
for p in versioned:
    t=p.read_text('utf-8')
    assert 'stampImages(r)' in t and "r.star >= 4 ? ['special']" in t and 'id="assetStatus"' in t
    embedded=json.loads(re.search(r'<script[^>]*id="rows"[^>]*>([\s\S]*?)</script>',t)[1])
    by_name={r['name']:r for r in catalog}
    assert all(r['stamp']==by_name[r['name']]['stamp'] for r in embedded)
    assert 'stampImages(r, true)' in t and 'SECRET_BOSSES.has(r.name)' in t
    secret=json.loads(re.search(r'const SECRET_BOSSES = new Set\((\[[^\n]*\])\);',t)[1])
    assert secret==display_order.secret_boss_names(catalog) and len(secret)==12
    scopes=['M_'+p.stem[1:]] if re.fullmatch(r'm\d{4}',p.stem) else sorted({m for r in embedded for m in r.get('maps',[]) if m.startswith('M_10')}) if p.stem=='hard' else []
    assert embedded==sorted(embedded,key=lambda r:display_order.sort_key(r,scopes)),p.name
    # The generator expands sibling IDs to [id, name, star, page] for links.
    assert all({k:v for k,v in x.items() if k!='sib'}==
               {k:v for k,v in by_name[x['name']].items() if k!='sib'} for x in embedded),p.name
    assert all([s[0] for s in x.get('sib',[])]==by_name[x['name']].get('sib',[]) for x in embedded),p.name
assert stamps['clearRule']['prefabBinding']['spriteName']=='popup2_landing_stamp_clear'
assert next(r['cn'] for r in stamps['items'] if r['key']=='clear')=='好友连钓挑战成功'
snapshot['stamp_collection']={'sprites':12,'eligible_special_models':394,'identity_and_special':187,
    'gallery':'packs/acefishing/stamps.html','interpretation':'m8 > 3 in acquired legacy landing code; user confirmed; modern mode overrides pending',
    'csv_columns':17,'black_axolotl':'source material points to shark; correct skin not acquired; runtime overrides unverified',
    'directory_boss_style':'primary identity only, except 12 secret-ground final bosses SECRET+BOSS; viewer policy only',
    'clear':'legacy friend relay successful landing; verified original serialized binding; current runtime use unverified'}
snapshot['stamp_qa']={'directory':str(BASE/'glb_verify/stamps_20261029'),
                      'files':len(files(BASE/'glb_verify/stamps_20261029'))}
snapshot['black_clear_qa']={'directory':str(BASE/'glb_verify/black_clear_20261029'),
                          'files':len(files(BASE/'glb_verify/black_clear_20261029'))}
pending=[[r['bundle'],e['go'],m] for r in fx.values() for e in r['emitters'] for m in e.get('pendingModules',[])]
assert len(pending)==2
snapshot['particle_pending']={'modules':pending,'0787_noise':'enabled but zero effective strength; no visual parameters changed'}
manifest={p.name:{'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in models}
baseline=VERIFY/'模型文件校验_2026-10-28.json'
assert manifest==json.loads(baseline.read_text('utf-8')), 'GLBs unexpectedly changed'
model_manifest='模型文件校验_'+RUN_DATE+'.json'
(VERIFY/model_manifest).write_text(json.dumps(manifest,ensure_ascii=False,indent=1)+'\n',encoding='utf-8')
snapshot['motion']={'models':len(motion),'clips':sum(len(r['clips']) for r in motion.values()),
                    'manifest':'核验记录/'+model_manifest}
qa=BASE/'glb_verify/trilingual_order_20261029'
regression=json.loads((qa/'motion_regression.json').read_text('utf-8'))
assert regression['status']=='passed' and regression['models']==8 and regression['checks']==35
production=json.loads((qa/'production_checks.json').read_text('utf-8'))
assert production['badges']==['HIDDEN','HIDDEN'] and production['clip']=='ani_swim'
assert all(not b['disabled'] for b in production['buttons'])
snapshot['animation_switch_qa']={'directory':str(qa),'files':len(files(qa)),
    'version':'20261029a','models':8,'checks':35,'status':'passed; browser behavior only',
    'all_816_clip_names_match_catalog':True}
names=json.loads((SOURCE/'logs/trilingual_order_20261029/fish_names_audit.json').read_text('utf-8'))
assert (names['rows'],names['koRows'],names['enNames'])==(803,687,0)
md=ARCH/'钓鱼发烧友_鱼名清单_中英韩.md'
assert md.read_bytes()==(BASE/'docs'/md.name).read_bytes()
assert hashlib.sha256(md.read_bytes()).hexdigest()==names['outputSha256']
assert len({r['zh'] for r in names['names']})==803
snapshot['fish_names_md']={'path':str(md),'sha256':names['outputSha256'],
    'rows':803,'korean_rows':687,'english_rows':0,'missing_korean':116,'status':'partial; no invented translations'}
snapshot['viewer_order']={'key':'home-point unlock level, point order, stars, original source order',
    'pages':16,'generator_matches':True,'secret_bosses':12,'unknown_levels':'after known levels'}
snapshot['latest_qa']={'directory':str(BASE/'glb_verify/fx_jump_20261028'),
                     'files':len(files(BASE/'glb_verify/fx_jump_20261028'))}
snapshot['size_rank_qa']={'directory':str(BASE/'glb_verify/size_rank_20261028'),
                        'files':len(files(BASE/'glb_verify/size_rank_20261028'))}

scene_dir=PACK/'scenes'
if (scene_dir/'catalog.json').exists():
    scene=json.loads((scene_dir/'catalog.json').read_text('utf-8'))
    scene_manifest=json.loads((scene_dir/'file_manifest.json').read_text('utf-8'))
    for name,r in scene_manifest.items():
        p=scene_dir/name
        assert p.is_file() and p.stat().st_size==r['bytes'] and hashlib.sha256(p.read_bytes()).hexdigest()==r['sha256'],name
    assert len(scene['exports'])==191 and all((scene_dir/r['glb']).is_file() for r in scene['exports'])
    assert sum(r['kind']=='scene' for r in scene['exports'])==106
    assert sum(r['kind']=='boat' for r in scene['exports'])==85
    assert scene['summary']['mapRowsNameMatched']==80
    assert 'MapData.m7 is m_strFileName' in scene['mappingInterpretation']
    source_qa=json.loads((BASE/'glb_verify/scenes_20261029/source_checks.json').read_text('utf-8'))
    assert source_qa['status']=='passed' and source_qa['checks']['glbFiles']==191
    browser_qa=json.loads((BASE/'glb_verify/scenes_20261029/browser_checks.json').read_text('utf-8'))
    assert browser_qa['status']=='passed' and not browser_qa['pageErrors']
    package=scene_dir/'acefishing-scenes.zip'
    expected_hash=(scene_dir/'package.sha256').read_text('utf-8').split()[0]
    assert hashlib.sha256(package.read_bytes()).hexdigest()==expected_hash
    snapshot['scenes']={**scene['summary'],'manifestFiles':len(scene_manifest),
        'gallery':'packs/acefishing/scenes/index.html','package':'packs/acefishing/scenes/acefishing-scenes.zip',
        'packageSha256':expected_hash,'packageBytes':package.stat().st_size,
        'mapping':'Acquired 10.3.1 native code verifies MapData.m7 scene filename; special-mode environment overrides remain under audit',
        'rendering':'static prefab inspection; camera/water/day-night/particles/postprocessing pending',
        'sourceChecks':source_qa['checks'],'browserModels':len(browser_qa['models'])}
    for name in ['packs/acefishing/scenes/catalog.json','packs/acefishing/scenes/index.html',
                 'packs/acefishing/scenes/README.md','packs/acefishing/scenes/file_manifest.json',
                 'packs/acefishing/scenes/package.sha256','docs/acefishing_场景资源提取_20261029.md',
                 'scripts/ac_scene_inventory.py','scripts/ac_scene_export.py',
                 'scripts/ac_scene_verify.py','scripts/ac_scene_delivery.py','scripts/ac_split_pages.py',
                 'scripts/_ac_scene_browser_verify.py',
                 'glb_verify/scenes_20261029/source_checks.json','glb_verify/scenes_20261029/browser_checks.json']:
        p=BASE/name
        snapshot['key_files'][name]={'bytes':p.stat().st_size,'md5':hashlib.md5(p.read_bytes()).hexdigest()}
    assembly_file=scene_dir/'assembled/manifest.json'
    if assembly_file.exists():
        assembly=json.loads(assembly_file.read_text('utf-8'))
        source_checks=json.loads((BASE/'glb_verify/scene_restore_20261029/assembly_checks.json').read_text('utf-8'))
        browser_checks=json.loads((BASE/'glb_verify/scene_restore_20261029/browser_checks.json').read_text('utf-8'))
        assert source_checks['status']=='passed' and source_checks['checks']['scenes']==73
        assert browser_checks['status']=='passed' and len(browser_checks['models'])==8 and not browser_checks['pageErrors']
        assert len(browser_checks['mirageVariants'])==3
        zip_checks=json.loads((BASE/'glb_verify/scene_restore_20261029/zip_checks.json').read_text('utf-8'))
        assert zip_checks['status']=='passed' and zip_checks['packageSha256']==expected_hash
        assert len(zip_checks['models'])==4 and not zip_checks['pageErrors'] and not zip_checks['badResponses'] and not zip_checks['failedRequests']
        assert {r['name'] for r in zip_checks['models']}=={'M_0014_01','M_8100_07','M_0013_03','M_0012_02'}
        for row in assembly['entries']:
            p=(scene_dir/'assembled'/row['glb']).resolve()
            assert p.is_relative_to(scene_dir.resolve()) and hashlib.sha256(p.read_bytes()).hexdigest()==row['sha256']
        snapshot['scene_assembly']={'scenes':len(assembly['entries']),
            'with_boat':sum(bool(r['boat']) for r in assembly['entries']),
            'source_emitters':sum(r['emitters'] for r in assembly['entries']),
            'animations':source_checks['checks']['animations'],'native_camera':{'position':[0,4,0],'euler':[30,0,0],'fov':60},
            'mirage_groups':3,'browser_models':8,'source_checks':source_checks['checks'],
            'zip_standalone_models':4,'zip_standalone_status':zip_checks['status'],
            'gallery':'packs/acefishing/scenes/assembled/index.html',
            'limits':'Lighting/color, unsupported particle modules, water mesh morphing and full real-device comparison remain pending'}
        atmosphere_file=scene_dir/'assembled/atmosphere.json'
        if atmosphere_file.exists():
            atmosphere=json.loads(atmosphere_file.read_text('utf-8'))
            atmosphere_qa=json.loads((BASE/'glb_verify/scene_atmosphere_20261029/checks.json').read_text('utf-8'))
            assert atmosphere_qa['status']=='passed' and len(atmosphere_qa['models'])==10 and not atmosphere_qa['pageErrors']
            assert len(atmosphere_qa['continuousVariants'])==3
            assert atmosphere_qa['transition']['end']['phase']['state']==5
            for name,expected in atmosphere_qa['codeHashes'].items():
                assert hashlib.sha256((scene_dir/'assembled'/name).read_bytes()).hexdigest()==expected,name
            pending={}
            for row in assembly['entries']:
                record=json.loads((scene_dir/'assembled'/row['data']).read_text('utf-8'))
                for emitter in record['emitters']:
                    for item in emitter['pending']:pending[item]=pending.get(item,0)+1
            assert pending=={'NoiseModule':7,'TrailModule':3,'BillboardRotationXY':2,'StretchRendererBoundaries':1},pending
            snapshot['scene_assembly']['limits']='Ambient SH/probes, HDR/postprocessing, weather/controllers, active Noise/Trail and listed renderer boundaries remain pending'
            snapshot['scene_atmosphere']={'source_color_space':atmosphere['colorSpace'],
                'main_light':atmosphere['mainLight'],'cycle':atmosphere['cycle'],
                'source_shaders':len(atmosphere['shaders']),'water_meshes':5,'mesh_particle_references':5,
                'standard_particle_draw_passes':15,'browser_models':10,'continuous_variants':3,
                'continuous_frames':[r['frames'] for r in atmosphere_qa['continuousVariants']],
                'pending_emitters':pending,'deep_sea_entry_phase':'unresolved; explicitly marked initial inspection state',
                'real_device_equivalence':False}
            for name in ['packs/acefishing/scenes/assembled/atmosphere.json','packs/acefishing/scenes/assembled/water-meshes.json',
                         'packs/acefishing/scenes/assembled/lighting.js','packs/acefishing/scenes/assembled/particles.js',
                         'packs/acefishing/scenes/assembled/particle-math.js','packs/acefishing/scenes/assembled/particle-renderer.js',
                         'scripts/ac_scene_atmosphere.py','scripts/ac_scene_atmosphere_delivery.py',
                         'scripts/_ac_scene_atmosphere_verify.py','scripts/_ac_scene_shader_audit.py',
                         'docs/acefishing_场景昼夜与粒子修正_20261029.md','glb_verify/scene_atmosphere_20261029/checks.json']:
                p=BASE/name
                snapshot['key_files'][name]={'bytes':p.stat().st_size,'md5':hashlib.md5(p.read_bytes()).hexdigest()}
        redfog_report=BASE/'glb_verify/scene_redfog_20261029/checks.json'
        if redfog_report.exists():
            redfog=json.loads(redfog_report.read_text('utf-8'))
            assert redfog['status']=='passed' and not redfog['pageErrors']
            for name,expected in redfog['codeHashes'].items():
                assert hashlib.sha256((scene_dir/'assembled'/name).read_bytes()).hexdigest()==expected,name
            assert redfog['gpuBiasPixels']=={'redNegativeBias':[102,0,51],'blueNegativeBias':[51,0,102]}
            proof=json.loads((scene_dir/'assembled/evidence/redfog/source.json').read_text('utf-8'))
            assert len(proof['emitters'])==13 and all(g['active'] for e in proof['emitters'] for g in e['activeChain'])
            snapshot['scene_redfog']={'scene':'M_0013_03','active_source_cloud_children':13,
                'source_colors_retained':True,'gpu_bias_pixels':redfog['gpuBiasPixels'],
                'full_native_sort_key':'not yet verified','real_device_equivalence':False}
            for name in ['scripts/_ac_scene_redfog_verify.py','scripts/_ac_scene_redfog_delivery.py','scripts/_ac_scene_native_audit.py',
                         'docs/acefishing_13-3云雾查证_20261029.md','glb_verify/scene_redfog_20261029/checks.json',
                         'packs/acefishing/scenes/assembled/evidence/redfog/source.json']:
                p=BASE/name
                snapshot['key_files'][name]={'bytes':p.stat().st_size,'md5':hashlib.md5(p.read_bytes()).hexdigest()}
        camera_report=BASE/'glb_verify/scene_camera_20261029/checks.json'
        if camera_report.exists():
            camera_qa=json.loads(camera_report.read_text('utf-8'))
            assert camera_qa['status']=='passed' and len(camera_qa['models'])==5 and not camera_qa['pageErrors']
            assert camera_qa['verticalGestureKeepsYaw'] and camera_qa['cameraWhilePaused']
            assert camera_qa['verticalScrollPixels']>10
            for name,expected in camera_qa['codeHashes'].items():
                assert hashlib.sha256((scene_dir/'assembled'/name).read_bytes()).hexdigest()==expected,name
            profile=json.loads((scene_dir/'assembled/camera.json').read_text('utf-8'))
            assert profile['nativeImageSha256']==atmosphere['nativeImageSha256']
            assert profile['manualYaw']['min']==profile['horizontalTracking']['negativeYawStop360']-360
            assert profile['manualYaw']['max']==profile['horizontalTracking']['positiveYawStop']
            snapshot['scene_camera']={'position':profile['position'],'euler_unity':profile['eulerUnity'],
                'fov':profile['fov'],'manual_yaw':profile['manualYaw'],
                'source_tracking':profile['horizontalTracking'],'browser_models':len(camera_qa['models']),
                'touch_and_vertical_scroll':True,'automatic_fish_tracking':'not simulated'}
            for name in ['packs/acefishing/scenes/assembled/camera.js','packs/acefishing/scenes/assembled/camera.json',
                         'scripts/ac_scene_camera.py','scripts/_ac_scene_camera_verify.py','scripts/_ac_scene_camera_delivery.py',
                         'docs/acefishing_场景水平视角_20261029.md','glb_verify/scene_camera_20261029/checks.json']:
                p=BASE/name
                snapshot['key_files'][name]={'bytes':p.stat().st_size,'md5':hashlib.md5(p.read_bytes()).hexdigest()}
        for name in ['packs/acefishing/scenes/assembled/index.html','packs/acefishing/scenes/assembled/runtime.js',
                     'packs/acefishing/scenes/assembled/manifest.json','packs/acefishing/scenes/assembled/README.md',
                     'docs/acefishing_场景装配还原_20261029.md','scripts/ac_scene_assemble.py',
                     'scripts/ac_scene_assembly_verify.py','scripts/ac_scene_restore_delivery.py',
                     'scripts/_ac_scene_assembly_browser_verify.py',
                     'scripts/_ac_scene_zip_verify.py',
                     'glb_verify/scene_restore_20261029/assembly_checks.json','glb_verify/scene_restore_20261029/browser_checks.json',
                     'glb_verify/scene_restore_20261029/zip_checks.json']:
            p=BASE/name
            snapshot['key_files'][name]={'bytes':p.stat().st_size,'md5':hashlib.md5(p.read_bytes()).hexdigest()}

turn_dir = PACK / "turn-sample"
if (turn_dir / "sample.json").exists():
    turn = json.loads((turn_dir / "sample.json").read_text("utf-8"))
    turn_model = turn_dir / "斑马鱼_自制左右转.glb"
    original = PACK / "fish" / (turn["sourceModel"] + ".glb")
    assert hashlib.sha256(turn_model.read_bytes()).hexdigest() == turn["sha256"]
    assert hashlib.sha256(original.read_bytes()).hexdigest() == turn["sourceSha256"]
    assert turn.get("revision") == "native-gait-wide-arc" and turn.get("originalPoseCycles") == 2
    qa_dir = BASE / "glb_verify/turn_20261115/v3"
    kinematics_qa = qa_dir / "kinematics_checks.json"
    render_qa = qa_dir / "render_checks.json"
    motion = json.loads(kinematics_qa.read_text("utf-8"))["after"]
    rendered = json.loads(render_qa.read_text("utf-8"))
    assert motion["sha256"] == rendered["modelSha256"] == turn["sha256"]
    assert set(motion["clips"]) == set(rendered["renderedClips"]) == set(turn["customClips"])
    assert rendered["frames"] == 65 and rendered["minCoveredPixels"] > 250
    assert all(row["maxSlipDeg"] < 5 and row["maxExtraDeformationInBodyLengths"] < 2e-6
               for row in motion["clips"].values())
    snapshot["custom_turn_sample"] = {
        "source_model": turn["sourceModel"], "clips": turn["customClips"], "sha256": turn["sha256"],
        "page": "packs/acefishing/turn-sample/index.html",
        "kinematics_qa": str(kinematics_qa), "render_qa": str(render_qa),
        "browser_qa_scope": "current page HTTP checked; interactive browser connection timed out",
        "asset_origin": "custom preview on one original rig",
        "revision": turn["revision"],
    }
    for path in [turn_dir / "index.html", turn_dir / "preview.js", turn_dir / "sample.json",
                 turn_model, kinematics_qa, render_qa, qa_dir / "宽弧左右转.gif",
                 BASE / "scripts/ac_turn_sample.py", BASE / "scripts/_ac_turn_kinematics_audit.py",
                 BASE / "scripts/_ac_render_turn_check.py",
                 BASE / "docs/acefishing_动作共用与左右转样片_20261115.md"]:
        snapshot["key_files"][path.relative_to(BASE).as_posix()] = {
            "bytes": path.stat().st_size, "md5": hashlib.md5(path.read_bytes()).hexdigest()
        }
library_dir = turn_dir / "library"
if (library_dir / "index.json").exists():
    library = json.loads((library_dir / "index.json").read_text("utf-8"))
    additions = {row["id"]: row for row in library["models"]}
    pending = {row["id"]: row for row in library["pending"]}
    assert len(additions) == len(library["models"]) == library["published"]
    assert len(pending) == len(library["pending"]) == library["deferred"]
    assert not (additions.keys() & pending.keys())
    assert len(additions) + len(pending) + 1 == library["examined"] == len(catalog)
    assert set(additions) | set(pending) | {turn["sourceModel"]} == {row["name"] for row in catalog}
    assert set(additions) == {path.stem for path in library_dir.glob("*.glb")}
    assert set(additions) == {path.stem for path in library_dir.glob("*.json") if path.stem != "index"}
    total_bytes = 0
    for model, row in additions.items():
        raw = (library_dir / (model + ".glb")).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == row["sha256"], model
        total_bytes += len(raw)
        sidecar = json.loads((library_dir / (model + ".json")).read_text("utf-8"))
        assert sidecar["sourceModel"] == model and sidecar["sourceClip"] == row["swim"]
        assert abs(sidecar["duration"] - row["duration"]) <= 0.00005
        for name in ("custom_turn_left", "custom_turn_right"):
            assert len(sidecar["clips"][name]["pathXZ"]) == 121
    library_qa = BASE / "glb_verify/turn_20261115/library"
    verified = json.loads((library_qa / "verification.json").read_text("utf-8"))
    assert set(verified["byModel"]) == set(additions)
    assert verified["modelsChecked"] == len(additions) and verified["clipsChecked"] == 2 * len(additions)
    assert verified["maxSlipDeg"] < 5.1
    snapshot["turn_library"] = {
        "examined": library["examined"], "published": len(additions),
        "deferred": len(pending), "reference": turn["sourceModel"],
        "counts": library["counts"], "glb_bytes": total_bytes,
        "checks": {"clips": verified["clipsChecked"], "max_slip_deg": verified["maxSlipDeg"],
                   "rendered_examples": verified["examples"]},
        "manifest_sha256": hashlib.sha256((library_dir / "index.json").read_bytes()).hexdigest(),
    }
    for path in [
        library_dir / "index.json", BASE / "scripts/ac_turn_library.py",
        BASE / "scripts/_ac_turn_library_verify.py",
        BASE / "docs/acefishing_宽弧转向批量适配_20261115.md",
        library_qa / "宽弧转向对照.gif", library_qa / "verification.json",
    ]:
        data = path.read_bytes()
        snapshot["key_files"][path.relative_to(BASE).as_posix()] = {
            "bytes": len(data), "md5": hashlib.md5(data).hexdigest()
        }

pilot_dir = turn_dir / "maneuvers"
if (pilot_dir / "index.json").exists():
    pilot_file = pilot_dir / "index.json"
    pilot_rows = json.loads(pilot_file.read_text("utf-8"))["models"]
    pilot_qa = BASE / "glb_verify/turn_20261115/maneuvers"
    pilot_checks = json.loads((pilot_qa / "verification.json").read_text("utf-8"))
    by_id = {row["id"]: row for row in pilot_rows}
    assert len(by_id) == len(pilot_rows) and set(by_id) == set(pilot_checks)
    assert set(by_id) == {path.stem for path in pilot_dir.glob("*.glb")}
    assert set(by_id) == {path.stem for path in pilot_dir.glob("*.json") if path.stem != "index"}
    for model, row in by_id.items():
        raw = (pilot_dir / (model + ".glb")).read_bytes()
        sidecar = json.loads((pilot_dir / (model + ".json")).read_text("utf-8"))
        reviewed = pilot_checks[model]
        assert hashlib.sha256(raw).hexdigest() == row["sha256"] == reviewed["sha256"]
        assert sidecar["sourceModel"] == model and sidecar["angles"] == row["angles"] == reviewed["renderedLeftTurns"]
        assert set(reviewed["motions"]) == set(sidecar["clips"]) - {sidecar["sourceClip"]}
        assert all(metric["maxSlipDeg"] < 5 for metric in reviewed["motions"].values())
    snapshot["turn_maneuvers"] = {
        "models": len(by_id), "clips": sum(len(row["motions"]) for row in pilot_checks.values()),
        "sets": {model: row["angles"] for model, row in by_id.items()},
        "page": "packs/acefishing/turn-sample/index.html?pilot=1",
    }
    for path in [pilot_file, pilot_qa / "verification.json", pilot_qa / "普通鱼多角度.gif",
                 pilot_qa / "鲸豚平转与内倾.gif", BASE / "scripts/ac_turn_maneuvers.py",
                 BASE / "scripts/_ac_turn_maneuvers_verify.py",
                 BASE / "docs/acefishing_多角度与鲸豚转向样片_20261115.md"]:
        data = path.read_bytes()
        snapshot["key_files"][path.relative_to(BASE).as_posix()] = {
            "bytes": len(data), "md5": hashlib.md5(data).hexdigest()
        }
    mako = "feb_fi_0286_01"
    if mako in pilot_checks:
        motions = pilot_checks[mako]["motions"]
        assert set(motions) == {f"custom_turn_{side}_60{suffix}" for side in ("left", "right")
                                for suffix in ("", "_quick")}
        for side in ("left", "right"):
            quick = motions[f"custom_turn_{side}_60_quick"]
            assert quick["nativeCycles"] == 1 and quick["maxEdgeChangeBodyLengths"] < .028
            assert quick["distanceBodyLengths"] < .60 * motions[f"custom_turn_{side}_60"]["distanceBodyLengths"]
        snapshot["turn_maneuvers"]["mako_quick"] = {
            "model": mako, "clips": len(motions), "degrees": 60, "sha256": by_id[mako]["sha256"]
        }
        for path in [pilot_dir / (mako + ".json"), pilot_qa / "灰鲭鲨宽弧与轻侧弯快转.gif",
                     BASE / "docs/acefishing_灰鲭鲨轻侧弯快转_20261115.md"]:
            data = path.read_bytes()
            snapshot["key_files"][path.relative_to(BASE).as_posix()] = {
                "bytes": len(data), "md5": hashlib.md5(data).hexdigest()
            }

fleet_dir = turn_dir / "fleet"
if (fleet_dir / "index.json").exists():
    fleet_index = fleet_dir / "index.json"
    fleet = json.loads(fleet_index.read_text("utf-8"))
    fleet_rows = {row["id"]: row for row in fleet["models"]}
    fleet_pending = {row["id"]: row for row in fleet["pending"]}
    assert len(fleet_rows) == len(fleet["models"]) and len(fleet_pending) == len(fleet["pending"])
    assert set(fleet_rows) | set(fleet_pending) == {row["name"] for row in catalog}
    assert set(fleet_rows) & set(fleet_pending) == {key for key, row in fleet_rows.items() if not row["quickAngles"]}
    assert sum(fleet["statuses"].values()) == fleet["checked"] == len(catalog)
    assert set(fleet_rows) == {p.stem for p in fleet_dir.glob("*.glb")}
    assert set(fleet_rows) == {p.stem for p in fleet_dir.glob("*.json") if p.stem != "index"}
    qa = BASE / "glb_verify/turn_20261115/fleet"
    checks_file = qa / "verification.json"
    readback = json.loads(checks_file.read_text("utf-8"))
    assert set(readback["verified"]) == set(fleet_rows)
    assert readback["models"] == len(fleet_rows)
    continuation = {}
    for fish, row in fleet_rows.items():
        raw = (fleet_dir / (fish + ".glb")).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == row["sha256"], fish
        profile = json.loads((fleet_dir / (fish + ".json")).read_text("utf-8"))
        assert profile["sourceModel"] == fish and profile["angles"] == row["angles"]
        assert profile["quickAngles"] == row["quickAngles"]
        treatment = profile.get("gaitTreatment")
        if treatment:
            continuation[treatment] = continuation.get(treatment, 0) + 1
        clips = set(profile["clips"]) - {profile["sourceClip"]}
        assert len(clips) == 2 * (len(row["angles"]) + len(row["quickAngles"]))
        assert set(readback["verified"][fish]) == clips
    snapshot["turn_fleet"] = {
        "checked": fleet["checked"], "models": len(fleet_rows), "clips": readback["clips"],
        "max_slip_deg": readback["maxSlipDeg"], "statuses": fleet["statuses"], "styles": fleet["styles"],
        "pending_reasons": fleet["counts"],
        "page": "packs/acefishing/turn-sample/index.html?fleet=1",
    }
    for path in [fleet_index, checks_file, BASE / "scripts/ac_turn_fleet.py",
                 BASE / "scripts/_ac_turn_fleet_verify.py", BASE / "docs/acefishing_整库转向适配_20261115.md",
                 *(qa / row["image"] for row in readback["examples"].values())]:
        data = path.read_bytes()
        snapshot["key_files"][path.relative_to(BASE).as_posix()] = {
            "bytes": len(data), "md5": hashlib.md5(data).hexdigest()
        }
    if continuation:
        snapshot["turn_fleet"]["continuation"] = continuation
        for path in [BASE / "scripts/ac_turn_refine.py", BASE / "docs/acefishing_转向续修与独立标定_20261115.md"]:
            data = path.read_bytes()
            snapshot["key_files"][path.relative_to(BASE).as_posix()] = {
                "bytes": len(data), "md5": hashlib.md5(data).hexdigest()
            }

cruise_dir = PACK / "turn-sample/cruise"
cruise_index = cruise_dir / "index.json"
if cruise_index.exists():
    manifest = json.loads(cruise_index.read_text("utf-8"))
    samples = manifest["models"]
    assert manifest["animation"] == "custom_cruise_pilot"
    catalog_names = {row["name"]: row["cn"] for row in catalog}
    assert len(samples) == len({row["id"] for row in samples})
    assert {row["id"] for row in samples} == {path.stem for path in cruise_dir.glob("*.glb")}
    for row in samples:
        fish = row["id"]
        assert row["name"] == catalog_names[fish]
        assert hashlib.sha256((PACK / "fish" / (fish + ".glb")).read_bytes()).hexdigest() == row["nativeSha256"]
        assert hashlib.sha256((cruise_dir / (fish + ".glb")).read_bytes()).hexdigest() == row["sampleSha256"]
    snapshot["cruise_pilot"] = {"page": "packs/acefishing/turn-sample/cruise/index.html",
                                "models": [row["id"] for row in samples],
                                "animation": manifest["animation"]}
    for path in (cruise_index, cruise_dir / "index.html", cruise_dir / "preview.js",
                 BASE / "scripts/ac_cruise_pilot.py",
                 BASE / "docs/acefishing_连续游动样片_20261128.md"):
        data = path.read_bytes()
        snapshot["key_files"][path.relative_to(BASE).as_posix()] = {
            "bytes": len(data), "md5": hashlib.md5(data).hexdigest()
        }


direction_page = cruise_dir / "direction.html"
if direction_page.is_file():
    direction_files = [
        direction_page, cruise_dir / "direction.js", cruise_dir / "steering.js",
        cruise_dir / "steering-rig.js", cruise_dir / "vendor/LICENSE",
        cruise_dir / "vendor/build/three.module.min.js",
        cruise_dir / "vendor/examples/jsm/loaders/GLTFLoader.js",
        cruise_dir / "vendor/examples/jsm/utils/BufferGeometryUtils.js",
        BASE / "docs/acefishing_三维自由游动_20261128.md",
    ]
    assert 'direction.html' in (cruise_dir / "index.html").read_text("utf-8")
    fleet_profiles = cruise_dir / "fleet-profiles.json"
    fleet = json.loads(fleet_profiles.read_text(encoding="utf-8"))
    published = fleet["models"]
    pending = fleet["pending"]
    identifiers = [row["id"] for row in published + pending]
    assert len(identifiers) == len(set(identifiers)) == fleet["checked"] == len(catalog)
    assert set(identifiers) == {row["name"] for row in catalog}
    assert all(row["reason"] and row["detail"] for row in pending)
    for row in published:
        assert row["bodyLength"] > 0 and len(row["spine"]) >= 2 and row["tailBone"]
        if row["asset"] == "source":
            source_dir = PACK / "fish"
            assert row["playClip"] == "ani_swim" and row["omitRoot"] is None
        else:
            assert row["asset"] == "fleet"
            source_dir = cruise_dir.parent / "fleet"
            assert row["playClip"] == "custom_turn_left_60" and row["omitRoot"] == "CustomTurnRoot"
        assert (source_dir / (row["id"] + ".glb")).is_file()
    direction_files.extend([
        fleet_profiles, PACK / "index.html", cruise_dir.parent / "index.html",
        cruise_dir.parent / "preview.js", BASE / "scripts/ac_split_pages.py",
        BASE / "scripts/ac_direction_fleet.py", BASE / "scripts/ac_direction_motion.py",
        BASE / "docs/acefishing_三维自由游动通用鱼_20261128.md",
        cruise_dir / "natural-swim.js", cruise_dir / "vendor/yuka/LICENSE",
        cruise_dir / "vendor/yuka/src/steering/behaviors/ArriveBehavior.js",
        cruise_dir / "vendor/yuka/src/steering/SteeringBehavior.js",
        cruise_dir / "vendor/yuka/src/math/Vector3.js",
        BASE / "docs/acefishing_自主游动与算法来源_20261202.md",
        BASE / "docs/acefishing_巡游追击与逃逸_20261202.md",
    ])
    for path in direction_files:
        data = path.read_bytes()
        snapshot["key_files"][path.relative_to(BASE).as_posix()] = {
            "bytes": len(data), "md5": hashlib.md5(data).hexdigest()
        }
    snapshot["free_swim"] = {
        "page": direction_page.relative_to(BASE).as_posix(),
        "models": [row["id"] for row in published],
        "checked": fleet["checked"],
        "pending_by_reason": fleet["counts"],
        "assets": {kind: sum(row["asset"] == kind for row in published) for kind in ("source", "fleet")},
    }


SNAP.write_text(json.dumps(snapshot, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
assert json.loads(SNAP.read_text(encoding="utf-8")) == snapshot

index = ARCH / "交接包/02_资源全索引.md"
text = index.read_text(encoding="utf-8")
field_count = len(set().union(*(r.keys() for r in catalog)))
text = re.sub(r"图鉴数据，\d+ 字段", f"图鉴数据，{field_count} 字段", text)
if (scene_dir/'catalog.json').exists() and '| `packs/acefishing/scenes/` |' not in text:
    anchor='| `packs/acefishing/index.html`'
    row='| `packs/acefishing/scenes/` | 场景原包、静态模型、贴图与来源清单 | 106场景 / 85船 / 606PNG / 51原包 | 完整ZIP见场景页 |\n'
    text=text.replace(anchor,row+anchor,1)
text = re.sub(r"生成时间 \*\*[^*]+\*\*", "生成时间 **" + snapshot["generated_at"] + "**", text)
text=re.sub(r'`\.\./(?:核验记录/)?资源核验_\d{4}-\d{2}-\d{2}\.json`',
            '`../核验记录/'+SNAP.name+'`',text)
text = text.replace('印章（接入 6 枚）','印章（接入 12 枚）')
text = text.replace('整段动画固定取景','动画切换状态及整段固定取景')
for name, value in snapshot["key_files"].items():
    pat = r"(\| `" + re.escape(name) + r"` \| )\d+( \| `)[a-f0-9]+(` \|)"
    text = re.sub(pat, lambda m: m[1] + str(value["bytes"]) + m[2] + value["md5"] + m[3], text)
checksum_table='### 关键文件校验值（MD5）\n\n| 文件 | 字节 | MD5 |\n|---|---|---|\n'
checksum_table+=''.join('| `'+name+'` | '+str(value['bytes'])+' | `'+value['md5']+'` |\n' for name,value in snapshot['key_files'].items())+'\n'
text=re.sub(r'### 关键文件校验值（MD5）[\s\S]*?(?=## B\.)',lambda _:checksum_table,text)
for name,label in [('packs/acefishing/_lib/fx/depth.js','共享深度粒子绘制'),
                   ('packs/acefishing/_lib/motion.js','整段动画固定取景'),
                   ('packs/acefishing/motion.json','815 模型 / 1092 条跳跃取景范围'),
                   ('packs/acefishing/size-ranks.json','804 模型 D–SSS 旧版代码映射参考'),
                   ('packs/acefishing/_lib/size-ranks.js','长度评级详情与玩法切换')]:
    if '| `'+name+'` |' not in text.split('### 关键文件')[0]:
        anchor='| `packs/acefishing/_lib/stamp/*.png`'
        row='| `'+name+'` | '+label+' | 1 | '+str(round((BASE/name).stat().st_size/1024))+' KB |\n'
        text=text.replace(anchor,row+anchor,1)
for name,label in [('packs/acefishing/stamps.html','游戏印章原图收藏'),
                   ('packs/acefishing/stamps.json','12枚印章来源与校验'),
                   ('packs/acefishing/_lib/stamp/acefishing-stamps.zip','12枚原图与来源打包'),
                   ('docs/钓鱼发烧友_鱼名清单_中英韩.md','803个去重原文名；英韩缺项标注'),
                   ('docs/acefishing_动画切换排序与三语名单_20261029.md','动画/排序/徽章/名单核对记录')]:
    if '| `'+name+'` |' not in text.split('### 关键文件')[0]:
        anchor='| `packs/acefishing/_lib/stamp/*.png`'
        row='| `'+name+'` | '+label+' | 1 | '+str(round((BASE/name).stat().st_size/1024))+' KB |\n'
        text=text.replace(anchor,row+anchor,1)
text=re.sub(r'(\| `packs/acefishing/_lib/stamp/\*\.png` \| [^|]+ \| )[^|]+( \|)',lambda m:m[1]+'**12**'+m[2],text)
for name in snapshot['key_files']:
    if (BASE/name).is_file():
        pat=r'(\| `'+re.escape(name)+r'` \| [^|\n]* \| [^|\n]* \| )[^|\n]+(\|)'
        text=re.sub(pat,lambda m:m[1]+str(round((BASE/name).stat().st_size/1024))+' KB '+m[2],text)
text = re.sub(r'全部脚本，其中 `ac_\*\.py` \d+ 个 \| \*\*\d+\*\*',
    f"全部脚本，其中 `ac_*.py` {ws['scripts_ac']} 个 | **{ws['scripts_total']}**",text)
text = text.replace('真机 v10.3.10 存档 bundle（另有 hash/ver 两个文本）','真机资源快照 bundle（另有 hash/ver 两个文本；应用版本见最新核对）')
text = text.replace("真机 v10.3.10 全量 bundle | **2121**", "真机 v10.3.10 存档 bundle（另有 hash/ver 两个文本） | **2119**")
text = re.sub(r"(粒子特效参数 \| 9 条鱼 / \*\*80 发射器\*\* \| )\d+ KB", lambda m: m[1] + str(round((PACK / "fx.json").stat().st_size/1024)) + " KB", text)
text = re.sub(r"(尾焰渲染器 \| 1 \| )\d+ KB", lambda m: m[1] + str(round((PACK / "_lib/fx/booster.js").stat().st_size/1024)) + " KB", text)
text = re.sub(r"(八轮完整记录 \| 1 \| )\d+ KB", lambda m: m[1] + str(round((BASE / "docs/acefishing_进展.md").stat().st_size/1024)) + " KB", text)
note = "## 2026-10-28 德斯特罗修复补充"
if note not in text:
    text += "\n" + note + "\n\n- 最新修复日志：`D:/GameRip/acefishing/logs/destro_20261028/修复记录.md`；原始粒子/材质、前后回归报告和备份均在同目录。\n- 新验收图在 `_game_assets/glb_verify/destro_20261028/`（子目录单列，原表 verify_images 保持顶层文件计数口径）。\n- 新增脚本：`scripts/_ac_destro_verify.py`、`scripts/_ac_resource_scan.py`。16 页特效缓存版本 `20261028f`。\n- 本轮修复经过运行/像素回归；完整实机视觉一致性尚未验收。\n"
index.write_text(text, encoding="utf-8")

summary = ARCH / "资源清单.md"
text = summary.read_text(encoding="utf-8")
scan_summary='<!-- SCAN-SUMMARY:BEGIN -->\n'
scan_summary+='- 实扫日期：'+RUN_DATE+'；[机器可读核验](核验记录/'+SNAP.name+')。\n'
scan_summary+=f'- 鱼类：{len(models)} 模型、{len(catalog)} 清单条目、{len(ws["pages_html"])} 个分册/剧情页；缺失 0。\n'
scan_summary+=f'- 鱼粒子：{len(fx)} 条鱼、{ws["fx_emitters"]} 个发射器；脚本总计 {ws["scripts_total"]} 个。\n'
if 'scene_assembly' in snapshot:
    s=snapshot['scene_assembly']
    scan_summary+=f'- 场景装配：{s["scenes"]} 场景、{s["with_boat"]} 个匹配船、{s["animations"]} 项原生动画、{s["source_emitters"]} 份源发射器定义。\n'
if "turn_library" in snapshot:
    turns = snapshot["turn_library"]
    scan_summary += f'- 自制宽弧转向：新增 {turns["published"]} 个适配模型，另有斑马鱼样片及 {turns["deferred"]} 个待评估模型。[鱼类左右转样片](http://127.0.0.1:8800/turn-sample/index.html)\n'
elif "custom_turn_sample" in snapshot:
    scan_summary += '- 自制样片含斑马鱼左右转两段，提供播放和 GLB 下载。[斑马鱼左右转样片](http://127.0.0.1:8800/turn-sample/index.html)\n'
if "turn_maneuvers" in snapshot:
    pilot_delivery = snapshot["turn_maneuvers"]
    scan_summary += f'- 多角度与鲸豚样片含 {pilot_delivery["models"]} 个模型、{pilot_delivery["clips"]} 段自制动作。[打开样片](http://127.0.0.1:8800/turn-sample/index.html?pilot=1)\n'
if "turn_fleet" in snapshot:
    fleet_delivery = snapshot["turn_fleet"]
    scan_summary += f'- 整库转向复核 {fleet_delivery["checked"]} 个模型，发布 {fleet_delivery["models"]} 个、{fleet_delivery["clips"]} 段。[全鱼库转向](http://127.0.0.1:8800/turn-sample/index.html?fleet=1)\n'
if "cruise_pilot" in snapshot:
    count = len(snapshot["cruise_pilot"]["models"])
    scan_summary += f'- 自制连续游动包含 {count} 个模型。[连续游动样片](http://127.0.0.1:8800/turn-sample/cruise/index.html)\n'

if "free_swim" in snapshot:
    fish_count = len(snapshot["free_swim"]["models"])
    scan_summary += f'- {fish_count} 个标定模型可实时改变三维游向。[三维自由游动](http://127.0.0.1:8800/turn-sample/cruise/direction.html)\n'

scan_summary+='<!-- SCAN-SUMMARY:END -->'
text=re.sub(r'<!-- SCAN-SUMMARY:BEGIN -->[\s\S]*?<!-- SCAN-SUMMARY:END -->',lambda _:scan_summary,text)
summary.write_text(text,encoding='utf-8')
note29='''
## 2026-10-29 印章与遗留项复查

- 四星及以上有SPECIAL FISH星级资格；目录按用户要求优先身份章，仅秘密最终Boss双章。不要混同游戏结算标志与网页展示政策。
- `packs/acefishing/stamps.html` 为12枚原图收藏页，支持单张PNG及全部ZIP；总览有入口，来源清单为stamps.json。
- 黑色蝾螈正确贴图仍待核实，正式页明确标注，不能当成已修复。
- 完整证据与日志见权威进展及 `D:/GameRip/acefishing/logs/stamps_20261029/`；本次机器可读核验为资源核验_2026-10-29.json，逐模型SHA256为模型文件校验_2026-10-29.json。
'''
for p in (index,):
    current=p.read_text('utf-8')
    if '## 2026-10-29 印章与遗留项复查' not in current:p.write_text(current+note29,'utf-8')
print(json.dumps({"snapshot": str(SNAP), "models": len(models), "pages": len(ws["pages_html"]),
                  "fx_fish": len(fx), "fx_emitters": ws["fx_emitters"],
                  "scripts": ws["scripts_total"], "versioned_pages": len(versioned),
                  "phone_bundles": snapshot["source"]["phone_patch_asset_bundles"],
                  "new_qa_files": len(files(BASE / "glb_verify/destro_20261028")),
                  "latest_qa_files": snapshot['latest_qa']['files'],
                  "missing_models": missing}, ensure_ascii=False, indent=2))
