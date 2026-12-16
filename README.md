# MusicSorter 2.2

把 QQ 音乐 / 网易云音乐的「我喜欢的音乐」整理成自定义歌单的本地桌面工具：**PySide6 原生窗口 + 单文件绿色 EXE**。界面与交互参考 Apple / macOS 风格（浅色玻璃卡片、分段控件、分步引导），**不拉起浏览器**。

源码托管在 GitHub，本地只需一个 `MusicSorter.exe` 和测试用的 CSV 文件，不用安装 Python。

## 2.0 功能

- **界面与分类 v3（2.2 新增）**：Apple 浅色风组件库（涟漪按钮、滑动分段胶囊、年份输入、标签 chip、统计卡、轻提示）与 Tabler 图标；六步向导重排为实时命中列表、模板建议卡与跨歌单重复统计；分类树升级为多标签（最多 3 个，首项为主分类）+ 置信度 + 待复核，删除「喊麦」并新增「另类 / 地下说唱」，旧喊麦自动迁移到「Phonk 与 Drift」；支持手动改分类/批量改分类、恢复规则分类、只按主分类归入歌单，以及减少动效开关。旧 CSV 与旧分类树首次启动自动备份后升级。
- **原生桌面软件**：默认启动 PySide6 窗口，不打开浏览器、不依赖 WebView2。
- **底部全局播放栏（2.1 新增）**：在「歌单管理」或「喜欢管理」表格里**双击任意歌曲**即可直接从平台流式播放；播放栏常驻内容区底部、切页不中断。包含封面、歌名/歌手（过长省略）、VIP/试听徽标、红心喜欢、评论数（点击看热评）、更多菜单、随机、上一首/播放暂停/下一首、可拖动进度条与时间、静音/音量、标准/SQ 音质、歌词浮层（逐行高亮、点击跳转）、播放队列浮层（双击切歌）。音效按钮暂为禁用并注明原因：QQ 音乐 / 网易云音效与均衡器是平台私有能力，无法接入。在线流式失败时会自动下载到本地缓存重试；SQ 不可用时自动降级并提示实际音质。
- **双平台**：QQ 音乐 / 网易云音乐，在窗口右上角分段控件切换；登录凭证只保存在本机数据目录。
- **六步整理向导**：登录平台 → 同步我喜欢 → 分类与筛选 → 歌单命名 → 预览并同步 → 核对与维护。
  - 每一步下方都直接写明「下一步还缺什么」，不会出现没有原因的灰按钮。
- **两级分类词库**：默认 9 个大类、33 个小类（如 `流行 Pop / 华语流行`、`电子 Electronic / Phonk 与 Drift`），一首歌最多 3 个标签，主分类为第一项，可在「分类与命名」里自定义增删改名；只是筛选词库，不会自动建几十个歌单。
- **三类可选筛选**：按流派（大类 / 小类）、按歌手（按第一主唱歌手）、按上线/发行时间（2020s、2010s、2000s…、更早、时间未知，以及自定义起止年份）。全部可选，直接点子项就会自动勾选对应开关；流派大类显示半选/已选状态，只选小类不会带入同组其他小类；同一类多选为「或」，不同类之间为「且」。
- **歌单由你命名**：每条方案自己填歌单名，可选「新建歌单」「使用已有歌单（保留原名）」或「跳过」。同名可编辑歌单会自动复用、只补差量，不重复新建；快捷模板包含按小类 / 按歌手 / 按时间段。
- **预览 / 执行 / 核对**：执行前显示命中、已在歌单、待新增、当前数量、预计总数；执行后可一键核对平台实际数量。
- **歌单管理**：新建、重命名（网易云支持；QQ 接口暂不支持，按钮会禁用并说明）、删除（二次确认 + 自动备份）、从喜欢里选曲添加、批量移除、批量移动到其他歌单；曲目按页读取、边读边显示，喜欢歌单先显示本地快照再后台刷新；喜欢歌单和收藏歌单只读。
- **喜欢管理**：批量取消喜欢 / 重新喜欢之前取消过的歌曲；操作前自动保存快照，记录到 `unliked_history.json`，可回选恢复。
- **安全与留痕**：破坏性操作前二次确认 + 本地自动备份（`backups/`）+ 操作记录（最多保留最近 200 条）。
- **可选 LLM 兜底**：在设置页填写 OpenAI 兼容接口即可；不配置也能正常按规则分类。
- **保留旧版兼容**：旧「分类」列与 11 类规则快照仍保留（883 首基准逐首一致）；`serve` 子命令仍可启动旧版网页控制台。

## 下载使用（Windows）

