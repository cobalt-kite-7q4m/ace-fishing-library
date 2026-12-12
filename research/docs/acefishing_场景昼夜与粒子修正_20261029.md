# 钓鱼发烧友：昼夜、直射光与场景粒子修正（2026-10-29）

本轮继续使用已取得的10.3.1原生代码、2021.3.57f2资源和APK着色器。修复M_8100_07闪帧与一批共用粒子问题，接入已核实的昼夜状态和着色器项。**仍不是全部效果或逐场景实机一致性验收。**

## 已接入的昼夜和材质

普通钓场按现版DayNightCycle的时段边界1200、1210、2400、2410、3590、3600秒检查一小时循环；三段过渡均为原代码10秒。地图页偏移的原式为((nSelMapPage % MapMax)×15 %60)×60秒；网页普通钓场使用与显示资源对应的常规地图页上下文。未捕获某次玩家切场的历史状态及异步加载时序，不能据此声称所有入场边界逐帧相同。天空从原有可选贴图中按代码规则选择；9章与13-3的指定白昼图规则保留。

主方向光旋转(33,0,0)，三个时段颜色和强度直接取MapEnvData静态构造及其元数据初始化数组。强度为1.7000000476837158、4、7；没有用网页滑杆拟定参数。水面移植已证太阳直射项，岸景按原代码切换RGB_A_VertexLit并乘原灯光颜色。**原水面着色器的环境SH项尚未取得运行时值，当前未填自定环境光系数。**

天空按WC_Sky的_MainTex、_Texture2、_Blend在Gamma空间插值；PlayerSettings.m_ActiveColorSpace=0已证。相关显示材质绕过预览器环境贴图和色调映射；原Unlit/Texture、Custom/Texture、RGB_A使用相应原图方程。Mobile/Diffuse接入原直射光项，完整光照探针/环境项仍列待查。

DayNightMapObject原控制的feb_dayobj、feb_nightobj及两类_vt节点按原状态边界显隐；原本关闭但由该脚本管理的几何保留为运行时可控。VT直接子节点的Renderer会改用WC_AlphaVertexLit，包含ParticleSystemRenderer；泛型元数据的类型参数已核实为Renderer。allday中材质名以Blend开头者采用代码捕获的startColor.maxColor作颜色乘数，未把每颗粒子的随机色当该常量。

水面接入APK ResourceManager的msh_wave000…004，按原12状态索引切换。UV首格仍是原SpriteTexObject重映射后的ratio×(1-v)，然后逐帧偏移；修正了本轮检查中发现的重复V偏移，未改成整数1/5。月亮位置的随机范围、移动速率、Z=14与淡入淡出累计逻辑也取自DayNightMapObject相关方法；网页随机结果不对应某次设备自动随机种子。

蜃景海峡InitForMirageStrait固定黄昏，鱼神InitForGodFishMode进入夜间，已按现版入口设置。深海裂缝InitForDeepSea的玩法入场时段链仍未核实：默认明确保留装配检查初态，手动昼夜选项只检查已经核实的状态，不把普通钓场时钟套成裂缝采用规则。

## 粒子修正及原始依据

