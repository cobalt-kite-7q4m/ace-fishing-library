"""Deliver the manual horizontal view with checked original camera evidence."""
from pathlib import Path
import json,sys
from ac_scene_atmosphere_delivery import main as deliver,ARCH
from ac_scene_delivery import append_once
from ac_scene_inventory import BASE,OUT,write_json

sys.stdout.reconfigure(encoding='utf-8')


def main():
    qa=json.loads((BASE/'glb_verify/scene_camera_20261029/checks.json').read_text('utf-8'))
    assert qa['status']=='passed' and len(qa['models'])==5 and not qa['pageErrors']
    deliver()
    sha=(OUT/'package.sha256').read_text('utf-8').split()[0]
    note=f'''用户明确要求可调水平视角。本次只加原机位的手动朝向控制，滑杆/角度读数/鼠标与触屏横拖/归中；切场景及游戏初始视角归中，暂停仍能调角，自由查看/低头看船保留。位置(0,4,0)、初始俯角30、FOV60保持原值，不绕场景中心移动；没有添加虚构鱼或声称自动追鱼已移植。

现版MainCamObject.ChaseHorizontal0x3f93960读取源停止角5.00740909576416与355.01971435546875，并结合鱼X门槛0.6555780172348022和-1.1794209480285645；PostFishChase0x3f95228通过虚拟目标LookAt，反馈函数0x4017290。网页手动范围参考角度换算为[-4.98028564453125,5.00740909576416]，不是游戏全状态硬夹取；拖动灵敏度是网页操作映射。数据在camera.json，输入SHA与此前atmosphere证据一致。

5代表场景真实相机矩阵/位置/方向/FOV/无滚转、键盘、鼠标与真实触屏、暂停、模式切换、切场景归中、390px布局通过，页面/控制台错误0。原10场景/三组连续重生、8场景、13-3源色与像素排序回归也已重跑；不代替实机自动追鱼全流程验收。

入口scenes/assembled/index.html?v=20261029e#M_0012_02；模块camera.js，profile camera.json，源摘录/报告/截图在assembled/evidence/camera；文档acefishing_场景水平视角_20261029.md；脚本ac_scene_camera.py、_ac_scene_camera_verify.py、_ac_scene_camera_delivery.py。完整ZIP SHA256 `{sha}`，当前ZIP独立运行及必需资源实扫以对应当前hash报告为准。816鱼及原场景GLB/catalog/17列CSV/shared booster/depth未改，原Noise/Trail、环境SH/完整后处理等边界继续保留。'''
    for p in [BASE/'docs/acefishing_进展.md',ARCH/'memory/2026-10-29.md',ARCH/'memory/ACEFISHING_线索总览.md',ARCH/'MEMORY.md',ARCH/'资源清单.md',ARCH/'交接包/02_资源全索引.md']:
        append_once(p,'## 2026-10-29：原机位可调水平视角',note)
    write_json(Path('D:/GameRip/acefishing/logs/scene_camera_20261029/delivery.json'),
        {'packageSha256':sha,'packageBytes':(OUT/'acefishing-scenes.zip').stat().st_size,'runtimeVersion':'20261029e','cameraModels':len(qa['models'])})


if __name__=='__main__':main()
