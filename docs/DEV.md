# MusicSorter 开发与构建

写给要改代码、跑测试或自己打包的人；普通使用看仓库根目录的 [README](../README.md)。

## 从源码运行

要求 Python 3.10+（Windows 打包使用 3.13）。

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
source .venv/bin/activate
pip install -r requirements.txt

# 启动 PySide6 桌面窗口（默认）
PYTHONPATH=src python -m music_sorter

# 无界面自检（打包冒烟测试 / CI 用）
PYTHONPATH=src python -m music_sorter --self-test

# 兼容旧版：启动本地网页控制台
PYTHONPATH=src python -m music_sorter serve --no-browser --port 17890

# 离线分类 CSV
PYTHONPATH=src python -m music_sorter classify --input 喜欢.csv --output 分类结果.csv

# 版本
PYTHONPATH=src python -m music_sorter version
```

## 测试与构建

```bash
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

测试覆盖：

- 旧 883 首分类快照回归（11 类数量与逐首一致）。
- 两级词库默认 9 大类 / 33 小类、旧 11 类映射、增删改名与持久化。
- 筛选规则：同维度「或」、跨维度「且」、第一主歌手、发行时间段 / 自定义年份 / 时间未知 / 旧分类条件。
- 歌单方案：自定义命名、新歌单、同名复用只补差量、跳过、校验、预览、执行、部分失败报告、幂等重跑、核对不一致 / 歌单丢失。
- 旧版规划 / 规则覆盖 / 本地 HTTP API 测试保留。
- PySide6 无界面冒烟测试：主窗口五个页面、筛选控件勾选级联。
- v2.3：省略标签不设原生 tooltip、悬层滚动条在视口内并自动隐藏、预览行点击发出完整队列且按钮不冒泡、查看全部双击播放、音质档位与大小解析、音质小窗只列真实档位、播放栏显示实际档位并切档（`tests/test_v2_3_improvements.py`，8 项）。
- Android 0.5.41（`tests/test_android_v0_5_41.py`）：歌词页动态光斑背景与切行光斑脉冲彻底移除、时间条跳转即时定位歌词且移除滚动容器遮罩；底部主菜单切页入场动画去掉透明度淡入，修复深色模式切页闪黑。
- Windows 2.9.3 / Android 0.5.39（`tests/test_v2_9_3_splash.py`、`tests/test_android_v0_5_39.py`）：启动加载画面可拖动且不再强制置顶；开始整理向导修复回看步骤死按钮并保留登录校验；歌词逐字进度刷新节流并移除引发 WebView 重绘闪烁的阴影滤镜。
- Windows 2.9.2 / Android 0.5.38（`tests/test_v2_9_2_ui_workbench.py`、`tests/test_android_v0_5_38.py`）：主题切换复用播放器保活播放；沉浸模式新增顶部悬浮退出按钮；桌面歌词浮窗紧凑布局、自动隐藏与配色/透明度/字号等自定义设置；分类管理工作台（搜索、行内重命名、右键增删与上下移、撤销、保存前影响预览和未保存离开拦截）。
- Windows 2.9.1 / Android 0.5.37（`tests/test_v2_9_1_lyrics.py`、`tests/test_android_v0_5_37.py`）：歌词页点击跳转并保持播放状态、点击/纵向滚动/横向切页手势分离、当前句固定字号入场与逐行/逐字进度填充、间奏呼吸与切行光斑、滚动后暂停自动跟随与「回到当前歌词」、加载骨架/失败重试/空态；网易云与 QQ 音乐按平台读取逐字歌词，无逐字资源时回落逐行歌词；修复桌面切换深浅色后正在播放页重复播放条重现。
- Android 0.5.36（`tests/test_android_v0_5_36.py`）：歌词页独立光斑持续漂移缩放与后台暂停、原生 MediaPlayer 播放与音频焦点打断恢复、设置页「与其他应用同时播放」开关及完整桥接。
- Windows 2.9.0 / Android 0.5.35（`tests/test_v2_9_artist.py`、`tests/test_android_v0_5_35.py`）：在线歌手主页按平台与账号隔离、不跨平台补资料，热门/全部/专辑分页与专辑曲目，播放页歌手入口与底部播放条隐藏；双色渐变随机缓慢流动、后台暂停与减少动态效果；队列与错误提示按曲目来源平台及能力降级提示。
- Android 0.5.34（`tests/test_android_v0_5_34.py`）：播放页/歌词页歌手入口与本地歌手信息页（歌曲/专辑、搜索、播放全部与随机播放）、歌曲列表字母封面缩小与浅色不撞色方案、喜欢爱心描边修边。
- Windows 2.8.1 / Android 0.5.33（`tests/test_v2_8_player_and_icon.py`、`tests/test_android_v0_5_32.py`、`tests/test_android_v0_5_33.py`）：修复正在播放页重复播放条、音质小窗边框与播放条左区点击；C1 图标按 `docs/LOGO.md` 规范化并补 Android 单色主题图标；Android 自适应图标字形缩小留出边距。
- Windows 2.8.0（`tests/test_v2_8_player_and_icon.py`）：C1「MS 音轨标」全平台图标与版本链路、正在播放页（歌名/歌手/队列/歌词高亮/点击跳转）、播放队列「下一首播放」/移除/清空、桌面歌词悬浮条、迷你播放模式、会话持久化与重启暂停恢复。
- Windows 2.7.2（`tests/test_v2_7_2_exclude_artists.py`，9 项）：筛选与歌单方案「剔除歌手」模型、旧数据兼容、摘要/校验/预览、筛选编辑器与选歌手弹层、只设剔除时的向导命中预览与下一步、版本与文档一致。
- Android 0.5.30（`tests/test_android_v0_5_30.py`，4 项）：分类与筛选「剔除歌手」入口、搜索多选弹层、主歌手匹配与剔除优先规则、Node 行为测试、版本与文档一致。
- Android 0.5.29（`tests/test_android_v0_5_29.py`，3 项）：分类与筛选页「歌手」行及歌单曲目行分隔线覆盖回归，校验分隔线只作用于伪元素或边框，浅深色下列表行表面保持透明。
- Android 0.5.28（`tests/test_android_v0_5_28.py`，9 项）：Apple HIG 不透明内容卡片与玻璃控制层、系统字体 200% 与双指缩放、44dp 触控热区、浅深色对比度 token、歌单大封面/紧凑列表切换与持久化、歌曲封面与新版迷你播放栏、全屏大封面、安全区外弹层焦点循环与 `inert` 背景、CSS 括号平衡与 JS 语法。
- Android 0.5.27（`tests/test_android_v0_5_27.py`，10 项）：本地存储写入失败兜底与完整备份恢复、启动初始化顺序、歌单详情虚拟滚动与局部刷新、网易云列表优先同步与 15 分钟详情缓存、隐藏读取 WebView 复用、版本/文档一致、前端模块拆分及 Node 行为测试。
- Windows 2.7.0（`tests/test_v2_7_desktop_hig.py`）：Apple HIG + Spotify Desktop 视觉 token、无全窗柔光、纸面面板、侧栏折叠记忆、设置页行布局与版本链路。
- Windows 2.7.1（`tests/test_v2_7_1_font_engine.py`）：Windows 默认 GDI 字体引擎（ClearType）配置、保留显式 `fontengine=` 与 offscreen 平台设置、启动顺序与版本链路。
- Windows 2.6.0（`tests/test_v2_6_transfer.py`，7 项）：跨平台歌单搬家匹配、官方链接、任务/核对结果持久化与离屏对话框加载。
- Android WebView Playwright 冒烟（`tests/test_android_ui_smoke.py`，5 项）：使用模拟 `AppBridge` 与种子 localStorage 验证启动读取真实数据、歌单详情缓存命中不发网络请求、按需读取后写缓存、虚拟滚动切换、局部勾选更新、喜欢筛选局部刷新与设置页版本/备份入口，0.5.28 HIG 外壳下歌单双列封面/列表切换持久化、迷你栏热区与全屏大封面、弹层焦点循环与 `inert`，0.5.30 分类与筛选「剔除歌手」搜索多选、摘要/命中数同步与生成方案沿用剔除条件，以及分隔线规则不会把筛选行、歌单曲目行和设置行整行染灰（浅色/深色）。未安装 `playwright` 或浏览器时自动跳过；安装后可单独运行：
  `python -m unittest tests.test_android_ui_smoke -v`（可用环境变量 `MUSICSORTER_CHROMIUM` 指定 Chromium 路径）。
