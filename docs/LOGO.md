# MusicSorter 品牌标志规范（C1「MS 音轨标」）

本文是桌面端、Android 端与文档/网页共用的图标母版规范。所有平台图标必须由 `packaging/make_icons.py` 从同一套参数生成，禁止各端单独拉伸、描边或改色。

## 1. 母版网格

| 项目 | 规范值 |
| --- | --- |
| 母版画布 | 512 × 512 px，1× 网格 |
| 外形 | 圆角方形（squircle），圆角半径 116（22.7%） |
| 背景 | 蓝色纵向渐变，顶部 `#2BA0FF` → 底部 `#0052D6`，左上柔光、右下轻微压暗 |
| 内描边 | 白色低透明度细描边（内缩 4，α64；最外沿内缩 1，α28），只做边缘高光，不加厚边框 |
| 标志字形 | 白色「MS」，描边宽度 48（16 px 模块 × 3），圆头圆角 |
| 字形安全框 | `x=76, y=145, w=360, h=222`，光学中心 `(256, 256)` |
| 字形阴影 | 颜色 `rgba(0,42,112)`，向下偏移 5，高斯模糊 7，透明度 0.42 |
| 单色层 | 透明底 + 纯白字形，不再加渐变/阴影，供 Android 主题图标使用 |

标志原字形绘制后先按像素边界裁切，再等比缩放并居中放进安全框；各端只能按平台遮罩改变外形（圆角方、圆形、自适应遮罩），不能单独移动字形或改变宽高比。

## 2. 颜色与尺寸

- 品牌蓝渐变：`#2BA0FF` → `#0052D6`。
- 标志前景：纯白 `#FFFFFF`。
- 桌面/启动图/安卓传统图标使用 512 母版直接缩放；Android 自适应前景把字形额外缩到 `ADAPTIVE_GLYPH_SCALE = 0.61`，保证字形落在 108dp 画布中央 66dp 安全直径内，并给厂商 72dp 可视遮罩留出呼吸感（显示后字形约占图标宽度 64%，不再贴边显挤）。
- 最小使用尺寸：完整图标建议不小于 24 px；16 / 24 px 仅用于 Windows 任务栏/资源管理器等系统强制小尺寸，由母版自动缩放，不单独简化改画。

## 3. 平台导出清单

| 用途 | 文件 | 尺寸/规格 |
| --- | --- | --- |
| 仓库/README 母版 | `build/icon.png` | 512 圆角方 |
| Windows 程序与窗口图标 | `src/music_sorter/resources/ui/app_icon.png` | 512 圆角方 |
| Windows 多尺寸 ICO | `packaging/MusicSorter.ico` | 16/24/32/48/64/128/256 |
| 启动画面源图 | `packaging/make_splash.py` | 读取 `build/icon.png` |
| Android 传统图标 | `mipmap-{mdpi,hdpi,xhdpi,xxhdpi,xxxhdpi}/ic_launcher.png` | 48/72/96/144/192 圆角方 |
| Android 圆形图标 | 同目录 `ic_launcher_round.png` | 48/72/96/144/192 圆形 |
| Android 自适应前景 | `drawable-xxxhdpi/ic_launcher_foreground.png` | 432 满版渐变 + 安全区字形 |
| Android 13+ 主题单色层 | `drawable-xxxhdpi/ic_launcher_monochrome.png` | 432 透明底白色字形 |
| Android 应用内品牌图 | `drawable-nodpi/ic_brand.png`、`assets/www/icon.png` | 256 圆角方 |

## 4. 禁止事项

- 不改变「MS」字形比例、笔画粗细与字间距；不重排、不裁切字形。
- 不替换渐变方向或品牌蓝，不把图标改成黑白/线框（主题单色层除外）。
- 不添加外框、描边、贴纸、水印、额外文字或圆角半径。
- 不把带背景的图标放在同色大面积蓝底上导致边缘消失；浅色/深色界面都使用同一母版图标。

## 5. 修改与验收

1. 只改 `packaging/make_icons.py` 顶部的母版常量，然后运行：
   ```bash
   python packaging/make_icons.py
   ```
2. 检查每张导出图尺寸与命名是否和上表一致；新增/删除平台时同步更新本文件和脚本。
3. 运行全量测试，并至少目检 512、192、96、48 px 以及 Android 单色层。
4. 旧版图标与方案归档在 `XMLRXXX/tinytools-archive`，大改版保留旧版，不覆盖旧文件。