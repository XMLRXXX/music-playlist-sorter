from __future__ import annotations

"""v2.2 离屏组件画廊：`music-sorter gui --gallery`。

集中展示 v2.2 的 token、按钮、分段控件、输入框、标签、指标卡、玻璃面板与图标集，
用于核对视觉一致性与离屏截图回归。
"""

import sys

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QMainWindow, QPushButton,
    QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from . import theme
from .widgets import (
    ElidedLabel, GlassPanel, SlidingPill, StatCard, TagChip, Toast, YearInput,
    danger_button, ghost_button, install_auto_hide_scrollbar, make_label, primary_button, secondary_button,
)


def _section(title: str, subtitle: str = "") -> QVBoxLayout:
    box = QVBoxLayout()
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(10)
    box.addWidget(make_label(title, "sectionTitle"))
    if subtitle:
        box.addWidget(make_label(subtitle, "muted", wrap=True))
    return box


def _row(*widgets, spacing: int = 10, stretch_end: bool = True) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(spacing)
    for w in widgets:
        row.addWidget(w)
    if stretch_end:
        row.addStretch(1)
    return row


class GalleryWindow(QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("MusicSorter v2.2 组件画廊")
        self.resize(1360, 860)
        self.setMinimumSize(1180, 760)
        root = QWidget()
        root.setObjectName("galleryRoot")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header = QFrame()
        header.setObjectName("galleryHeader")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(28, 20, 28, 16)
        hl.setSpacing(12)
        hl.addWidget(make_label("MusicSorter · v2.2 组件画廊", "pageTitle"))
        hl.addStretch(1)
        hl.addWidget(make_label("Apple 浅色 · 8pt 栅格 · 蓝 #0A84FF", "muted"))
        outer.addWidget(header)

        scroll = QScrollArea()
        install_auto_hide_scrollbar(scroll)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setObjectName("galleryScroll")
        content = QWidget()
        content.setObjectName("galleryContent")
        body = QVBoxLayout(content)
        body.setContentsMargins(28, 20, 28, 32)
        body.setSpacing(22)

        body.addLayout(self._tokens_section())
        body.addLayout(self._buttons_section())
        body.addLayout(self._inputs_section())
        body.addLayout(self._chips_section())
        body.addLayout(self._cards_section())
        body.addLayout(self._glass_section())
        body.addLayout(self._icons_section())
        body.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        self.status_toast = None
        QTimer.singleShot(350, self._show_toast)

    def _show_toast(self):
        self.status_toast = Toast.show_message(self, "组件画廊已就绪：Toast 3 秒后自动消失", "success")
        return self.status_toast

    def _tokens_section(self) -> QVBoxLayout:
        box = _section("1 · 颜色与字号", "BG / SIDEBAR / CARD / 文字三级 / 强调蓝 / 状态色")
        row = QHBoxLayout()
        row.setSpacing(10)
        swatches = [
            ("BG", theme.BG), ("SIDEBAR", theme.SIDEBAR_BG), ("CARD", theme.CARD),
            ("TEXT", theme.TEXT), ("TEXT 2", theme.TEXT_SECONDARY), ("TEXT 3", theme.TEXT_TERTIARY),
            ("ACCENT", theme.ACCENT), ("SUCCESS", theme.SUCCESS), ("WARNING", theme.WARNING),
            ("DANGER", theme.DANGER),
        ]
        for name, color in swatches:
            sw = QFrame()
            sw.setFixedSize(102, 64)
            sw.setStyleSheet(
                f"background: {color}; border: 1px solid {theme.BORDER}; border-radius: 10px;"
            )
            sw.setToolTip(f"{name} {color}")
            col = QVBoxLayout()
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(3)
            col.addWidget(sw)
            col.addWidget(make_label(name, "tinyMuted"))
            row.addLayout(col)
        row.addStretch(1)
        box.addLayout(row)

        type_row = QHBoxLayout()
        type_row.setSpacing(18)
        for text, size, weight in [
            ("页面标题 20pt", 20, 700), ("卡片标题 12pt", 12, 600),
            ("正文 10pt", 10, 400), ("辅助 9pt", 9, 400),
        ]:
            lbl = QLabel(text)
            lbl.setFont(theme.font(size, weight))
            lbl.setStyleSheet(f"color: {theme.TEXT}; background: transparent;")
            type_row.addWidget(lbl)
        type_row.addStretch(1)
        box.addLayout(type_row)
        return box

    def _buttons_section(self) -> QVBoxLayout:
        box = _section("2 · 按钮（RippleButton）", "主 / 次 / 幽灵 / 危险 / 禁用，点击出现 0.6s 涟漪；减少动效时退化为普通按钮")
        p = primary_button("开始整理")
        theme.apply_button_icon(p, "play")
        s = secondary_button("选择歌手…")
        theme.apply_button_icon(s, "music", theme.TEXT)
        g = ghost_button("清空")
        d = danger_button("删除歌单")
        theme.apply_button_icon(d, "trash")
        disabled = primary_button("下一步（未满足条件）")
        disabled.setEnabled(False)
        icon_only = secondary_button("")
        icon_only.setFixedSize(36, 36)
        icon_only.setIcon(theme.tabler_icon("search", theme.TEXT, 18))
        icon_only.setIconSize(QSize(18, 18))
        icon_only.setToolTip("搜索")
        box.addLayout(_row(p, s, g, d, disabled, icon_only))
        return box

    def _inputs_section(self) -> QVBoxLayout:
        box = _section("3 · 输入控件", "YearInput 104×36：清空=不限；1900–2100；非法红边")
        y1 = YearInput(); y1.setValue(2010)
        y2 = YearInput()
        y3 = YearInput(); y3.setText("1899")
        y4 = YearInput(); y4.setText("20")
        row = _row(y1, make_label("至", "muted"), y2, y3, y4)
        box.addLayout(row)
        seg = SlidingPill([("genres", "流派"), ("artists", "歌手"), ("time", "上线时间")])
        seg.setFixedWidth(360)
        seg.changed.connect(lambda key: Toast.show_message(self, f"分段切换到：{key}", "info"))
        box.addLayout(_row(seg))
        elided = ElidedLabel("周杰伦 - 以父之名（超长歌名在窄窗口自动省略，悬停看完整名称）")
        elided.setFixedWidth(300)
        elided.setStyleSheet(f"font-size: {theme.fs(10)}; color: {theme.TEXT};")
        elided.setToolTip("周杰伦 - 以父之名（超长歌名在窄窗口自动省略，悬停看完整名称）")
        box.addWidget(elided)
        return box

    def _chips_section(self) -> QVBoxLayout:
        box = _section("4 · 标签与状态", "TagChip 胶囊；可删除；主分类加粗")
        chips = _row(
            TagChip("国风与民族 / 古风", "accent", removable=True, primary=True),
            TagChip("华语流行", "neutral"),
            TagChip("待复核 0.48", "warning"),
            TagChip("已迁移", "success"),
            TagChip("错误", "danger"),
            TagChip("+2", "neutral"),
        )
        box.addLayout(chips)
        return box

    def _cards_section(self) -> QVBoxLayout:
        box = _section("5 · 指标卡", "20pt 数字 + 9pt 标题/说明；强调蓝用于关键结论")
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(StatCard("导入歌曲", "888", "覆盖 17 个旧分类", accent=True), 1)
        row.addWidget(StatCard("多标签歌曲", "227", "25.6% 的歌曲进入多个候选", accent=False), 1)
        row.addWidget(StatCard("待复核", "57", "置信度 < 0.55，建议人工确认", accent=False), 1)
        box.addLayout(row)
        return box

    def _glass_section(self) -> QVBoxLayout:
        box = _section("6 · 玻璃面板（简化）", "半透明白底 + 1px 白描边 + 轻阴影；不做实时背景模糊")
        host = QFrame()
        host.setStyleSheet(
            "background: qlineargradient(x1:0, y1:0, x2:1, y2:1, "
            "stop:0 #dceeff, stop:0.55 #f3f0ff, stop:1 #e8f7f0); border-radius: 16px;"
        )
        hl = QHBoxLayout(host)
        hl.setContentsMargins(24, 24, 24, 24)
        panel = GlassPanel()
        panel.setMinimumHeight(108)
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(20, 16, 20, 16)
        pl.setSpacing(6)
        pl.addWidget(make_label("GlassPanel", "sectionTitle"))
        pl.addWidget(make_label("浮层/播放栏底衬可用；圆角 14px，背景透明度 84%。", "muted", wrap=True))
        hl.addWidget(panel, 1)
        box.addWidget(host)
        return box

    def _icons_section(self) -> QVBoxLayout:
        box = _section("7 · Tabler Icons (MIT)", "24px 线性图标资产，统一着色；已打包进 resources/icons/tabler")
        names = [
            "home", "playlist", "heart", "heart-filled", "star", "star-filled", "music", "search",
            "filter", "tags", "settings", "player-play", "player-pause", "player-track-next",
            "player-track-prev", "shuffle", "volume-2", "volume", "volume-off", "disc", "list-details",
            "sparkles", "wand", "edit", "trash", "plus", "x", "check", "chevron-down", "chevron-right",
            "chevron-left", "arrow-left", "arrow-right", "refresh", "info-circle", "alert-triangle",
            "message-circle", "file-music", "headphones", "microphone-2", "cloud-download", "external-link",
            "device-speaker", "lock", "arrows-sort",
        ]
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        for i, name in enumerate(names):
            cell = QVBoxLayout()
            cell.setSpacing(4)
            icon_label = QLabel()
            icon_label.setPixmap(theme.tabler_icon(name, theme.TEXT, 24).pixmap(24, 24))
            icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            icon_label.setStyleSheet("background: transparent;")
            caption = make_label(name, "tinyMuted")
            caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cell.addWidget(icon_label)
            cell.addWidget(caption)
            wrapper = QWidget()
            wrapper.setLayout(cell)
            grid.addWidget(wrapper, i // 11, i % 11)
        box.addLayout(grid)
        return box


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    app = QApplication.instance() or QApplication(argv[:1])
    theme.configure_typography()
    app.setFont(theme.font(10))
    app.setStyleSheet(theme.build_stylesheet())
    win = GalleryWindow()
    win.show()
    return int(app.exec())


if __name__ == "__main__":
    raise SystemExit(main())