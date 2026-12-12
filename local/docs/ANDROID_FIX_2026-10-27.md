# 安卓安装与兼容性排查进展

日期：2026-10-27，Asia/Taipei。本记录接续当日最初的失败测试，保留原始失败记录，不将未完成项记为成功。

## 已解决：Macrorify 安装与初始化

仍使用已核对哈希和签名证书的 Macrorify 1.6.0.2 / versionCode 218 原版 x86 分包，没有更换或修改 APK。

在分包目录中使用相对文件名、非流式安装，并只选择基础包、x86、DPI、英文与中文配置包，安装返回 **Success**：

```powershell
# 工作目录：.cache\android\macrorify-1.6.0.2-x86
& 'D:\leidian\LDPlayer9\adb.exe' -s emulator-5554 install-multiple --no-streaming com.kok_emm.mobile.apk config.x86.apk config.xxhdpi.apk config.en.apk config.zh.apk
```

设备再次查询确认 `com.kok_emm.mobile` 已安装，版本 1.6.0.2。此方法已验证有效；流式模式、文件路径和分包数量同时发生了变化，尚未单独判定哪一个因素导致最初的解析失败。

用户明确同意接受应用协议，并授权仅在测试模拟器内启用悬浮窗、屏幕采集、无障碍模拟点击。初始化向导已全部完成：

- 悬浮窗：系统查询 `SYSTEM_ALERT_WINDOW: allow`。
- 无障碍服务：系统查询已启用 Macrorify 的 EMMAccessibility。
- 屏幕采集：Android 授权后，向导显示 ON。
- 已进入 Macrorify 主界面和在线宏商店。

## 专用宏已找到，下载需要用户登录

在线商店实际搜索到：

- 名称：Ace Fishing - AUTO CATCH。
- 作者：kienns1996。
- 版本：1.4.9.3。
- 页面：`https://www.kok-emm.com/macro/1182`。

点击 INSTALL 后，应用明确提示必须先 Sign In。因此没有完成宏下载、导入或运行，也没有进入编辑器读取宏实现。已停在账号登录页面，等待用户在应用内自行登录；没有创建账号或填写凭证。

证据位于 `artifacts/android-fix/`：

- `macrorify-exit-wizard.png`：完成初始化后的主界面。
- `macrorify-ace-results.png`：真实商店搜索结果。
- `macrorify-ace-details.png`：对应宏详情与版本。
- `macrorify-install-result.png`：下载前的登录要求。
- `macrorify-signin.png`：待用户接管的空白登录页面。

## 游戏：全新雷电实例仍未通过环境检查

为区分原实例与干净环境，新建了独立实例 **AceFishing-Lab / index 1**，配置为 2 核、2048 MB、1280×720、240 DPI。它没有复制原实例的游戏或应用数据。

在该实例中单独安装用户指定来源的正版游戏 10.3.1，安装成功。启动后仍报 **00000032**，要求使用指定模拟器或真实手机。实际界面记录为 `artifacts/android-fix/clean-ldplayer-blocked.xml`。

该对照说明新建雷电实例仍未解决问题，不能将错误仅归于原实例里已安装的其他软件。具体检测项仍未确认。独立实例随后已关闭，未删除，供后续复查。

另外，原实例中游戏被拦截后曾主动请求回到桌面。日志调用者 UID 与游戏包一致。这会干扰其他应用初始化，因此配置 Macrorify 前已完全停止该游戏进程。

## 逍遥 MEmu：安装完成，游戏仍未通过检查

MEmu 官方 9.2.7 更新记录曾明确列出 Ace Fishing 兼容修复：

https://www.memuplay.com/blog/memu-9-2-7-is-officially-released.html

从官方当前下载页取得 9.5.8.0 离线安装包，保存为 `.cache/android/MEmu-Setup-9.5.8.0.exe`：

- 官方地址：`https://dl.memuplay.net/download/MEmu-Setup-9.5.8.0-ha94cb217e.exe`。
- 大小：764604672 字节。
- SHA-256：`fbc0a3c59d8e7c0844c96ac8a40a45c9a80637c8a54f52346a9d2735fd6e9b9e`。
- Authenticode 状态：Valid。
- 签名发布者：Shanghai Microvirt Software Technology Co., Ltd.。

最初安装请求的 Windows 管理员确认被取消。用户随后自行完成安装，本轮已实际检测到逍遥 9.5.8.0 / Android 9 / API 28，实例 0，连接地址 `127.0.0.1:21503`。

已在逍遥使用非流式方式安装同一份发行方游戏 APK，安装返回 Success，设备查询版本为 10.3.1。启动后仍显示 **00000032**，要求使用官方指定模拟器或真实手机。

通过官方命令 `memuc getconfigex -i 0 enable_su` 核对，结果为 `Value: 0`，即 Root 模式已经关闭。虚拟机配置中的 `enable_su` 同样为 0，`ro.secure=1`、`ro.debuggable=0`，`which su` 没有返回路径。没有修改这些配置，也没有确认错误对应的具体检测项。

本轮测试时没有在逍遥安装或运行 Macrorify。游戏报错发生在登录与钓鱼前，不能归因于宏执行。截图证据为 `artifacts/memu-test/game-startup-result.png`，诊断为同目录 `doctor.json`，本地观察配置为 `config.memu.toml`。游戏报错后已停止其进程，逍遥保留运行。

逍遥历史更新记录中的兼容修复不能证明当前游戏版本兼容；本轮实测结果为不通过。

## 工具修正

Macrorify 无障碍服务启用后，Android UIAutomator 曾返回空根节点。旧的调试脚本可能继续读取先前的 XML，导致看到过期界面。调试脚本已改为每次使用唯一文件名，失败时直接停止读取；此后导航依据新的屏幕截图。

## 后续条件

1. 先找到能够正常进入游戏的环境。两个雷电实例和当前逍遥均被拒绝，尚未找到发行方明确指定的模拟器与版本；可用安卓真机先验证同一官方客户端能否进入游戏。
2. 游戏可正常运行后，再由用户自行登录 Macrorify 下载专用宏，继续适配与测试。雷电中的工具初始化结果不能视作逍遥已完成初始化。

目前已解决工具安装和初始化，游戏正常启动仍未解决。没有自动购买、登录游戏账号、运行钓鱼宏或消耗游戏资源。