- 当前全量 330 项测试：`.venv` 全量运行 324 项通过、6 项 Playwright 冒烟因未安装依赖自动跳过；另用安装 Playwright 的 `/opt/python3.12/bin/python` 单独运行相关冒烟通过。

Windows 打包由 GitHub Actions 工作流 `.github/workflows/build-windows.yml` 完成：推送 `v*` 标签后自动跑测试、用 PyInstaller 构建 `MusicSorter.exe`、跑 `--self-test`、生成 `SHA256SUMS.txt` 并发布 Release。本地手动构建可在 Windows 下执行：

```bash
pyinstaller --clean --noconfirm MusicSorter.spec
```

打包入口是 `packaging/entry.py`，图标 / DPI 清单位于 `build/` 与 `packaging/MusicSorter.manifest`。

## Android 端构建

安卓端源码在仓库的 `android/` 目录，不依赖 Gradle，直接用 Android SDK build-tools 构建（minSdk 26 / targetSdk 35）。需要 JDK 17、Android SDK（platform 35 与 build-tools 35.0.0）以及自己的签名 keystore：

```bash
export ANDROID_SDK_ROOT=/path/to/android-sdk   # 或 ANDROID_HOME
export JAVA_HOME=/path/to/jdk17
export MUSICSORTER_KEYSTORE=/path/to/your.keystore
export MUSICSORTER_KS_PASS='你的 keystore 密码'
# 可选：MUSICSORTER_KS_ALIAS（默认 musicsorter）、MUSICSORTER_APK_NAME
bash android/tools/build_apk.sh
```

