# MusicSorter

把 QQ 音乐 / 网易云音乐的「我喜欢的音乐」按 11 个歌单分类整理好的本地工具：**Python 后端 + 本地网页控制台 + 单文件绿色 EXE**。源码托管在 GitHub，本地只需要一个 `MusicSorter.exe` 和测试用的 CSV 文件，不用安装 Python。

## 功能

- 支持 **QQ 音乐** 与 **网易云音乐** 两个平台，在页面顶部切换。
- 手机扫码登录；Cookie / 登录凭证只保存在本机数据目录，不上传任何服务器。
- 拉取「我喜欢的音乐」全量歌曲并保存快照；新增歌曲会对比上一次快照单独标出。
- 使用共享规则分成 11 类：华语流行、华语独立摇滚、电子纯音乐、网络热歌、日系ACG、phonk、欧美流行、古风、粤语金曲、K-POP、喊麦。
- 未命中的歌曲进入「待定」，可以在网页里手动指定分类；人工指定会写入本地用户规则，下次自动生效。
- 可选 LLM 兜底（在 `%LOCALAPPDATA%\MusicSorter\config.json` 配置 OpenAI 兼容接口）。
- 执行前先生成预览：每个分类是「新建歌单」还是「加到已有同名歌单」，一目了然。
- 支持只选部分分类、调整每批数量和间隔、随时停止、失败/删除明细写入报告。
- 执行后核对每个分类歌单的数量。
- 支持导入 CSV（缺 `song_id` 的歌曲仍可分类，但不能自动加歌）。

## 下载使用（Windows）

1. 打开仓库的 **Releases**，下载最新的 `MusicSorter.exe`（可附带下载 `SHA256SUMS.txt` 校验）。
2. 双击 `MusicSorter.exe`，几秒后会自动打开浏览器页面 `http://127.0.0.1:17890/`（端口被占用会自动顺延）。
3. 页面右上角显示版本号与数据目录提示，使用完点「退出」即可关闭本地服务。

> EXE 未做数字签名，Windows SmartScreen 首次运行可能提示「更多信息 → 仍要运行」。  
> 绿色单文件，不写注册表、不需要安装；登录凭证、CSV、报告在 `%LOCALAPPDATA%\MusicSorter\`。

## 使用步骤

1. **扫码登录**：选择平台 → 点「扫码登录」→ 用手机 App 扫码并确认。登录成功后二维码弹窗会自动关闭。
2. **拉取/导入**：点「拉取最新我喜欢」从账号读取喜欢列表；或点「导入 CSV」（列：`歌名,歌手,专辑,song_id,mid,song_type`）。
3. **分类**：点「按规则分类」，查看各分类数量与「待定」歌曲；待定歌曲可在表格里选分类后点「确定」。
4. **生成预览**：点「生成预览」，勾选这次要执行的分类；歌单已存在会显示当前数量，不存在会显示「新建」。
5. **执行添加**：点「开始添加」，确认后执行。可以调整每批数量与批间隔，任务日志会实时滚动；中途可停止。
6. **核对**：执行完点「核对歌单数量」，核对表里会显示目标数量、实际数量和差异。

## 分类规则

优先级：

1. 用户人工指定 / 逐曲覆盖 `overrides.txt`（最高）
2. 歌手映射 `artist_map.txt`、`artist_map_supplement.txt`
3. 标题关键词：`phonk` → phonk；`slowed/sped up/remix/nightcore/...` → 电子纯音乐
4. 文字系统：韩文 → K-POP；假名 → 日系ACG；西里尔字母 → 电子纯音乐
5. 其余 → 待定

规则文件位于 `src/music_sorter/resources/rules/`；用户人工指定的覆盖保存在 `%LOCALAPPDATA%\MusicSorter\rules\overrides.txt`，优先于内置规则。

### QQ 音乐的重要约定

- **phonk 不自动新建歌单**：QQ 音乐账号里已有自己的 `phonk` 歌单，程序只往已有同名歌单里加；如果找不到同名歌单，会跳过并在报告里说明，不会自动创建 `phonk`。
- 其余分类找不到同名歌单时会自动新建。
- 不会删除任何旧歌单；程序没有自动删歌单入口。
- 添加接口有频率限制，程序会按批次等待并在限流时自动退避重试。

### 网易云音乐

- 通过扫码登录并获取 Cookie；「我喜欢的音乐」按 `specialType=5` 或名称匹配找到。
- 拉取全量曲目 ID 后分块获取歌曲详情。
- 加歌优先调用 `/playlist/track/add`，失败时回退到 `/playlist/manipulate/tracks`。

## 数据目录（`%LOCALAPPDATA%\MusicSorter\`）

```
MusicSorter/
├─ config.json             # LLM 配置（可选，api_key 也可用环境变量 MUSIC_SORTER_API_KEY）
├─ rules/overrides.txt     # 你手动指定的分类
├─ qq/
│  ├─ credential.json      # QQ 登录凭证（敏感，勿分享）
│  ├─ liked_songs.csv
│  ├─ classified_songs.csv
│  ├─ export_meta.json / new_songs.json
│  ├─ apply_report.json / verify_report.json
│  └─ login_qr.png
└─ netease/
   ├─ netease_cookie.txt   # 网易云 Cookie（敏感，勿分享）
   ├─ device.json
   └─ ...（同上各类 CSV/JSON）
