from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
    QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from . import theme
from .pages import LikesPage, PlaylistPage, SettingsPage, TaxonomyPage
from .widgets import SegmentedControl, hbox, make_label, vbox
from .wizard import WizardPage
from .workers import run_task
from .. import __version__
from ..config import PLATFORM_NAMES


class MainWindow(QMainWindow):
    def __init__(self, state, data_dir=None, parent=None):
        super().__init__(parent)
        self.state = state
        self._tasks = set()
        self.platform = "qq"
        self.setWindowTitle("MusicSorter · 歌单整理工作台")
        self.setWindowIcon(theme.app_icon())
        self.resize(1366, 840)
        self.setMinimumSize(1160, 720)

        root = QWidget()
        root.setObjectName("appRoot")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_sidebar())

        content = QWidget()
        content.setObjectName("appRoot")
        cl = QVBoxLayout(content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(self._build_topbar())
        self.stack = QStackedWidget()
        cl.addWidget(self.stack, 1)
        outer.addWidget(content, 1)

        self.wizard = WizardPage(state, self.platform)
        self.playlist_page = PlaylistPage(state, self.platform)
        self.likes_page = LikesPage(state, self.platform)
        self.taxonomy_page = TaxonomyPage(state, self.platform)
        self.settings_page = SettingsPage(state, self.platform)
        self.pages = {
            "wizard": self.wizard,
            "playlist": self.playlist_page,
            "likes": self.likes_page,
            "taxonomy": self.taxonomy_page,
            "settings": self.settings_page,
        }
        for page in self.pages.values():
            self.stack.addWidget(page)
        self.wizard.account_changed.connect(self._update_account_pill)
        self.wizard.navigate_page.connect(self.show_page)

        self.nav_buttons["wizard"].setChecked(True)
        self.stack.setCurrentWidget(self.wizard)
        self.refresh_account_async()

    # ---------------- 左侧边栏 ----------------
    def _build_sidebar(self) -> QFrame:
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(232)
        layout = QVBoxLayout(side)
        layout.setContentsMargins(14, 22, 14, 16)
        layout.setSpacing(4)

        brand = QHBoxLayout()
        brand.setContentsMargins(8, 0, 6, 0)
        brand.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(theme.app_icon().pixmap(38, 38))
        logo.setFixedSize(38, 38)
        brand.addWidget(logo)
        btext = QVBoxLayout()
        btext.setSpacing(1)
        btext.addWidget(make_label("MusicSorter", "brandTitle"))
        btext.addWidget(make_label("歌单整理工作台", "brandSub"))
        brand.addLayout(btext, 1)
        layout.addLayout(brand)
        layout.addSpacing(20)

        self.nav_buttons: dict[str, QPushButton] = {}
        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)

        def add_section(title: str):
            lbl = make_label(title, "tinyMuted")
            lbl.setContentsMargins(12, 8, 0, 3)
            layout.addWidget(lbl)

        def add_nav(key: str, text: str, glyph: str):
            btn = QPushButton(text)
            btn.setObjectName("navBtn")
            btn.setCheckable(True)
            btn.setFixedHeight(40)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setIcon(theme.make_icon(glyph, "#4a4a4f", 18))
            btn.setIconSize(QSize(18, 18))
            btn.toggled.connect(lambda checked, b=btn, g=glyph: b.setIcon(
                theme.make_icon(g, theme.ACCENT if checked else "#4a4a4f", 18)))
            btn.clicked.connect(lambda _=False, k=key: self.show_page(k))
            self._nav_group.addButton(btn)
            self.nav_buttons[key] = btn
            layout.addWidget(btn)

        add_section("整理")
        add_nav("wizard", "开始整理", "wizard")
        add_nav("playlist", "歌单管理", "playlist")
        add_nav("likes", "喜欢管理", "like")
        add_section("分类")
        add_nav("taxonomy", "分类与命名", "taxonomy")
        add_section("其他")
        add_nav("settings", "设置", "settings")
        layout.addStretch(1)
        footer = make_label(f"本地桌面应用 · 数据只存本机\n版本 {__version__}", "tinyMuted")
        footer.setContentsMargins(10, 0, 0, 0)
        layout.addWidget(footer)
        return side

    # ---------------- 顶栏 ----------------
    def _build_topbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("topBar")
        bar.setFixedHeight(56)
        l = hbox(bar, (28, 8, 28, 4), 10)
        hint = make_label("原生桌面窗口 · 不打开浏览器", "tinyMuted")
        l.addWidget(hint)
        l.addStretch(1)
        self.account_pill = QLabel("● 未登录")
        self.account_pill.setTextFormat(Qt.TextFormat.RichText)
        self.account_pill.setStyleSheet(
            f"background: {theme.SURFACE}; border: 1px solid {theme.BORDER}; border-radius: 15px; "
            f"padding: 6px 13px; font-size: 9pt; color: {theme.TEXT_SECONDARY};"
        )
        l.addWidget(self.account_pill)
        self.platform_seg = SegmentedControl([("qq", "QQ 音乐"), ("netease", "网易云音乐")])
        self.platform_seg.changed.connect(self._on_platform_changed)
        l.addWidget(self.platform_seg)
        ver = make_label(f"v{__version__}", "tinyMuted")
        ver.setContentsMargins(4, 0, 0, 0)
        l.addWidget(ver)
        return bar

    def show_page(self, key: str) -> None:
        page = self.pages.get(key)
        if page is None:
            return
        self.stack.setCurrentWidget(page)
        btn = self.nav_buttons.get(key)
        if btn and not btn.isChecked():
            btn.setChecked(True)
        if hasattr(page, "on_show"):
            page.on_show()
        self.refresh_account_async()

    def _on_platform_changed(self, key: str) -> None:
        if key == self.platform:
            return
        if self.wizard.is_busy():
            self.platform_seg.set_current(self.platform, emit=False)
            QMessageBox.information(self, "任务正在运行", "有任务正在进行（同步或核对），请等待完成或先停止，再切换平台。")
            return
        self.wizard.flush_schemes()
        self.platform = key
        self._set_account_pill({"logged_in": False, "account": "", "loading": True})
        self.wizard.set_platform(key)
        self.playlist_page.set_platform(key)
        self.likes_page.set_platform(key)
        self.taxonomy_page.set_platform(key)
        current = self.stack.currentWidget()
        if current is not self.wizard and hasattr(current, "on_show"):
            current.on_show()
        self.refresh_account_async()

    # ---------------- 账号状态 ----------------
    def refresh_account_async(self) -> None:
        platform = self.platform

        def work(_log):
            return self.state.platform(platform).status()

        def done(st):
            if platform == self.platform:
                self._update_account_pill(st or {})

        def failed(msg):
            if platform == self.platform:
                self._set_account_pill({"logged_in": False, "account": "", "error": msg})

        run_task(self, work, done, failed)

    def _set_account_pill(self, st: dict) -> None:
        if st.get("loading"):
            self.account_pill.setText(f"<span style='color:{theme.TEXT_TERTIARY}'>●</span> 正在检查登录状态…")
            return
        if st.get("logged_in"):
            acct = st.get("account") or f"{PLATFORM_NAMES.get(self.platform, '')} 账号"
            self.account_pill.setText(f"<span style='color:#34c759'>●</span> {acct}")
        else:
            self.account_pill.setText(f"<span style='color:{theme.TEXT_TERTIARY}'>●</span> 未登录")

    def _update_account_pill(self, st: dict) -> None:
        self._set_account_pill(st or {})

    def closeEvent(self, event) -> None:  # noqa: N802
        try:
            self.wizard.flush_schemes()
        except Exception:
            pass
        for provider in self.state.providers.values():
            try:
                provider.close()
            except Exception:
                pass
        super().closeEvent(event)
