# 钓鱼发烧友 · 场景资源

本次从已取得的手机快照获取场景资源，建立来源清单、原包副本、解码贴图、原始层级数据和静态 GLB。**资源获取已完成本轮列明的范围；完整游戏场景渲染仍待还原。** 不把文件存在或网页加载成功当成实机一致。

用既有图鉴服务打开 [场景资源页](http://127.0.0.1:8791/scenes/index.html)，支持按资源包筛选、搜索、查看与下载。需要从图鉴目录运行 `serve.py 8791`，不能用 file:// 直接加载 GLB。页面用相对路径引用既有 `_lib`，请保留整个 `packs/acefishing` 结构。

本轮取得：

- 23 个钓场主包，106 个场景预置体、85 个船预置体，均已导出 GLB。
- 51 个相关 AssetBundle 原包，逐个匹配原随包 hash 清单的 MD5 与文件长度。另保留 2 个从已取得的 10.3.1 APK 读取的内置依赖，并逐字节与 APK 条目比对。
- 606 份 Texture2D 解码 PNG，按完整 RGBA 像素去重为 355 份；保留各包中的重复引用，不擅自合并目录。
- 8 个从 AudioClip 取得的环境音/音乐文件；另含昼夜天空、波纹序列、天气、世界地图及部分玩法辅助素材。
- MapData 80 行原文、对应中文原字表名称。`m7` 的 80 个字符串均能匹配到已获取预置体，涉及 73 个不同名字；首轮只记名称匹配；本轮现版代码已证m7为场景文件名，见下节场景装配。特殊玩法环境覆盖仍分别核对。

## 文件

- `catalog.json`：来源、原包校验、贴图像素校验、预置体、表内名称匹配、GLB 和预览限制。
- `source/`：51 个未修改原包；`source/apk/`：2 个内置依赖。
- `glb/资源包/`：106 个场景及 85 个船的静态预置体 GLB。
- `textures/资源包/`：直接解码的 RGBA PNG。文件名附原对象 ID，避免同名覆盖。
- `raw/`：GameObject、Transform、Renderer、Material、Animation、ParticleSystem、Light 等原始 typetree；网格元数据、贴图尺寸、shader 结构及索引。完整二进制仍在 source/，JSON 不替代原包。
- `shaders/`：从原 compressedBlob 解压的各平台 GPU 程序二进制，及其中实际存在的 GLSL 原文。
- `audio/`：游戏音频。
- `file_manifest.json`：交付文件逐项大小和 SHA256。
- `acefishing-scenes.zip`：本目录打包，含清单、原包与导出物。完整解压ZIP后运行根目录 `start_scene.bat`，或在根目录运行 `python serve.py 8792` 后浏览 `http://127.0.0.1:8792/`。需本机Python；保留 `scenes/` 与 `_lib/` 的相对结构。原包/模型/图片也可单独使用。

## 已核实的结构

`M_0001.unity3d` 包含多个钓场和船预置体；`M_0001_01.unity3d` 等带钓点后缀的包，经检查装的是鱼卡 UI，不能按文件名当钓场模型。主包为 Unity `2021.3.57f2` 构建；这个数字是资源包引擎版本，不是游戏应用版本。

不少岸景本身是分层面片，结合船等三维网格组成。GLB 保留源预置体的局部位移、四元数、缩放和层级，做 Unity → glTF 的 Z 轴及三角绕序转换、UV 的 V 翻转；没有把原场景改造成自绘地形。

`Custom/RGB_A` 的原 GPU 程序直接给出 MainTex.xyz 和 AlphaTex.w。GLB 按这两个通道合成透明图片，没有用 AlphaTex 的灰度猜遮罩。源代码还表明该 shader 不用材质 `_Color`，因此没有把材质残留颜色乘上去。其原 pass 为 SrcAlpha/OneMinusSrcAlpha、ZWrite Off、Cull Off。

`boat12_5` 的法线通道 dimension=52（0x34）含高位标志，真实分量数取低四位。场景导出使用能处理该字段及外部 resS 流的 MeshHandler；另以规范化标志后的独立顶点流读取交叉校验。没有修改鱼类导出器或鱼 GLB。

## 静态预览的边界

白色层可能来自原材质未绑定 `_MainTex` 的天空/水面层。没有借其他游戏贴图补齐。灯光及部分自定义 shader 用中性预览显示，具体限制逐资源写入清单和页面。

保留子节点的原始启用状态。个别根预置体原本关闭；为检查其网格，预览显式显示根节点，同时保留并提示源关闭标志。这不证明游戏何时启用它。粒子、船动画、昼夜切换、水面帧序列和天气没有在这个静态 GLB 中运行。

旧版 Mono 代码证实其加载流程会改场景根位置、设置水面 shader 与帧序列、选择船并调用 SetLight/SetSky/SetDayNightCycle。它解释了“只有 prefab 不足以复现画面”，**不能将其中旧版参数直接写成现代采用值**。现代相机、运行时位移、天空/水面赋图、昼夜天气选择、后处理仍待证。

## 核验与复跑

源数值核验通过：51 个原包、606 份 PNG 像素、191 个 GLB、1,967 个节点变换、1,176 个网格部分及 UV、472 份内嵌图像、190 次 RGB/Alpha 通道合成、8 个音频。306 个包内网格经过两种解码路径交叉比较，节点世界矩阵最大误差为 0。这是源数据一致性核验，不是逐场景实机验收。

脚本在 `_game_assets/scripts/`：`ac_scene_inventory.py`（原包/素材/清单）、`ac_scene_export.py`（静态 GLB）、`ac_scene_verify.py`（源数据核验）、`ac_scene_delivery.py`（打包与同步记录）。运行日志在 `D:/GameRip/acefishing/logs/scenes_20261029/`，核验报告与截图在 `_game_assets/glb_verify/scenes_20261029/`。

全量重新获取时，先运行 inventory，再运行 export、verify、delivery，最后运行既有 `_ac_resource_scan.py` 更新总清单。日志重定向到上述目录；源包只读。导出器在改写已存在且内容不同的 GLB 前备份，并在写入后回读校验。


## 浏览器检查

已检查8个代表场景/船模型加载（含原关闭根与特殊顶点通道的船）、606项贴图列表、Sky包11张图片筛选、名称搜索、音频元数据、51项原包列表、390px窄屏布局、8个下载/依赖链接及no-store响应。页面脚本错误0。报告为 `glb_verify/scenes_20261029/browser_checks.json`；这仍不是实机画面验收。


## 继续：场景装配

73个场景现有水面序列、天空、对应船与基础环境粒子的装配预览。14-1倒悬金字塔及蜃景海峡三组亮环黑洞/金字塔已接入。入口 `assembled/index.html`，完整证据和限制见 `assembled/README.md`。原始检查页仍保留静态预置体，不与装配还原混同。


## 继续：昼夜、直射光与粒子修正

当前装配已接入已核实的昼夜/直射光/材质方程及粒子修正，M_8100_07闪帧修复。132份源发射器定义；7 Noise/3 Trail、部分朝向/拉伸、环境SH/后处理与裂缝入场时段仍待核实。见 `assembled/README.md`。

原始来源：`D:\GameRip\acefishing\src\phone\files_all\files\patch_asset_2021357_1`。

完整包 SHA256：`04de49131de19092955c75588e3ea1b56c1c6ad9ff4e44556f4d9e682bdd9309`。
