# 鱼长评级与世界纪录核对（2026-10-28）

用户要求：查出各鱼长度范围与 SSS 等大小评级的关系，录入网页；随后明确更高评级也要，并尝试查询世界纪录。当前手机不便连接，用户选择“现在不能，先保留待核实项”。

## 本轮交付与证据边界

16 个模型分册已增加“SSS 参考”入口，点开查看七档长度区间；同一模型的不同玩法按实际鱼编号分开，不合并范围。页面显著标明：数值取自已取得的资源快照；字段映射和边界依据旧版游戏代码，当前 IL2CPP 客户端逻辑尚待复核。因此这是有来源的参考数据，**不是已核实的当前版本完整评级规则**。

R、SR、SSR 已在详情列为“长度区间待核实”；SSSR 在 `BigFishRankPoint` 中确有名称，但不能仅凭这个条目认定当前玩法已启用。世界纪录显示“尚未取得可核实的榜单数据”，没有把理论上限或个人纪录当成世界纪录。

## 可复核的原始证据

- 当前取得的鱼表：`D:/GameRip/acefishing/src/phone/data_plain.txt`，4783 行 FishData。SHA256：`eb7212688e7f492e338459f3295efa3144dcce4443c02aad7e20520447fcd901`。
- 评级名称：同目录 `data3_plain.txt` 的 BigFishRankPoint，按原顺序为 D/C/B/A/S/SS/SSS/R/SR/SSR/SSSR；这是大鱼积分表，不是长度表，积分数值不能直接当长度阈值。
- 简中字表 `files_all/files/patch_font/font5.txt`：`#Research_Grade_A/S/SS/SSS` 分别对应 Ⅳ/Ⅴ/Ⅵ/Ⅶ；`#LandingTip_FishLength_01/02` 说明长度级别。卡片 A/S/SS/SSS/R/SR/SSR 是另一个系统，没有拿卡片等级当鱼长。
- 旧版可读 DLL：`D:/GameRip/acefishing/src/dex/mono/dlls/Assembly-CSharp.dll`，SHA256 `fc4f117bc1f0607f9ae53725c3eb04c9c031a98429246a955ba12253018ea5fb`。原归档名含 2014，不据此断言 DLL 的准确发布日期；反编译代码写出的请求 app_version 为 2.1.2，不能冒充 10.3.1 代码。
- 旧 FishData 构造器逐项读取 m62…m68；旧 `GameData.GetFishGrade(string,float)` 按顺序作 `length <= threshold` 判断，返回 1…7。旧 `Localization.GetLengthOfFish` 在简中分支乘 100 转厘米。

| 参考档 | 原字段上界 | 区间表达 |
|---|---|---|
| D / Ⅰ | m62 | 长度 ≤ m62；未假定实际生成下限为 0 |
| C / Ⅱ | m63 | m62 < 长度 ≤ m63 |
| B / Ⅲ | m64 | m63 < 长度 ≤ m64 |
| A / Ⅳ | m65 | m64 < 长度 ≤ m65 |
| S / Ⅴ | m66 | m65 < 长度 ≤ m66 |
| SS / Ⅵ | m67 | m66 < 长度 ≤ m67 |
| SSS / Ⅶ | m68 | m67 < 长度 ≤ m68 |

旧代码两个重载对超过最高档阈值的处理不同：记录重载封顶为 7，字符串重载越过七个阈值会回退 1；因此网页只展示各档内部区间，没有扩写“超过 m68 仍是 SSS”。这些行为也不能外推到现代高评级。

## 覆盖、异常与精度

