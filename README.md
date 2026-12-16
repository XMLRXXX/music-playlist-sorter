<div align="center">
  <img src="build/icon.png" width="112" alt="MusicSorter 图标">
  <h1>MusicSorter 歌单整理工作台</h1>
  <p>把 QQ 音乐 / 网易云音乐的「我喜欢的音乐」，按流派、歌手、上线时间整理成你自己的歌单。本地桌面软件，Windows 单文件绿色 exe，不用装 Python。</p>
  <p>
    <a href="https://github.com/XMLRXXX/music-playlist-sorter/releases/latest"><img src="https://img.shields.io/github/v/release/XMLRXXX/music-playlist-sorter?label=release" alt="release"></a>
    <a href="https://github.com/XMLRXXX/music-playlist-sorter/releases"><img src="https://img.shields.io/github/downloads/XMLRXXX/music-playlist-sorter/total?label=downloads" alt="downloads"></a>
    <img src="https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-0078D6" alt="platform">
    <a href="LICENSE"><img src="https://img.shields.io/github/license/XMLRXXX/music-playlist-sorter?label=license" alt="license"></a>
    <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+">
    <a href="https://github.com/XMLRXXX/music-playlist-sorter/actions/workflows/build-windows.yml"><img src="https://github.com/XMLRXXX/music-playlist-sorter/actions/workflows/build-windows.yml/badge.svg" alt="CI"></a>
  </p>
  <p><a href="https://github.com/XMLRXXX/music-playlist-sorter/releases/latest/download/MusicSorter.exe"><b>下载最新版 MusicSorter.exe</b></a></p>
</div>