1. 打开仓库 **Releases**，下载最新的 `MusicSorter.exe`（可附带 `SHA256SUMS.txt` 校验）。
2. 双击 `MusicSorter.exe` 直接打开桌面窗口。
3. 数据默认在 `%LOCALAPPDATA%\MusicSorter\`；左侧「设置」可以打开数据目录或查看操作记录。

> EXE 未做数字签名，Windows SmartScreen 首次运行可能提示「更多信息 → 仍要运行」。
> 绿色单文件，不写注册表、不需要安装；登录凭证、CSV、备份与报告都在本机数据目录。

## 使用步骤

1. **登录平台**：在「开始整理」第 1 步点「扫码登录」，手机 App 扫码并确认。
2. **同步我喜欢**：拉取最新「我喜欢的音乐」（或导入 CSV），自动按规则分类。
3. **设置筛选条件**：按需勾选流派 / 歌手 / 上线时间，实时显示命中歌曲数，可点「查看命中歌曲」。
4. **命名歌单方案**：点「添加歌单方案」或使用快捷模板；每条方案填自己的歌单名并选择目标。
5. **预览并同步**：确认预览表后执行；可调批大小 / 间隔，随时停止。
6. **核对与维护**：核对数量；之后可在「歌单管理」「喜欢管理」批量维护。

## 平台差异与已知限制

- 两个平台都依赖非官方接口/接口库；平台改接口或触发风控时可能失败，失败原因会写入任务日志和报告，不会静默丢失。
- QQ 音乐接口暂不支持歌单重命名；界面中按钮禁用并提示在手机 QQ 音乐修改。
- 演唱者含「A / B」时按第一主歌手归类筛选；发行时间取不到的歌曲归入「时间未知」。
- 「喜欢 / 收藏 / 订阅」歌单只读，不能改名、删除或直接增删曲目；取消/恢复喜欢请使用「喜欢管理」。
- 删除歌单前会备份曲目清单到本地，但平台侧删除不可恢复，请谨慎操作。
- 首次登录与真实歌单写入需要你本人扫码并在手机上确认。
- 在线播放依赖平台返回的播放地址：VIP/付费歌曲需先在平台登录且有相应会员权益；无版权、下架或地区受限歌曲会提示无法播放。
- **播放栏音效暂不可用**：QQ 音乐 / 网易云的音乐音效、环绕声、均衡器属于各自客户端私有功能，第三方无法调用；界面保留按钮但禁用并悬停说明。
- 歌词支持逐行 LRC（无逐字歌词）；评论弹窗展示热评；QQ 音乐播放地址是私有接口拼接，如接口调整可能需要在后续版本更新。

## 数据目录（`%LOCALAPPDATA%\MusicSorter\`）

```
MusicSorter/
├─ config.json              # LLM 配置、播放器偏好（音质 / 随机 / 音量）
├─ player_cache/            # 播放兜底缓存（在线流式失败时自动写入）
├─ taxonomy.json            # 自定义大类 / 小类词库
├─ operation_log.json       # 最近 200 条操作记录
├─ rules/overrides.txt      # 旧版手动分类覆盖
├─ qq/
│  ├─ credential.json       # QQ 登录凭证（敏感，勿分享）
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

Windows EXE 由 GitHub Actions 自动打包（`.github/workflows/build-windows.yml`）：

- 推送 `v*` 标签时自动运行测试 → `pyinstaller MusicSorter.spec` → `--self-test` 冒烟测试 → 生成 `SHA256SUMS.txt` → 发布 GitHub Release。
- 也可以手动触发 `workflow_dispatch`，在 Actions 的 Artifacts 里下载 `MusicSorter-windows`。

## 项目结构

```
src/music_sorter/
├─ app.py                # CLI 入口、AppState / JobManager、旧版 HTTP 兼容
├─ __main__.py           # python -m music_sorter 入口
├─ config.py             # 数据目录、默认配置、平台常量
├─ rules.py              # 旧 11 类规则引擎
├─ classifier.py         # 批量分类、两级词库映射与可选 LLM 兜底
├─ taxonomy.py           # 9 大类 / 33 小类词库与旧 11 类映射
├─ schemes.py            # 筛选条件、歌单方案、预览 / 执行 / 核对
├─ storage.py            # CSV / JSON / 快照对比 / 备份 / 操作记录
├─ planner.py            # 旧版预览、执行、核对逻辑
├─ providers/
│  ├─ base.py
│  ├─ qq.py              # QQ 音乐适配器（qqmusic-api-python）
│  ├─ netease.py         # 网易云适配器（自写 weapi/eapi）
│  └─ netease_crypto.py
├─ ui/                   # PySide6 原生界面
│  ├─ theme.py           # Apple 风浅色主题、图标绘制、QSS
│  ├─ workers.py         # 后台异步任务
│  ├─ widgets.py         # 卡片、步骤条、筛选编辑器、分段控件
│  ├─ dialogs.py         # 歌手选择、喜欢选曲、恢复喜欢、命中查看
│  ├─ wizard.py          # 六步整理向导
│  ├─ pages.py           # 歌单管理 / 喜欢管理 / 分类与命名 / 设置
│  ├─ main_window.py     # 侧边栏 + 顶栏 + 页面切换
│  └─ entry.py           # QApplication 入口、自检 / 截图
├─ resources/            # 内置规则与默认配置
└─ web/                  # 旧版网页控制台（兼容保留）
packaging/entry.py       # PyInstaller 入口
MusicSorter.spec         # 单文件打包配置
tests/                   # 单元测试与 883 回归样本
```

## License

MIT