- 816 个模型的 catalog 明细涉及 4446 个鱼编号，全部与当前 FishData 一一匹配。
- 804 个模型至少有一组七档正值递增阈值；12 个模型没有有效组（10 个裂缝 Boss、亚特兰蒂斯鱼神、百慕大鱼神）。它们显示未配置，未填“0 cm”。
- 29 个模型存在多组不同的有效阈值。有些差别只是原表精度不同，也保留玩法差异，不取平均。
- 引用明细中另有 450 条全零记录、13 条非递增记录。全零与异常组保留适用编号，分别提示未配置/数据异常，不能从同模型其它玩法借数值。
- 生成 190 组有效阈值，加 1 组全零、1 组异常，合计 192 组。厘米值以 Decimal 按原表小数乘 100，保存为字符串，避免网页统一四舍五入改变显示边界；这不是端上单精度运算的逐位模拟。
- 例：常规 Fi_0661_01 的 SSS 参考为 `985.003 < 长度 ≤ 1075 cm`；Df_1263 为 `985 < 长度 ≤ 1075 cm`；Cn_0661_01 为 `985.0033244 < 长度 ≤ 1074.995691 cm`。

## 更高评级尚缺什么

FishData 另有 m73、m75 非零递增长度形字段，已经逐编号原样存入日志 `extra_thresholds_unmapped.json`。没有把它们直接指定给 R/SR，亦没有凭比例发明 SSR/SSSR 上下界。

新版 10.3.1 使用受保护的 IL2CPP：metadata 长 20927380、头部 `41454994533f01d06a7800d06a780047dc08f5f6e204cf73e006917fcba9bc6a`；可读方法名及 FishData/GetFishGrade 实现仍未恢复。另一个本线工具目录已有相同结论和完整静态分析：`D:/钓鱼发烧友脚本/artifacts/acefishing-source-review/latest-10.3.1/checkpoint-20261028.json`，没有重复把其 protected-loader 边界当作已破解。

尝试取得公开历史 4.3/4.5 客户端来交叉验证，APKMirror 下载链接过期、直接请求 403；Downzen 4.5 页面可读但文件请求 403，未取得可校验安装包，未安装或运行任何下载程序。不能用镜像网页的宣传文字替代代码中的长度判断。

## 世界纪录调查

- [开发者在 App Store 的版本记录](https://apps.apple.com/us/app/ace-fishing-wild-catch/id694972182) 明确记载地区 Boss 世界纪录改为赛季制（2025 年记录）；页面已附来源。后续数值必须附服务器/适用玩法、赛季、查询时间，不能把旧榜数字称为当前纪录。
- 旧 `PhpManager.SendSReqTopFishRecordAfter` 使用 `top_fish_record`，响应含 `worldbest_fish_len`、持有者、时间，同时另有 `mybest_fish_len`。这证明旧世界纪录来自服务响应，不在静态鱼种表。当前地址、验证及赛季协议尚未核实，没有向旧接口发送虚构参数。
- 本地 save2/play2/newdivision/newguild 已按旧 PhpManagerUtil 算法只读解码，通过 MD5 和 JSON 校验；只保存字段形状报告，未输出账号明文。save2.m7 是个人捕获记录，不是世界榜；没有作为世界纪录导入。
- ADB 当前设备列表为空。用户已明确暂不能连接手机，先保留高评级和世界纪录为待核实项，未安排后台轮询。

## 文件与复核

- 产品：`packs/acefishing/size-ranks.json`、`_lib/size-ranks.js`；16 页引入同一脚本。catalog、原 17 列 CSV、模型二进制未改。
- 可重跑导出：`scripts/ac_size_ranks.py`。安装与生成器同步：`scripts/_ac_add_size_rank_ui.py`、`ac_split_pages.py`。
- 日志、原代码、提取报告及修改前页面备份：`D:/GameRip/acefishing/logs/size_rank_20261028/`。
- 每个导出值均以 Decimal 逐字段对照原表；浏览器核对普通鱼、德斯特罗玩法切换、无长度数据、异常组、关闭与原按钮；资源交付按 `_ac_resource_scan.py` 实扫。

## 后续接续点

用户方便连接运行游戏的手机后，优先只读核对当前版本 R/SR/SSR 乃至 SSSR 的实际启用与字段映射，再核对各鱼当前榜单。仍可离线继续 protected loader 研究，但目前不能据此补造区间或纪录。