脚本从 `android/app/src/main/AndroidManifest.xml` 读取 `versionCode` / `versionName`，产物写到 `android/build/MusicSorter-Android-v<版本>.apk`。`android/build/`、APK、keystore 均不进 Git；签名文件和密码不要写进仓库。

安卓端结构：

```
android/
  app/src/main/
    AndroidManifest.xml
    assets/www/          前端界面、分类规则与登录桥接（app.js / classifier.js / rules-data.js /
                         transfer-core.js / playlist-cache.js 等）
    java/com/xmlrxxx/musicsorter/
      MainActivity.java  原生壳、登录 WebView、文件与剪贴板桥接
      QqClient.java      QQ 音乐登录与接口
      NeteaseClient.java 网易云登录、手机号验证码与接口
    res/                 图标与主题资源
  app/libs/              zxing-core-3.5.3.jar（二维码）
  tools/build_apk.sh     构建脚本
```

## 项目结构

```
src/music_sorter/
  app.py              应用入口、AppState 数据读写、命令行子命令
  storage.py          CSV / JSON / 备份 / 操作记录
  transfer.py         跨平台歌单搬家匹配算法、任务与核对结果持久化（v2.6.0）
  taxonomy.py         两级分类词库默认值与持久化
  labels.py           多标签读写（最多 3 个，首项为主分类）
  schemes.py          歌单方案筛选、预览、去重与核对
  classifier.py       规则分类 / 可选 LLM 兜底
  quality.py          音质档位标准化、排序与文件大小格式化（v2.3）
  providers/
    qq.py             QQ 音乐接口（登录、歌单、播放 URL 与各档大小）
    netease.py        网易云音乐接口
    base.py           Provider 基类与公共格式化
  ui/
    main_window.py    主窗口、侧栏、页面切换、播放信号接线
    wizard.py         六步向导、第 3 步筛选与实时预览试听
    pages.py          歌单管理 / 喜欢管理 / 分类与命名 / 设置（含跨平台歌单搬家入口）
    transfer_dialog.py 跨平台歌单搬家向导对话框（生成链接/文本 → 只读核对缺失歌曲）
    player.py         底部播放栏、PlayerController、音质小窗、歌词与队列浮层
    widgets.py        通用组件：ElidedLabel / HoverTip / AutoHideScrollBar / 表格配置等
    dialogs.py        修改分类、查看全部（QuickLookDialog）、筛选条件等弹窗
    theme.py          Apple 浅色主题、QSS、DPI 字号与矢量图标
    gallery.py        图标库页面
  resources/          默认配置、规则、Tabler 图标
  web/                旧版网页控制台（serve 子命令兼容用）
tests/                单元测试（unittest）
android/              安卓端源码、zxing 依赖与 APK 构建脚本
packaging/            PyInstaller 入口与 Windows 清单
build/                 图标与打包中间产物
docs/                  截图、开发文档
```

### v2.3 实现备忘

- 悬停提示：`ElidedLabel` 不再 `setToolTip`；只在 `_is_elided()` 为真、悬停 400ms 后调用 `show_hover_tip`，提示是自绘浅色 `HoverTip`，不使用图形阴影（Windows 150% 下避免文字二次栅格化）。
- 自动隐藏滚动条：`install_auto_hide_scrollbar(view)` 把原生竖向滚动条设为 `ScrollBarAlwaysOff`，在 `view.viewport()` 内部叠加 `AutoHideScrollBar`；表格通过 `configure_table` 自动接入，其余 `QScrollArea` / `QListWidget` / `QTreeWidget` 显式调用。
- 预览试听：`WizardPage.play_requested = Signal(str, object, int, bool)`，由 `MainWindow._on_play_requested` 接到全局播放器；`QuickLookDialog` 双击发出 `play_requested(object, int)`。
- 音质：provider `play_url(row, quality)` 支持 `standard / hq / sq`，返回 `available_qualities=[{mode,label,desc,size_bytes,vip}]`。QQ 从 `File` 的 `size_128mp3 / size_320mp3 / size_192ogg / size_192aac / size_flac / size_new[3]/[5]` 读取；网易云从歌曲详情 `sq/hr/h/m/l` 的 `size` 读取。PlayBar 的 `QualityPopup` 只渲染这些真实档位；`PlayerController.qualities_changed` 向界面同步可用档位、实际档位与加载状态，缺档按优先级自动降级。

