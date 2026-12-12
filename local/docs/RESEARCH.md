# 资料记录

调研日期：2026-10-26。优先采用原作者、工具维护方和 Android 官方资料。公开页面可访问不等于宏适配当前游戏。

## 可参考的已有方案

| 来源 | 已核查内容 | 对本项目的作用 |
| --- | --- | --- |
| [Ace Fishing – AUTO CATCH](https://www.kok-emm.com/macro/1182) | 作者 kienns1996，宏版本 1.4.9.3，页面标注更新于 2022-12-27，Android 8+；近期评论有好评，也有修理和弹窗处理失效的报告 | 研究既有操作流程；尚未安装或验证此宏 |
| [ACE Fishing Beta](https://www.kok-emm.com/macro/1149) | 宏版本 1.0.0，2022-08-06，作者写 Android >8，游戏必须英文 | 备用历史资料；不是现代兼容性证明 |
| [autoTouchAceFishing](https://github.com/ashtonfei/autoTouchAceFishing) | Lua 源码，依赖越狱 iPhone 7 Plus、AutoTouch 3.6.1、游戏 2.4.5 繁体中文，固定坐标与颜色检测 | 研究战斗控制结构；不直接移植固定坐标 |
| [懒人助手](https://lazybot.vip/) | 主要为苹果设备与触动脚本的部署资料 | 用户选择安卓后不作为本次部署方案；页面宣称的兼容性未独立验证 |
| [逍遥官方兼容修复记录](https://www.memuplay.com/blog/memu-9-2-7-is-officially-released.html) | 2025 年的版本记录提到修复 Ace Fishing 兼容问题 | 备选模拟器依据；当前电脑已有雷电，因此先复用现有环境 |

## 本次部署采用的官方文档

- [Android ADB 文档](https://developer.android.com/tools/adb)：明确指定设备、读取信息、`exec-out screencap -p`。
- [Python venv](https://docs.python.org/3/library/venv.html)：项目独立运行环境。
- [OpenCV Python 包说明](https://pypi.org/project/opencv-python/)：使用 headless 发行包，避免额外桌面显示依赖。
- [scrcpy 官方仓库](https://github.com/Genymobile/scrcpy)：视频与控制候选工具。
- [scrcpy 开发文档](https://github.com/Genymobile/scrcpy/blob/master/doc/develop.md)：视频和控制独立连接、帧协议及缓冲边界。
- [scrcpy 录制文档](https://github.com/Genymobile/scrcpy/blob/master/doc/recording.md)：无窗口、无控制及限时录制验证。
- [scrcpy Windows 官方下载与校验值](https://github.com/Genymobile/scrcpy/blob/master/doc/windows.md)：本次固定 5.0.1 win64 便携版，SHA-256 为 `b12a2c4ee8be317422451fc7dcf8ee20a71b5ea7ef9ad73ddd825a25316227a5`。

## 尚未验证的内容

目标游戏当前版本与渠道兼容性、战斗界面的识别锚点、持续触控能力、视频流到 Python 的帧延迟、整条控制链路延迟、长时间挂机稳定性与 AI 处理成功率均未实测。不能把本次诊断或工具录制结果视为上述能力已完成。

## 已下载与实际学习的材料

`autoTouchAceFishing` 原仓库已下载，并对 Lua 文件完整逐函数分析；来源固定提交和 SHA-256 见 `references/manifest.json`，结果见 `docs/LEGACY_SCRIPT_REVIEW.md`。其余宏页面目前只有资料核查，不声称已取得或运行宏本体。

scrcpy 5.0.1 便携包已通过官方 SHA-256 校验，`--version` 和命令参数检查通过。模拟器随后关闭，因此未进行 scrcpy 的设备端视频流测试；观察程序按预期报告断连，不能称为 60 秒在线稳定性测试通过。
