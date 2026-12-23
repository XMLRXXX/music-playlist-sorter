<div align="center">
  <img src="build/icon.png" width="112" alt="MusicSorter 图标">
  <h1>MusicSorter 歌单整理</h1>
  <p>把 QQ 音乐 / 网易云音乐的「我喜欢的音乐」，按流派、歌手、上线时间整理成自己的歌单。</p>
  <p>同一个仓库提供 Windows 桌面版和 Android 手机版。</p>
  <p>
    <a href="https://github.com/XMLRXXX/music-playlist-sorter/releases/latest"><img src="https://img.shields.io/github/v/release/XMLRXXX/music-playlist-sorter?label=release" alt="release"></a>
    <a href="https://github.com/XMLRXXX/music-playlist-sorter/releases"><img src="https://img.shields.io/github/downloads/XMLRXXX/music-playlist-sorter/total?label=downloads" alt="downloads"></a>
    <img src="https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-0078D6" alt="Windows 10/11 x64">
    <img src="https://img.shields.io/badge/platform-Android%208%2B-3DDC84?logo=android&logoColor=white" alt="Android 8+">
    <a href="LICENSE"><img src="https://img.shields.io/github/license/XMLRXXX/music-playlist-sorter?label=license" alt="license"></a>
  </p>
  <p>
    <a href="https://github.com/XMLRXXX/music-playlist-sorter/releases/latest/download/MusicSorter.exe"><b>下载 Windows 桌面版</b></a>
    ·
    <a href="https://github.com/XMLRXXX/music-playlist-sorter/releases/latest/download/MusicSorter-Android-v0.5.41.apk"><b>下载 Android 手机版</b></a>
  </p>
</div>

