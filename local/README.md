# Ace Fishing 安卓自动化研究基础架构

本项目先提供可运行、可测量的 Android 设备观察基础，再接入游戏战斗和 AI 事务处理。

## 最新实测：2026-10-27

已从用户指定的发行方链接安装《钓鱼发烧友》10.3.1。游戏在原雷电实例、新建的干净雷电实例及逍遥 9.5.8.0 中均报 **00000032**，运行环境问题尚未解决。逍遥的 Root 模式已确认关闭。

雷电中的 Macrorify 1.6.0.2 安装与初始化已完成。在线商店已找到 Ace Fishing - AUTO CATCH 1.4.9.3，但下载需要用户登录。逍遥已安装并接入本地诊断工具，配置为 `config.memu.toml`；游戏环境检查未通过，因此尚未在逍遥安装或运行宏。

最新进展见 `docs/ANDROID_FIX_2026-10-27.md`；最初失败证据保留在 `docs/ANDROID_TEST_2026-10-27.md`。

## 安卓运行方式与当前完成范围

目标设备是安卓手机或安卓模拟器。当前已部署的程序运行在 Windows 电脑上，通过 ADB 连接安卓；它不是装在手机上的 APK，也还没有自动钓鱼功能。

如果希望先试已有安卓方案，见 `docs/ANDROID_START_HERE.md`。其中 Macrorify 是安卓运行工具，Ace Fishing 专用宏是需要另外导入的脚本；两者都不要求苹果设备。

## 历史源码参考，不作为安卓交付

已将公开仓库下载到 `references/autoTouchAceFishing`，固定提交为 `61cb5f57f6d2da40e9b0e3021095133868a6cb59`。`docs/LEGACY_SCRIPT_REVIEW.md` 记录了对全部 407 行、26 个函数的分析，包括持续按压的战斗流程、自动购买路径、无超时等待和领奖条件问题。

源码表明持续触点控制是首要要求。现有基础层的有限时长 ADB 手势不能替代它；后续以视频流和 `DOWN/MOVE/UP` 为重点。原脚本仅供阅读，未在设备运行。

## 当前已部署

- 独立 Python 3.12 环境，依赖安装在项目的 `.venv` 内。
- 复用现有雷电模拟器 9 及其 ADB，明确绑定 `emulator-5554`。
- 设备与前台应用诊断、PNG 截图、截图耗时基准、定时观察、离线图片识别和 RGB 取样。
- 局部颜色与模板规则接口，连续帧状态确认，冲突和未知状态暂停。
- 单一触控入口：控制权仲裁、画面版本、状态版本、超时和坐标校验。真实触控尚未在设备上验证。
- AI 操作建议的数据契约，尚未连接模型服务。
- 日志、最新截图、状态和可选的有限帧录制。
- 官方便携版 scrcpy 的固定版本安装脚本，为后续视频流采集准备工具。

**这还不是自动钓鱼成品。** 目前没有经过标定的游戏识别规则，也没有战斗策略。现有诊断、观察、截图、基准命令全部只读，不会点击游戏。

## 直接使用

在项目文件夹中双击：

| 文件 | 用途 |
| --- | --- |
| `诊断设备.cmd` | 查看连接状态、Android 版本、游戏是否安装 |
| `开始观察.cmd` | 连续观察 60 秒；Ctrl+C 提前停止 |
| `测量截图延迟.cmd` | 采集 20 个截图样本，生成延迟报告 |

结果位于 `artifacts`：

- `doctor.json`：设备诊断报告。
- `snapshot.png`、`snapshot.json`：单次截图与元数据。
- `latest.png`、`latest.json`：最近一次观察画面与状态；断连后 JSON 会标记画面过期。
- `events.jsonl`：结构化事件日志，单文件 2 MB，最多保留两个轮转备份。
- `benchmark.json`：截图传输与解码的样本和 p50/p95/p99。
- `frames/`：只有显式录制时才生成，默认最多保留 120 帧。

所有资料留在本地。目前没有 AI 请求、账号信息收集或云端上传。

## 当前设备的实际检查结果

