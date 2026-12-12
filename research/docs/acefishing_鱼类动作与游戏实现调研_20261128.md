# 钓鱼发烧友图鉴｜鱼类动作素材与游戏实现调研

日期 2026-11-28

## 先补什么

优先打磨一段连贯的单鱼巡游。鱼摆尾提速，接着滑行，随后补一两拍。在支持独立鳍骨的样本上再接入刹停、微调姿态和重新起游。这样能直接检查尾拍、速度和朝向是否配得上。现有转向片段可以承担中途绕开的动作。

本轮读取 GLB 的动画目录。原模型 816 个，`ani_swim` 有 815 个、`ani_scamper` 有 816 个、`ani_jump` 有 815 个、`ani_splash` 有 275 个。转向样片 789 个，含 6,124 段自制转向，另有 27 个暂缓型号。样片均带 `ani_swim` 和 `ani_scamper`。遇到 `ani_scamper` 先逐条看姿态、位移和首尾帧，再决定能否借用其中的动作。下文是图鉴预览的动作提案，参数按模型的原动作和骨架标定。

## 真实鱼动作与可用素材

- **短促摆尾与滑行。** 锦鲤研究测了主动摆尾和滑行阶段的速度与运动学。样片可先用原尾拍相位，随推进加速，随后减弱摆幅，保留一段逐渐衰减的前进速度。先看速度峰值与尾拍的先后，再看每次滑行的距离。 [锦鲤运动学论文](https://pubmed.ncbi.nlm.nih.gov/17562892/)
- **刹停、悬停和起步。** 蓝鳃太阳鱼的高速拍摄提供胸鳍参与制动的依据。另一项研究对 13 种近中性浮力鱼测量了悬停姿态及鳍的运动，Dryad 有姿态和鳍的数据文件。适合对照鳍展开、减速、停住和小幅纠偏的动作顺序。可在支持相应骨骼的样本切到前侧视角看胸鳍。 [制动实验](https://dash.harvard.edu/entities/publication/73120379-0354-6bd4-e053-0100007fdf3b) · [悬停论文](https://pmc.ncbi.nlm.nih.gov/articles/PMC12280926/) · [Dryad 数据](https://datadryad.org/dataset/doi:10.5061/dryad.9cnp5hqw7)
- **受惊急逃。** 斑马鱼幼体的五机位研究重建了 C 形启动。鱼先屈身改变方向，随后在舒展时主要加速。Dryad 提供可单独读取的说明与约 1.10 GB 的重建数据。适合设计一次有外界触发的急逃，再接减速和恢复。转角与屈身幅度要按当前成年鱼模型的原动作和骨链做验证。 [快启数据和说明](https://datadryad.org/dataset/doi:10.5061/dryad.gv43sm2)
- **发现目标、接近和取食。** 斑马鱼幼体捕猎论文的 Movie S1 是实际捕猎录像，Movie S2 是探索录像。先看两段里接近、停顿和再动的节奏。样片可让鱼偏头对准目标，短促游近，随后制动、取食或绕开。取食口型要核对鱼种和下颌骨。 [论文及实拍 S1、S2](https://pmc.ncbi.nlm.nih.gov/articles/PMC12912987/#sec16) · [数据和分析代码](https://zenodo.org/records/18382330)
- **升潜、定层与离底。** 宽吻海豚有实测尾片上下拍动与滑行数据，适合参考鲸豚动作。大西洋蓝鳍金枪鱼研究包含野外游潜记录。比目鱼可先看 MBARI 水下机器人拍到的离底与沿底移动，按现有蒙皮和鳍骨决定能表现多少。 [宽吻海豚运动学](https://pubmed.ncbi.nlm.nih.gov/37345501/) · [蓝鳍金枪鱼游潜](https://pmc.ncbi.nlm.nih.gov/articles/PMC6549966/) · [MBARI 比目鱼原始实拍](https://www.youtube.com/watch?v=ueymd93jGs0)

这些资料用于观察动作顺序、姿态和轨迹。幼体、成鱼与不同生物的时长和幅度各自取样。第一轮可以直接从论文补充视频、轨迹和作者公开视频取参照。

## 已有游戏怎么实现

- **Koi Farm** 最适合读源码。鱼的逻辑管理速度、短促加速和转向，身体代码按运动更新脊线、尾和鳍。可以顺着这两处看巡游路线与鱼身变形如何衔接。项目采用 Apache 2.0 加 Commons Clause，可直接阅读源码与授权文本。 [鱼的运动逻辑](https://github.com/jobtalle/Koi/blob/master/js/koi/fish/fish.js) · [鱼身逻辑](https://github.com/jobtalle/Koi/blob/master/js/koi/fish/fishBody.js) · [许可证](https://github.com/jobtalle/Koi/blob/master/LICENSE.md)
- **Ocean Rift** 最适合研究特殊骨架。开发者介绍了如何用关节波驱动海蛇，再让鲨鱼的鳍、尾和下颌由不同脚本控制。文中也描述了海豚对玩家的接近和探查。可借鉴的做法是先保留各类鱼的原游姿，再针对骨架叠加能支撑具体行为的局部动作。 [开发者实现讲解](https://roadtovr.com/the-need-for-procedural-animation-in-virtual-reality-ocean-rift-developer/3/)
- **ABZÛ** 最适合研究鱼群。制作人确认鱼群由程序组织，鱼会响应邻鱼和潜水员。若以后加同屏鱼群，可以先做接近、局部避让、再聚合，观察个体转向是否有先后。制作人的公开说明给出了这些交互方向，具体控制量仍需自行设计。 [制作人说明](https://blog.playstation.com/2015/06/12/explore-a-lush-and-mysterious-ocean-world-in-giant-squids-abzu/) · [GDC 分享](https://www.gdcvault.com/play/1024409/Creating-the-Art-of-ABZ)
- **Fishing Planet** 最贴近遛鱼。马尔代夫更新的开发公告描述了马林鱼和剑鱼可能朝玩家冲来，使鱼线变松。可以参考鱼的运动和钓线张力如何一起变化，再研究《钓鱼发烧友》自己的咬钩状态。 [开发公告存档](https://store.steampowered.com/news/posts/?appids=380600&enddate=1762447435&feed=steam_community_announcements)
- **PolyFish 与 Nagomi** 提供网页端参考。PolyFish 是 MIT 许可的 Three.js 项目，可读觅食、冲刺和避敌逻辑，以及单独的游动着色器。Nagomi 的作者文档展示了滑行、悬停、爆发和急转如何进入同一套状态选择。现有图鉴已有骨骼动画，首轮可参考两者的触发与衔接方式。 [PolyFish 行为源码](https://github.com/unclemattmakes/polyfish/blob/main/src/entities/Creature.js) · [游动着色器](https://github.com/unclemattmakes/polyfish/blob/main/src/rendering/SwimMaterial.js) · [Nagomi 实现说明](https://github.com/mortdudley/procedural-koi-threejs/blob/main/docs/how-it-works.md)

## 样片顺序与验收

1. **斑马鱼做连续巡游。** 串起巡游、摆尾加速、滑行、补拍、缓转。保持固定相机，分别看顶视和侧视，再对照原 `ani_swim`。检查切换点的速度、鱼头朝向和躯干曲线是否连续。
2. **有独立胸鳍骨的鱼做刹停。** 先回查骨名、权重和原鳍姿态，再做逐渐减速、短暂停位、重新起步。随后试受惊急逃或接近目标，每个新动作的触发条件都能单独复现。
3. **特殊鱼逐一挑样。** 鲸豚先用宽吻海豚验证原上下尾拍中的滑行和升潜。鳐看翼状鳍的驱动范围，长体鱼看弯曲的传播，比目鱼看离底时的身体平面。各组以自己原来的骨架与动作做量化和视觉对照。
4. **场景行为后接。** 多鱼避让、捕食、钓线互动依赖目标或场景状态，待单鱼的姿态与位移衔接过关后再接入。

本轮交付为资料索引、原有动画目录复核和样片设计。网页动作仍处于提案阶段。
