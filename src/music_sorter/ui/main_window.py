from __future__ import annotations

import os
import sys
import threading

from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QPropertyAnimation, QRect, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QColor, QCursor, QKeySequence, QPainter, QPainterPath, QPen, QShortcut
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel, QMainWindow, QMenu, QMessageBox,
    QPushButton, QSizePolicy, QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget,
)

from . import theme
from .pages import LikesPage, PlaylistPage, SettingsPage, TaxonomyPage
from .player import LyricsPanel, PlayerBar, PlayerController, QueuePanel, load_last_platform
from .artist_page import ArtistPage
from .player_extras import DesktopLyricsWindow, MiniPlayerWindow, NowPlayingPage
from .widgets import AmbientBackground, SegmentedControl, hbox, make_label, vbox
from .wizard import WizardPage
from .workers import run_task
from .. import __version__
from ..artist_service import ArtistService
from ..config import PLATFORM_NAMES, load_config, save_config


_PAGE_TITLES = {
    "wizard": "开始整理",
    "playlist": "歌单管理",
    "likes": "喜欢管理",
    "taxonomy": "分类与命名",
    "settings": "设置",
    "nowplaying": "",
    "artist": "",
}

_NAV_ITEMS = (
    ("wizard", "开始整理", "sparkles", "wizard"),
    ("playlist", "歌单管理", "playlist", "playlist"),
    ("likes", "喜欢管理", "heart", "like"),
    ("taxonomy", "分类与命名", "tags", "taxonomy"),
    ("settings", "设置", "settings", "settings"),
)


def _force_exit_now() -> None:
    """关闭看门狗：事件循环 2.5 秒内仍未退出时强制结束进程。"""
    try:
        os._exit(0)
    except Exception:
        pass