2026-10-26 检测到雷电 9、Android 9 / API 28。设备配置报告为 1280×720，但前台应用使实际截图旋转为 **720×1280**。坐标以截图尺寸为准。

配置中的国际版游戏包名为 `com.com2us.acefishing.normal.freefull.google.global.android.common`。10 月 26 日初次检查时尚未安装；10 月 27 日已安装 10.3.1，但启动被环境检查拒绝，详见最新实测记录。

初次 20 个截图样本全部成功，截图请求到解码完成的中位数约 **945.5 ms**，p95 约 **1033.5 ms**。这是当前设备、当前画面的结果，不是游戏 FPS，也没有包含触控或游戏响应延迟。这条截图通道可用于诊断和慢速流程，不能据此承担实时张力控制。

## 命令行入口

无需激活环境。在本目录使用 PowerShell：

```powershell
.\.venv\Scripts\python.exe -m ace_lab doctor
.\.venv\Scripts\python.exe -m ace_lab devices
.\.venv\Scripts\python.exe -m ace_lab snapshot
.\.venv\Scripts\python.exe -m ace_lab benchmark --samples 20
.\.venv\Scripts\python.exe -m ace_lab observe --seconds 60
.\.venv\Scripts\python.exe -m ace_lab observe --seconds 30 --record
.\.venv\Scripts\python.exe -m ace_lab replay --image artifacts\snapshot.png
.\.venv\Scripts\python.exe -m ace_lab sample --image artifacts\snapshot.png --x 0.5 --y 0.5
```

更换设备时，修改 `config.toml` 中的 `device.serial`。可以用 `--config <配置路径>` 指定另一份配置，该选项放在子命令之前。设备离线时不会自动改用另一台设备，也不会重启共享的 ADB 服务。

## 规则与动作边界

`profiles/unconfigured.json` 是当前启用的空规则集。`profiles/example.disabled.json` 仅说明格式，包含占位颜色，默认禁用，不能直接当成游戏规则启用。

规则使用标准化 ROI 坐标 `[左, 上, 右, 下]`，颜色使用 RGB。模板匹配和颜色占比的分数是**匹配分数**，不是统计意义上的识别概率。标定配置可固定分辨率，遇到不同尺寸会返回未知状态。

控制器默认 dry-run。真实输入需要同时启用配置和运行时开关；当前命令行没有开放执行动作的入口。AI 输出必须作为结构化数据交给调度器；建议引用的截图、控制权或游戏状态过期，就会被拒绝。需要人工确认的动作直接拒绝执行。

第一阶段 ADB 输入适配器只提供有限时长的点击、滑动和长按，不具备可持续抢占的 `DOWN/MOVE/UP` 战斗控制。未来换用视频流及持续触控通道前，不能宣称实时战斗链路已经完成。

## 重建环境

使用稳定版 Python 3.11 或以上；当前部署使用 3.12.14：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
.\.venv\Scripts\python.exe -m pip install --no-deps -e .
.\.venv\Scripts\python.exe -m pytest -q
```

如果系统没有注册 `py -3.12`，请将首条命令替换为实际 Python 3.12 可执行文件路径。依赖锁文件记录本次安装版本；模型运行库尚未引入。

安装便携 scrcpy：

```powershell
.\.venv\Scripts\python.exe scripts\setup_scrcpy.py
```

安装脚本只从 Genymobile 的官方 GitHub 发布地址下载，核对官方公开 SHA-256 后解压到本项目的 `tools` 中，不修改全局 PATH。

## 后续顺序

1. 在目标设备安装并进入正版《钓鱼发烧友》，确认当前包名、版本和实际截图尺寸。
2. 用视频流替代高延迟的逐次 ADB 截图，并单独测量解码到帧可用的延迟与丢帧。
3. 采集人工钓鱼画面，标定准备、抛竿、战斗、结算和已知弹窗。
4. 增加可取消的持续触控适配器，验证张力控制及停止时释放触控。
5. 战斗闭环稳定后，再接 AI；模型建议经过新画面复核，验证过的流程才转成规则。

详见 `docs/ARCHITECTURE.md` 与 `docs/RESEARCH.md`。游戏实际规则和账号处罚以运营方当前条款为准。
