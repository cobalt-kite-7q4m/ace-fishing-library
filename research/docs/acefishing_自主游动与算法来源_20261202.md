# 自主游动与动作来源

[试游红色心灵](http://127.0.0.1:8800/turn-sample/cruise/direction.html?fish=feb_Fi_0662_01&mode=natural) · [试游斑马鱼](http://127.0.0.1:8800/turn-sample/cruise/direction.html?fish=feb_fi_0309_01&mode=natural)

「自主游动」让鱼自行选目标，靠近时减速，离开活动中心后逐渐折返。选定的鱼会在三维空间里改变深度。打开带模式的链接即可观看，开启系统减弱动态效果时点「开始游动」。手动改变方位或仰角可接管游向，滚转和暂停仍可使用。自主模式收起调试箭头和轨迹线。

## 实际接入的算法

- **到达目标。** 网页直接调用 Yuka 的 ArriveBehavior.calculate，根据距离生成期望速度与当前速度之差，再交给已有的逐鱼转弯控制器。Yuka 的基础类与 Arrive 源码随页本地加载，Vector3 复用现有 Three.js。目标的选择、活动范围、深度和远离中心时的折返由图鉴实现。Yuka 自带的 Wander 只生成 XZ 平面转向力。[Arrive 源码](https://github.com/Mugen87/yuka/blob/master/src/steering/behaviors/ArriveBehavior.js) · [Wander 源码](https://github.com/Mugen87/yuka/blob/master/src/steering/behaviors/WanderBehavior.js)
- **发力和滑行。** 红色心灵和斑马鱼按各自原游姿的半周期安排摆尾和滑行。滑行时尾摆逐渐收小，鱼保留进入滑行时的航向和一段前进速度；重新发力时再接近目标。实现保留原关键帧的相位，在各自中后段脊骨的平均姿态与当前姿态之间做四元数插值。头部和其他附属部位继续播放原关键帧。原样片提供了斑马鱼的制作先例，红色心灵的节奏是本次自制演绎。[原图鉴样片说明](acefishing_连续游动样片_20261128.md)
- **方向变化的分布。** Calovi 等跟踪了红鼻灯类鱼的间歇推进。作者公开的数据中，取半径 250 毫米水槽的单鱼记录，比较同一序列里相邻且两端距壁均超过 60 毫米的发力事件，得到 2,555 对。水平航向改变量的绝对值中位数为 17.19°，第 90 百分位为 39.25°。两条样板选择新目标时借用这个分布的形状，最高取第 99 百分位；左右符号和目标深度另选。网页选目标的频率、三维运动及摆尾次数是自制设计，这批实测数据描述的是实验鱼的平面事件。[Calovi 等的原始论文](https://doi.org/10.1371/journal.pcbi.1005933) · [作者数据 v1，CC BY 4.0](https://doi.org/10.6084/m9.figshare.5687083.v1)
- **左右鳍的作用。** 开源游戏 Veloren 的中型鱼动画把前后躯干、头、尾及左右鳍分开，按速度和航向变化驱动。蓝鳃太阳鱼转弯实验也测到了左右胸鳍产生不同方向和大小的力。红色心灵使用自己的四根带蒙皮权重及原旋转关键帧的鳍骨；本次设计让弯内侧鳍的原有摆程收小，外侧保留原拍。这个处理以 Veloren 为设计参照，幅度和侧别属于图鉴演绎。[Veloren 游动源码](https://github.com/veloren/veloren/blob/1c5924eda28d855d2f11e1e24f041a38ae10bef6/voxygen/anim/src/fish_medium/swim.rs) · [Drucker 与 Lauder 的转弯实验](https://pubmed.ncbi.nlm.nih.gov/11171296/)

## 模型覆盖

自主择向和到点减速接入既有的 676 个可游型号。两个摆尾样板启用额外的滑行姿态，其余型号保留各自游姿，靠近目标时调整推进和播放速度。红色心灵四条原鳍轨道相对各自首帧的最大旋转约为 2.2° 至 3.9°，适合做细微的左右差异。

对 676 个原模型的检查中，有 161 个两侧都具有符合 Bone_L_fin / Bone_R_fin 命名、有直接蒙皮权重、原游姿旋转距首帧超过 0.1° 的骨骼。此数是按骨名和数据筛出的候选数，解剖位置及实际镜头仍需逐鱼确认。

源代码入口为 `turn-sample/cruise/natural-swim.js`。行为数据、鳍骨逐项检查、复验脚本、网页实播和动画预览归档在 `D:/GameRip/acefishing/logs/swim_research_20261202/`。