```

切换数据目录：设置环境变量 `MUSIC_SORTER_DATA_DIR`，或启动参数 `--data-dir 路径`。

## 从源码运行

要求 Python 3.10+（Windows 打包使用 3.13）。

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
source .venv/bin/activate
pip install -r requirements.txt

# 启动本地控制台
PYTHONPATH=src python -m music_sorter serve
# 不自动打开浏览器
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

测试包含：

- 旧 883 首分类快照回归（11 类数量：华语流行 461、华语独立摇滚 96、电子纯音乐 92、网络热歌 47、日系ACG 43、phonk 40、欧美流行 39、古风 24、粤语金曲 19、K-POP 18、喊麦 4，逐首一致）。
- 规则覆盖优先级。
- 规划 / 执行 / 停止 / QQ phonk 不自动新建 / 核对逻辑。
- 本地 HTTP API：导入、后台分类、待定人工指定、未登录报错、双平台状态。

Windows EXE 由 GitHub Actions 自动打包（`.github/workflows/build-windows.yml`）：

- 推送 `v*` 标签时自动运行测试 → `pyinstaller MusicSorter.spec` → 冒烟测试 → 生成 `SHA256SUMS.txt` → 发布 GitHub Release。
- 也可以手动触发 `workflow_dispatch`，在 Actions 的 Artifacts 里下载 `MusicSorter-windows`。

## 项目结构

```
src/music_sorter/
├─ app.py                # 本地 HTTP 服务、后台任务管理、静态页面
├─ __main__.py           # python -m music_sorter 入口
├─ config.py             # 数据目录、默认配置、平台常量
├─ rules.py              # 11 类分类规则引擎
├─ classifier.py         # 批量分类与可选 LLM 兜底
├─ storage.py            # CSV / JSON / 快照对比
├─ planner.py            # 预览、执行、核对
├─ providers/
│  ├─ base.py
│  ├─ qq.py              # QQ 音乐适配器（qqmusic-api-python）
│  ├─ netease.py         # 网易云适配器（自写 weapi/eapi）
│  └─ netease_crypto.py
├─ resources/            # 内置规则与默认配置
└─ web/                  # 本地控制台（index.html / app.js / style.css）
packaging/entry.py       # PyInstaller 入口
MusicSorter.spec         # 单文件打包配置
tests/                   # 单元测试与 883 回归样本
```

## 已知限制

- 两个平台都依赖非官方接口/接口库；平台改接口或触发风控时，拉取、加歌可能失败，失败原因会写入任务日志与 `apply_report.json`，不会静默丢失。
- QQ 音乐登录态过期后需要重新扫码；扫码等待 5 分钟会自动过期并刷新二维码。
- 首次登录与真实歌单写入需要你本人扫码并在手机上确认。
- 不处理视频/音频文件本身，不涉及下载歌曲或版权内容，只整理歌单名称与成员。
- 不会删除已有歌单；如需清理旧歌单请手动在 App 中操作。

## License

MIT