> **TinyTools 系列**：[MusicSorter 歌单整理](https://github.com/XMLRXXX/music-playlist-sorter) · [FrameToolbox 本地工具箱](https://github.com/XMLRXXX/frame-toolbox) · [FrameGrab 视频抽帧](https://github.com/XMLRXXX/frame-grab) · [ChatClean 对话清洗](https://github.com/XMLRXXX/chat-clean) · [PhoneRemote 手机遥控](https://github.com/XMLRXXX/phone-remote) · [旧版存档](https://github.com/XMLRXXX/XMLRXXX)

| 分类与筛选：实时预览命中歌曲，点一下就能试听 | 音质小窗：只列这首歌真实拥有的档位和大小 |
| :---: | :---: |
| <img src="docs/screenshot-main.png" width="560" alt="MusicSorter 第 3 步分类与筛选：左侧筛选条件，右侧实时预览命中歌曲"> | <img src="docs/screenshot-quality.png" width="190" alt="MusicSorter 音质小窗：SQ 无损品质、HQ 高品质、标准品质及文件大小"> |

浅色 Apple 风格界面，不打开浏览器、不依赖网页组件。下载一个 `MusicSorter.exe` 双击就能用，数据只保存在你自己的电脑上。

## 能做什么

- **登录两个平台**：QQ 音乐 / 网易云音乐，在窗口右上角切换；手机扫码登录。登录凭证只保存在本机数据目录。
- **把「我喜欢的音乐」分好类**：同步喜欢歌单（也可以导入 CSV），按两级词库自动打标签。默认 9 个大类、33 个小类，一首歌最多 3 个标签。
- **按条件挑歌**：按流派（大类 / 小类）、按歌手、按上线时间（2020s、2010s、2000s… 或自定义年份）筛选；条件都可以不选，同一类多选是「或」，不同类之间是「且」。
- **自己命名歌单**：每个筛选条件生成一条歌单方案，自己填名字；可以新建、追加到已有歌单或跳过。同名歌单会自动复用，只补没有的歌。
- **先预览再写入**：执行前先看命中和待新增数量，可调批次与间隔、随时停止；写完后可以一键核对平台实际数量。
- **边看边听，不用靠歌名猜风格**（2.3 新增）：第 3 步右侧预览里的歌曲**单击就能试听**，「查看全部」里**双击也能播放**，队列是当前筛选命中的全部歌曲。
- **底部播放栏**：在歌单管理 / 喜欢管理表格里双击歌曲播放；有封面、歌词（点击跳转）、评论数、红心喜欢、随机、上一首 / 下一首、播放队列。
- **三档音质小窗**（2.3 新增）：播放栏音质按钮支持 **标准 / HQ / SQ**，点开小窗只显示**当前歌曲真实拥有的档位**、品质说明和文件大小；歌曲没有所求档位时自动降级，按钮显示实际正在播放的档位。
- **歌单管理**：新建、重命名（网易云支持；QQ 接口暂不支持）、删除（二次确认 + 自动备份）、从喜欢里选曲添加、批量移除、移动到其他歌单。
- **喜欢管理**：批量取消喜欢；取消前自动保存快照，之后可以勾选重新喜欢。
- **安全留痕**：删除、移除、移动、取消喜欢前自动备份到本地；操作记录最多保留最近 200 条。
- **可选 AI 兜底**：设置页可以填 OpenAI 兼容接口，让规则分不出来的歌多一层分类；不配置也能正常使用。

## 安装

1. 打开 [Releases](https://github.com/XMLRXXX/music-playlist-sorter/releases/latest)，下载最新版 `MusicSorter.exe`（可同时下载 `SHA256SUMS.txt` 核对文件）。
2. 双击 `MusicSorter.exe` 直接打开窗口，不需要安装。首次运行如果 Windows 提示「已保护你的电脑」，点「更多信息 → 仍要运行」（exe 没有数字签名）。
3. 在「开始整理」第 1 步点「扫码登录」，用手机 QQ 音乐 / 网易云音乐扫码并确认。
4. 按向导一步一步点「下一步」：同步我喜欢 → 分类与筛选 → 歌单命名 → 预览并同步 → 核对与维护。

只支持 Windows 10 / 11 64 位。切换数据目录可以用启动参数 `--data-dir 路径`，或设置环境变量 `MUSIC_SORTER_DATA_DIR`。

## 使用步骤

1. **登录平台**：右上角先选 QQ 音乐或网易云音乐，再扫码登录。
2. **同步我喜欢**：点「拉取最新我喜欢」；没有登录也可以导入已有 CSV。
3. **分类与筛选**：左侧勾选流派 / 歌手 / 上线时间，右侧实时显示命中歌曲；点击歌曲可直接试听，觉得不对可点「改分类」。
4. **命名歌单方案**：点「添加歌单方案」或快捷模板（按小类 / 按歌手 / 按时间段），填歌单名并选择新建 / 追加 / 跳过。
5. **预览并同步**：确认命中、已在歌单、待新增和预计总数后执行；可调批大小和间隔，随时停止。
6. **核对与维护**：执行完核对数量；之后在「歌单管理」「喜欢管理」「分类与命名」里继续调整。

### 第 3 步预览的小提示

- 点整行任意位置（「改分类」按钮除外）就会从这首开始播放；底部播放栏会同步显示歌名和播放控制。
- 只显示前 8 首时，点右下角「查看全部」，列表里**双击**歌曲即可播放。
- 音质按钮上的字是**实际播放档位**：例如选了 SQ 但歌曲只有 HQ，会自动用 HQ 播放并显示 `HQ`；点按钮可以换成这首歌有的其他档位。

## 常见问题

**扫码或同步失败？**
两个平台都通过非官方接口读取数据，平台改接口或触发风控时可能暂时失败；失败原因会写在任务日志里，不会悄悄丢歌。QQ 音乐如果提示「登录设备超限」，请到手机 QQ 音乐的设备管理里移除不用的设备后再扫。

**为什么有的歌不能播放？**
在线播放依赖平台返回的播放地址。VIP / 付费歌曲需要当前账号有对应权益；无版权、下架或地区受限的歌曲会提示无法播放。在线流式失败时会尝试缓存到本地再播。

**为什么 QQ 音乐不能重命名歌单？**
QQ 音乐接口目前不提供重命名，按钮会禁用并提示到手机 QQ 音乐里改；其他编辑功能正常。

**为什么音质按钮显示的不是我选的？**
歌曲本身没有那个档位时会自动降级，按钮显示实际档位，并提示「已自动降级为 … 播放」。音质小窗里也只列这首歌真实拥有的档位。

**歌手写了两个人为什么只按第一个分？**
筛选和分类按第一主唱歌手归类；发行时间取不到的歌曲归到「时间未知」。

**喜欢 / 收藏 / 订阅歌单为什么不能改？**
这些平台歌单是只读的，不能改名、删除或直接增删曲目；取消或恢复喜欢请用「喜欢管理」。

**播放栏的音效按钮为什么是灰的？**
QQ 音乐 / 网易云的音乐音效、环绕声、均衡器是各自客户端的私有功能，第三方播放器接不进来；可以用系统音量或外放设备调节。

**数据存在哪里？安全吗？**
默认在 `%LOCALAPPDATA%\MusicSorter\`，包括配置、分类结果、备份、操作记录和登录凭证。凭证和歌单数据只留在本机，不会上传到作者服务器；请勿把自己的 `credential.json`、`netease_cookie.txt` 或 CSV 发给别人。

**界面上的滚动条去哪了？**
表格和列表的滚动条改为悬在视口内侧的细滑块：滚动、悬停右缘或拖动时出现，停 1.2 秒自动淡出，内容不足一屏时隐藏，不再顶出卡片边缘。

## 更新与反馈

- 每个版本改了什么见 [CHANGELOG.md](CHANGELOG.md)，历史版本在 [Releases](https://github.com/XMLRXXX/music-playlist-sorter/releases)。
- 遇到问题或有建议欢迎提 [Issue](https://github.com/XMLRXXX/music-playlist-sorter/issues)；参与代码请看 [CONTRIBUTING.md](CONTRIBUTING.md)。遇到安全问题请按 [SECURITY.md](SECURITY.md) 私下反馈。

## 开发与构建

从源码运行、测试、打包 Windows exe、项目结构与数据目录明细都整理在 [docs/DEV.md](docs/DEV.md)。

## License

[MIT](LICENSE)