## 数据目录（`%LOCALAPPDATA%\MusicSorter\`）

```
MusicSorter/
├─ config.json              # LLM 配置、播放器偏好（音质 / 随机 / 音量）
├─ player_cache/            # 播放兜底缓存（在线流式失败时自动写入，按档位隔离）
├─ taxonomy.json            # 自定义大类 / 小类词库
├─ operation_log.json       # 最近 200 条操作记录
├─ rules/overrides.txt      # 旧版手动分类覆盖
├─ qq/
│  ├─ credential.json       # QQ 登录凭证（敏感，勿分享）
│  ├─ qq/device.json        # 固定虚拟设备指纹（避免重复扫码触发设备超限）
│  ├─ liked_songs.csv / classified_songs.csv
│  ├─ schemes.json          # 歌单方案（按平台分别保存）
│  ├─ schemes_report.json / schemes_verify.json
│  ├─ unliked_history.json  # 取消喜欢的历史（用于恢复）
│  ├─ backups/              # 删除 / 移除 / 移动 / 取消喜欢前自动备份
│  └─ export_meta.json / apply_report.json / verify_report.json / login_qr.png
└─ netease/
   ├─ netease_cookie.txt    # 网易云 Cookie（敏感，勿分享）
   └─ ...（同上）
```

切换数据目录：设置环境变量 `MUSIC_SORTER_DATA_DIR`，或启动参数 `--data-dir 路径`。

## 平台差异与实现限制

- 两个平台都依赖非官方接口/接口库；平台改接口或触发风控时可能失败，失败原因会写入任务日志和报告，不会静默丢失。
- QQ 音乐接口暂不支持歌单重命名；界面中按钮禁用并提示在手机 QQ 音乐修改。
- 演唱者含「A / B」时按第一主歌手归类筛选；发行时间取不到的歌曲归入「时间未知」。
- 「喜欢 / 收藏 / 订阅」歌单只读，不能改名、删除或直接增删曲目；取消/恢复喜欢请使用「喜欢管理」。
- 删除歌单前会备份曲目清单到本地，但平台侧删除不可恢复。
- 首次登录与真实歌单写入需要本人扫码并在手机上确认。
- 在线播放依赖平台返回的播放地址：VIP/付费歌曲需先在平台登录且有相应会员权益；无版权、下架或地区受限歌曲会提示无法播放。
- 桌面播放栏不提供平台专属音效（QQ 音乐 / 网易云的音乐音效、环绕声等属于各自客户端私有功能，第三方无法调用）；所需声音增强可使用系统音频增强或外放设备调节。
- 歌词支持网易云音乐 / QQ 音乐逐字歌词，无逐字资源时回落逐行 LRC；正在播放页与歌词页支持点击歌词跳转、手动滚动后「回到当前歌词」；桌面歌词悬浮条始终置顶且可拖动、锁定位置、调字号，并支持自定义颜色、透明度与自动隐藏；重启后恢复上次播放队列、歌曲和进度，恢复后保持暂停不自动出声。评论弹窗展示热评；QQ 音乐播放地址是私有接口拼接，如接口调整可能需要在后续版本更新。
- Windows 系统托盘菜单仅在当前桌面环境提供系统托盘时显示；Ctrl+Alt+空格 / 左 / 右全局热键仅在 Windows 生效，应用内快捷键在焦点位于主窗口时生效。
- 历史兼容：旧「分类」列与 11 类规则快照仍保留；`serve` 子命令仍可启动旧版网页控制台。

## 发布流程

1. 更新 `src/music_sorter/__init__.py`、`pyproject.toml` 中的版本号，并在 `CHANGELOG.md` 顶部写清改动与测试数量。
2. 在仓库根目录跑全量测试和 `--self-test`。
3. 提交后打标签 `vX.Y.Z` 并推送，等待 Actions 构建并生成 Release。
4. 下载 Release 中的 `MusicSorter.exe` 在 Windows 上启动，检查 `--ui-diag`、界面显示与基本操作。
5. 若本版包含 Android 端：更新 `android/app/src/main/AndroidManifest.xml` 的 `versionCode` / `versionName`，执行 `android/tools/build_apk.sh`；真机覆盖安装并检查登录、同步与主要页面。
6. 安卓端 APK 与 Windows 桌面版共用同一个 Release：把 `MusicSorter-Android-v<版本>.apk` 作为附件上传，并把它的 SHA256 追加到 `SHA256SUMS.txt` 后覆盖上传，避免 `/releases/latest/download/MusicSorter.exe` 链接失效。
7. Release 说明和 `CHANGELOG.md` 只写用户可感知的功能与结果，不写实现方案、控件位置、像素尺寸、截图打包方式、测试细节或 APK 体积；技术细节留在开发文档中。
