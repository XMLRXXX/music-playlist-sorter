<div align="center">
  <img src="build/icon.png" width="112" alt="MusicSorter 图标">
  <h1>MusicSorter 歌单整理</h1>
  <p>把 QQ 音乐 / 网易云音乐的「我喜欢的音乐」，按流派、歌手、上线时间整理成自己的歌单，支持在线歌手主页、逐字歌词与应用内播放。<br>同一个仓库提供 Windows 桌面版和 Android 手机版。</p>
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
    <a href="https://github.com/XMLRXXX/music-playlist-sorter/releases/latest"><b>下载 Android 手机版</b></a>
  </p>
</div>

> **TinyTools 系列**：[MusicSorter 歌单整理（桌面 / 安卓）](https://github.com/XMLRXXX/music-playlist-sorter) · [FrameToolbox 本地工具箱](https://github.com/XMLRXXX/frame-toolbox) · [FrameGrab 视频抽帧](https://github.com/XMLRXXX/frame-grab) · [ChatClean 对话清洗](https://github.com/XMLRXXX/chat-clean) · [PhoneRemote 手机遥控](https://github.com/XMLRXXX/phone-remote) · [旧版存档](https://github.com/XMLRXXX/tinytools-archive)

<p align="center">
  <img src="docs/screenshot-main.png" width="410" alt="Windows 桌面版浅色主界面">
  <img src="docs/screenshot-dark.png" width="410" alt="Windows 桌面版深色主界面">
</p>
<p align="center">
  <img src="docs/android-home.png" width="170" alt="Android 手机版开始整理">
  <img src="docs/android-likes.png" width="170" alt="Android 手机版喜欢管理">
  <img src="docs/android-playlist.png" width="170" alt="Android 手机版歌单歌曲">
</p>

## 简介

MusicSorter 把「我喜欢的音乐」按流派、歌手、上线时间自动分类，再用六步向导生成、写入和核对歌单。

- **双平台**：支持 QQ 音乐 / 网易云音乐；Windows 桌面版和 Android 手机版共用同一套整理流程与分类词库。
- **在线歌手主页**：正在播放页点击歌手名进入当前登录平台的歌手主页，展示头像、简介、地区 / 粉丝 / 歌曲数 / 专辑数，以及热门歌曲、全部歌曲、专辑和专辑曲目；QQ 音乐与网易云音乐各自读取自己的资料，不跨平台拼接。
- **同系列视觉**：Windows 桌面版与 Android 端采用同一套 Liquid Glass 柔光玻璃视觉，支持浅色 / 深色 / 跟随系统，桌面端保留宽屏双栏、键鼠与右键效率。
- **自动分类**：默认 9 个大类、33 个小类，一首歌最多 3 个标签；可随时手动改分类、补分类。
- **分类管理工作台**：桌面端支持搜索大类 / 小类、双击重命名、右键新增 / 上移下移 / 删除、撤销与保存前影响预览，未保存离开会拦截提示；安卓端同步提供折叠、搜索、撤销与影响预览。
- **按条件挑歌**：按流派（大类 / 小类）、歌手、上线时间筛选，同类多选为「或」、不同类之间为「且」。
- **歌单管理**：新建、合并、多选删除歌单，向已有歌单追加歌曲；喜欢管理支持批量取消 / 恢复喜欢、筛选未分类并加入已有歌单。QQ 音乐同步时会自动把旧版「我喜欢的音乐」里的失效占位记录反查替换为当前可播放版本，并保留原有分类。
- **跨平台歌单搬家**：桌面端支持 QQ 音乐与网易云歌曲跨平台匹配、生成官方链接并只读核对缺失歌曲。
- **先预览再写入**：写入前查看命中与待新增数量，可调批次与间隔、随时停止；写完后可一键核对平台实际数量。
- **本地数据**：登录凭证、分类结果和备份只保存在本机，不上传到作者服务器。
- **应用内播放**：QQ 音乐与网易云音乐歌曲可直接在 App 内播放；安卓端点歌曲直接播放，右侧图标一键加入播放列表，底部播放栏可喜欢、查看播放列表，左右滑动歌名切换上一首 / 下一首，还可展开全屏播放器，支持唱片 / 歌词 / 播放队列横向切换、封面与歌词、进度拖动、随机播放与播放队列，并跟随手机深浅色自动切换；设置中可开启「与其他应用同时播放」。桌面端与安卓全屏播放器均支持标准 / HQ / SQ 音质选择与自动降级，桌面端另支持随机 / 顺序 / 单曲循环 / 列表循环四种播放模式、会员状态显示与评论；桌面端提供完整的正在播放页（封面、歌词、播放队列）、桌面歌词悬浮条（可自定义配色 / 透明度 / 自动隐藏）、迷你播放模式、沉浸模式悬浮退出、托盘菜单与快捷键，切换深浅色主题不会中断播放，并在重启后恢复上次播放的歌曲和进度（保持暂停，不自动出声）。
- **逐字歌词与歌词页**：网易云音乐与 QQ 音乐按平台读取逐字歌词，没有逐字资源时自动回落逐行歌词；歌词页支持点击任意歌词行跳转、纵向滚动与横向切页手势分离、手动滚动后暂停自动跟随并显示「回到当前歌词」，播放中约 4 秒后回到当前句。

## 下载与安装

| 平台 | 文件 | 系统要求 |
|---|---|---|
| Windows 桌面版 | Release 附件 `MusicSorter.exe`（桌面版 2.9.3，绿色单文件，免安装） | Windows 10 / 11 64 位 |
| Android 手机版 | Release 附件 `MusicSorter-Android-v0.5.41.apk` | Android 8.0 及以上 |

下载时可同时下载 `SHA256SUMS.txt` 核对文件。

**Windows**

1. 双击 `MusicSorter.exe` 直接打开，不用安装 Python。若 SmartScreen 提示「已保护你的电脑」，点「更多信息 → 仍要运行」。
2. 在「开始整理」第 1 步选择平台并扫码登录，然后按向导下一步操作。

**Android**

1. 把 APK 传到手机并安装，首次安装需允许「安装未知应用」。
2. 打开 App，按提示选择平台并登录：QQ 音乐支持免扫码登录（失败时可用二维码兜底）；网易云支持手机号验证码（4 位或 6 位）或 App 内官方网页扫码。
3. 右上角「使用说明」可随时打开六步操作说明和界面预览。

## 操作步骤

### Windows 桌面版

1. **登录平台**：右上角选择 QQ 音乐或网易云音乐，手机扫码登录。
2. **同步我喜欢**：点「拉取最新我喜欢」；没有登录也可以导入已有 CSV。
3. **分类与筛选**：勾选流派 / 歌手 / 上线时间，右侧实时预览命中歌曲；点击可试听，分类不对可点「改分类」。
4. **命名歌单方案**：添加歌单方案或使用快捷模板（按小类 / 按歌手 / 按时间段），填歌单名并选择新建 / 追加 / 跳过。
5. **预览并同步**：确认命中、已在歌单、待新增与预计总数后执行；可调批次和间隔，随时停止。
6. **核对与维护**：执行完核对数量；之后在「歌单管理」「喜欢管理」「分类与命名」继续调整。

### Android 手机版

1. **开始整理**：在「开始整理」选择 QQ 音乐 / 网易云音乐并登录。
2. **同步**：点「去同步喜欢歌曲」，同步喜欢的音乐与自建歌单；QQ 音乐会自动恢复旧版失效占位歌曲。
3. **分类与筛选**：按流派 / 歌手 / 年份筛选歌曲；可在全部 / 未分类 / 待复核之间切换并调整分类。
4. **方案与命名**：添加歌单方案、填写名称，选择新建 / 追加 / 跳过。
5. **预览与同步**：确认命中与待新增数量后开始写入；可查看进度并停止任务。
6. **核对与维护**：在「核对与维护」检查写入结果；「歌单」「喜欢」「分类」页可继续管理歌单、批量取消或恢复喜欢。歌单与喜欢列表点歌曲即可直接播放；点每首歌右侧的图标加入播放列表，点右侧三个点可多选后移动、移除或改分类。喜欢页右侧的细滚动条会随页面滑动同步位置。底部播放栏可喜欢歌曲、查看播放列表，左右滑动歌名切换上一首 / 下一首；点歌名或封面展开全屏播放器，可横向切换唱片 / 歌词 / 播放队列，在歌词页点任意歌词跳转，或在正在播放页点歌手名查看在线歌手主页。

## 注意事项

- 两个平台都通过非官方接口读取数据，平台调整接口或触发风控时可能登录 / 同步失败；失败原因会显示在提示或任务日志里。
- 在线播放依赖平台返回的播放地址，VIP / 付费、下架或地区受限的歌曲可能无法播放；歌曲缺少所选音质档位时桌面端会自动降级并显示实际档位。
- QQ 音乐接口暂不支持歌单重命名，请到手机 QQ 音乐修改；只读歌单不能改名或直接增删曲目，取消 / 恢复喜欢请用「喜欢管理」。
- Windows 数据默认在 `%LOCALAPPDATA%\MusicSorter\`，Android 数据保存在 App 本地目录；请勿把登录凭证、Cookie 或含个人歌单的 CSV 发给别人。

## 开发与构建

源码、测试、项目结构，以及 Windows exe / Android APK 的构建方法见 [docs/DEV.md](docs/DEV.md)；安卓源码位于 [android/](android/)。每个版本的改动见 [CHANGELOG.md](CHANGELOG.md)，历史版本在 [Releases](https://github.com/XMLRXXX/music-playlist-sorter/releases)，问题反馈请提 [Issue](https://github.com/XMLRXXX/music-playlist-sorter/issues)。

## 免责声明

- 本项目为个人开发的非官方工具，与 QQ 音乐、网易云音乐及其关联公司无任何关联。
- 软件按「现状」提供，不保证接口长期可用、分类结果完全准确或写入操作不会出错；使用前请自行备份歌单与重要数据。
- 平台接口调整、风控、限流或账号异常可能导致登录 / 同步 / 写入失败或受限，请遵守平台服务条款并合理控制请求频率；因使用本工具造成的账号限制、数据丢失或其他损失，作者不承担责任。
- 请勿使用本工具处理他人账号数据或用于任何违法用途；登录凭证仅保存在本机，请妥善保管。

## License

[MIT](LICENSE)