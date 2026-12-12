"""Package the checked M13-3 sorting correction and preserve its source findings."""
from pathlib import Path
import json,sys
from ac_scene_atmosphere_delivery import main as deliver_atmosphere,ARCH
from ac_scene_delivery import append_once
from ac_scene_inventory import BASE,OUT,write_json

sys.stdout.reconfigure(encoding='utf-8')


def main():
    checks=json.loads((BASE/'glb_verify/scene_redfog_20261029/checks.json').read_text('utf-8'))
    assert checks['status']=='passed' and not checks['pageErrors']
    deliver_atmosphere()
    sha=(OUT/'package.sha256').read_text('utf-8').split()[0]
    note=f'''用户更正编号为M_0013_03。原feb_Cloud_Dark云烟组有紫色及橙红色光晕；20份ParticleSystem定义与原始树逐项相同，启用父链已查。不是网页新增红雾，但此前观感不能当原样：网页sortingFudge方向相反，Glow(1)原偏移3被压到前景，现修正方向。未修改贴图、色键、透明度、尺寸或发射量。关于圆筒残留Z被拉长10倍的中途判断已排除，原实现本已正确，不算修复成果。

同场景白昼/同仿真4秒的隔离前后检查和正式绘制器实像素测试通过：红负偏移时RGB(102,0,51)，交换偏移后(51,0,102)，脚本错误0。现版10场景/3组连续重生及8场景/三组景物回归重跑通过。完整原生透明排序键和逐像素实机一致性仍未验收。

裂缝天空入口新增代码证据：0x3f5be08的协程读取DeepSeaOnlineManager当次词条列表，取DeepSeaFieldAffixData的skyID并在0x3f5c160调用InitSkyTexture(string)；无适用词条时0x3f5c314用tex_day_000。回调0x42e2adc绑定两张天空槽并初始化水面/状态。未捕获某次服务器选定词条，默认仍明确为检查状态，未套普通昼夜规则。

预览scenes/assembled/index.html?v=20261029d#M_0013_03；新doc acefishing_13-3云雾查证_20261029.md；QA glb_verify/scene_redfog_20261029；portable evidence在assembled/evidence/redfog，含源树依据、GPU规则、前后图、像素测试和裂缝代码摘录。完整ZIP SHA256 `{sha}`，独立ZIP加载报告及全资源实扫以当前hash报告为准。7 Noise/3 Trail/2 billboard XY/1拉伸、环境SH/后处理等仍待证。816鱼、catalog/17列CSV、shared booster/depth未改。'''
    heading='## 2026-10-29：13-3云雾查证与透明叠层方向修正'
    for p in [BASE/'docs/acefishing_进展.md',ARCH/'memory/2026-10-29.md',ARCH/'memory/ACEFISHING_线索总览.md',ARCH/'MEMORY.md',ARCH/'资源清单.md',ARCH/'交接包/02_资源全索引.md']:
        append_once(p,heading,note)
    write_json(Path('D:/GameRip/acefishing/logs/scene_redfog_20261029/delivery.json'),
        {'packageSha256':sha,'packageBytes':(OUT/'acefishing-scenes.zip').stat().st_size,'scene':'M_0013_03','runtimeVersion':'20261029d','checks':checks['status']})


if __name__=='__main__':main()
