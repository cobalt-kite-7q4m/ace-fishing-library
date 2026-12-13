# 钓鱼发烧友 · Ace Fishing

[按鱼名或地图查模型](鱼类索引.csv) · [全部下载](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/tag/archive-20261213) · [逐文件清单](分包文件清单.csv) · [校验值](SHA256.csv)

图鉴收录 **816 个 GLB 文件**。同一种鱼可能有多套外形。已配置三维游动的有 **676 个对象**，其余 **140 个对象**见[动作待处理](动作待处理.json)，其中也包含非鱼对象。

## 批量下载

所有附件均可直接免登录下载。使用下方批量脚本时，请先安装 Python 3.10 或更高版本和 GitHub CLI，再运行 `gh auth login`。从本仓库下载源码并解压，在包含 [download.py](download.py) 和 SHA256.csv 的目录运行 `python download.py`。按数字选择用途，输入 6 下载全部。中断后重新运行会跳过校验通过的 ZIP。文件保存在 downloads 目录，按需解压。也可以直接点下表手动下载。

## 换电脑后怎么打开

| 想做什么 | 下载哪些 ZIP | 解压后怎么用 |
|---|---|---|
| 看鱼、查图鉴 | atlas + fish | 双击 atlas 下的「启动图鉴.bat」 |
| 看巡游、追击和逃逸 | atlas + fish + motion | 启动后打开[三维游动](http://127.0.0.1:8800/turn-sample/cruise/direction.html) |
| 看场景 | atlas + fish + scenes | 在图鉴进入场景，文件位于 atlas/scenes |
| 单独看模型 | fish | 从 atlas/fish 选择 GLB，在 Blender 中导入 |
| 继续开发 | 克隆仓库，按需下载下表附件 | 先解压附件，再用当前分支的同名源码覆盖旧版 |

同名前缀的编号包需要全部下载，每个 ZIP 均可单独解压。extras 包补充印章下载附件和验收脚本。

直接点下表包名即可免登录下载。将所有 ZIP **解压到同一个目录**，保留内部路径。Windows 需安装 Python 3。启动后保留命令窗口，访问[本地图鉴](http://127.0.0.1:8800/index.html)。如果网页先打开，请等待服务启动后刷新。GitHub 的 Code → Download ZIP 只包含源码、说明和索引。

| 下载 | 用途 | 文件数 | 压缩大小 |
|---|---|---:|---:|
| [atlas.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/atlas.zip) | 图鉴网页、图标、清单和启动器 | 118 | 11.1 MiB |
| [fish-01.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/fish-01.zip) | 图鉴原模型 | 146 | 45.4 MiB |
| [fish-02.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/fish-02.zip) | 图鉴原模型 | 158 | 45.6 MiB |
| [fish-03.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/fish-03.zip) | 图鉴原模型 | 154 | 45.5 MiB |
| [fish-04.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/fish-04.zip) | 图鉴原模型 | 127 | 45.6 MiB |
| [fish-05.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/fish-05.zip) | 图鉴原模型 | 106 | 45.5 MiB |
| [fish-06.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/fish-06.zip) | 图鉴原模型 | 109 | 45.6 MiB |
| [fish-07.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/fish-07.zip) | 图鉴原模型 | 16 | 6.8 MiB |
| [motion-01.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/motion-01.zip) | 转向样片与三维游动 | 228 | 45.8 MiB |
| [motion-02.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/motion-02.zip) | 转向样片与三维游动 | 232 | 45.8 MiB |
| [motion-03.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/motion-03.zip) | 转向样片与三维游动 | 234 | 45.7 MiB |
| [motion-04.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/motion-04.zip) | 转向样片与三维游动 | 236 | 45.7 MiB |
| [motion-05.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/motion-05.zip) | 转向样片与三维游动 | 192 | 45.8 MiB |
| [motion-06.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/motion-06.zip) | 转向样片与三维游动 | 180 | 45.6 MiB |
| [motion-07.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/motion-07.zip) | 转向样片与三维游动 | 160 | 45.7 MiB |
| [motion-08.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/motion-08.zip) | 转向样片与三维游动 | 197 | 45.5 MiB |
| [motion-09.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/motion-09.zip) | 转向样片与三维游动 | 280 | 45.7 MiB |
| [motion-10.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/motion-10.zip) | 转向样片与三维游动 | 296 | 45.8 MiB |
| [motion-11.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/motion-11.zip) | 转向样片与三维游动 | 258 | 45.8 MiB |
| [motion-12.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/motion-12.zip) | 转向样片与三维游动 | 196 | 45.6 MiB |
| [motion-13.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/motion-13.zip) | 转向样片与三维游动 | 178 | 37.9 MiB |
| [scenes-01.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/scenes-01.zip) | 地图、场景、材质与音效 | 110 | 41.5 MiB |
| [scenes-02.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/scenes-02.zip) | 地图、场景、材质与音效 | 456 | 45.8 MiB |
| [scenes-03.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/scenes-03.zip) | 地图、场景、材质与音效 | 161 | 45.4 MiB |
| [scenes-04.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/scenes-04.zip) | 地图、场景、材质与音效 | 1,315 | 45.9 MiB |
| [scenes-05.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/scenes-05.zip) | 地图、场景、材质与音效 | 80 | 43.8 MiB |
| [scenes-06.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/scenes-06.zip) | 地图、场景、材质与音效 | 99 | 42.7 MiB |
| [scenes-07.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/scenes-07.zip) | 地图、场景、材质与音效 | 12 | 40.5 MiB |
| [scenes-08.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/scenes-08.zip) | 地图、场景、材质与音效 | 12 | 42.1 MiB |
| [scenes-09.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/scenes-09.zip) | 地图、场景、材质与音效 | 14 | 44.6 MiB |
| [scenes-10.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/scenes-10.zip) | 地图、场景、材质与音效 | 12 | 42.1 MiB |
| [scenes-11.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/scenes-11.zip) | 地图、场景、材质与音效 | 14 | 45.1 MiB |
| [scenes-12.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/scenes-12.zip) | 地图、场景、材质与音效 | 312 | 7.5 MiB |
| [bundles-01.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-01.zip) | 原始 Unity 资源包 | 183 | 45.8 MiB |
| [bundles-02.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-02.zip) | 原始 Unity 资源包 | 364 | 45.8 MiB |
| [bundles-03.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-03.zip) | 原始 Unity 资源包 | 381 | 45.7 MiB |
| [bundles-04.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-04.zip) | 原始 Unity 资源包 | 205 | 45.6 MiB |
| [bundles-05.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-05.zip) | 原始 Unity 资源包 | 165 | 45.8 MiB |
| [bundles-06.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-06.zip) | 原始 Unity 资源包 | 244 | 45.6 MiB |
| [bundles-07.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-07.zip) | 原始 Unity 资源包 | 168 | 45.8 MiB |
| [bundles-08.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-08.zip) | 原始 Unity 资源包 | 170 | 45.7 MiB |
| [bundles-09.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-09.zip) | 原始 Unity 资源包 | 128 | 45.8 MiB |
| [bundles-10.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-10.zip) | 原始 Unity 资源包 | 112 | 45.6 MiB |
| [bundles-11.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-11.zip) | 原始 Unity 资源包 | 182 | 45.6 MiB |
| [bundles-12.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-12.zip) | 原始 Unity 资源包 | 364 | 45.8 MiB |
| [bundles-13.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-13.zip) | 原始 Unity 资源包 | 381 | 45.7 MiB |
| [bundles-14.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-14.zip) | 原始 Unity 资源包 | 205 | 45.6 MiB |
| [bundles-15.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-15.zip) | 原始 Unity 资源包 | 165 | 45.8 MiB |
| [bundles-16.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-16.zip) | 原始 Unity 资源包 | 244 | 45.6 MiB |
| [bundles-17.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-17.zip) | 原始 Unity 资源包 | 168 | 45.8 MiB |
| [bundles-18.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-18.zip) | 原始 Unity 资源包 | 170 | 45.7 MiB |
| [bundles-19.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-19.zip) | 原始 Unity 资源包 | 128 | 45.8 MiB |
| [bundles-20.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-20.zip) | 原始 Unity 资源包 | 112 | 45.6 MiB |
| [bundles-21.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-21.zip) | 原始 Unity 资源包 | 641 | 45.8 MiB |
| [bundles-22.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-22.zip) | 原始 Unity 资源包 | 351 | 45.8 MiB |
| [bundles-23.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/bundles-23.zip) | 原始 Unity 资源包 | 18 | 3.3 MiB |
| [evidence.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/evidence.zip) | 动作、场景与图鉴的实验记录 | 879 | 84.9 MiB |
| [extras.zip](https://github.com/cobalt-kite-7q4m/ace-fishing-library/releases/download/archive-20261213/extras.zip) | 补充验证脚本、图鉴附件与研发资料 | 36 | 1.9 MiB |

## 继续研发

- [图鉴与网页](atlas/)包含网页源码和数据索引。[三维游动](atlas/turn-sample/cruise/)中的转向、巡游、追击和逃逸是项目自制行为。查看 fleet-profiles.json 可追溯模型、骨骼和动作来源。
- [研发文档](research/docs/)记录动作标定、场景装配、印章与剧情。[维护脚本](research/scripts/)用于导出和验收。原研究环境的路径在换机后需要重新配置。
- [本地版源码](local/src/ace_local/)含钓鱼、装备、库存、商店和成长逻辑。[测试](local/tests/)和[续做记录](local/docs/本地版续做记录-20261202.txt)独立保存。上次记录停在启动加载阶段，客户端交接尚未验证。运行需另备环境和本地配置。
- 更新代码请提交到 Git。更换资源时新建日期标签，重新生成文件清单和 SHA-256。旧快照保留，便于回退。解压后的大文件请放在独立目录。

## 归档范围

收录图鉴及其配套资源、原始 Unity 素材、研发源码与选定实验记录。账号、存档、抓包、身份验证资料、设备镜像、私人截图、第三方工具链及临时构建缓存留在本机。工程包含历史实验，未逐项重跑。
