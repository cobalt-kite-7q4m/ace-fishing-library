"""Synchronize this verified turn into authority, logs and both memory sets."""
from pathlib import Path
BASE=Path(__file__).resolve().parents[1]
ARCH=Path('C:/Users/LOCAL_USER/Desktop/ai大学习/钓鱼游戏资源收集/04_钓鱼发烧友')
OTHER=BASE.parent/'.workbuddy/memory'
doc=BASE/'docs/acefishing_动画切换排序与三语名单_20261029.md'
heading='## 2026-10-29：全局动画切换、排序、徽章优先级与原文名单'
entry='''

'''+heading+'''

- 用户反馈“都有啊”：本轮按全局动画状态问题修复。motion.js 按模型/动作请求失效校验、等待当前模型及动作更新后播放；默认实际 swim，加载中禁用动作，零额外跨动作混合，恢复本模型百分比正常取景。16页及生成器 motion=20261029a；FX=20261028f、size=20261028c。原始 GLB/XYZ、catalog/17列CSV不改。全部816模型动作名对齐；8代表模型35项浏览器回归通过，正式页隐藏鱼jump→swim→复位及按钮通过、error为空。不可称逐条实机视觉已验收。
- 全16页按本体渔场的原MapData.m9等级→原渔场顺序→FishData.m8星级→源表次序排序。先选择本体出现位置，避免常规鱼被另一个秘密玩法的位置带走；无有效等级后置、不编等级。成员/内容不变，生成器逐页排序一致。
- 覆盖旧展示政策：目录及预览有身份章时不再叠SPECIAL；无身份章且四星以上才SPECIAL。仅秘密渔场最终Boss显示SECRET+BOSS；旧DungeonInfo最高阶段首目标算法与当前DungeonTurnData对应12条，未把Df_xx15也盖Boss。此为用户指定网页政策，原游戏结算星级资格并未被改写。
- 黑蝾螈又查2119包，解码3104贴图/2492不同RGBA；1个dynamic_font外部字体资源错误。相似度前35候选仍未确认正确黑皮肤。保守单编号包/同号材质/MainTex错号检查仅命中0428，但不能说游戏所有类型的错图只有它；0091的m59错图集是另一个已知问题。0428原包→鲨鱼图链及网页像素一致结论不变；未替图/染黑/借粉色，正确资源和运行时覆盖待证。
- 已交付去重MD“钓鱼发烧友_鱼名清单_中英韩.md”：803中文原文名（去6个非动物对象、合并7组中文同名），687项韩文来自真实鱼卡去明确评级/卡片后缀。只三列名字。英文完整字表尚未取得（0项），韩文缺116；—明确缺项，三语并未完成。0505名单保留字表原“北方塞鲸”，网页仍按用户授权“冰岛鱼神”。不得用Mesh英文或自译填空。
- 当前f6161 hash列出font2(KO)/font3(EN)的文件大小和校验，完整文件本地缺失；当前数据/APK和2014/patch46 font/font_mini未补出鱼名。未把失败推测CDN地址当采用值，未构造账号/认证请求。用户暂不能连接手机的待核实状态继续保留。
- 完整证据：docs/acefishing_动画切换排序与三语名单_20261029.md；日志/备份D:/GameRip/acefishing/logs/trilingual_order_20261029/；回归与图glb_verify/trilingual_order_20261029/。仍待黑皮肤、外语缺项、现代水面/水花、高级长度/纪录、0757 Noise/0778 Trail/后处理；未改另一agent代码解读线。
'''
def append(p,text):
    current=p.read_text('utf-8') if p.exists() else ''
    if heading not in current:p.write_text(current+text,'utf-8')
# Authority is written before memory as required by the project instructions.
append(BASE/'docs/acefishing_进展.md',entry)
log=Path('D:/GameRip/acefishing/logs/trilingual_order_20261029')
(log/'本轮记录.md').write_text(doc.read_text('utf-8'),'utf-8')
for memory in [ARCH/'memory',OTHER]:
    append(memory/'2026-10-29.md',entry)
    append(memory/'ACEFISHING_线索总览.md',entry)
for p in [ARCH/'MEMORY.md',OTHER/'MEMORY.md']:
    append(p,entry)
for p in [ARCH/'交接包/02_资源全索引.md',ARCH/'资源清单.md']:
    append(p,'\n\n'+heading+'\n\n16页motion=20261029a；恢复渔场等级/渔场/星级排序及身份章优先（秘密最终Boss例外双章）。8模型35项动画回归通过，816动作名对齐。去重名单803中文/687韩文，英文0、缺韩文116，属于待补齐核对稿。黑蝾螈仍未取得正确皮肤。完整记录见工作区docs/acefishing_动画切换排序与三语名单_20261029.md，证据D:/GameRip/acefishing/logs/trilingual_order_20261029/，验收图glb_verify/trilingual_order_20261029/。\n')
print('authority, log, two memory sets and archive inventories synchronized')
result='\n- 本轮最终实扫：816模型/17页/16新版动作页/9特效鱼80发射器/189脚本，缺失0；全部GLB SHA256与2026-10-28逐项一致，catalog/17列CSV/booster.js未改。资源核验与清单已更新。\n'
for p in [BASE/'docs/acefishing_进展.md',ARCH/'memory/2026-10-29.md',ARCH/'memory/ACEFISHING_线索总览.md',
          ARCH/'MEMORY.md',OTHER/'MEMORY.md',OTHER/'2026-10-29.md',OTHER/'ACEFISHING_线索总览.md']:
    current=p.read_text('utf-8')
    if result.strip() not in current:p.write_text(current+result,'utf-8')