> **TinyTools 系列**：[MusicSorter 歌单整理（桌面 / 安卓）](https://github.com/XMLRXXX/music-playlist-sorter) · [FrameToolbox 本地工具箱](https://github.com/XMLRXXX/frame-toolbox) · [FrameGrab 视频抽帧](https://github.com/XMLRXXX/frame-grab) · [ChatClean 对话清洗](https://github.com/XMLRXXX/chat-clean) · [PhoneRemote 手机遥控](https://github.com/XMLRXXX/phone-remote) · [旧版存档](https://github.com/XMLRXXX/tinytools-archive)

---

## 应用截图

<p align="center">
  <img src="docs/screenshot-main.png" width="410" alt="Windows 桌面版浅色主界面">
  <img src="docs/screenshot-dark.png" width="410" alt="Windows 桌面版深色主界面">
</p>
<p align="center">
  <img src="docs/android-home.png" width="170" alt="Android 手机版开始整理">
  <img src="docs/android-likes.png" width="170" alt="Android 手机版喜欢管理">
  <img src="docs/android-playlist.png" width="170" alt="Android 手机版歌单歌曲">
</p>

## 核心特性

- **双平台**：QQ 音乐 / 网易云音乐通用，Windows 桌面版与 Android 手机版共用同一套整理流程和分类词库。
- **自动分类**：默认 9 个大类、33 个小类，一首歌最多 3 个标签；支持按流派、歌手、上线时间组合筛选。
- **分类管理工作台**：桌面端可搜索、重命名、增删、上下移动分类，保存前预览影响并支持撤销；安卓端同步提供折叠、搜索、撤销与影响预览。
- **歌单管理与写入**：新建、合并、多选删除歌单，向已有歌单追加歌曲；写入前预览命中与待新增数量，可调批次与间隔并随时停止。
- **跨平台歌单搬家**：桌面端支持 QQ 音乐与网易云歌曲跨平台匹配、生成官方链接并只读核对缺失歌曲。
- **应用内播放**：支持标准 / HQ / SQ 音质选择与自动降级；桌面端提供完整播放页、桌面歌词、迷你模式与播放恢复，Android 端支持全屏播放器、播放队列与后台同时播放。
- **逐字歌词与歌手主页**：按平台读取逐字歌词，缺少逐字资源时自动回落逐行歌词；播放页可进入当前平台的在线歌手主页。
- **本地数据**：登录凭证、分类结果和备份只保存在本机，不上传到作者服务器。

## 快速开始

| 平台 | 文件 | 系统要求 |
|---|---|---|
| Windows 桌面版 | Release 附件 [`MusicSorter.exe`](https://github.com/XMLRXXX/music-playlist-sorter/releases/latest/download/MusicSorter.exe)（桌面版 2.9.3，绿色单文件，免安装） | Windows 10 / 11 64 位 |
| Android 手机版 | Release 附件 [`MusicSorter-Android-v0.5.41.apk`](https://github.com/XMLRXXX/music-playlist-sorter/releases/latest/download/MusicSorter-Android-v0.5.41.apk) | Android 8.0 及以上 |

下载时可同时下载 [`SHA256SUMS.txt`](https://github.com/XMLRXXX/music-playlist-sorter/releases/latest/download/SHA256SUMS.txt) 核对文件。

1. 下载并打开对应版本：Windows 双击 `MusicSorter.exe`（若 SmartScreen 提示，点「更多信息 → 仍要运行」）；Android 安装 APK，首次需允许「安装未知应用」。
2. 选择 QQ 音乐或网易云音乐并登录：Windows 在右上角选平台后手机扫码；Android 按 App 内提示操作（QQ 音乐支持免扫码登录，网易云支持手机号验证码或官方网页扫码）。
3. 在「开始整理」同步喜欢的音乐，按向导筛选歌曲、预览命中结果并写入歌单。

## 使用说明

1. **登录平台**：选择当前要整理的平台并完成登录；没有登录时桌面端也可以导入已有 CSV。
2. **同步我喜欢**：拉取最新喜欢的音乐与自建歌单；QQ 音乐会提示旧版失效占位歌曲的处理结果。
3. **分类与筛选**：按流派 / 歌手 / 上线时间筛选，右侧实时预览命中歌曲；分类不对可手动修改。
4. **命名歌单方案**：添加歌单方案或使用快捷模板，填写歌单名并选择新建 / 追加 / 跳过。
5. **预览并同步**：确认命中、已在歌单、待新增与预计总数后执行；完成后可核对数量并继续维护。

完整的双端操作步骤、功能细节、账号与接口注意事项见 **[docs/USAGE.md](docs/USAGE.md)**。

## 技术栈

- **桌面端**：Python + PySide6，Windows 10 / 11 x64 原生窗口
- **Android 端**：Android WebView + 本地 HTML / CSS / JavaScript
- **打包与发布**：PyInstaller 单文件 EXE、Android SDK 构建 APK、GitHub Actions 自动发布

## 开发与构建

源码、测试、项目结构，以及 Windows exe / Android APK 的构建方法见 [docs/DEV.md](docs/DEV.md)；安卓源码位于 [android/](android/)。每个版本的改动见 [CHANGELOG.md](CHANGELOG.md)，历史版本在 [Releases](https://github.com/XMLRXXX/music-playlist-sorter/releases)，问题反馈请提 [Issue](https://github.com/XMLRXXX/music-playlist-sorter/issues)。

## 免责声明

- 本项目为个人开发的非官方工具，与 QQ 音乐、网易云音乐及其关联公司无任何关联。
- 软件按「现状」提供，不保证接口长期可用、分类结果完全准确或写入操作不会出错；使用前请自行备份歌单与重要数据。
- 平台接口调整、风控、限流或账号异常可能导致登录 / 同步 / 写入失败或受限，请遵守平台服务条款并合理控制请求频率；因使用本工具造成的账号限制、数据丢失或其他损失，作者不承担责任。
- 请勿使用本工具处理他人账号数据或用于任何违法用途；登录凭证仅保存在本机，请妥善保管。

## License

[MIT](LICENSE)