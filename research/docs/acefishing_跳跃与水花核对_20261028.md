# 2026-10-28：跳跃、其余特效与新增勘误

本页只记录本线已取得的游戏资源及代码证据。页面播放、取景策略是预览器设计，不作为游戏相机参数。德斯特罗同场景深度修复已得到用户“修好了”的明确反馈；其余鱼的运行回归不等于逐条游戏内视觉验收。

## 已实施

### 跳跃完整位移与取景

- 旧 `_strip_rootmotion.py` / `_restore_jump_arc.py` 曾删除 jump/splash 的前后位移并压低高度。审计发现 801 模型的 1077 条位移轨道被改；对应备份均与原 v8 导出逐浮点相同。
- `_ac_restore_native_motion.py --apply` 已备份、恢复原 XYZ、回读逐位校验。新复扫 `jump_after.log`：2212 条位移轨道、814 个模型，有备份的轨道差异数为 **0**；22 条无相应备份的轨道保留现有原数据。
- `_ac_motion_bounds.py` 对 **815 模型 / 1092 条 jump 或 splash**，按真实蒙皮顶点、原关键帧及相邻帧中点测量整段范围，输出 `motion.json`，errors=0。814 与 815 的口径不同：前者必须存在位移通道，后者按剪辑名称计数。
- `motion.js` 按完整范围和当前视角、视口取景，目标不逐帧跟随鱼头或根骨。原始前进位移保留；跳跃预览单次播放，可重播，避免无限循环时跳回原点。切回游动恢复近景；跳跃时按复位仍按整段范围取景。
- 单次播放和相机范围计算属于网页预览策略。未擅自添加抛物线、高度系数、水线偏移或游戏内相机常量。

### 九条特效鱼

- 复用当前 model-viewer 所含的 THREE 构造器，把粒子放入同一场景，共享鱼体深度缓冲。移除了遮挡顶层按钮的 z-index；网格缩略图不再抢占主预览的特效状态。
- 80 个发射器首材质的原 pass：75 个 `SrcAlpha/One`，5 个 `SrcAlpha/OneMinusSrcAlpha`；全部 `ZTest LEqual / ZWrite Off / Cull Off`。0778 的 None 渲染器另有第二份相同材质，原始材质统计会多计 1，不代表 81 个发射器。
- 读取并处理原生局部/世界模拟、层级缩放、独立尺寸、初始旋转、旋转/速度生命期、颜色生命期、TwoCurves 上下界、梯度随机、负重力修饰值、源发射上限和 billboard 最大屏占比。
- 新补：0858 的 3 个定时爆发发射器，0778 的按移动距离发射；旧预览只看 rateOverTime，会漏掉这些效果。
- 0787 的 `black` 使用 `Mobile/Particles/Alpha Blended`。颜色从白、橙变成黑，同时保留 alpha；统一加色会使黑色段不可见。现已恢复这条混合规则。`fx_fire` 的原模式是 Stretch，长度系数 0、速度系数约 0.1，现按速度方向伸展。
- APK PhysicsManager 实读 gravity=(0,-9.8100004196167,0)，已乘原 gravityModifier；源负修饰值产生向上的加速度。
- 所有 16 页和生成器缓存版本统一 `20261028f`。`model-viewer.min.js` 只追加相同 THREE 构造器导出，原件在备份中。

**仍有精度边界**：0757 的一组、0787 的两组 NoiseModule，以及0778 的一组 TrailModule尚未还原。None 渲染器不伪装成普通面片。Five-bucket 预染色仍为网页采样近似；Gamma 游戏管线与 model-viewer 色彩处理、游戏场景后处理和实际动态外观仍待核对。没有为了放大效果添加尺寸、亮度或随机运动系数。

0858 的粒子链来自 `.christmas` 变体。当前沿用既有导出范围显示这套原资源；游戏何时启用该变体尚未证实，不能据此断言普通造型始终带有节日粒子。

### 名称和印章

- 10 个代表分类为“裂缝Boss”的模型改用 `boss` 印章；不改变 MapData 钓点 Boss 标志的含义。
- 用户明确授权 `feb_fi_0505_01` 的显示名和其鱼神明细改为“冰岛鱼神”；0498“狂暴的北方塞鲸”保留。原始游戏字表不改。
- catalog、相关分册内嵌数据、原 17 列 CSV 和生成器规则同步，保留此前世界鱼/鱼神的人工勘误。

## 黑色蝾螈：已定位异常，正确皮肤仍缺证据