- M_8100_07的多组金字塔原发射形状缩放为(0,0,0)。旧网页把零通过“或1”变成1，使重生位置乱跳；现保留零值。发射调度按源速率积分并在每个出生时刻处理容量，修正单粒子上限在寿命交界的空帧。
- 发射器绑定到实际动画节点；区分Local=0和World=1仿真。补源Box/Sphere/Cone的基础形状、源形状旋转、世界/本地方向、力、源重力乘积、此批资源中dampen=1且drag=0的硬限速、速度/角速度Hermite积分、ColorBySpeed及表内UV动画。未将这些数值当作可任意修改的采用值。力与限速的网页积分属于数值实现，不能据此认定Unity内部每一步完全相同。
- 源零缩放平面不能求逆TRS来换算方向；修正为使用原层级四元数方向，避免0×奇异逆矩阵产生NaN。完整层级/缩放边界仍需引擎级核对。
- 补出5份原网格粒子引用：13-3的圆筒和鱼神场景4份灯光平面，使用原位置、UV和索引。鱼神灯光源法向缓冲含非有限值；该无光照程序不读取法向，JSON明确省略这份无用法向并记录状态，原二进制未改，未生成一份假法向。
- 原材质纹理采样与ST取回源数据。Particles/Standard Unlit共有15个装配发射器：源pass0为GrabPass、pass1为ShadowCaster，实际绘制pass2才含_SrcBlend/_DstBlend等属性；现选该通道并按实际材质值解析，避免覆盖块及错误深度。Mobile粒子固定通道不误套材质中已经无效的旧_Mode/_SrcBlend残留。
- 场景单独使用原Gamma乘法和逐发射器透明排序，不改鱼库共享depth.js/booster.js。原材质染色、预乘关键字及源混合/深度/剔除值保留；未加自拟Bloom。
- BoatObject.Update已证：首个符合_ef名称条件的直接子节点粒子，按3.5–6.5秒原范围再次Play；已接入，保留尚存粒子的年龄。此前仅按一次性预置体启动会漏掉后续船边水花。
- URL仅改hash时原页不换场景的问题同步修正，列表选择和链接切换均能等待当前场景。

## 仍未完成

7个有效Noise模块、3个Trail模块仍未照引擎算法完整移植；未以自定Curl/随机抖动或直线尾带替代。2个billboard的XY三维旋转、1个拉伸渲染边界也保留待核实。源Collision配置为平面模式且所有平面引用为零的26份定义没有被擅自补成Y=0碰撞。

环境SH/探针、HDR/后处理、完整天气/闪电及部分控制器流程尚未完成。基本光照和采样方程已接入，不代表原引擎所有变体、mip链、边界与仿真空间逐像素等同。水面切换是原网格切换，没有编造网格形变。

同时只读取得APK的libunity.so研究副本（未修改另一个代码分析项目），确认有粒子模块绑定、无可直接使用的Noise导出符号；仅取得参数与二进制还不能冒称已经核实其完整仿真函数。

## 核验与使用

73场景、72个可证对应船、132份源发射器定义、67个动画。装配源核验通过：1349节点世界矩阵误差0、855个网格部分、486份内嵌图、73份水面UV与67动画。

新增10个代表场景的运行检查、三时段参数与实际水面着色器uniform、完整10秒过渡终态、5类水面网格、网格粒子、暂停及窄屏检查通过，页面/控制台错误0。M_8100_07三组各连续检查跨多次重生，10个单粒子金字塔各始终存活1颗，X/Z未发生随机跳变；源Y运动未删。另保留并重跑既有8场景/三组景物通用回归。这些检查不代替实机画面对照。

入口：`scenes/assembled/index.html#M_8100_07`、`#M_0014_01`。新增昼夜选择和原图检查；“游戏昼夜”遵从已证普通/特殊模式分支，待查模式在页面明示。

完整解压`acefishing-scenes.zip`后，保留scenes/与_lib/相对结构，运行根目录start_scene.bat（需Python），或运行`python serve.py 8792`并打开`http://127.0.0.1:8792/`。GLB保存几何/首帧纹理与动画，动态水面、昼夜和粒子由同目录JS驱动。

数据与来源：assembled/atmosphere.json、water-meshes.json、data/及evidence/atmosphere/。新检查在glb_verify/scene_atmosphere_20261029/checks.json，原检查在glb_verify/scene_restore_20261029/。脚本为ac_scene_atmosphere.py、ac_scene_atmosphere_delivery.py和_ac_scene_atmosphere_verify.py。

