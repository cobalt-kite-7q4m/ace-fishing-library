# 安卓模拟器安装与启动测试记录

日期：2026-10-27，Asia/Taipei。按用户要求，遇到问题后停止，不再请求夜间交互。

## 本次实际完成

1. 启动本机雷电模拟器 9.5.18.0 的实例 0，确认 Android 9 / API 28 及 ADB 在线。
2. 使用用户提供的干净链接 `http://play.qpyou.cn/r?c=4666`。页面指向发行方下载地址 `http://dn.qpyou.cn/AceFishing/AceFishing_1031_Pn67kj4n23.apk`。
3. 下载并检查 APK。包名为 `com.com2us.acefishing.normal.freefull.google.global.android.common`，版本 10.3.1，versionCode 100303，minSdk 23，targetSdk 36，包含 ARM 32/64 位库。雷电声明支持对应 ABI。
4. 游戏安装返回 Success；再次查询设备，确认目标包及版本已安装。
5. 启动游戏，读取界面并保存截图。游戏明确拒绝当前运行环境，未到达登录或钓鱼界面。
6. Macrorify 1.6.0.2 的 x86 原版分包从 APKPure 下载，XAPK SHA-1 与下载页公布值一致，20 个分包的签名证书指纹均匹配公布指纹。安装提交返回解析失败，设备未检出该应用。
7. 保存记录后停止测试，并关闭本次启动的雷电实例。没有导入或运行钓鱼宏。

## 游戏阻塞点

错误码：**00000032**。

屏幕提示为检测到异常、违反安全策略，并要求使用官方指定模拟器或真实手机重新运行。该提示表明本次雷电环境被游戏拒绝；具体触发条件尚未定位，不能仅凭提示确定为某项设置导致。

截图：`artifacts/android-test/game-ready.png`。

可核对的界面文本：`artifacts/android-test/game-blocked.xml`。

没有尝试绕过环境检查、修改游戏或更改模拟器安全设置。未登录账号，未创建游戏角色，未进入钓鱼，未消耗游戏资源。

## Macrorify 安装结果

来源：https://apkpure.net/macrorify-image-auto-clicker/com.kok_emm.mobile/download

本机没有检测到 Google Play 应用，因此使用其原版 APK 分包；未安装 APKPure 商店或额外安装器。

下载文件为 1.6.0.2 / versionCode 218 的 x86 XAPK。分包安装返回：

`INSTALL_PARSE_FAILED_UNEXPECTED_EXCEPTION`，AndroidManifest.xml 解析失败。

安装未成功。未授予无障碍、悬浮窗或屏幕采集权限，未登录 Macrorify，未导入 Ace Fishing – AUTO CATCH。按用户“有问题就停下”的要求，没有继续尝试其他安装方式。

## 保留文件与完整性

- 游戏 APK：`.cache/android/AceFishing_1031.apk`。
- 游戏 APK SHA-256：`63292d3b68df60f66aefec11878e7f73efc2006af310c49be8b5cc4faf80c972`。
- Macrorify XAPK：`.cache/android/Macrorify_1.6.0.2_x86.xapk`。
- Macrorify XAPK SHA-1：`dec06e27f7b2207e7b7692fd8a144b73b25cb949`。
- Macrorify XAPK SHA-256：`273613727cdc2f410fbf56db8cbf8151da17bbab2afc87fad2559171ce39a3a3`。
- Macrorify 分包签名证书 SHA-256：`5acc3d54c8b1b1eaf58a1e441b50cb9692f27230a7b21ae59edae60d5917936a`。
- 结构化安装记录与截图：`artifacts/android-test/`。

文件哈希和证书指纹用于核对本次材料，不代表已经完成应用安全审计。

## 恢复测试的前提

先解决正版游戏在目标安卓环境中的正常启动问题。可由用户确认发行方支持的模拟器，或使用真实安卓手机。游戏能够正常进入钓鱼界面后，再解决 Macrorify 安装及专用宏的适配问题。

本次结果只能报告“游戏安装成功，运行环境检查未通过；Macrorify 安装失败”，不能报告自动钓鱼测试成功。