- 模型 `feb_fi_0428_01`，材质 `mtr_0428` 的 `_MainTex` 在源包中直接指向 `Tex_0427`。
- 该图与 `tex_0427.unity3d` 的鲨鱼图像逐像素一致，图像 SHA256：`573dd39b746753f70c1a1c0514874b6bd884a53e7e8e7895ec1c18dc76190787`。
- 两份 `tex_0428.unity3d` 的 MD5 均为 `4BBB2983AF0467A38522E6DA2CA2DFD0`，与取得快照的 `hash.txt` 一致。另一个同网格材质 `SouthAmericanLungfish` 无主贴图，不能把它的旧 FBX 材质名当正确皮肤依据。
- 扫过 2119 个真机 bundle 和 APK 的 2453 个资源文件，尚未找到可确认的正确黑色贴图。没有把粉色蝾螈图替换过来，也没有自绘。0428 的纹理内容本轮未改，问题继续开放。
- 收尾检查 ADB 可用设备数为0，暂不能从连接中的游戏客户端追加核对正确皮肤或运行时资源引用。

## 水面与水花：当前资产已找到，当前触发逻辑未证实

当前 APK 的 ResourceManager 有以下直接引用，并已解出 prefab、材质、shader 和贴图：

| 原资源 | APK 文件 | 原参数摘要 |
|---|---|---|
| `effect/prefabs/feb_efj001` | `dcc3034a5d1b9454a9b1de43e6b82bd0` | 非循环，发射时长约0.34s，粒子寿命0.5s，rate30，size5 |
| `effect/prefabs/feb_efs001` | `edfb5080d27dd4a29a5d63bac9e9cb48` | 循环，时长约0.35s，寿命约0.77s，rate20，size约3.98 |
| `effect/prefabs/feb_efl001` | `948c553d23e134964a44284c58bd457a` | 循环，寿命约0.37s，rate30，speed0，size约0.3 |

三者共用 `tex_efw001`（64×64，白色RGB、变化alpha），shader为 `Mobile/Particles/Alpha Blended`，世界空间模拟、Shape缩放模式。当前资源中的 `map/watersurface/msh_wave000..004` 和 `feb_wavewake` 也已追到引用；不能只凭文件名把水族馆水面套入战斗场景。

**旧2014 Mono代码参考，尚非当前触发结论**：

- `InGameProc` 创建同名 `feb_efj001` / `feb_efs001` / `feb_efl001`。
- `FishObject` 使用 PreJumping→Jumping→PostJumping 状态，按骨骼世界Y阈值辨别出水、入水；Jump 两次触发水花，坐标取骨骼位置并令y=0。Splash持续播放并更新位置，结束时停止。
- 旧 `GetParticleSize()` 为 `4 + 2*(鱼缩放x - 0.5)`；旧角色另有与鱼体尺度有关的起跳基准偏移。不能直接在当前 GLB 的y=0随意放水面。
- 旧 `WaterRipple` 是屏幕扭曲后处理，而非水面的环状网格。

当前 APK 使用受保护 IL2CPP metadata，现代触发时序、鱼体偏移、粒子尺寸运行时覆盖、场景水面参数仍未核对。**正式 jump 页面尚未添加水面与水花**，以免把旧版常量/自行拟合效果称作当前游戏实现。

## 版本与回归证据

- APK `PlayerSettings.bundleVersion=10.3.1`，ActiveColorSpace=Gamma；该 APK 的受保护 metadata 与真机快照中的文件逐字节相同，SHA256 `5e702bcbcd49b8fe9579e1a7530448d8ca32dea17b3352e704a497c5194d1624`。历史“真机10.3.10”不能由 `Update_10310` 直接推定；此后以确切资源路径/快照及实读值为准。
- `browser_native_fx.json`：九鱼都进入共享深度渲染，80个发射器均加载，九鱼都有实际可绘制粒子，采样坐标有限值。
- `browser_jump.json`：普通蝴蝶鱼、德斯特罗、冰岛鱼神全段播放至finished，起止取景目标相同。
- 原始树、源包扫描、材质、备份和报告：`D:/GameRip/acefishing/logs/fx_jump_20261028/`。验收图：`glb_verify/fx_jump_20261028/`。816个GLB的最终逐文件SHA256另列于归档 `模型文件校验_2026-10-28.json`。
- 旧服务替换曾被自动审批拒绝，未停止原服务；本轮沿用8791并升级资源版本号。不能声称当前运行中的服务已经发送no-store。

引擎语义辅助核对：[MinMaxCurve.Evaluate](https://docs.unity.cn/6000.1/Documentation/ScriptReference/ParticleSystem.MinMaxCurve.Evaluate.html)、[Unity 2020.3 Renderer](https://docs.unity3d.com/2020.3/Documentation/Manual/PartSysRendererModule.html)、[ScalingMode](https://docs.unity3d.com/ru/2020.1/ScriptReference/ParticleSystemScalingMode.html)。它们用于解释引擎字段，不代替本游戏序列化值与运行时代码证据。