参数来自本线原包/现版代码；引擎语义辅助参考[Unity 2021.3官方C#参考](https://github.com/Unity-Technologies/UnityCsReference/blob/2021.3/Modules/ParticleSystem/Managed/ParticleSystemStructs.cs)与[官方Shape说明](https://learn.unity.com/tutorial/particle-system-shape-2019-3)。它们不充作本游戏参数。

## 13-3 云雾查证与透明叠层修正

用户最终确认编号为 M_0013_03（阿尔芬西亚），不是最初记成的 9100-08。原包确有 `Effect/feb_Cloud_Dark` 云烟、光晕、环形云、电光与漂浮石块；这组红紫色不是网页新增素材。但前一版把透明排序偏移的方向写反，不能把此前那团浓雾的观感当作游戏原样。

### 原包证据

当前装配的20个发射器定义逐项等于已保存的 M_0013 原始 ParticleSystem 树，追溯 Transform → GameObject 后，各自源父链均启用。`Glow (1)` 原始 startColor 为 (0.4388326406478882, 0.1999821662902832, 0.5943396091461182, 1)，颜色生命期首个 RGB 键为 (0.5943396091461182, 0.244785338640213, 0.08784259855747223)。两者相乘的首键 RGB 约 (0.2608, 0.0490, 0.0522)，所以这层本来就含红紫色；首键透明度为0，不能把该RGB键当成一张不透明红图。

`Glow 1`、`Glow 1 (1)` 另有原始橙色启动颜色。原 Mobile 粒子 GPU 程序是 `texture × clamp(vertexColor,0,1)`；该变体没有读取材质残留 `_TintColor`，不能为了改观感另乘一次材质色。纹理、色键、透明度、发射数量和尺寸均保持原值。证据含路径、源组件ID、启用父链、纹理SHA256、原ColorModule及GPU程序SHA256，见 `scenes/assembled/evidence/redfog/source.json`。

### 修正内容与边界

Unity 的 Sorting Fudge 较小值使粒子系统优先显示在前。源参数中，`Glow (1)` 为3，云层为2，两个暖光层为-2和-1；原网页却将正值加到 Three.js 的“越大越后绘制”顺序，把应靠后的色层放到了前面。现在修正偏移方向，保留原数值和着色公式。参见 [Unity 官方排序规则](https://docs.unity3d.com/es/current/ScriptReference/ParticleSystemRenderer-sortingFudge.html)。这是引擎语义依据，具体数值来自本游戏原包。

完整 Unity 原生透明排序键构造及与所有透明静态物体的边界仍未逐项复刻；本次核验确认的是偏移方向和相同距离下的真实混合结果，不能扩大成逐像素实机一致性声明。

早先排查时曾误判圆筒关闭三轴尺寸却仍取残留 Z 值。回读确认原实现已正确忽略残留，该问题已排除，未修改尺寸，也不记作修复成果。

### 核验

- 原场景固定白昼、同一仿真时刻4秒的前后画面：测试前态只在隔离浏览器中重建旧偏移符号，不改磁盘正式文件。修正后云、暖光、电光与石块的前后关系变化可见。
- 两张同位置、同透明度的红/蓝卡片交换原排序偏移，实绘中心像素分别为 (102,0,51) 与 (51,0,102)，较小偏移确实显示在前。测试使用场景正式粒子绘制器，未用截图颜色推定游戏参数。
- 新增报告 `glb_verify/scene_redfog_20261029/checks.json`；仍需同时通过原10场景/三组连续重生和8场景回归。运行检查不替代实机画面对照。

场景页版本为 `20261029d`。7个 Noise、3个 Trail、2个 billboard XY旋转、1个拉伸边界，以及环境SH/探针/后处理和部分控制器仍待核实；本次未补随机雾、假尾带或自定Bloom。

### 裂缝入口的继续查证

只读现版原生代码新增确认：`DeepSeaGameProc.<LoadWeatherObject>d__152.MoveNext` 在 0x3f5bf78 起读取 DeepSeaOnlineManager 当次玩法词条列表，取 `DeepSeaFieldAffixData.get_m_strSkyID` 后于 0x3f5c160 调用 `InitSkyTexture(string)`；没有适用词条则在 0x3f5c314 走 `tex_day_000`。天空加载回调0x42e2adc将该图同时绑定到_MainTex和_Texture2，再初始化对应水面与插值状态。代码支持按词条进入固定天空，不能仅凭场景编号断言当次必为昼/昏/夜。具体服务器选择未捕获，网页仍明确保留检查状态，没有把随机普通天空冒称裂缝采用规则。

## 场景原机位水平视角

用户要求做成可以调节左右角度的版本。场景页新增左右转头滑杆、角度读数、鼠标/触屏横拖和归中按钮；相机保留原始位置 (0,4,0)、初始俯角30°与FOV60，只改变水平朝向。原来的自由检查和低头看船仍可用，移动滑杆会回到原机位；切场景及“游戏初始视角”会归中。暂停水面/粒子后仍可调视角，手机竖向手势保留滚动。

### 原始依据及手动查看的范围

已取得10.3.1原生代码 MainCamObject.ChaseHorizontal（0x3f93960）会按鱼的X位置，通过 SimpleFeedbackFloat（0x4017290）更新虚拟注视点。UpdatePostFishChase（0x3f95228）随后 Transform.LookAt 该点；该流程没有将相机绕场景中心移动。源反馈公式为 `current+(target-current)*min(speed*deltaTime,1)`。InitCamera（0x3f928dc）及 MapEnvData 静态构造确认了初始机位、旋转与FOV。

源常量池0x4d7fdc0给出两个水平追踪停止角度：5.00740909576416°、355.01971435546875°。分支还要求鱼X分别大于0.6555780172348022或小于-1.1794209480285645；它不是不附条件的欧拉角硬夹取。**网页手动范围参考这两个角度，换算为左4.98028564453125°至右5.00740909576416°，显示读数保留两位小数。不能把这一手动范围冒充所有游戏过程的绝对限制。**

此版用于用户手动查看，没有加入虚构鱼的运动，也未声称完整重现自动追鱼、动态俯仰、缩放、震动或不同状态切换。拖动灵敏度按滑杆范围与画面宽度换算，是网页操作映射，不标为游戏触控采用值。原始粒子、光照、水面参数均未随视角调整改变。

旋转采用源初始俯角与用户水平角，按[Unity 2021.3 Quaternion.Euler 的 Z-X-Y 顺序](https://docs.unity3d.com/2021.3/Documentation/ScriptReference/Quaternion.Euler.html)计算，再反射Z轴接入网页坐标；正角向右看。这个变换保持相机世界位置不变，不是自由轨道相机的围绕中心旋转。

### 核验与交付

新增5场景检查（M_0012_02、M_0013_03、M_8100_07、M_0014_01、M_9100_08）通过：左/中/右实际相机位置、朝向、俯角、FOV、无滚转；键盘首尾、鼠标拖动、真实触屏手势、归中、暂停、自由查看/看船/原机位切换、切场景归中及390px布局，页面/控制台错误0。检查角度响应与位置不变，不等于实机自动追鱼全流程验收。

手机竖向手势实测滚动65像素，水平角保持0。初轮并行回归出现两次60秒场景加载超时，失败日志保留为verify_parallel_timeout.log与assembly_parallel_timeout.log；最终交付按串行复查报告判断，没有提高超时门槛掩盖失败。

代码为 `scenes/assembled/camera.js`、`camera.json` 与现有runtime/index；源摘录、方法索引和输入SHA256在 `assembled/evidence/camera/`。脚本 `ac_scene_camera.py`、`_ac_scene_camera_verify.py`；报告与左/中/右及手机截图在 `glb_verify/scene_camera_20261029/`。原始鱼库与场景GLB未修改。

入口：`scenes/assembled/index.html?v=20261029e#M_0012_02`。完整包仍需保持scenes/与_lib/相对目录，通过HTTP使用。

既有Noise/Trail、环境SH/探针、完整后处理、部分控制器与实机一致性仍未完成；水平控制不改变这些核实边界。