class WindowControlButton(QPushButton):
    """自绘窗口控制按钮：最小化 / 最大化还原 / 关闭，细线矢量图标随主题和悬停变色。"""

    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self.kind = str(kind)
        self._maximized = False
        self.setObjectName("winCtrlClose" if self.kind == "close" else "winCtrlBtn")
        self.setFixedSize(36, 30)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._apply_tooltip()

    def _apply_tooltip(self) -> None:
        if self.kind == "min":
            self.setToolTip("最小化")
            self.setAccessibleName("最小化")
        elif self.kind == "max":
            self.setToolTip("还原" if self._maximized else "最大化")
            self.setAccessibleName("还原" if self._maximized else "最大化")
        else:
            self.setToolTip("关闭")
            self.setAccessibleName("关闭")

    def set_maximized(self, maximized: bool) -> None:
        self._maximized = bool(maximized)
        self._apply_tooltip()
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        hovered = self.underMouse()
        if self.kind == "close" and (hovered or self.isDown()):
            color = QColor("#FFFFFF")
        elif hovered or self.isDown():
            color = QColor(theme.TEXT)
        else:
            color = QColor(theme.TEXT_SECONDARY)
        pen = QPen(color, 1.25, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if self.kind == "min":
            painter.drawLine(QPoint(13, 15), QPoint(23, 15))
        elif self.kind == "max":
            if self._maximized:
                painter.drawRoundedRect(14.5, 11.5, 8.0, 7.4, 1.0, 1.0)
                path = QPainterPath()
                path.moveTo(12.4, 13.3)
                path.lineTo(12.4, 10.0)
                path.lineTo(20.0, 10.0)
                path.lineTo(20.0, 17.4)
                path.lineTo(17.5, 17.4)
                painter.drawPath(path)
            else:
                painter.drawRoundedRect(12.8, 10.4, 10.4, 9.2, 1.2, 1.2)
        else:
            painter.drawLine(QPoint(13, 11), QPoint(23, 19))
            painter.drawLine(QPoint(23, 11), QPoint(13, 19))
        painter.end()


class MainWindow(QMainWindow):
    def __init__(self, state, data_dir=None, parent=None):
        super().__init__(parent)
        self.state = state
        self._tasks = set()
        self._closing = False
        self._shutdown_done = False
        self._force_exit_on_close = False
        self.platform = load_last_platform(getattr(state, "data_dir", None)) or "qq"
        self._current_page = "wizard"
        self._now_return_page = "wizard"
        self._immersive = False
        self._outer_layout = None
        self._topbar = None
        self._tray = None
        self._tray_menu = None
        self._tray_play_action = None
        self._tray_lyrics_action = None
        self._tray_mini_action = None
        self._lyrics_overlay: DesktopLyricsWindow | None = None
        self._mini_window: MiniPlayerWindow | None = None
        self._app_shortcuts: list[QShortcut] = []
        self._hotkeys_registered = False
        self._restore_session_scheduled = False
        self._sidebar_collapsed = self._load_sidebar_collapsed()
        self._nav_toggle_buttons: dict[str, tuple[QPushButton, str, str]] = {}
        self.setWindowTitle("MusicSorter · 歌单整理工作台")
        self.setWindowIcon(theme.app_icon())
        # Windows 端保留原生窗口样式（阴影、贴靠、缩放、任务栏动画），通过 WM_NCCALCSIZE
        # 隐藏系统白色标题栏；其他平台用 Qt 无边框窗口。
        if not sys.platform.startswith("win"):
            self.setWindowFlags(
                Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint |
                Qt.WindowType.WindowMinimizeButtonHint | Qt.WindowType.WindowMaximizeButtonHint |
                Qt.WindowType.WindowCloseButtonHint
            )
        self.resize(1360, 860)
        self.setMinimumSize(1100, 740)
        self._nav_anim: QPropertyAnimation | None = None
        self._scheme_watch_connected = False
        self._titlebar_no_drag_widgets: list[QWidget] = []
        self._win_handle_ready = False
        self._build_ui()
        self._setup_player_extras()
        self._connect_system_theme_watch()
        self.refresh_account_async()
        QTimer.singleShot(0, self._restore_player_session)

    def _build_ui(self) -> None:
        """构建整窗界面；主题切换时可在保留数据状态的前提下重建一套新皮肤。"""
        root = AmbientBackground()
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        self._outer_layout = outer
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(12)
        outer.addWidget(self._build_sidebar())

        content = QWidget()
        content.setObjectName("contentRoot")
        self._content = content
        cl = QVBoxLayout(content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(10)
        self._topbar = self._build_topbar()
        cl.addWidget(self._topbar)
        self.stack = QStackedWidget()
        cl.addWidget(self.stack, 1)
        if getattr(self, "player", None) is None:
            self.player = PlayerController(self.state, self)
        else:
            # 主题换肤只换视图：沿用同一个播放器控制器和音频输出，避免中断正在播放的歌曲。
            if self.player.parent() is not self:
                self.player.setParent(self)
        if self.platform != "qq":
            self.player.platform = self.platform
        self.player_bar = PlayerBar(self.player)
        cl.addWidget(self.player_bar)
        outer.addWidget(content, 1)

        self.wizard = WizardPage(self.state, self.platform)
        self.playlist_page = PlaylistPage(self.state, self.platform)
        self.likes_page = LikesPage(self.state, self.platform)
        self.taxonomy_page = TaxonomyPage(self.state, self.platform)
        self.taxonomy_page.navigate_requested.connect(self.show_page)
        self.settings_page = SettingsPage(self.state, self.platform)
        self.now_playing_page = NowPlayingPage(self.player)
        self.artist_service = ArtistService(self.state)
        self.artist_page = ArtistPage(self.player, self.artist_service)
        self.pages = {
            "wizard": self.wizard,
            "playlist": self.playlist_page,
            "likes": self.likes_page,
            "taxonomy": self.taxonomy_page,
            "settings": self.settings_page,
            "nowplaying": self.now_playing_page,
            "artist": self.artist_page,
        }
        for page in self.pages.values():
            self.stack.addWidget(page)
        self.wizard.account_changed.connect(self._update_account_pill)
        self.wizard.navigate_page.connect(self.show_page)
        self.wizard.play_requested.connect(self._on_play_requested)
        self.playlist_page.play_requested.connect(self._on_play_requested)
        self.likes_page.play_requested.connect(self._on_play_requested)

        self.lyrics_panel = LyricsPanel(self.player, self._content)
        self.queue_panel = QueuePanel(self.player, self._content)
        self.lyrics_panel.closed.connect(lambda: self.player_bar.set_external_toggle("lyrics", False))
        self.queue_panel.closed.connect(lambda: self.player_bar.set_external_toggle("queue", False))
        self.player_bar.toggle_lyrics_requested.connect(self._toggle_lyrics_panel)
        self.player_bar.toggle_queue_requested.connect(self._toggle_queue_panel)
        self.player_bar.open_now_playing_requested.connect(self._open_now_playing)
        self.player_bar.mini_mode_requested.connect(self._toggle_mini_mode)
        self.now_playing_page.back_requested.connect(self._exit_now_playing)
        self.now_playing_page.immersive_requested.connect(self._set_immersive)
        self.now_playing_page.desktop_lyrics_requested.connect(self._toggle_desktop_lyrics)
        self.now_playing_page.mini_mode_requested.connect(self._toggle_mini_mode)
        self.now_playing_page.artist_requested.connect(self._open_artist_page)
        self.artist_page.back_requested.connect(self._exit_artist_page)
        self.player.vip_corrected.connect(self._on_vip_corrected)

        self.nav_buttons["wizard"].setChecked(True)
        self.stack.setCurrentWidget(self.wizard)
        self._current_page = "wizard"
        if self.platform != "qq":
            self.platform_seg.set_current(self.platform, emit=False)
            self.wizard.set_platform(self.platform)
            self.playlist_page.set_platform(self.platform)
            self.likes_page.set_platform(self.platform)
            self.taxonomy_page.set_platform(self.platform)
            # 仅恢复平台字段；不调用 set_platform，避免在 UI 构建阶段把待恢复的磁盘会话清空。
            self.player.platform = self.platform

    def _current_page_key(self) -> str:
        for key, page in getattr(self, "pages", {}).items():
            if self.stack.currentWidget() is page:
                return key
        return "wizard"

    def _toggle_theme(self) -> None:
        if hasattr(self, "wizard") and self.wizard.is_busy():
            QMessageBox.information(self, "任务正在运行", "有任务正在进行（同步或核对），请等待完成或先停止，再切换外观。")
            return
        next_mode = "dark" if theme.current_mode() == "light" else "light"
        try:
            from ..config import load_config, save_config
            cfg = load_config(self.state.data_dir)
            ui_cfg = cfg.get("ui") if isinstance(cfg.get("ui"), dict) else {}
            ui_cfg["theme"] = next_mode
            cfg["ui"] = ui_cfg
            save_config(cfg, self.state.data_dir)
        except Exception:
            pass
        self.apply_theme_preference(next_mode)

    def _connect_system_theme_watch(self) -> None:
        """外观为「跟随系统」时，系统深浅色切换后自动重建界面。"""
        if self._scheme_watch_connected:
            return
        try:
            from PySide6.QtGui import QGuiApplication
            QGuiApplication.styleHints().colorSchemeChanged.connect(self._on_system_color_scheme_changed)
            self._scheme_watch_connected = True
        except Exception:
            pass

    def _on_system_color_scheme_changed(self, *_args) -> None:
        if theme.preferred_mode() != "system":
            return
        if hasattr(self, "wizard") and self.wizard.is_busy():
            return
        QTimer.singleShot(0, lambda: self.apply_theme_preference("system"))

    def apply_theme_preference(self, pref: str) -> None:
        """应用 light / dark / system 外观并重建界面（外观偏好由调用方负责保存）。"""
        if hasattr(self, "wizard") and self.wizard.is_busy():
            QMessageBox.information(self, "任务正在运行", "有任务正在进行（同步或核对），请等待完成或先停止，再切换外观。")
            return
        theme.apply_theme(QApplication.instance(), pref)
        self._rebuild_ui_for_theme()

    def _rebuild_ui_for_theme(self) -> None:
        page = self._current_page_key()
        was_immersive = bool(self._immersive)
        lyrics_open = bool(getattr(self, "lyrics_panel", None) and self.lyrics_panel.isVisible())
        queue_open = bool(getattr(self, "queue_panel", None) and self.queue_panel.isVisible())
        overlay_visible = bool(self._lyrics_overlay is not None and self._lyrics_overlay.isVisible())
        mini_visible = bool(self._mini_window is not None and self._mini_window.isVisible())
        old_central = self.takeCentralWidget()
        try:
            self._teardown_player_extras()
        except Exception:
            pass
        try:
            self.wizard.shutdown()
        except Exception:
            pass
        # 关键：主题换肤只重建视图，不调用 self.player.shutdown()，
        # 复用同一个播放器/音频输出，正在播放的声音和进度不中断。
        self._build_ui()
        if old_central is not None:
            try:
                old_central.setParent(None)
                old_central.deleteLater()
                QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            except Exception:
                pass
        self._current_page = page
        self.show_page(page)
        self._setup_player_extras()
        self._apply_native_window_style()
        self.refresh_account_async()
        self._immersive = False
        if was_immersive and page == "nowplaying":
            self._set_immersive(True)
        if overlay_visible and self._lyrics_overlay is not None:
            self._lyrics_overlay.show_lyrics()
            self._sync_lyrics_overlay_state(True)
        if mini_visible and self._mini_window is not None:
            self.hide()
            self._mini_window.show_mini()
            self._refresh_tray_state()
        if lyrics_open or queue_open:
            QTimer.singleShot(0, lambda: self._restore_panels_after_theme(lyrics_open, queue_open))
        try:
            self.player.emit_ui_state()
        except Exception:
            pass

    def _restore_panels_after_theme(self, lyrics_open: bool, queue_open: bool) -> None:
        try:
            if lyrics_open and not self.lyrics_panel.isVisible():
                self._toggle_lyrics_panel()
            if queue_open and not self.queue_panel.isVisible():
                self._toggle_queue_panel()
        except Exception:
            pass

    # ---------------- 左侧边栏 ----------------
    def _load_sidebar_collapsed(self) -> bool:
        try:
            cfg = load_config(getattr(self.state, "data_dir", None))
            ui_cfg = cfg.get("ui") if isinstance(cfg.get("ui"), dict) else {}
            return bool(ui_cfg.get("sidebar_collapsed", False))
        except Exception:
            return False

    def _save_sidebar_collapsed(self, collapsed: bool) -> None:
        try:
            cfg = load_config(getattr(self.state, "data_dir", None))
            ui_cfg = cfg.get("ui") if isinstance(cfg.get("ui"), dict) else {}
            ui_cfg["sidebar_collapsed"] = bool(collapsed)
            cfg["ui"] = ui_cfg
            save_config(cfg, getattr(self.state, "data_dir", None))
        except Exception:
            pass

    def _build_sidebar(self) -> QFrame:
        side = QFrame()
        side.setObjectName("sidebar")
        self._sidebar = side
        side.setFixedWidth(76 if self._sidebar_collapsed else 256)
        layout = QVBoxLayout(side)
        layout.setContentsMargins(12 if self._sidebar_collapsed else 14, 16, 12 if self._sidebar_collapsed else 14, 14)
        layout.setSpacing(4)
        self._sidebar_layout = layout

        brand_wrap = QWidget()
        brand_wrap.setFixedHeight(44)
        brand = QHBoxLayout(brand_wrap)
        brand.setContentsMargins(8 if not self._sidebar_collapsed else 4, 2, 4, 0)
        brand.setSpacing(10)
        self._brand_row = brand
        logo = QLabel()
        logo.setPixmap(theme.app_icon().pixmap(36, 36))
        logo.setFixedSize(36, 36)
        brand.addWidget(logo)
        self._brand_text = QWidget()
        btext = QVBoxLayout(self._brand_text)
        btext.setContentsMargins(0, 0, 0, 0)
        btext.setSpacing(1)
        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(6)
        title_row.addWidget(make_label("MusicSorter", "brandTitle"))
        title_row.addWidget(make_label(f"v{__version__}", "brandTag"))
        title_row.addStretch(1)
        btext.addLayout(title_row)
        brand_sub = make_label("歌单整理工作台", "brandSub")
        brand_sub.setFixedHeight(16)
        btext.addWidget(brand_sub)
        brand.addWidget(self._brand_text, 1)
        if self._sidebar_collapsed:
            self._brand_text.hide()
        layout.addWidget(brand_wrap)
        layout.addSpacing(19)

        self.nav_buttons: dict[str, QPushButton] = {}
        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        nav_wrap = QWidget()
        nav_wrap.setObjectName("navWrap")
        self._nav_wrap = nav_wrap
        nav_layout = QVBoxLayout(nav_wrap)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(4)
        self._nav_indicator = QFrame(nav_wrap)
        self._nav_indicator.setObjectName("navIndicator")
        self._nav_indicator.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._nav_indicator.hide()

        def add_nav(key: str, text: str, tabler_name: str, _glyph: str):
            btn = QPushButton("" if self._sidebar_collapsed else text)
            btn.setObjectName("navPill")
            btn.setCheckable(True)
            btn.setFixedHeight(42)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setIcon(theme.tabler_icon(tabler_name, theme.TEXT_SECONDARY, 19))
            btn.setIconSize(QSize(19, 19))
            btn.setToolTip(text if self._sidebar_collapsed else "")
            if self._sidebar_collapsed:
                btn.setStyleSheet("")  # 由 QSS 动态属性控制居中
            btn.toggled.connect(lambda checked, b=btn, g=tabler_name: (
                b.setIcon(theme.tabler_icon(g, theme.ACCENT if checked else theme.TEXT_SECONDARY, 19)),
                self._move_nav_indicator(b) if checked else None))
            btn.clicked.connect(lambda _=False, k=key: self.show_page(k))
            self._nav_group.addButton(btn)
            self.nav_buttons[key] = btn
            self._nav_toggle_buttons[key] = (btn, text, tabler_name)
            nav_layout.addWidget(btn)

        for key, text, icon_name, glyph in _NAV_ITEMS:
            add_nav(key, text, icon_name, glyph)
        layout.addWidget(nav_wrap)
        layout.addStretch(1)
        self._sidebar_footer = make_label(f"本地桌面应用 · 数据只存本机\n版本 {__version__}", "tinyMuted")
        self._sidebar_footer.setContentsMargins(8, 0, 0, 0)
        if self._sidebar_collapsed:
            self._sidebar_footer.hide()
        layout.addWidget(self._sidebar_footer)
        self._apply_sidebar_collapsed_state()
        return side

    def _toggle_sidebar(self) -> None:
        self._set_sidebar_collapsed(not self._sidebar_collapsed)
        self._save_sidebar_collapsed(self._sidebar_collapsed)

    def _set_sidebar_collapsed(self, collapsed: bool) -> None:
        self._sidebar_collapsed = bool(collapsed)
        self._apply_sidebar_collapsed_state()

    def _apply_sidebar_collapsed_state(self) -> None:
        if not hasattr(self, "_sidebar"):
            return
        collapsed = bool(self._sidebar_collapsed)
        self._sidebar.setFixedWidth(76 if collapsed else 256)
        self._sidebar_layout.setContentsMargins(10 if collapsed else 14, 16, 10 if collapsed else 14, 14)
        self._brand_row.setContentsMargins(6 if collapsed else 8, 2, 4, 0)
        if hasattr(self, "_brand_text"):
            self._brand_text.setVisible(not collapsed)
        if hasattr(self, "_sidebar_footer"):
            self._sidebar_footer.setVisible(not collapsed)
        for key, (btn, text, icon_name) in getattr(self, "_nav_toggle_buttons", {}).items():
            btn.setText("" if collapsed else text)
            btn.setToolTip(text if collapsed else "")
            btn.setProperty("collapsed", collapsed)
            try:
                btn.style().unpolish(btn)
                btn.style().polish(btn)
            except Exception:
                pass
            checked = btn.isChecked()
            btn.setIcon(theme.tabler_icon(icon_name, theme.ACCENT if checked else theme.TEXT_SECONDARY, 19))
        if hasattr(self, "_sidebar_toggle"):
            self._sidebar_toggle.setIcon(theme.tabler_icon("chevron-right" if collapsed else "chevron-left", theme.TEXT_SECONDARY, 18))
            self._sidebar_toggle.setToolTip("展开侧栏" if collapsed else "折叠侧栏")
            self._sidebar_toggle.setAccessibleName("展开侧栏" if collapsed else "折叠侧栏")
        QTimer.singleShot(0, self._sync_nav_indicator)

    # ---------------- 顶栏 ----------------
    def _build_topbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("topBar")
        bar.setFixedHeight(56)
        l = hbox(bar, (14, 8, 12, 8), 10)
        self._sidebar_toggle = QPushButton()
        self._sidebar_toggle.setObjectName("topIconBtn")
        self._sidebar_toggle.setFixedSize(34, 34)
        self._sidebar_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sidebar_toggle.setIcon(theme.tabler_icon(
            "chevron-right" if self._sidebar_collapsed else "chevron-left", theme.TEXT_SECONDARY, 18))
        self._sidebar_toggle.setToolTip("展开侧栏" if self._sidebar_collapsed else "折叠侧栏")
        self._sidebar_toggle.setAccessibleName("展开侧栏" if self._sidebar_collapsed else "折叠侧栏")
        self._sidebar_toggle.clicked.connect(self._toggle_sidebar)
        l.addWidget(self._sidebar_toggle)
        self._topbar_title = make_label(_PAGE_TITLES.get(self._current_page, ""), "topbarTitle")
        l.addWidget(self._topbar_title)
        l.addStretch(1)
        self.account_wrap = QFrame()
        self.account_wrap.setObjectName("accountPill")
        self.account_wrap.setStyleSheet(
            f"QFrame#accountPill {{ background: {theme.SURFACE_ALT}; "
            f"border: 1px solid {theme.BORDER}; border-radius: 10px; }}"
        )
        al = QHBoxLayout(self.account_wrap)
        al.setContentsMargins(12, 4, 10, 4)
        al.setSpacing(6)
        self.account_pill = QLabel("● 未登录")
        self.account_pill.setTextFormat(Qt.TextFormat.RichText)
        self.account_pill.setStyleSheet(
            f"background: transparent; border: none; font-size: {theme.fs(9)}; color: {theme.TEXT_SECONDARY};"
        )
        self.account_vip_badge = QLabel("")
        self.account_vip_badge.setObjectName("accountVipBadge")
        self.account_vip_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.account_vip_badge.hide()
        al.addWidget(self.account_pill)
        al.addWidget(self.account_vip_badge)
        l.addWidget(self.account_wrap)
        self.platform_seg = SegmentedControl([("qq", "QQ 音乐"), ("netease", "网易云音乐")])
        self.platform_seg.setFixedWidth(216)
        self.platform_seg.setFixedHeight(34)
        self.platform_seg.changed.connect(self._on_platform_changed)
        self.platform_seg.set_current(self.platform, emit=False)
        l.addWidget(self.platform_seg)
        self.theme_btn = QPushButton("深色" if theme.current_mode() == "light" else "浅色")
        self.theme_btn.setObjectName("themeBtn")
        self.theme_btn.setFixedSize(58, 34)
        self.theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_btn.setToolTip("切换浅色 / 深色外观；跟随系统可在设置页选择")
        self.theme_btn.clicked.connect(self._toggle_theme)
        l.addWidget(self.theme_btn)
        self.min_btn = WindowControlButton("min", bar)
        self.max_btn = WindowControlButton("max", bar)
        self.close_btn = WindowControlButton("close", bar)
        self.min_btn.clicked.connect(self.showMinimized)
        self.max_btn.clicked.connect(self._toggle_maximize)
        self.close_btn.clicked.connect(self.close)
        controls = QWidget(bar)
        controls.setObjectName("windowControls")
        ctrl_layout = QHBoxLayout(controls)
        ctrl_layout.setContentsMargins(2, 0, 0, 0)
        ctrl_layout.setSpacing(2)
        ctrl_layout.addWidget(self.min_btn)
        ctrl_layout.addWidget(self.max_btn)
        ctrl_layout.addWidget(self.close_btn)
        l.addWidget(controls, 0, Qt.AlignmentFlag.AlignVCenter)
        self._window_controls = controls
        self._titlebar_no_drag_widgets = [
            self._sidebar_toggle, self.account_wrap, self.platform_seg, self.theme_btn,
            self.min_btn, self.max_btn, self.close_btn,
        ]
        self._update_window_controls()
        return bar

    def _toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def _update_window_controls(self) -> None:
        btn = getattr(self, "max_btn", None)
        if btn is not None:
            btn.set_maximized(self.isMaximized())

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self._update_window_controls()

    # ---------------- Windows 自绘标题栏（保留原生阴影/贴靠/缩放） ----------------
    def _win_dpr(self) -> float:
        try:
            return max(1.0, float(self.devicePixelRatioF() or 1.0))
        except Exception:
            return 1.0

    def _apply_native_window_style(self) -> None:
        """Windows：设置深色窗口边框与圆角偏好，避免无标题栏后系统仍画浅色描边。"""
        if not sys.platform.startswith("win"):
            return
        try:
            import ctypes
            hwnd = int(self.winId())
            dark = 1 if theme.current_mode() == "dark" else 0
            dwm = ctypes.windll.dwmapi
            dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), ctypes.c_uint(20),
                                      ctypes.byref(ctypes.c_int(dark)), ctypes.c_uint(4))
            try:
                pref = ctypes.c_int(2)  # DWMWCP_ROUND
                dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), ctypes.c_uint(33),
                                          ctypes.byref(pref), ctypes.c_uint(4))
            except Exception:
                pass
        except Exception:
            pass

    def _win_hit_test(self, hwnd: int) -> int:
        """WM_NCHITTEST：边缘缩放 + 顶部栏拖动/双击最大化，交互控件保持客户端响应。"""
        try:
            import ctypes
            user32 = ctypes.windll.user32
            pos = QCursor.pos()
            local = self.mapFromGlobal(pos)
            w, h = max(1, self.width()), max(1, self.height())
            maxed = bool(user32.IsZoomed(ctypes.c_void_p(hwnd)))
            border = 6
            if not maxed and not self.isFullScreen():
                left = local.x() < border
                right = local.x() >= w - border
                top = local.y() < border
                bottom = local.y() >= h - border
                if top and left:
                    return 13  # HTTOPLEFT
                if top and right:
                    return 14  # HTTOPRIGHT
                if bottom and left:
                    return 16  # HTBOTTOMLEFT
                if bottom and right:
                    return 17  # HTBOTTOMRIGHT
                if left:
                    return 10  # HTLEFT
                if right:
                    return 11  # HTRIGHT
                if top:
                    return 12  # HTTOP
                if bottom:
                    return 15  # HTBOTTOM
            # 顶部 74px（16px 外留白 + 58px 顶栏）作为可拖动标题区；按钮/胶囊/分段控件留给 Qt。
            if 0 <= local.y() < 74:
                for widget in getattr(self, "_titlebar_no_drag_widgets", []):
                    if widget is None:
                        continue
                    try:
                        if not widget.isVisible():
                            continue
                        origin = widget.mapToGlobal(QPoint(0, 0))
                        if QRect(origin, widget.size()).contains(pos):
                            return 1  # HTCLIENT
                    except Exception:
                        continue
                return 2  # HTCAPTION
            return 1  # HTCLIENT
        except Exception:
            return 1

    def _apply_max_min_info(self, hwnd: int, lparam: int) -> None:
        """WM_GETMINMAXINFO：最大化精确贴合当前显示器工作区，不遮任务栏、不留白边。"""
        if not lparam:
            return
        try:
            import ctypes
            from ctypes import wintypes

            class POINT(ctypes.Structure):
                _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

            class MINMAXINFO(ctypes.Structure):
                _fields_ = [
                    ("ptReserved", POINT), ("ptMaxSize", POINT), ("ptMaxPosition", POINT),
                    ("ptMinTrackSize", POINT), ("ptMaxTrackSize", POINT),
                ]

            class MONITORINFO(ctypes.Structure):
                _fields_ = [
                    ("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD),
                ]

            user32 = ctypes.windll.user32
            user32.MonitorFromWindow.restype = ctypes.c_void_p
            user32.MonitorFromWindow.argtypes = [ctypes.c_void_p, wintypes.DWORD]
            user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            mon = user32.MonitorFromWindow(ctypes.c_void_p(hwnd), 2)  # MONITOR_DEFAULTTONEAREST
            if not mon:
                return
            mi = MONITORINFO()
            mi.cbSize = ctypes.sizeof(MONITORINFO)
            if not user32.GetMonitorInfoW(ctypes.c_void_p(mon), ctypes.byref(mi)):
                return
            work, screen = mi.rcWork, mi.rcMonitor
            mmi = ctypes.cast(ctypes.c_void_p(lparam), ctypes.POINTER(MINMAXINFO)).contents
            mmi.ptMaxPosition.x = work.left - screen.left
            mmi.ptMaxPosition.y = work.top - screen.top
            mmi.ptMaxSize.x = work.right - work.left
            mmi.ptMaxSize.y = work.bottom - work.top
            dpr = self._win_dpr()
            mmi.ptMinTrackSize.x = max(1, int(round(self.minimumWidth() * dpr)))
            mmi.ptMinTrackSize.y = max(1, int(round(self.minimumHeight() * dpr)))
        except Exception:
            pass

    def nativeEvent(self, eventType, message):  # noqa: N802
        if sys.platform.startswith("win"):
            try:
                import ctypes
                from ctypes import wintypes
                addr = int(message)
                msg = ctypes.cast(ctypes.c_void_p(addr), ctypes.POINTER(wintypes.MSG)).contents
                hwnd = int(msg.hWnd) if msg.hWnd else int(self.winId())
                if msg.message == 0x0083 and msg.wParam:  # WM_NCCALCSIZE
                    return True, 0
                if msg.message == 0x0024:  # WM_GETMINMAXINFO
                    self._apply_max_min_info(hwnd, int(msg.lParam))
                    return True, 0
                if msg.message == 0x0084:  # WM_NCHITTEST
                    return True, self._win_hit_test(hwnd)
                if msg.message == 0x0312:  # WM_HOTKEY
                    self._handle_global_hotkey(int(msg.wParam))
                    return True, 0
            except Exception:
                pass
        return super().nativeEvent(eventType, message)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._win_handle_ready:
            self._win_handle_ready = True
            self._apply_native_window_style()
        self._register_global_hotkeys()
        if getattr(self, "_pending_lyrics_show", False) and self._lyrics_overlay is not None:
            self._pending_lyrics_show = False
            if self._lyrics_overlay.preference_enabled():
                self._lyrics_overlay.show_lyrics()
                self._sync_lyrics_overlay_state(True)
        QTimer.singleShot(0, self._sync_nav_indicator)

    def _sync_player_bar_visibility(self) -> None:
        """正在播放页已有独立播控条，底部播放栏只在普通页面和沉浸退出后显示。"""
        bar = getattr(self, "player_bar", None)
        if bar is None:
            return
        should_show = (not self._immersive) and self._current_page_key() not in ("nowplaying", "artist")
        # 主题切换会重建整套界面；新控件在首次布局前 isVisible() 仍为 False，
        # 必须显式 setVisible，否则“正在播放”页的重复播放条会在窗口显示时重新冒出来。
        bar.setVisible(bool(should_show))

    def show_page(self, key: str) -> None:
        page = self.pages.get(key)
        if page is None:
            return
        current_key = self._current_page_key()
        if key != current_key:
            current = self.pages.get(current_key)
            if current is not None and hasattr(current, "confirm_leave") and not current.confirm_leave(self):
                return
        if key != "nowplaying" and self._immersive:
            self._set_immersive(False)
        self.stack.setCurrentWidget(page)
        self._current_page = key
        self._sync_player_bar_visibility()
        if hasattr(self, "_topbar_title"):
            self._topbar_title.setText(_PAGE_TITLES.get(key, ""))
        btn = self.nav_buttons.get(key)
        if btn and not btn.isChecked():
            btn.setChecked(True)
        if btn:
            QTimer.singleShot(0, lambda b=btn: self._move_nav_indicator(b, animate=False))
        if hasattr(page, "on_show"):
            page.on_show()
        self.refresh_account_async()

    def _move_nav_indicator(self, button: QPushButton, animate: bool = True) -> None:
        """侧边栏选中胶囊平滑滑动到当前导航按钮。"""
        if not hasattr(self, "_nav_indicator") or button is None:
            return
        wrap_w = self._nav_wrap.width()
        if wrap_w <= 1:
            QTimer.singleShot(0, lambda: self._move_nav_indicator(button, animate=False))
            return
        target = QRect(0, button.y(), wrap_w, button.height())
        if not self._nav_indicator.isVisible():
            self._nav_indicator.setGeometry(target)
            self._nav_indicator.show()
            self._nav_indicator.lower()
            return
        if self._nav_anim is not None:
            try:
                self._nav_anim.stop()
            except Exception:
                pass
        if animate and not getattr(theme, "REDUCE_MOTION", False):
            anim = QPropertyAnimation(self._nav_indicator, b"geometry", self)
            anim.setDuration(int(getattr(theme, "ANIM_PILL_MS", 180)))
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.setStartValue(self._nav_indicator.geometry())
            anim.setEndValue(target)
            anim.start()
            self._nav_anim = anim
        else:
            self._nav_indicator.setGeometry(target)
        self._nav_indicator.lower()

    def _sync_nav_indicator(self) -> None:
        btn = next((b for b in self.nav_buttons.values() if b.isChecked()), None)
        self._move_nav_indicator(btn, animate=False)

    def _on_platform_changed(self, key: str) -> None:
        if key == self.platform:
            return
        if hasattr(self, "taxonomy_page") and self.taxonomy_page is not None:
            if not self.taxonomy_page.confirm_leave(self):
                self.platform_seg.set_current(self.platform, emit=False)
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
        self.settings_page.platform = key
        self.lyrics_panel.hide()
        self.queue_panel.hide()
        self.player_bar.set_external_toggle("lyrics", False)
        self.player_bar.set_external_toggle("queue", False)
        self.player.set_platform(key)
        if self._immersive:
            self._set_immersive(False)
        if self._current_page == "nowplaying":
            self.show_page(self._now_return_page or "wizard")
            self._now_return_page = "wizard"
        elif self._current_page == "artist":
            self.artist_service.clear_cache(self.platform)
            self.artist_page._token += 1
            self.show_page("nowplaying" if self.player.queue else "wizard")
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

    def _set_account_vip_badge(self, vip_value, logged: bool) -> None:
        """顶栏会员徽标：会员橙色 VIP，非会员灰色非会员，未知/未登录不显示。"""
        if not logged or vip_value is None:
            self.account_vip_badge.hide()
            self.account_vip_badge.setText("")
            tip = ""
        elif bool(vip_value):
            tip = "当前账号：会员，可完整播放会员歌曲"
            self.account_vip_badge.setText("VIP")
            self.account_vip_badge.setStyleSheet(
                f"background: {theme.WARNING_SOFT}; color: {theme.WARNING}; border: 1px solid {theme.WARNING}; "
                f"border-radius: 8px; padding: 1px 7px; font-size: {theme.fs(8)}; font-weight: 700;"
            )
            self.account_vip_badge.show()
        else:
            tip = "当前账号：非会员，仅可试听会员歌曲"
            self.account_vip_badge.setText("非会员")
            self.account_vip_badge.setStyleSheet(
                f"background: transparent; color: {theme.TEXT_TERTIARY}; border: 1px solid {theme.BORDER_STRONG}; "
                f"border-radius: 8px; padding: 1px 7px; font-size: {theme.fs(8)}; font-weight: 700;"
            )
            self.account_vip_badge.show()
        for widget in (self.account_wrap, self.account_pill, self.account_vip_badge):
            widget.setToolTip(tip)

    def _set_account_pill(self, st: dict) -> None:
        if st.get("loading"):
            self.account_pill.setText(f"<span style='color:{theme.TEXT_TERTIARY}'>●</span> 正在检查登录状态…")
            self._set_account_vip_badge(None, False)
            return
        if st.get("risk_cooldown"):
            info = st.get("risk") or {}
            hours = float(info.get("remaining_hours") or 0)
            acct = st.get("account") or "网易云"
            self.account_pill.setText(
                f"<span style='color:{theme.WARNING}'>●</span> {acct} · 风控冷却中（约剩 {hours:.1f} 小时）"
            )
            self._set_account_vip_badge(st.get("vip"), bool(st.get("logged_in")))
            return
        if st.get("logged_in"):
            acct = st.get("account") or f"{PLATFORM_NAMES.get(self.platform, '')} 账号"
            if st.get("pending_profile"):
                acct = f"{acct} · 资料刷新中"
            self.account_pill.setText(f"<span style='color:#34c759'>●</span> {acct}")
            self._set_account_vip_badge(st.get("vip"), True)
        else:
            self.account_pill.setText(f"<span style='color:{theme.TEXT_TERTIARY}'>●</span> 未登录")
            self._set_account_vip_badge(None, False)

    def _update_account_pill(self, st: dict) -> None:
        self._set_account_pill(st or {})

    def _on_vip_corrected(self, platform: str, _is_vip: bool) -> None:
        """播放到试听片段后，立即把顶栏与登录卡片的会员状态刷新为非会员。"""
        if platform != self.platform:
            return
        self.refresh_account_async()
        try:
            self.wizard._refresh_status_async()
        except Exception:
            pass

    # ---------------- 播放栏 ----------------
    def _on_play_requested(self, platform: str, rows, index: int, liked_all: bool) -> None:
        if platform != self.platform:
            return
        self.player.play_queue(platform, rows, index, liked_all=liked_all)

    def _place_panels(self) -> None:
        content = getattr(self, "_content", None)
        if content is None:
            return
        bar_h = self.player_bar.height() if hasattr(self, "player_bar") else 92
        for panel in (getattr(self, "lyrics_panel", None), getattr(self, "queue_panel", None)):
            if panel is None:
                continue
            x = max(8, content.width() - panel.width() - 18)
            y = max(8, content.height() - bar_h - panel.height() - 12)
            panel.move(x, y)

    def _toggle_lyrics_panel(self) -> None:
        show = not self.lyrics_panel.isVisible()
        if show:
            self.queue_panel.hide()
            self.player_bar.set_external_toggle("queue", False)
            self._place_panels()
            self.lyrics_panel.show()
            self.lyrics_panel.raise_()
        else:
            self.lyrics_panel.hide()
        self.player_bar.set_external_toggle("lyrics", show)

    def _toggle_queue_panel(self) -> None:
        show = not self.queue_panel.isVisible()
        if show:
            self.lyrics_panel.hide()
            self.player_bar.set_external_toggle("lyrics", False)
            self._place_panels()
            self.queue_panel.show()
            self.queue_panel.raise_()
        else:
            self.queue_panel.hide()
        self.player_bar.set_external_toggle("queue", show)

    # ---------------- 正在播放 / 沉浸 / 迷你 / 桌面歌词 ----------------
    def _open_now_playing(self) -> None:
        current = self._current_page_key()
        if current != "nowplaying":
            self._now_return_page = current
        self.lyrics_panel.hide()
        self.queue_panel.hide()
        self.player_bar.set_external_toggle("lyrics", False)
        self.player_bar.set_external_toggle("queue", False)
        self.show_page("nowplaying")
        self.now_playing_page.on_show()

    def _open_artist_page(self, platform: str, artist_name: str) -> None:
        current = self._current_page_key()
        if current != "artist":
            self._artist_return_page = current
        self.now_playing_page._stop_ambient()
        self.show_page("artist")
        account = self.artist_service.account_key(platform) if platform else ""
        self.artist_page.open_artist(platform, artist_name, account=account)

    def _exit_artist_page(self) -> None:
        target = self._artist_return_page or "nowplaying"
        if target == "artist":
            target = "nowplaying"
        self._artist_return_page = "nowplaying"
        self.show_page(target)
        if target == "nowplaying":
            self.now_playing_page.on_show()

    def _exit_now_playing(self) -> None:
        if self._immersive:
            self._set_immersive(False)
        target = self._now_return_page or "wizard"
        if target == "nowplaying":
            target = "wizard"
        self._now_return_page = "wizard"
        self.show_page(target)

    def _handle_escape(self) -> None:
        if self._immersive:
            self._set_immersive(False)
            return
        if self._current_page_key() == "nowplaying":
            self._exit_now_playing()

    def _set_immersive(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self._immersive:
            self.now_playing_page.set_immersive_state(enabled)
            self._sync_player_bar_visibility()
            return
        self._immersive = enabled
        if self._immersive:
            self.lyrics_panel.hide()
            self.queue_panel.hide()
            self.player_bar.set_external_toggle("lyrics", False)
            self.player_bar.set_external_toggle("queue", False)
            self._sidebar.hide()
            if self._topbar is not None:
                self._topbar.hide()
            if self._outer_layout is not None:
                self._outer_layout.setContentsMargins(0, 0, 0, 0)
        else:
            self._sidebar.show()
            if self._topbar is not None:
                self._topbar.show()
            if self._outer_layout is not None:
                self._outer_layout.setContentsMargins(12, 12, 12, 12)
            self._apply_sidebar_collapsed_state()
        self._sync_player_bar_visibility()
        self.now_playing_page.set_immersive_state(self._immersive)

    def _setup_player_extras(self) -> None:
        self._tray_playing = False
        self._pending_lyrics_show = False
        self._lyrics_overlay = DesktopLyricsWindow(self.player, getattr(self.state, "data_dir", None))
        self._lyrics_overlay.visibilityChanged.connect(self._sync_lyrics_overlay_state)
        self._mini_window = MiniPlayerWindow(self.player)
        self._mini_window.restore_requested.connect(self._restore_from_mini)
        self.player.playback_changed.connect(self._on_playback_for_tray)
        self.player.track_changed.connect(self._refresh_tray_state)
        self._setup_tray()
        self._setup_app_shortcuts()
        if self._lyrics_overlay.preference_enabled():
            if self.isVisible():
                self._lyrics_overlay.show_lyrics()
            else:
                self._pending_lyrics_show = True
        self._sync_lyrics_overlay_state(self._lyrics_overlay.isVisible())
        self._refresh_tray_state()

    def _teardown_player_extras(self) -> None:
        self._unregister_global_hotkeys()
        for sc in self._app_shortcuts:
            try:
                sc.deleteLater()
            except Exception:
                pass
        self._app_shortcuts = []
        if self._tray is not None:
            try:
                self._tray.hide()
                self._tray.deleteLater()
            except Exception:
                pass
            self._tray = None
            self._tray_menu = None
            self._tray_play_action = None
            self._tray_lyrics_action = None
            self._tray_mini_action = None
        if self._mini_window is not None:
            try:
                self._mini_window.shutdown()
                self._mini_window.deleteLater()
            except Exception:
                pass
            self._mini_window = None
        if self._lyrics_overlay is not None:
            try:
                self._lyrics_overlay.shutdown()
                self._lyrics_overlay.deleteLater()
            except Exception:
                pass
            self._lyrics_overlay = None
        self._pending_lyrics_show = False

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(theme.app_icon(), self)
        tray.setToolTip("MusicSorter")
        menu = QMenu(self)
        act_show = menu.addAction("显示主窗口")
        act_show.triggered.connect(self._restore_main_window)
        self._tray_play_action = menu.addAction("播放")
        self._tray_play_action.triggered.connect(self.player.toggle_play)
        act_prev = menu.addAction("上一首")
        act_prev.triggered.connect(self.player.previous)
        act_next = menu.addAction("下一首")
        act_next.triggered.connect(self.player.next)
        menu.addSeparator()
        self._tray_mini_action = menu.addAction("迷你模式")
        self._tray_mini_action.triggered.connect(self._toggle_mini_mode)
        self._tray_lyrics_action = menu.addAction("桌面歌词")
        self._tray_lyrics_action.setCheckable(True)
        self._tray_lyrics_action.triggered.connect(self._set_desktop_lyrics_visible)
        menu.addSeparator()
        act_quit = menu.addAction("退出 MusicSorter")
        act_quit.triggered.connect(self._quit_from_tray)
        self._tray_menu = menu
        self._tray = tray
        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()

    def _setup_app_shortcuts(self) -> None:
        bindings = [
            ("Esc", self._handle_escape, Qt.ShortcutContext.WindowShortcut),
            ("Ctrl+Alt+Space", self.player.toggle_play, Qt.ShortcutContext.ApplicationShortcut),
            ("Ctrl+Alt+Left", self.player.previous, Qt.ShortcutContext.ApplicationShortcut),
            ("Ctrl+Alt+Right", self.player.next, Qt.ShortcutContext.ApplicationShortcut),
            ("Ctrl+Alt+L", self._toggle_desktop_lyrics, Qt.ShortcutContext.ApplicationShortcut),
            ("Ctrl+Alt+M", self._toggle_mini_mode, Qt.ShortcutContext.ApplicationShortcut),
        ]
        for seq, slot, context in bindings:
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(context)
            sc.activated.connect(slot)
            self._app_shortcuts.append(sc)

    def _on_playback_for_tray(self, playing: bool) -> None:
        self._tray_playing = bool(playing)
        self._refresh_tray_state()

    def _refresh_tray_state(self, *_args) -> None:
        if self._tray is None:
            return
        row = self.player.current_row() if self.player is not None else None
        if isinstance(row, dict) and row:
            title = str(row.get("歌名") or "未知歌曲")
            artist = str(row.get("歌手") or "")
            self._tray.setToolTip(f"MusicSorter · {title}" + (f" - {artist}" if artist else ""))
        else:
            self._tray.setToolTip("MusicSorter")
        if self._tray_play_action is not None:
            self._tray_play_action.setText("暂停" if getattr(self, "_tray_playing", False) else "播放")
        if self._tray_mini_action is not None:
            visible = bool(self._mini_window and self._mini_window.isVisible())
            self._tray_mini_action.setText("返回主窗口" if visible else "迷你模式")
        if self._tray_lyrics_action is not None:
            visible = bool(self._lyrics_overlay and self._lyrics_overlay.isVisible())
            self._tray_lyrics_action.setChecked(visible)

    def _on_tray_activated(self, reason) -> None:
        try:
            reasons = (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick)
            if reason in reasons:
                self._restore_main_window()
        except Exception:
            pass

    def _toggle_mini_mode(self) -> None:
        if self._mini_window is None:
            return
        if self._mini_window.isVisible():
            self._restore_from_mini()
            return
        if self._immersive:
            self._set_immersive(False)
        self.lyrics_panel.hide()
        self.queue_panel.hide()
        self.player_bar.set_external_toggle("lyrics", False)
        self.player_bar.set_external_toggle("queue", False)
        self.hide()
        self._mini_window.show_mini()
        self._refresh_tray_state()

    def _restore_from_mini(self) -> None:
        if self._mini_window is not None:
            self._mini_window.hide()
        self.bring_to_front()
        self._refresh_tray_state()

    def _restore_main_window(self) -> None:
        if self._mini_window is not None and self._mini_window.isVisible():
            self._mini_window.hide()
        self.bring_to_front()
        self._refresh_tray_state()

    def _toggle_desktop_lyrics(self) -> None:
        overlay = self._lyrics_overlay
        if overlay is None:
            return
        if overlay.isVisible():
            overlay.hide_lyrics()
        else:
            overlay.show_lyrics()
        self._sync_lyrics_overlay_state(overlay.isVisible())

    def open_desktop_lyrics_settings(self) -> None:
        overlay = self._lyrics_overlay
        if overlay is None:
            return
        overlay.open_settings_dialog()
        self._sync_lyrics_overlay_state(overlay.isVisible())

    def _set_desktop_lyrics_visible(self, visible: bool) -> None:
        overlay = self._lyrics_overlay
        if overlay is None:
            return
        if visible:
            overlay.show_lyrics()
        else:
            overlay.hide_lyrics()
        self._sync_lyrics_overlay_state(overlay.isVisible())

    def _sync_lyrics_overlay_state(self, visible: bool) -> None:
        if hasattr(self, "now_playing_page") and self.now_playing_page is not None:
            self.now_playing_page.set_desktop_lyrics_state(bool(visible))
        if self._tray_lyrics_action is not None:
            self._tray_lyrics_action.setChecked(bool(visible))

    def _restore_player_session(self) -> None:
        if self.player is None:
            return
        try:
            if self.player.restore_last_session():
                self._refresh_tray_state()
        except Exception:
            pass

    def _quit_from_tray(self) -> None:
        self.close()

    def _register_global_hotkeys(self) -> None:
        if self._hotkeys_registered or not sys.platform.startswith("win"):
            return
        try:
            import ctypes
            self._global_hotkey_hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            mods = 0x0002 | 0x0001 | 0x4000  # MOD_CONTROL | MOD_ALT | MOD_NOREPEAT
            mapping = {0x4D51: 0x20, 0x4D52: 0x25, 0x4D53: 0x27}  # 空格 / 左 / 右
            any_ok = False
            for hid, vk in mapping.items():
                try:
                    if user32.RegisterHotKey(self._global_hotkey_hwnd, hid, mods, vk):
                        any_ok = True
                except Exception:
                    pass
            self._hotkeys_registered = any_ok
        except Exception:
            pass

    def _unregister_global_hotkeys(self) -> None:
        if not self._hotkeys_registered or not sys.platform.startswith("win"):
            return
        try:
            import ctypes
            hwnd = getattr(self, "_global_hotkey_hwnd", int(self.winId()))
            for hid in (0x4D51, 0x4D52, 0x4D53):
                try:
                    ctypes.windll.user32.UnregisterHotKey(hwnd, hid)
                except Exception:
                    pass
        except Exception:
            pass
        self._hotkeys_registered = False

    def _handle_global_hotkey(self, hid: int) -> None:
        if hid == 0x4D51:
            self.player.toggle_play()
        elif hid == 0x4D52:
            self.player.previous()
        elif hid == 0x4D53:
            self.player.next()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        QTimer.singleShot(0, self._sync_nav_indicator)
        self._place_panels()

    def bring_to_front(self) -> None:
        """第二次启动时让已有窗口回到前台。"""
        try:
            if self.isMinimized():
                self.showNormal()
            else:
                self.show()
            self.raise_()
            self.activateWindow()
        except Exception:
            pass

    def _perform_shutdown(self) -> None:
        """幂等清理：关闭窗口和事件循环退出后都会调用。"""
        if self._shutdown_done:
            return
        self._shutdown_done = True
        try:
            self._teardown_player_extras()
        except Exception:
            pass
        for name in ("lyrics_panel", "queue_panel"):
            panel = getattr(self, name, None)
            if panel is not None:
                try:
                    panel.hide()
                except Exception:
                    pass
        try:
            if hasattr(self, "now_playing_page"):
                self.now_playing_page.shutdown()
            if hasattr(self, "artist_page"):
                self.artist_page.shutdown()
        except Exception:
            pass
        try:
            self.wizard.shutdown()
        except Exception:
            pass
        try:
            self.player.shutdown()
        except Exception:
            pass
        try:
            self.state.jobs.cancel()
        except Exception:
            pass
        for provider in getattr(self.state, "providers", {}).values():
            try:
                provider.close()
            except Exception:
                pass

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._closing:
            try:
                super().closeEvent(event)
            except Exception:
                event.accept()
            return
        if hasattr(self, "taxonomy_page") and self.taxonomy_page is not None:
            if not self.taxonomy_page.confirm_leave(self):
                event.ignore()
                return
        self._closing = True
        if getattr(self, "_force_exit_on_close", False):
            # 看门狗必须在清理动作之前启动：若 QtMultimedia/FFmpeg 析构阻塞在
            # closeEvent 内，事件循环定时器无法触发，独立线程才能兜底退出。
            try:
                watchdog = threading.Timer(2.5, _force_exit_now)
                watchdog.daemon = True
                watchdog.start()
            except Exception:
                pass
        self._perform_shutdown()
        try:
            super().closeEvent(event)
        except Exception:
            event.accept()
        if not event.isAccepted():
            self._closing = False
            return
        app = QApplication.instance()
        if app is not None:
            QTimer.singleShot(0, app.quit)
