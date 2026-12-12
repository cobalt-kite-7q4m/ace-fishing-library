"""Export acquired camera tracking evidence and derived manual inspection bounds."""
import json,shutil,struct,sys
from pathlib import Path
from ac_scene_inventory import OUT,write_json,digest

sys.stdout.reconfigure(encoding='utf-8')
NATIVE=Path('D:/钓鱼发烧友脚本/artifacts/acefishing-source-review/latest-10.3.1')
LOG=Path('D:/GameRip/acefishing/logs/scene_camera_20261029')


def main():
    image=(NATIVE/'emulated-game-library/libil2cpp.virtual-memory.bin').read_bytes()
    metadata=(NATIVE/'emulated-metadata-loader/global-metadata.decoded.dat').read_bytes()
    old=json.loads((OUT/'assembled/atmosphere.json').read_text('utf-8'))
    assert digest(image)==old['nativeImageSha256'] and digest(metadata)==old['metadataSha256']
    def floats(offset,count):return list(struct.unpack_from('<'+str(count)+'f',image,offset))
    positive,wrapped=floats(0x4d7fdc0,2)
    negative_x,positive_x=floats(0x4d52848,2)
    position=floats(0x4e2d818,2)+[0]
    euler=floats(0x4dcdfa8,2)+[0]
    assert position==[0,4,0] and euler==[30,0,0]
    assert 0<positive<180<wrapped<360
    profile={'schema':1,'nativeImageSha256':digest(image),'metadataSha256':digest(metadata),
        'position':position,'eulerUnity':euler,'fov':60,
        'horizontalTracking':{'method':'0x3f93960','postUpdate':'0x3f95228','feedback':'0x4017290',
            'positiveYawStop':positive,'negativeYawStop360':wrapped,
            'positiveFishXGate':positive_x,'negativeFishXGate':negative_x,
            'yawPoolRva':'0x4d7fdc0','fishXPoolRva':'0x4d52848',
            'semantics':'Conditional tracking stops: positive yaw in (stop,180) and fish X above its gate, or negative wrapped yaw in (180,stop) and fish X below its gate. Not a hard Euler clamp.',
            'feedbackFormula':'current+(target-current)*min(speed*deltaTime,1)',
            'pose':'Camera stays at the source position and LookAt uses its virtual target; fish-tracking feedback updates that target.'},
        'manualYaw':{'min':wrapped-360,'max':positive,'initial':0,
            'semantics':'Manual viewer bounds derived from acquired tracking stop angles. Keeps source pitch, roll, FOV and position; not an automatic fishing simulation or a claim of hard game limits.'},
        'coordinateConversion':'Unity Euler Z-X-Y order, then reflect Z for the web scene; positive yaw looks right.',
        'rotationReference':'https://docs.unity3d.com/2021.3/Documentation/ScriptReference/Quaternion.Euler.html'}
    dest=OUT/'assembled/evidence/camera';dest.mkdir(parents=True,exist_ok=True)
    for p in (LOG/'native').glob('*.asm.txt'):shutil.copy2(p,dest/p.name)
    original=Path('D:/GameRip/acefishing/logs/scene_restore_20261029/native/MainCamObject__InitCamera__3f928dc.asm.txt')
    shutil.copy2(original,dest/original.name)
    methods=json.loads((LOG/'native/scene_methods.json').read_text('utf-8'))
    for row in methods:
        row['sourceDisassembly']=row['disassembly'];row['disassembly']=Path(row['disassembly']).name
    write_json(dest/'methods.json',methods)
    write_json(OUT/'assembled/camera.json',profile);write_json(LOG/'source.json',profile)
    print(json.dumps({'position':position,'eulerUnity':euler,'manualYaw':profile['manualYaw']},ensure_ascii=False,indent=1))


if __name__=='__main__':main()
