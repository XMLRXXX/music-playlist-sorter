"""桌面端播放扩展：正在播放页、队列管理、桌面歌词与迷你播放器。"""
from __future__ import annotations

import math
import random
import time
from bisect import bisect_right
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction, QColor, QCursor, QFontMetrics, QGuiApplication, QKeySequence, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient, QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame,
    QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu,
    QMessageBox, QPushButton, QSizePolicy, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from . import theme
from .player import (
    CommentsDialog, ElidedLabel, PLAY_MODES, PLAY_MODE_LABELS, PLAY_MODE_ORDER, PlayModeButton,
    SeekSlider, _rounded_cover, format_time, normalize_play_mode,
)
from .lyrics_view import LyricListWidget, LyricsPayload, lines_from_entries
from .widgets import CleanCheckBox, install_auto_hide_scrollbar, make_label, secondary_button
from ..config import load_config, save_config
from ..quality import QUALITY_LABELS, normalize_quality


_TABLER = {
    "play": "player-play", "pause": "player-pause", "prev": "player-track-prev",
    "next": "player-track-next", "volume": "volume-2", "mute": "volume-off",
    "heart": "heart", "heart_filled": "heart-filled", "comment": "message-circle",
    "back": "arrow-left", "expand": "maximize", "restore": "minimize",
    "mini": "pip", "lock": "lock", "close": "close",
}


def _icon(kind: str, color: str = theme.TEXT_SECONDARY, size: int = 18):
    name = _TABLER.get(kind)
    if name == "close":
        return theme.make_icon("close", color, size)
    if name:
        return theme.tabler_icon(name, color, size)
    return theme.make_icon(kind, color, size)


def _icon_button(kind: str, tooltip: str, color: str = theme.TEXT_SECONDARY,
                 size: int = 32, icon_size: int = 17, obj: str = "npIconBtn") -> QPushButton:
    btn = QPushButton()
    btn.setObjectName(obj)
    btn.setFixedSize(size, size)
    btn.setIcon(_icon(kind, color, icon_size))
    btn.setIconSize(QSize(icon_size, icon_size))
    btn.setToolTip(tooltip)
    btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn


class CoverArt(QLabel):
    """固定尺寸的大封面，按窗口 DPR 生成圆角裁切图。"""

    def __init__(self, size: int = 228, radius: int = 22, parent=None):
        super().__init__(parent)
        self._size = int(size)
        self._radius = int(radius)
        self._source = QPixmap()
        self.setFixedSize(self._size, self._size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._refresh()

    def set_cover(self, pixmap) -> None:
        self._source = pixmap if isinstance(pixmap, QPixmap) else QPixmap()
        self._refresh()

    def _refresh(self) -> None:
        dpr = self.devicePixelRatioF() or 1.0
        if not self._source.isNull():
            self.setPixmap(_rounded_cover(self._source, self._size, self._radius, dpr))
            return
        self.setPixmap(_rounded_cover(None, self._size, self._radius, dpr))


class LyricsView(LyricListWidget):
    """正在播放页的大字号歌词列表：固定行高、逐字/逐行填充、平滑滚动跟随与点击跳转。"""

    def __init__(self, parent=None):
        super().__init__(
            parent,
            object_name="npLyricsList",
            base_pt=11,
            active_pt=14,
            min_height=38,
            vpad=11,
            margin=14,
            spacer=True,
            placeholder_height=120,
            placeholder_text="在歌单管理中双击歌曲即可播放并显示歌词",
        )


class NowPlayingPage(QWidget):
    """主区域的正在播放页：左封面信息 / 中歌词 / 右队列 + 底部播控。"""

    back_requested = Signal()
    immersive_requested = Signal(bool)
    desktop_lyrics_requested = Signal()
    mini_mode_requested = Signal()
    artist_requested = Signal(str, str)

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setObjectName("nowPlayingPage")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._meta: dict | None = None
        self._rowing = False
        self._playing = False
        self._loading = False
        self._seeking = False
        self._syncing_volume = False
        self._duration_ms = 0
        self._last_ms = 0
        self._backdrop = QPixmap()
        self._entries: list[tuple[int, str]] = []
        self._queue_rows: list[dict] = []
        self._queue_current = -1
        self._immersive = False
        self._lyrics_overlay_on = False
        self._comment_dialog: CommentsDialog | None = None
        self._mode_menu: QMenu | None = None
        self._shortcuts: list[QShortcut] = []
        self._ambient_rng = random.Random(20261222)
        self._ambient_h1 = 210.0
        self._ambient_h2 = 264.0
        self._ambient_from = (210.0, 264.0)
        self._ambient_to = (210.0, 264.0)
        self._ambient_start = 0.0
        self._ambient_next = 0.0
        self._ambient_anim_seconds = 1.8
        self._ambient_timer = QTimer(self)
        self._ambient_timer.setInterval(40)
        self._ambient_timer.timeout.connect(self._tick_ambient)
        self._build()
        self._connect()
        self._apply_initial_state()
        self._reset_ui()

    # ---------- 构建 ----------
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        self.back_btn = _icon_button("back", "返回 (Esc)")
        self.back_btn.clicked.connect(self.back_requested.emit)
        self.header_title = make_label("正在播放", "npHeaderTitle")
        self.quality_badge = make_label("标准", "npBadge")
        self.platform_badge = make_label("", "npBadge")
        self.platform_badge.hide()
        self.desktop_lyrics_btn = secondary_button("桌面歌词")
        self.desktop_lyrics_btn.setObjectName("npPillBtn")
        self.desktop_lyrics_btn.setCheckable(True)
        self.desktop_lyrics_btn.clicked.connect(self.desktop_lyrics_requested.emit)
        self.mini_btn = secondary_button("迷你模式")
        self.mini_btn.setObjectName("npPillBtn")
        self.mini_btn.clicked.connect(self.mini_mode_requested.emit)
        self.immersive_btn = secondary_button("沉浸模式")
        self.immersive_btn.setObjectName("npPillBtn")
        self.immersive_btn.clicked.connect(lambda: self.immersive_requested.emit(not self._immersive))
        for btn in (self.desktop_lyrics_btn, self.mini_btn, self.immersive_btn):
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setFixedHeight(32)
        header.addWidget(self.back_btn)
        header.addWidget(self.header_title)
        header.addWidget(self.quality_badge)
        header.addWidget(self.platform_badge)
        header.addStretch(1)
        header.addWidget(self.desktop_lyrics_btn)
        header.addWidget(self.mini_btn)
        header.addWidget(self.immersive_btn)
        root.addLayout(header)

        # 沉浸模式的常驻退出入口：独立悬浮在页内右上角，不依赖隐藏后的侧栏/顶栏。
        self.immersive_exit_btn = QPushButton("退出沉浸", self)
        self.immersive_exit_btn.setObjectName("npImmersiveExit")
        self.immersive_exit_btn.setIcon(_icon("restore", theme.TEXT, 16))
        self.immersive_exit_btn.setIconSize(QSize(16, 16))
        self.immersive_exit_btn.setToolTip("退出沉浸模式（Esc）")
        self.immersive_exit_btn.setAccessibleName("退出沉浸模式")
        self.immersive_exit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.immersive_exit_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.immersive_exit_btn.clicked.connect(lambda: self.immersive_requested.emit(False))
        self.immersive_exit_btn.hide()
        self._immersive_exit_effect = QGraphicsOpacityEffect(self.immersive_exit_btn)
        self._immersive_exit_effect.setOpacity(1.0)
        self.immersive_exit_btn.setGraphicsEffect(self._immersive_exit_effect)
        self.immersive_exit_btn.installEventFilter(self)
        self.immersive_hint = QLabel("已进入沉浸模式 · 按 Esc 或点上方按钮退出", self)
        self.immersive_hint.setObjectName("npImmersiveHint")
        self.immersive_hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.immersive_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.immersive_hint.hide()
        self._immersive_idle_timer = QTimer(self)
        self._immersive_idle_timer.setSingleShot(True)
        self._immersive_idle_timer.timeout.connect(self._dim_immersive_exit)
        self._immersive_hint_timer = QTimer(self)
        self._immersive_hint_timer.setSingleShot(True)
        self._immersive_hint_timer.timeout.connect(self.immersive_hint.hide)
        self.setMouseTracking(True)
        self.installEventFilter(self)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(14)
        body.addWidget(self._build_left_panel())
        body.addWidget(self._build_center_panel(), 1)
        body.addWidget(self._build_right_panel())
        root.addLayout(body, 1)
        root.addWidget(self._build_transport())

    def _build_left_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("npPanel")
        panel.setMinimumWidth(274)
        panel.setMaximumWidth(322)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(18, 20, 18, 18)
        layout.setSpacing(10)
        self.cover = CoverArt(228, 22)
        layout.addWidget(self.cover, 0, Qt.AlignmentFlag.AlignHCenter)
        self.badge_row = QHBoxLayout()
        self.badge_row.setContentsMargins(0, 0, 0, 0)
        self.badge_row.setSpacing(6)
        self.vip_badge = make_label("", "npBadge")
        self.trial_badge = make_label("试听片段", "npBadgeWarn")
        self.vip_badge.hide()
        self.trial_badge.hide()
        self.badge_row.addWidget(self.vip_badge)
        self.badge_row.addWidget(self.trial_badge)
        self.badge_row.addStretch(1)
        layout.addLayout(self.badge_row)
        self.title_label = QLabel("未在播放")
        self.title_label.setObjectName("npTrackTitle")
        self.title_label.setWordWrap(True)
        self.title_label.setMinimumWidth(0)
        self.title_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.title_label)
        self.artist_label = make_label("", "npTrackArtist")
        self.artist_label.setWordWrap(True)
        self.artist_label.setMinimumWidth(0)
        self.artist_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.artist_label.setToolTip("查看当前平台的歌手主页")
        self.artist_label.installEventFilter(self)
        layout.addWidget(self.artist_label)
        self.album_label = ElidedLabel("", mode=Qt.TextElideMode.ElideRight)
        self.album_label.setObjectName("npTrackAlbum")
        layout.addWidget(self.album_label)
        layout.addSpacing(2)
        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(8)
        self.like_btn = QPushButton("喜欢")
        self.like_btn.setObjectName("npActionBtn")
        self.like_btn.setIcon(_icon("heart", theme.TEXT_SECONDARY, 16))
        self.like_btn.setIconSize(QSize(16, 16))
        self.like_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.like_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.like_btn.setFixedHeight(34)
        self.comment_btn = QPushButton("评论")
        self.comment_btn.setObjectName("npActionBtn")
        self.comment_btn.setIcon(_icon("comment", theme.TEXT_SECONDARY, 16))
        self.comment_btn.setIconSize(QSize(16, 16))
        self.comment_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.comment_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.comment_btn.setFixedHeight(34)
        actions.addWidget(self.like_btn)
        actions.addWidget(self.comment_btn)
        actions.addStretch(1)
        layout.addLayout(actions)
        layout.addStretch(1)
        return panel

    def _build_center_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("npPanel")
        panel.setMinimumWidth(220)
        panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.addWidget(make_label("歌词", "npSectionTitle"))
        head.addStretch(1)
        self.lyrics_hint = make_label("点击歌词跳转", "tinyMuted")
        head.addWidget(self.lyrics_hint)
        layout.addLayout(head)
        self.lyrics_view = LyricsView()
        layout.addWidget(self.lyrics_view, 1)
        return panel

    def _build_right_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("npPanel")
        panel.setMinimumWidth(238)
        panel.setMaximumWidth(338)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 16, 14, 12)
        layout.setSpacing(8)
        head = QHBoxLayout()
        head.setContentsMargins(2, 0, 2, 0)
        head.setSpacing(6)
        head.addWidget(make_label("播放队列", "npSectionTitle"))
        self.queue_count = make_label("0 首", "tinyMuted")
        head.addWidget(self.queue_count)
        head.addStretch(1)
        self.clear_queue_btn = QPushButton("清空")
        self.clear_queue_btn.setObjectName("npSmallBtn")
        self.clear_queue_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.clear_queue_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_queue_btn.clicked.connect(self._clear_queue)
        head.addWidget(self.clear_queue_btn)
        layout.addLayout(head)

        tools = QHBoxLayout()
        tools.setContentsMargins(0, 0, 0, 0)
        tools.setSpacing(6)
        self.play_next_btn = QPushButton("下一首播放")
        self.play_next_btn.setObjectName("npSmallBtn")
        self.remove_btn = QPushButton("移除")
        self.remove_btn.setObjectName("npSmallBtn")
        for btn in (self.play_next_btn, self.remove_btn):
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setEnabled(False)
            tools.addWidget(btn)
        tools.addStretch(1)
        self.play_next_btn.clicked.connect(self._play_next_selected)
        self.remove_btn.clicked.connect(self._remove_selected)
        layout.addLayout(tools)

        self.queue_list = QListWidget()
        self.queue_list.setObjectName("npQueueList")
        install_auto_hide_scrollbar(self.queue_list)
        self.queue_list.setWordWrap(False)
        self.queue_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.queue_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.queue_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.queue_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.queue_list.customContextMenuRequested.connect(self._show_queue_menu)
        self.queue_list.itemDoubleClicked.connect(self._activate_queue_item)
        self.queue_list.itemActivated.connect(self._activate_queue_item)
        self.queue_list.itemSelectionChanged.connect(self._update_queue_actions)
        layout.addWidget(self.queue_list, 1)
        return panel

    def _build_transport(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("npTransport")
        layout = QVBoxLayout(bar)
        layout.setContentsMargins(18, 10, 18, 10)
        layout.setSpacing(6)
        prog = QHBoxLayout()
        prog.setContentsMargins(0, 0, 0, 0)
        prog.setSpacing(10)
        self.elapsed_label = QLabel("00:00")
        self.elapsed_label.setObjectName("npTimeLabel")
        self.elapsed_label.setFixedWidth(40)
        self.elapsed_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.seek_slider = SeekSlider()
        self.seek_slider.setObjectName("npSeekSlider")
        self.total_label = QLabel("00:00")
        self.total_label.setObjectName("npTimeLabel")
        self.total_label.setFixedWidth(40)
        self.total_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        prog.addWidget(self.elapsed_label)
        prog.addWidget(self.seek_slider, 1)
        prog.addWidget(self.total_label)
        layout.addLayout(prog)

        ctrl = QHBoxLayout()
        ctrl.setContentsMargins(0, 0, 0, 0)
        ctrl.setSpacing(10)
        self.mode_btn = PlayModeButton(_icon)
        self.prev_btn = _icon_button("prev", "上一首", size=38, icon_size=19)
        self.play_btn = QPushButton()
        self.play_btn.setObjectName("npPlayBtn")
        self.play_btn.setFixedSize(54, 54)
        self.play_btn.setIcon(_icon("play", theme.ON_ACCENT, 24))
        self.play_btn.setIconSize(QSize(24, 24))
        self.play_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next_btn = _icon_button("next", "下一首", size=38, icon_size=19)
        self.volume_btn = _icon_button("volume", "静音", size=34, icon_size=18)
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setObjectName("volumeSlider")
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setFixedWidth(96)
        self.volume_slider.setFixedHeight(20)
        self.volume_slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.volume_slider.setCursor(Qt.CursorShape.PointingHandCursor)
        ctrl.addStretch(1)
        ctrl.addWidget(self.mode_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        ctrl.addWidget(self.prev_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        ctrl.addWidget(self.play_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        ctrl.addWidget(self.next_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        ctrl.addSpacing(8)
        ctrl.addWidget(self.volume_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        ctrl.addWidget(self.volume_slider, 0, Qt.AlignmentFlag.AlignVCenter)
        ctrl.addStretch(1)
        layout.addLayout(ctrl)
        return bar

    # ---------- 信号连接 ----------
    def _connect(self) -> None:
        c = self.controller
        self.back_btn.clicked.connect(self.back_requested.emit)
        self.like_btn.clicked.connect(c.toggle_like)
        self.comment_btn.clicked.connect(self._open_comments)
        self.lyrics_view.seek_requested.connect(self._seek_to)
        self.mode_btn.clicked.connect(self._open_mode_menu)
        self.prev_btn.clicked.connect(c.previous)
        self.play_btn.clicked.connect(c.toggle_play)
        self.next_btn.clicked.connect(c.next)
        self.volume_btn.clicked.connect(c.toggle_mute)
        self.volume_slider.valueChanged.connect(self._on_volume_slider_changed)
        self.seek_slider.sliderPressed.connect(self._on_seek_pressed)
        self.seek_slider.sliderMoved.connect(self._on_seek_moved)
        self.seek_slider.sliderReleased.connect(self._on_seek_released)

        c.track_changed.connect(self._on_track_changed)
        c.playback_changed.connect(self._on_playback_changed)
        c.loading_changed.connect(self._on_loading)
        c.position_changed.connect(self._on_position)
        c.volume_changed.connect(self._on_volume_changed)
        c.quality_changed.connect(self._on_quality_changed)
        c.liked_changed.connect(self._on_liked_changed)
        c.comments_ready.connect(self._on_comments_ready)
        c.cover_changed.connect(self._on_cover)
        c.lyrics_loaded.connect(self._on_lyrics)
        c.queue_changed.connect(self._on_queue_changed)
        if hasattr(c, "play_mode_changed"):
            c.play_mode_changed.connect(self._on_play_mode_changed)
        elif hasattr(c, "shuffle_changed"):
            c.shuffle_changed.connect(lambda enabled: self._on_play_mode_changed("random" if enabled else "order"))

        shortcuts = [
            (Qt.Key.Key_Space, self._shortcut_toggle_play),
            (Qt.Key.Key_Left, lambda: self._nudge_seek(-5000)),
            (Qt.Key.Key_Right, lambda: self._nudge_seek(5000)),
            (Qt.Key.Key_Up, c.previous),
            (Qt.Key.Key_Down, c.next),
        ]
        for key, slot in shortcuts:
            sc = QShortcut(QKeySequence(key), self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(slot)
            self._shortcuts.append(sc)

    def _apply_initial_state(self) -> None:
        c = self.controller
        self._syncing_volume = True
        self.volume_slider.setValue(int(c.volume()))
        self._syncing_volume = False
        self._on_volume_changed(int(c.volume()))
        mode = getattr(c, "play_mode", None) or ("random" if bool(getattr(c, "shuffle", False)) else PLAY_MODE_ORDER)
        self.mode_btn.set_mode(normalize_play_mode(mode))
        q_mode = normalize_quality(getattr(c, "quality_mode", "standard"))
        self.quality_badge.setText(QUALITY_LABELS.get(q_mode, "标准"))

    def _reset_ui(self) -> None:
        self._meta = None
        self._rowing = False
        self._duration_ms = 0
        self._last_ms = 0
        self.title_label.setText("未在播放")
        self.platform_badge.hide()
        self.artist_label.setText("在歌单管理中双击歌曲开始播放")
        self.album_label.set_full_text("")
        self.vip_badge.hide()
        self.trial_badge.hide()
        self.cover.set_cover(None)
        self._backdrop = QPixmap()
        for btn in (self.like_btn, self.comment_btn, self.play_btn, self.prev_btn, self.next_btn, self.mode_btn):
            btn.setEnabled(False)
        self.comment_btn.setText("评论")
        self.like_btn.setText("喜欢")
        self.like_btn.setIcon(_icon("heart", theme.TEXT_SECONDARY, 16))
        self.comment_btn.setIcon(_icon("comment", theme.TEXT_SECONDARY, 16))
        self.lyrics_view.set_placeholder("在歌单管理中双击歌曲即可播放并显示歌词")
        self.seek_slider.setEnabled(False)
        self.seek_slider.blockSignals(True)
        self.seek_slider.setRange(0, 0)
        self.seek_slider.setValue(0)
        self.seek_slider.blockSignals(False)
        self.elapsed_label.setText("00:00")
        self.total_label.setText("00:00")
        self._playing = False
        self._refresh_play_button()
        self.update()

    # ---------- 背景 ----------
    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        bg = QColor(theme.WINDOW_BG)
        p.fillRect(self.rect(), bg)
        if not self._backdrop.isNull():
            scaled = self._backdrop.scaled(
                QSize(max(1, self.width()), max(1, int(self.height() * 0.9))),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            p.setOpacity(0.18)
            p.drawPixmap(QRect(0, 0, self.width(), self.height()), scaled)
            p.setOpacity(1.0)
        grad = QLinearGradient(0, 0, 0, max(1, self.height()))
        c0 = QColor(bg)
        c0.setAlpha(165)
        c1 = QColor(bg)
        c1.setAlpha(235)
        grad.setColorAt(0.0, c0)
        grad.setColorAt(1.0, c1)
        p.fillRect(self.rect(), grad)
        if self._meta is not None:
            dark = theme.current_mode() == "dark"
            t = time.monotonic()
            phase = t * 0.045
            w = max(1, self.width())
            h = max(1, self.height())
            orb_a = QColor.fromHslF((self._ambient_h1 % 360) / 360.0, 0.86,
                                    0.36 if dark else 0.72, 0.34 if dark else 0.26)
            orb_b = QColor.fromHslF((self._ambient_h2 % 360) / 360.0, 0.82,
                                    0.40 if dark else 0.68, 0.30 if dark else 0.24)
            g1 = QRadialGradient(w * (0.18 + 0.05 * math.sin(phase)), h * (0.10 + 0.04 * math.cos(phase * 0.8)),
                                 max(w, h) * 0.62)
            g1.setColorAt(0.0, orb_a)
            g1.setColorAt(1.0, QColor(orb_a.red(), orb_a.green(), orb_a.blue(), 0))
            p.fillRect(self.rect(), g1)
            g2 = QRadialGradient(w * (0.86 + 0.06 * math.cos(phase * 0.7)), h * (0.88 + 0.05 * math.sin(phase * 0.9)),
                                 max(w, h) * 0.58)
            g2.setColorAt(0.0, orb_b)
            g2.setColorAt(1.0, QColor(orb_b.red(), orb_b.green(), orb_b.blue(), 0))
            p.fillRect(self.rect(), g2)
        p.end()

    # ---------- 控制器信号 ----------
    def _on_track_changed(self, meta) -> None:
        if not isinstance(meta, dict):
            self._reset_ui()
            self._highlight_queue(-1)
            return
        self._meta = dict(meta)
        self._seed_ambient_from_track(self._meta)
        _plat = str(meta.get("platform") or (meta.get("row") or {}).get("_platform") or "")
        self.platform_badge.setText("QQ 音乐" if _plat == "qq" else ("网易云音乐" if _plat == "netease" else ""))
        self.platform_badge.setVisible(bool(_plat))
        self._rowing = True
        row = meta.get("row") or {}
        title = str(row.get("歌名") or "未知歌曲")
        artist = str(row.get("歌手") or "未知歌手")
        album = str(row.get("专辑") or "")
        self.title_label.setText(title)
        self.artist_label.setText(artist)
        self.album_label.set_full_text(f"专辑：{album}" if album else "")
        self.album_label.setToolTip(album)
        if meta.get("loading"):
            self.vip_badge.hide()
            self.trial_badge.hide()
            self.lyrics_view.set_placeholder("正在加载歌词…")
        elif meta.get("trial"):
            self.vip_badge.hide()
            self.trial_badge.show()
        elif meta.get("vip"):
            self.trial_badge.hide()
            self.vip_badge.setText("VIP")
            self.vip_badge.show()
        else:
            self.vip_badge.hide()
            self.trial_badge.hide()
        total = int(meta.get("total") or 0)
        has_queue = total > 0
        self.prev_btn.setEnabled(has_queue)
        self.next_btn.setEnabled(has_queue)
        self.mode_btn.setEnabled(has_queue)
        self.play_btn.setEnabled(has_queue and not bool(meta.get("loading")))
        self.like_btn.setEnabled(True)
        self.comment_btn.setEnabled(True)
        if meta.get("loading"):
            self._duration_ms = 0
            self.seek_slider.setEnabled(False)
            self.seek_slider.blockSignals(True)
            self.seek_slider.setRange(0, 0)
            self.seek_slider.setValue(0)
            self.seek_slider.blockSignals(False)
            self.elapsed_label.setText("00:00")
            self.total_label.setText("--:--")
        else:
            self._duration_ms = int(meta.get("duration_ms") or 0)
            self.seek_slider.setEnabled(self._duration_ms > 0)
            if self._duration_ms > 0:
                self.seek_slider.blockSignals(True)
                self.seek_slider.setRange(0, self._duration_ms)
                self.seek_slider.setValue(min(self._last_ms, self._duration_ms))
                self.seek_slider.blockSignals(False)
                self.total_label.setText(format_time(self._duration_ms))
        self._refresh_play_button()
        try:
            idx = int(meta.get("index"))
        except (TypeError, ValueError):
            idx = -1
        self._highlight_queue(idx)

    def _on_playback_changed(self, playing: bool) -> None:
        self._playing = bool(playing)
        self.lyrics_view.set_playing(self._playing)
        self._refresh_play_button()

    def _refresh_play_button(self) -> None:
        kind = "pause" if self._playing else "play"
        color = theme.ON_ACCENT if self.play_btn.isEnabled() else theme.TEXT_TERTIARY
        self.play_btn.setIcon(_icon(kind, color, 24))
        self.play_btn.setToolTip("暂停" if self._playing else "播放")

    def _on_loading(self, loading: bool) -> None:
        self._loading = bool(loading)
        if self._rowing:
            self.play_btn.setEnabled(not self._loading and bool(self._meta and int(self._meta.get("total") or 0) > 0))
            self._refresh_play_button()

    def _on_position(self, ms: int, total: int) -> None:
        try:
            ms_i = int(ms or 0)
            total_i = int(total or 0)
        except (TypeError, ValueError):
            ms_i, total_i = 0, 0
        self._last_ms = ms_i
        if total_i > 0:
            self._duration_ms = total_i
            self.seek_slider.setEnabled(True)
            if not self._seeking:
                self.seek_slider.blockSignals(True)
                if self.seek_slider.maximum() != total_i:
                    self.seek_slider.setRange(0, total_i)
                self.seek_slider.setValue(min(max(0, ms_i), total_i))
                self.seek_slider.blockSignals(False)
                self.elapsed_label.setText(format_time(min(max(0, ms_i), total_i)))
            self.total_label.setText(format_time(total_i))
        elif not self._seeking and not self._loading:
            self.elapsed_label.setText(format_time(ms_i))
        self.lyrics_view.set_position(ms_i)

    def _seek_to(self, ms: int) -> None:
        self._last_ms = max(0, int(ms))
        self.controller.seek(self._last_ms)
        self.lyrics_view.set_position(self._last_ms)
        if self.seek_slider.isEnabled():
            self.seek_slider.blockSignals(True)
            self.seek_slider.setValue(min(self._last_ms, self.seek_slider.maximum()))
            self.seek_slider.blockSignals(False)
        self.elapsed_label.setText(format_time(self._last_ms))

    def _nudge_seek(self, delta_ms: int) -> None:
        if self._duration_ms <= 0:
            return
        target = max(0, min(self._duration_ms, self._last_ms + int(delta_ms)))
        self._seek_to(target)

    def _shortcut_toggle_play(self) -> None:
        if self._rowing and self._meta and int(self._meta.get("total") or 0) > 0:
            self.controller.toggle_play()

    def _on_seek_pressed(self) -> None:
        self._seeking = True

    def _on_seek_moved(self, value: int) -> None:
        self.elapsed_label.setText(format_time(value))

    def _on_seek_released(self) -> None:
        self._seeking = False
        value = int(self.seek_slider.value())
        self._last_ms = value
        self.elapsed_label.setText(format_time(value))
        self.controller.seek(value)
        self.lyrics_view.set_position(value)

    def _on_volume_slider_changed(self, value: int) -> None:
        if self._syncing_volume:
            return
        self.controller.set_volume(int(value))

    def _on_volume_changed(self, value: int) -> None:
        self._syncing_volume = True
        self.volume_slider.blockSignals(True)
        self.volume_slider.setValue(int(value))
        self.volume_slider.blockSignals(False)
        self._syncing_volume = False
        self.volume_btn.setIcon(_icon("mute" if int(value) <= 0 else "volume", theme.TEXT_SECONDARY, 18))
        self.volume_btn.setToolTip("取消静音" if int(value) <= 0 else "静音")

    def _on_quality_changed(self, mode: str, actual: str) -> None:
        text = str(actual or "").strip() or QUALITY_LABELS.get(str(mode or ""), "标准")
        self.quality_badge.setText(text)

    def _on_liked_changed(self, liked: bool) -> None:
        self.like_btn.setText("已喜欢" if liked else "喜欢")
        self.like_btn.setIcon(_icon("heart_filled" if liked else "heart",
                                   theme.ACCENT if liked else theme.TEXT_SECONDARY, 16))
        self.like_btn.setToolTip("取消喜欢" if liked else "喜欢")

    def _on_comments_ready(self, payload) -> None:
        data = payload if isinstance(payload, dict) else {}
        display = str(data.get("display") or "").strip()
        loading = bool(data.get("loading"))
        if loading:
            self.comment_btn.setText("评论")
            self.comment_btn.setToolTip("正在读取评论数…")
        elif display:
            self.comment_btn.setText(f"评论 {display}")
            self.comment_btn.setToolTip(f"查看热门评论（{data.get('count', display)} 条）")
        else:
            self.comment_btn.setText("评论")
            self.comment_btn.setToolTip("查看热门评论")

    def _on_cover(self, pixmap) -> None:
        self.cover.set_cover(pixmap)
        self._backdrop = pixmap.copy() if isinstance(pixmap, QPixmap) and not pixmap.isNull() else QPixmap()
        self.update()

    def _on_lyrics(self, entries) -> None:
        lines = [line for line in lines_from_entries(entries) if str(line.get("text") or "").strip()]
        self._entries = [(int(line["t"]), str(line["text"])) for line in lines]
        if not self._entries:
            self.lyrics_view.set_entries([], "纯音乐或暂无歌词")
            return
        payload = entries if hasattr(entries, "lines") else LyricsPayload(self._entries, lines)
        self.lyrics_view.set_entries(payload)
        self.lyrics_view.set_position(self._last_ms)

    def _on_play_mode_changed(self, mode: str) -> None:
        self.mode_btn.set_mode(mode)

    def _open_comments(self) -> None:
        row = (self._meta or {}).get("row") if isinstance(self._meta, dict) else None
        if not isinstance(row, dict):
            return
        try:
            self._comment_dialog = CommentsDialog(self.controller, row, self)
            self._comment_dialog.show()
            self._comment_dialog.raise_()
        except Exception:
            pass

    def _open_mode_menu(self) -> None:
        menu = QMenu(self)
        current = normalize_play_mode(getattr(self.controller, "play_mode", PLAY_MODE_ORDER))
        for mode in PLAY_MODES:
            act = QAction(PLAY_MODE_LABELS.get(mode, mode), menu)
            act.setCheckable(True)
            act.setChecked(mode == current)
            act.triggered.connect(lambda _checked=False, m=mode: self.controller.set_play_mode(m))
            menu.addAction(act)
        self._mode_menu = menu
        pos = self.mode_btn.mapToGlobal(QPoint(0, -menu.sizeHint().height() - 6))
        menu.popup(pos)

    # ---------- 队列 ----------
    def _on_queue_changed(self, rows) -> None:
        self._queue_rows = [dict(r) for r in (rows or []) if isinstance(r, dict)]
        self.queue_count.setText(f"{len(self._queue_rows)} 首")
        self.queue_list.clear()
        if not self._queue_rows:
            item = QListWidgetItem("播放队列为空\n在歌单管理中双击歌曲开始播放")
            item.setForeground(QColor(theme.TEXT_TERTIARY))
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.queue_list.addItem(item)
            self._queue_current = -1
            self._update_queue_actions()
            return
        for i, r in enumerate(self._queue_rows):
            title = str(r.get("歌名") or "未知歌曲")
            artist = str(r.get("歌手") or "")
            _p = str(r.get("_platform") or r.get("sourcePlatform") or self.controller._row_platform(r) or "")
            _pname = "QQ" if _p == "qq" else ("网易云" if _p == "netease" else "")
            text = f"{i + 1:02d}  {title}" + (f" — {artist}" if artist else "") + (f"  [{_pname}]" if _pname else "")
            item = QListWidgetItem(text)
            tip = [title]
            if artist:
                tip.append(artist)
            if r.get("专辑"):
                tip.append(str(r.get("专辑")))
            item.setToolTip(" · ".join(tip))
            item.setData(Qt.ItemDataRole.UserRole, i)
            item.setSizeHint(QSize(200, 36))
            self.queue_list.addItem(item)
        idx = getattr(self.controller, "index", -1)
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            idx = -1
        self._queue_current = idx
        self._highlight_queue(idx, scroll=False)
        self._update_queue_actions()

    def _highlight_queue(self, index: int, scroll: bool = True) -> None:
        self._queue_current = int(index)
        if not self._queue_rows:
            return
        for i in range(self.queue_list.count()):
            item = self.queue_list.item(i)
            if item.data(Qt.ItemDataRole.UserRole) is None:
                continue
            if i == self._queue_current:
                item.setForeground(QColor(theme.ACCENT))
                item.setFont(theme.font(10, 700))
            else:
                item.setForeground(QColor(theme.TEXT))
                item.setFont(theme.font(10, 400))
        if scroll and 0 <= self._queue_current < self.queue_list.count():
            self.queue_list.scrollToItem(self.queue_list.item(self._queue_current),
                                         QAbstractItemView.ScrollHint.EnsureVisible)
        self._update_queue_actions()

    def _selected_queue_index(self) -> int:
        item = self.queue_list.currentItem()
        if item is None:
            return -1
        data = item.data(Qt.ItemDataRole.UserRole)
        return int(data) if isinstance(data, int) else -1

    def _update_queue_actions(self) -> None:
        idx = self._selected_queue_index() if hasattr(self, "queue_list") else -1
        has_rows = bool(self._queue_rows)
        has_sel = 0 <= idx < len(self._queue_rows)
        self.clear_queue_btn.setEnabled(has_rows)
        self.remove_btn.setEnabled(has_sel)
        self.play_next_btn.setEnabled(has_sel and idx != self._queue_current)

    def _activate_queue_item(self, item) -> None:
        if item is None:
            return
        idx = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(idx, int):
            self.controller.play_index(idx)

    def _play_next_selected(self) -> None:
        idx = self._selected_queue_index()
        if idx >= 0:
            self.controller.play_next(idx)

    def _remove_selected(self) -> None:
        idx = self._selected_queue_index()
        if idx >= 0:
            self.controller.remove_from_queue(idx)
            self.queue_list.setCurrentItem(None)
            self._update_queue_actions()

    def _clear_queue(self) -> None:
        if not self._queue_rows:
            return
        answer = QMessageBox.question(
            self, "清空播放队列", "确定清空播放队列吗？当前播放也会停止。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.controller.clear_queue()

    def _show_queue_menu(self, pos: QPoint) -> None:
        if not self._queue_rows:
            return
        item = self.queue_list.itemAt(pos)
        if item is not None:
            self.queue_list.setCurrentItem(item)
        idx = self._selected_queue_index()
        menu = QMenu(self)
        act_next = QAction("下一首播放", menu)
        act_next.setEnabled(0 <= idx < len(self._queue_rows) and idx != self._queue_current)
        act_next.triggered.connect(self._play_next_selected)
        act_remove = QAction("从队列移除", menu)
        act_remove.setEnabled(0 <= idx < len(self._queue_rows))
        act_remove.triggered.connect(self._remove_selected)
        act_clear = QAction("清空队列", menu)
        act_clear.triggered.connect(self._clear_queue)
        menu.addAction(act_next)
        menu.addAction(act_remove)
        menu.addSeparator()
        menu.addAction(act_clear)
        menu.exec(self.queue_list.viewport().mapToGlobal(pos))

    # ---------- 状态接口 ----------
    def set_immersive_state(self, enabled: bool) -> None:
        self._immersive = bool(enabled)
        self.immersive_btn.setText("退出沉浸" if self._immersive else "沉浸模式")
        self.immersive_btn.setIcon(_icon("restore" if self._immersive else "expand",
                                         theme.TEXT_SECONDARY, 16))
        self.immersive_btn.setIconSize(QSize(16, 16))
        self.immersive_btn.setVisible(not self._immersive)
        if self._immersive:
            self._place_immersive_overlay()
            self.immersive_exit_btn.show()
            self.immersive_exit_btn.raise_()
            self._wake_immersive_exit()
            self._show_immersive_hint()
        else:
            self._immersive_idle_timer.stop()
            self._immersive_hint_timer.stop()
            self.immersive_exit_btn.hide()
            self.immersive_hint.hide()

    def _show_immersive_hint(self) -> None:
        self.immersive_hint.adjustSize()
        self._place_immersive_overlay()
        self.immersive_hint.show()
        self.immersive_hint.raise_()
        self._immersive_hint_timer.start(3200)

    def _wake_immersive_exit(self) -> None:
        if not self._immersive:
            return
        self._immersive_exit_effect.setOpacity(1.0)
        self._immersive_idle_timer.start(3500)

    def _dim_immersive_exit(self) -> None:
        if self._immersive and self.immersive_exit_btn.isVisible():
            self._immersive_exit_effect.setOpacity(0.55)

    def _place_immersive_overlay(self) -> None:
        # 悬浮退出入口放在页头中间的留白区，避免盖住左右两侧按钮与队列“清空”。
        btn = getattr(self, "immersive_exit_btn", None)
        if btn is not None:
            btn.adjustSize()
            x = max(12, (self.width() - btn.width()) // 2)
            btn.move(x, 12)
        hint = getattr(self, "immersive_hint", None)
        if hint is not None:
            hint.adjustSize()
            hint.move(max(12, (self.width() - hint.width()) // 2), 54)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place_immersive_overlay()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self._wake_immersive_exit()
        super().mouseMoveEvent(event)

    def set_desktop_lyrics_state(self, enabled: bool) -> None:
        self._lyrics_overlay_on = bool(enabled)
        self.desktop_lyrics_btn.setChecked(self._lyrics_overlay_on)
        self.desktop_lyrics_btn.setText("桌面歌词 · 开" if self._lyrics_overlay_on else "桌面歌词")

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is getattr(self, "artist_label", None):
            if event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
                self._request_artist_page()
                return True
        if self._immersive and (obj is self or obj is getattr(self, "immersive_exit_btn", None)):
            if event.type() in (QEvent.Type.MouseMove, QEvent.Type.Enter, QEvent.Type.HoverMove, QEvent.Type.FocusIn):
                self._wake_immersive_exit()
        return super().eventFilter(obj, event)

    def _request_artist_page(self) -> None:
        if not self._meta:
            return
        row = self._meta.get("row") or {}
        artist = str(row.get("歌手") or "").strip()
        platform = str(self._meta.get("platform") or "").strip()
        if not artist:
            return
        self.artist_requested.emit(platform, artist)

    def _seed_ambient_from_track(self, meta: dict) -> None:
        row = meta.get("row") or {}
        text = f"{row.get('歌名', '')}|{row.get('歌手', '')}"
        h = 2166136261
        for ch in text:
            h ^= ord(ch)
            h = (h * 16777619) & 0xFFFFFFFF
        h1 = float(h % 360)
        h2 = float((h1 + 52 + (h % 47)) % 360)
        self._ambient_h1, self._ambient_h2 = h1, h2
        self._ambient_from = (h1, h2)
        self._ambient_to = (h1, h2)
        self._ambient_start = 0.0
        self._ambient_next = time.monotonic() + self._ambient_rng.uniform(8.0, 12.0)

    def _start_ambient(self) -> None:
        if not self._ambient_timer.isActive():
            self._ambient_timer.start()
        if self._ambient_next <= 0:
            self._ambient_next = time.monotonic() + self._ambient_rng.uniform(8.0, 12.0)

    def _stop_ambient(self) -> None:
        self._ambient_timer.stop()

    def _tick_ambient(self) -> None:
        if not self.isVisible():
            return
        now = time.monotonic()
        if now >= self._ambient_next:
            self._ambient_from = (self._ambient_h1, self._ambient_h2)
            d1 = self._ambient_rng.uniform(-20.0, 20.0)
            d2 = self._ambient_rng.uniform(-18.0, 18.0)
            if abs(d1) < 6:
                d1 = 6.0 if d1 >= 0 else -6.0
            if abs(d2) < 5:
                d2 = 5.0 if d2 >= 0 else -5.0
            self._ambient_to = (self._ambient_from[0] + d1, self._ambient_from[1] + d2)
            self._ambient_start = now
            self._ambient_anim_seconds = self._ambient_rng.uniform(1.5, 2.5)
            self._ambient_next = now + self._ambient_rng.uniform(8.0, 12.0)
        if self._ambient_start > 0:
            t = min(1.0, max(0.0, (now - self._ambient_start) / max(0.2, self._ambient_anim_seconds)))
            eased = t * t * (3.0 - 2.0 * t)
            self._ambient_h1 = self._ambient_from[0] + (self._ambient_to[0] - self._ambient_from[0]) * eased
            self._ambient_h2 = self._ambient_from[1] + (self._ambient_to[1] - self._ambient_from[1]) * eased
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._start_ambient()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._stop_ambient()

    def on_show(self) -> None:
        self.setFocus()
        self.lyrics_view.set_position(self._last_ms)
        self._highlight_queue(self._queue_current, scroll=True)
        self._start_ambient()
        QTimer.singleShot(0, self.update)

    def shutdown(self) -> None:
        self._stop_ambient()
        if self._mode_menu is not None:
            try:
                self._mode_menu.close()
            except Exception:
                pass


# =========================================================================
# 桌面歌词悬浮条
# =========================================================================
def lyrics_style_defaults() -> dict:
    return {
        "preset": "dark",
        "bg": "#1C202C",
        "bg_opacity": 88,
        "text": "#F5F5F7",
        "subtext": "#B7BEC9",
        "border": "#FFFFFF",
        "border_opacity": 18,
        "border_width": 1,
        "radius": 16,
        "width": 680,
        "auto_hide": True,
        "auto_hide_ms": 2500,
    }


def lyrics_style_presets() -> dict[str, dict]:
    return {
        "dark": {
            "bg": "#1C202C", "bg_opacity": 88, "text": "#F5F5F7", "subtext": "#B7BEC9",
            "border": "#FFFFFF", "border_opacity": 18, "border_width": 1,
        },
        "light": {
            "bg": "#F5F5F7", "bg_opacity": 92, "text": "#1D1D1F", "subtext": "#5B5B60",
            "border": "#1D1D1F", "border_opacity": 16, "border_width": 1,
        },
        "black": {
            "bg": "#000000", "bg_opacity": 92, "text": "#FFFFFF", "subtext": "#C7C7CC",
            "border": "#FFFFFF", "border_opacity": 16, "border_width": 1,
        },
        "high_contrast": {
            "bg": "#000000", "bg_opacity": 98, "text": "#FFFFFF", "subtext": "#FFFFFF",
            "border": "#FFFFFF", "border_opacity": 80, "border_width": 2,
        },
    }


def _clamp_int(value, lo: int, hi: int, fallback: int) -> int:
    try:
        return max(lo, min(hi, int(value)))
    except (TypeError, ValueError):
        return fallback


def _valid_hex_color(value, fallback: str) -> str:
    text = str(value or "").strip()
    color = QColor(text)
    if color.isValid():
        return color.name().upper()
    return fallback


def normalize_lyrics_style(raw: dict | None) -> dict:
    base = lyrics_style_defaults()
    data = raw if isinstance(raw, dict) else {}
    presets = lyrics_style_presets()
    preset = str(data.get("preset") or base["preset"]).strip().lower()
    if preset not in ("follow", "custom", *presets.keys()):
        preset = base["preset"]
    out = dict(base)
    out["preset"] = preset
    out["bg"] = _valid_hex_color(data.get("bg"), base["bg"])
    out["text"] = _valid_hex_color(data.get("text"), base["text"])
    out["subtext"] = _valid_hex_color(data.get("subtext"), base["subtext"])
    out["border"] = _valid_hex_color(data.get("border"), base["border"])
    out["bg_opacity"] = _clamp_int(data.get("bg_opacity"), 30, 100, base["bg_opacity"])
    out["border_opacity"] = _clamp_int(data.get("border_opacity"), 0, 100, base["border_opacity"])
    out["border_width"] = _clamp_int(data.get("border_width"), 0, 3, base["border_width"])
    out["radius"] = _clamp_int(data.get("radius"), 6, 28, base["radius"])
    out["width"] = _clamp_int(data.get("width"), 480, 1200, base["width"])
    out["auto_hide_ms"] = _clamp_int(data.get("auto_hide_ms"), 1000, 10000, base["auto_hide_ms"])
    out["auto_hide"] = bool(data.get("auto_hide", base["auto_hide"]))
    return out


def resolve_lyrics_style(raw: dict | None) -> dict:
    out = normalize_lyrics_style(raw)
    preset = out["preset"]
    if preset == "follow":
        base = lyrics_style_presets()["dark" if theme.current_mode() == "dark" else "light"]
        out.update(base)
    elif preset in lyrics_style_presets():
        out.update(lyrics_style_presets()[preset])
    return out


class DesktopLyricsWindow(QWidget):
    visibilityChanged = Signal(bool)

    def __init__(self, controller, data_dir=None, parent=None):
        super().__init__(
            parent,
            Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.controller = controller
        self.data_dir = data_dir
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setWindowTitle("MusicSorter 桌面歌词")
        self.setMouseTracking(True)
        self._entries: list[tuple[int, str]] = []
        self._times: list[int] = []
        self._active = -1
        self._last_ms = 0
        self._font_pt = 18
        self._locked = False
        self._enabled = False
        self._style = lyrics_style_defaults()
        self._chrome_visible = True
        self._previewing = False
        self._menu_open = False
        self._drag_offset: QPoint | None = None
        self._positioned = False
        self._shutting_down = False
        self._title = ""
        self._auto_hide_timer = QTimer(self)
        self._auto_hide_timer.setSingleShot(True)
        self._auto_hide_timer.timeout.connect(self._handle_auto_hide_timeout)
        self._build()
        self._load_config()
        self._apply_font()
        self._apply_style()
        self._connect()
        self._refresh_lyrics()

    def _build(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 10, 12, 10)
        layout.setSpacing(8)
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)
        self.current_label = ElidedLabel("未在播放", mode=Qt.TextElideMode.ElideRight)
        self.current_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.current_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.next_label = ElidedLabel("", mode=Qt.TextElideMode.ElideRight)
        self.next_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.next_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.current_label.setStyleSheet("color: #F5F5F7; background: transparent;")
        self.next_label.setStyleSheet("color: #B7BEC9; background: transparent;")
        text_col.addStretch(1)
        text_col.addWidget(self.current_label)
        text_col.addWidget(self.next_label)
        text_col.addStretch(1)
        layout.addLayout(text_col, 1)

        self.ctrl_container = QWidget(self)
        self.ctrl_container.setObjectName("lyricsCtrl")
        ctrl = QVBoxLayout(self.ctrl_container)
        ctrl.setContentsMargins(0, 0, 0, 0)
        ctrl.setSpacing(4)
        ctrl.addStretch(1)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.lock_btn = self._ctrl_btn("lock", "锁定位置", checkable=True)
        self.lock_btn.clicked.connect(lambda checked: self.set_locked(bool(checked)))
        self.font_small_btn = self._ctrl_btn("", "减小字号", text="A-")
        self.font_small_btn.clicked.connect(lambda: self._change_font(-2))
        self.font_large_btn = self._ctrl_btn("", "增大字号", text="A+")
        self.font_large_btn.clicked.connect(lambda: self._change_font(2))
        self.close_btn = self._ctrl_btn("close", "关闭桌面歌词")
        self.close_btn.clicked.connect(self._user_close)
        for btn in (self.lock_btn, self.font_small_btn, self.font_large_btn, self.close_btn):
            btn.installEventFilter(self)
            row.addWidget(btn)
        self.ctrl_layout = ctrl
        self.ctrl_row = row
        ctrl.addLayout(row)
        ctrl.addStretch(1)
        layout.addWidget(self.ctrl_container, 0, Qt.AlignmentFlag.AlignVCenter)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

    def _ctrl_btn(self, icon_kind: str, tooltip: str, text: str = "", checkable: bool = False) -> QPushButton:
        btn = QPushButton(text)
        btn.setFixedSize(28, 28)
        btn.setToolTip(tooltip)
        btn.setAccessibleName(tooltip)
        btn.setCheckable(checkable)
        btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        if icon_kind:
            btn.setIcon(_icon(icon_kind, "#ffffff", 14))
            btn.setIconSize(QSize(14, 14))
        return btn

    def _connect(self) -> None:
        c = self.controller
        c.track_changed.connect(self._on_track_changed)
        c.lyrics_loaded.connect(self._on_lyrics)
        c.position_changed.connect(self._on_position)
        c.playback_changed.connect(self._on_playback_changed)

    # ---------- 配置 ----------
    def _load_config(self) -> None:
        cfg = {}
        try:
            cfg = load_config(self.data_dir) or {}
        except Exception:
            cfg = {}
        data = cfg.get("desktop_lyrics") if isinstance(cfg.get("desktop_lyrics"), dict) else {}
        try:
            self._font_pt = max(12, min(32, int(data.get("font_size", 18))))
        except (TypeError, ValueError):
            self._font_pt = 18
        self._locked = bool(data.get("locked", False))
        self._enabled = bool(data.get("enabled", False))
        self._saved_x = data.get("x")
        self._saved_y = data.get("y")
        self._style = normalize_lyrics_style(data.get("style"))
        self.lock_btn.blockSignals(True)
        self.lock_btn.setChecked(self._locked)
        self.lock_btn.blockSignals(False)
        self._apply_lock_icon()

    def _save_config(self, enabled: bool | None = None) -> None:
        if self.data_dir is None:
            return
        if enabled is not None:
            self._enabled = bool(enabled)
        try:
            Path(self.data_dir).mkdir(parents=True, exist_ok=True)
            cfg = load_config(self.data_dir) or {}
            pos = self.pos()
            cfg["desktop_lyrics"] = {
                "enabled": bool(self._enabled),
                "font_size": int(self._font_pt),
                "locked": bool(self._locked),
                "x": int(pos.x()),
                "y": int(pos.y()),
                "style": dict(self._style),
            }
            save_config(cfg, self.data_dir)
        except Exception:
            pass

    def preference_enabled(self) -> bool:
        return bool(self._enabled)

    # ---------- 外观样式 ----------
    def effective_style(self) -> dict:
        return resolve_lyrics_style(self._style)

    def style_snapshot(self) -> dict:
        return dict(self._style)

    def font_size(self) -> int:
        return int(self._font_pt)

    def set_font_size(self, pt: int, persist: bool = True) -> None:
        self._font_pt = max(12, min(32, int(pt)))
        self._apply_font()
        if persist:
            self._save_config()

    def apply_style(self, style: dict | None, persist: bool = False) -> None:
        self._style = normalize_lyrics_style(style)
        self._apply_style()
        if persist:
            self._save_config()

    def _apply_style(self) -> None:
        style = self.effective_style()
        self.current_label.setStyleSheet(f"color: {style['text']}; background: transparent;")
        self.next_label.setStyleSheet(f"color: {style['subtext']}; background: transparent;")
        bg = QColor(style["bg"])
        light_bg = bg.lightness() > 150
        fg = style["text"]
        tint = "0,0,0" if light_bg else "255,255,255"
        self._apply_lock_icon()
        self.close_btn.setIcon(_icon("close", fg, 14))
        self.close_btn.setIconSize(QSize(14, 14))
        btn_qss = (
            f"QPushButton {{ background: rgba({tint},22); border: 1px solid rgba({tint},30); "
            f"border-radius: 14px; color: {fg}; font-size: 11px; font-weight: 700; padding: 0px; }}"
            f"QPushButton:hover {{ background: rgba({tint},50); }}"
            f"QPushButton:focus {{ border: 2px solid {theme.ACCENT}; }}"
            f"QPushButton:checked {{ background: rgba(10,132,255,190); border-color: rgba(120,190,255,220); color: #FFFFFF; }}"
        )
        for btn in (self.lock_btn, self.font_small_btn, self.font_large_btn, self.close_btn):
            btn.setStyleSheet(btn_qss)
        self.setFixedWidth(int(style["width"]))
        self._apply_font()
        self._arm_auto_hide()
        self.update()

    def _place_default(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            self.move(area.center().x() - self.width() // 2, area.bottom() - self.height() - 96)
        else:
            self.move(100, 100)
        self._positioned = True

    def _ensure_visible_position(self) -> None:
        if self._positioned:
            return
        self._positioned = True
        try:
            x = int(self._saved_x) if self._saved_x is not None else -1
            y = int(self._saved_y) if self._saved_y is not None else -1
        except (TypeError, ValueError):
            x = y = -1
        if x >= 0 and y >= 0:
            self.move(x, y)
            screen = QGuiApplication.screenAt(QPoint(x + self.width() // 2, y + self.height() // 2))
            if screen is None and QGuiApplication.primaryScreen() is not None:
                self._place_default()
            return
        self._place_default()

    # ---------- 显示 ----------
    def show_lyrics(self) -> None:
        self._ensure_visible_position()
        self._enabled = True
        self._previewing = False
        self._save_config(True)
        self._apply_style()
        self.show()
        self.raise_()
        self._wake_controls()

    def show_preview(self) -> None:
        if not self.isVisible():
            self._ensure_visible_position()
            self._previewing = True
            self.show()
            self.raise_()
        self._apply_style()
        self._wake_controls()

    def hide_preview(self) -> None:
        if self._previewing:
            self._previewing = False
            self.hide()

    def _user_close(self) -> None:
        self._enabled = False
        self._previewing = False
        self._auto_hide_timer.stop()
        self._save_config(False)
        self.hide()

    def hide_lyrics(self) -> None:
        self._user_close()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._apply_style()
        self._wake_controls()
        self.visibilityChanged.emit(True)

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._auto_hide_timer.stop()
        self.visibilityChanged.emit(False)

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._shutting_down:
            event.accept()
            return
        event.ignore()
        self._user_close()

    def shutdown(self) -> None:
        self._shutting_down = True
        self._auto_hide_timer.stop()
        self._save_config(self._enabled)
        self.hide()

    # ---------- 自动隐藏 / 交互 ----------
    def _cursor_inside(self) -> bool:
        if not self.isVisible():
            return False
        try:
            return self.frameGeometry().contains(QCursor.pos())
        except Exception:
            return False

    def _arm_auto_hide(self, ms: int | None = None) -> None:
        timer = getattr(self, "_auto_hide_timer", None)
        if timer is None:
            return
        if (not self._style.get("auto_hide", True) or not self.isVisible()
                or self._drag_offset is not None or self._menu_open):
            timer.stop()
            return
        delay = int(self.effective_style().get("auto_hide_ms", 2500)) if ms is None else int(ms)
        timer.start(max(300, delay))

    def _wake_controls(self, ms: int | None = None) -> None:
        if not self._chrome_visible:
            self._chrome_visible = True
            self.ctrl_container.show()
            self.update()
        self._arm_auto_hide(ms)

    def _hide_controls(self) -> None:
        if self._drag_offset is not None or self._menu_open or self._cursor_inside():
            return
        if self._chrome_visible:
            self._chrome_visible = False
            self.ctrl_container.hide()
            self.update()

    def _handle_auto_hide_timeout(self) -> None:
        if not self.isVisible() or not self._style.get("auto_hide", True):
            return
        if self._drag_offset is not None or self._menu_open:
            return
        if self._cursor_inside():
            self._arm_auto_hide()
            return
        self._hide_controls()

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        self._wake_controls()

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        timer = getattr(self, "_auto_hide_timer", None)
        if timer is not None and self._style.get("auto_hide", True) and self.isVisible():
            timer.start(600)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj in (getattr(self, "lock_btn", None), getattr(self, "font_small_btn", None),
                   getattr(self, "font_large_btn", None), getattr(self, "close_btn", None)):
            if event.type() in (QEvent.Type.Enter, QEvent.Type.MouseMove, QEvent.Type.FocusIn):
                self._wake_controls()
        return super().eventFilter(obj, event)

    def _show_context_menu(self, pos) -> None:
        self._menu_open = True
        self._auto_hide_timer.stop()
        self._wake_controls()
        menu = QMenu(self)
        act_style = menu.addAction("桌面歌词设置…")
        act_style.triggered.connect(self.open_settings_dialog)
        menu.addSeparator()
        act_lock = menu.addAction("锁定位置")
        act_lock.setCheckable(True)
        act_lock.setChecked(self._locked)
        act_lock.triggered.connect(self.set_locked)
        act_hide = menu.addAction("隐藏桌面歌词")
        act_hide.triggered.connect(self._user_close)
        try:
            menu.exec(self.mapToGlobal(pos))
        finally:
            self._menu_open = False
            self._arm_auto_hide(900)

    def open_settings_dialog(self):
        dialog = DesktopLyricsSettingsDialog(self, self)
        dialog.exec()
        return dialog

    # ---------- 外观/交互 ----------
    def _apply_font(self) -> None:
        self.current_label.setFont(theme.font(self._font_pt, 700))
        self.next_label.setFont(theme.font(max(10, self._font_pt - 7), 500))
        height = max(64, int(theme.aligned_font_px(self._font_pt) * 2.55 + 22))
        self.setFixedHeight(height)

    def _change_font(self, delta: int) -> None:
        new_pt = max(12, min(32, self._font_pt + int(delta)))
        if new_pt == self._font_pt:
            return
        self.set_font_size(new_pt, persist=True)

    def set_locked(self, locked: bool) -> None:
        self._locked = bool(locked)
        self.lock_btn.blockSignals(True)
        self.lock_btn.setChecked(self._locked)
        self.lock_btn.blockSignals(False)
        self._apply_lock_icon()
        self._save_config()

    def _apply_lock_icon(self) -> None:
        fg = self.effective_style().get("text", "#FFFFFF")
        self.lock_btn.setIcon(_icon("lock", fg, 14))
        self.lock_btn.setIconSize(QSize(14, 14))
        self.lock_btn.setToolTip("已锁定位置（点击解锁）" if self._locked else "锁定位置")

    def paintEvent(self, event) -> None:  # noqa: N802
        style = self.effective_style()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        radius = float(max(6, min(28, int(style.get("radius", 16)))))
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        bg = QColor(style["bg"])
        opacity = max(30, min(100, int(style.get("bg_opacity", 88))))
        grad = QLinearGradient(0, 0, 0, self.height())
        top = QColor(bg)
        top.setAlpha(int(round(255 * opacity / 100.0)))
        bottom = QColor(bg)
        bottom = bottom.darker(108)
        bottom.setAlpha(min(255, int(round(255 * (opacity + 2) / 100.0))))
        grad.setColorAt(0.0, top)
        grad.setColorAt(1.0, bottom)
        p.fillPath(path, grad)
        width = max(0, min(3, int(style.get("border_width", 1))))
        border_alpha = max(0, min(100, int(style.get("border_opacity", 18))))
        if self._chrome_visible and width > 0 and border_alpha > 0:
            border = QColor(style["border"])
            border.setAlpha(int(round(255 * border_alpha / 100.0)))
            p.setPen(QPen(border, float(width)))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        p.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._wake_controls()
        if event.button() == Qt.MouseButton.LeftButton and not self._locked:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._auto_hide_timer.stop()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None and not self._locked and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        self._wake_controls()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None:
            self._drag_offset = None
            self._save_config()
            self._arm_auto_hide(900)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._wake_controls()
            self.controller.toggle_play()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    # ---------- 歌词同步 ----------
    def _on_track_changed(self, meta) -> None:
        if not isinstance(meta, dict):
            self._title = ""
            self.current_label.set_full_text("未在播放")
            self.next_label.set_full_text("")
            self._entries = []
            self._times = []
            self._active = -1
            return
        row = meta.get("row") or {}
        self._title = str(row.get("歌名") or "")
        if meta.get("loading"):
            self.current_label.set_full_text(f"正在播放：{self._title}" if self._title else "正在加载…")
            self.next_label.set_full_text("")
            self._entries = []
            self._times = []
            self._active = -1

    def _on_lyrics(self, entries) -> None:
        items = [(int(t), str(txt).strip()) for t, txt in (entries or []) if str(txt).strip()]
        self._entries = items
        self._times = [t for t, _ in items]
        self._active = -1
        self._refresh_lyrics(force=True)

    def _on_position(self, ms: int, _total: int) -> None:
        self._last_ms = int(ms or 0)
        self._refresh_lyrics()

    def _on_playback_changed(self, _playing: bool) -> None:
        pass

    def _refresh_lyrics(self, force: bool = False) -> None:
        if not self._entries:
            if self._title:
                self.current_label.set_full_text(f"暂无歌词 · {self._title}")
            else:
                self.current_label.set_full_text("未在播放")
            self.next_label.set_full_text("")
            return
        idx = bisect_right(self._times, int(self._last_ms or 0)) - 1
        idx = max(0, min(idx, len(self._entries) - 1))
        if not force and idx == self._active:
            return
        self._active = idx
        self.current_label.set_full_text(self._entries[idx][1])
        nxt = self._entries[idx + 1][1] if idx + 1 < len(self._entries) else ""
        self.next_label.set_full_text(nxt)


class DesktopLyricsSettingsDialog(QDialog):
    """桌面歌词浮窗外观设置：预设、颜色、透明度、圆角、边框、宽度、字号与自动隐藏。"""

    COLOR_FIELDS = (
        ("bg", "背景色"),
        ("text", "主歌词色"),
        ("subtext", "下一句歌词色"),
        ("border", "边框颜色"),
    )
    PRESET_LABELS = (
        ("跟随应用深浅色", "follow"),
        ("深色玻璃", "dark"),
        ("浅色玻璃", "light"),
        ("纯黑", "black"),
        ("高对比", "high_contrast"),
        ("自定义", "custom"),
    )

    def __init__(self, overlay: DesktopLyricsWindow, parent=None):
        super().__init__(parent)
        self.setObjectName("desktopLyricsSettings")
        self.setWindowTitle("桌面歌词设置")
        self.setMinimumWidth(480)
        self._overlay = overlay
        self._saved_style = overlay.style_snapshot()
        self._saved_font = overlay.font_size()
        self._was_visible = overlay.isVisible()
        self._colors = {key: self._saved_style.get(key, lyrics_style_defaults()[key]) for key, _ in self.COLOR_FIELDS}
        self._syncing = True
        self._done = False
        self._build()
        self._load_from_snapshot(self._saved_style, self._saved_font)
        self._syncing = False
        self._update_contrast()
        if not self._was_visible:
            overlay.show_preview()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(14)
        title = QLabel("桌面歌词外观")
        title.setObjectName("pageTitle")
        root.addWidget(title)
        hint = QLabel("控件和边框会在鼠标停止操作后自动隐藏；悬停或移动鼠标恢复。")
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {theme.TEXT_SECONDARY};")
        root.addWidget(hint)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)

        self.preset_combo = QComboBox()
        for label, key in self.PRESET_LABELS:
            self.preset_combo.addItem(label, key)
        self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        form.addRow("外观预设", self.preset_combo)

        for key, label in self.COLOR_FIELDS:
            btn = QPushButton()
            btn.setObjectName("lyricsColorBtn")
            btn.setMinimumWidth(140)
            btn.setMinimumHeight(30)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, k=key, lb=label: self._pick_color(k, lb))
            self._color_btns = getattr(self, "_color_btns", {})
            self._color_btns[key] = btn
            form.addRow(label, btn)

        self.bg_opacity_spin = self._spin(30, 100, "%")
        self.bg_opacity_spin.valueChanged.connect(self._on_control_changed)
        form.addRow("背景不透明度", self.bg_opacity_spin)

        self.border_opacity_spin = self._spin(0, 100, "%")
        self.border_opacity_spin.valueChanged.connect(self._on_control_changed)
        form.addRow("边框不透明度", self.border_opacity_spin)

        self.border_width_spin = self._spin(0, 3, " px")
        self.border_width_spin.valueChanged.connect(self._on_control_changed)
        form.addRow("边框粗细", self.border_width_spin)

        self.radius_spin = self._spin(6, 28, " px")
        self.radius_spin.valueChanged.connect(self._on_control_changed)
        form.addRow("圆角", self.radius_spin)

        self.width_spin = self._spin(480, 1200, " px", step=20)
        self.width_spin.valueChanged.connect(self._on_control_changed)
        form.addRow("浮窗宽度", self.width_spin)

        self.font_spin = self._spin(12, 32, " pt", step=1)
        self.font_spin.valueChanged.connect(self._on_control_changed)
        form.addRow("歌词字号", self.font_spin)

        self.auto_hide_check = CleanCheckBox("鼠标离开后自动隐藏控件和边框")
        self.auto_hide_check.toggled.connect(self._on_auto_hide_toggled)
        form.addRow("自动隐藏", self.auto_hide_check)

        self.delay_spin = self._spin(1, 10, " 秒")
        self.delay_spin.valueChanged.connect(self._on_control_changed)
        form.addRow("隐藏延迟", self.delay_spin)
        root.addLayout(form)

        self.contrast_label = QLabel("")
        self.contrast_label.setWordWrap(True)
        root.addWidget(self.contrast_label)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        save_btn = buttons.button(QDialogButtonBox.StandardButton.Save)
        cancel_btn = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        save_btn.setText("保存")
        save_btn.setObjectName("primaryBtn")
        cancel_btn.setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    @staticmethod
    def _spin(lo: int, hi: int, suffix: str = "", step: int = 1) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(lo, hi)
        spin.setSingleStep(step)
        if suffix:
            spin.setSuffix(suffix)
        return spin

    def _load_from_snapshot(self, style: dict, font_pt: int) -> None:
        self._syncing = True
        style = normalize_lyrics_style(style)
        preset = style["preset"]
        idx = self.preset_combo.findData(preset)
        self.preset_combo.setCurrentIndex(idx if idx >= 0 else 0)
        for key, _ in self.COLOR_FIELDS:
            self._colors[key] = style[key]
            self._update_swatch(key)
        self.bg_opacity_spin.setValue(int(style["bg_opacity"]))
        self.border_opacity_spin.setValue(int(style["border_opacity"]))
        self.border_width_spin.setValue(int(style["border_width"]))
        self.radius_spin.setValue(int(style["radius"]))
        self.width_spin.setValue(int(style["width"]))
        self.font_spin.setValue(int(font_pt))
        self.auto_hide_check.setChecked(bool(style["auto_hide"]))
        self.delay_spin.setValue(max(1, min(10, int(round(int(style["auto_hide_ms"]) / 1000.0)))))
        self.delay_spin.setEnabled(self.auto_hide_check.isChecked())
        self._syncing = False

    def _update_swatch(self, key: str) -> None:
        btn = self._color_btns[key]
        color = QColor(self._colors[key])
        if not color.isValid():
            color = QColor("#808080")
        btn.setText(color.name().upper())
        text = "#111111" if color.lightness() > 150 else "#FFFFFF"
        btn.setStyleSheet(
            f"QPushButton#lyricsColorBtn {{ background: {color.name()}; color: {text}; "
            f"border: 1px solid rgba(128,128,128,120); border-radius: 8px; padding: 4px 10px; font-weight: 700; }}"
            f"QPushButton#lyricsColorBtn:focus {{ border: 2px solid {theme.ACCENT}; }}"
        )

    def _pick_color(self, key: str, title: str) -> None:
        initial = QColor(self._colors.get(key, "#808080"))
        color = QColorDialog.getColor(initial, self, f"选择{title}")
        if not color.isValid():
            return
        self._colors[key] = color.name().upper()
        self._update_swatch(key)
        self._set_preset_custom()
        self._live_apply()

    def _set_preset_custom(self) -> None:
        idx = self.preset_combo.findData("custom")
        if idx >= 0 and self.preset_combo.currentIndex() != idx:
            self.preset_combo.blockSignals(True)
            self.preset_combo.setCurrentIndex(idx)
            self.preset_combo.blockSignals(False)

    def _preset_colors(self, preset: str) -> dict:
        if preset == "follow":
            base = lyrics_style_presets()["dark" if theme.current_mode() == "dark" else "light"]
        elif preset in lyrics_style_presets():
            base = lyrics_style_presets()[preset]
        else:
            return {}
        return dict(base)

    def _on_preset_changed(self, _index: int) -> None:
        if self._syncing:
            return
        preset = self.preset_combo.currentData() or "custom"
        base = self._preset_colors(preset)
        if base:
            self._syncing = True
            for key, _ in self.COLOR_FIELDS:
                if key in base:
                    self._colors[key] = base[key]
                    self._update_swatch(key)
            if "bg_opacity" in base:
                self.bg_opacity_spin.setValue(int(base["bg_opacity"]))
            if "border_opacity" in base:
                self.border_opacity_spin.setValue(int(base["border_opacity"]))
            if "border_width" in base:
                self.border_width_spin.setValue(int(base["border_width"]))
            self._syncing = False
        self._live_apply()

    def _on_control_changed(self, *_args) -> None:
        if self._syncing:
            return
        self._set_preset_custom()
        self._live_apply()

    def _on_auto_hide_toggled(self, checked: bool) -> None:
        self.delay_spin.setEnabled(bool(checked))
        if self._syncing:
            return
        self._live_apply()

    def _collect_style(self) -> dict:
        preset = self.preset_combo.currentData() or "custom"
        return {
            "preset": preset,
            "bg": self._colors["bg"],
            "bg_opacity": int(self.bg_opacity_spin.value()),
            "text": self._colors["text"],
            "subtext": self._colors["subtext"],
            "border": self._colors["border"],
            "border_opacity": int(self.border_opacity_spin.value()),
            "border_width": int(self.border_width_spin.value()),
            "radius": int(self.radius_spin.value()),
            "width": int(self.width_spin.value()),
            "auto_hide": bool(self.auto_hide_check.isChecked()),
            "auto_hide_ms": int(self.delay_spin.value()) * 1000,
        }

    def _live_apply(self) -> None:
        if self._overlay is None:
            return
        self._overlay.apply_style(self._collect_style(), persist=False)
        self._overlay.set_font_size(self.font_spin.value(), persist=False)
        self._overlay.show_preview()
        self._update_contrast()

    @staticmethod
    def _relative_luminance(color: QColor) -> float:
        def channel(v: float) -> float:
            return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
        r = channel(color.redF())
        g = channel(color.greenF())
        b = channel(color.blueF())
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    def _update_contrast(self) -> None:
        style = resolve_lyrics_style(self._collect_style())
        bg = QColor(style["bg"])
        fg = QColor(style["text"])
        l1 = self._relative_luminance(fg)
        l2 = self._relative_luminance(bg)
        ratio = (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)
        if ratio < 4.5:
            self.contrast_label.setText(f"主歌词与背景对比度约 {ratio:.1f}:1，低于 4.5:1，可能不易辨认，建议提高对比度。")
            self.contrast_label.setStyleSheet("color: #C2410C; font-size: 9pt;")
        else:
            self.contrast_label.setText(f"主歌词与背景对比度约 {ratio:.1f}:1，满足常见可读性要求。")
            self.contrast_label.setStyleSheet(f"color: {theme.TEXT_SECONDARY}; font-size: 9pt;")

    def accept(self) -> None:
        if not self._done:
            self._done = True
            self._overlay.apply_style(self._collect_style(), persist=False)
            self._overlay.set_font_size(self.font_spin.value(), persist=False)
            self._overlay._save_config()
            if not self._was_visible:
                self._overlay.hide_preview()
        super().accept()

    def reject(self) -> None:
        if not self._done:
            self._done = True
            self._overlay.set_font_size(self._saved_font, persist=False)
            self._overlay.apply_style(self._saved_style, persist=False)
            if not self._was_visible:
                self._overlay.hide_preview()
        super().reject()


# =========================================================================
# 迷你播放器
# =========================================================================
class MiniPlayerWindow(QWidget):
    restore_requested = Signal()

    def __init__(self, controller, parent=None):
        super().__init__(
            parent,
            Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.controller = controller
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setWindowTitle("MusicSorter 迷你播放器")
        self.setFixedSize(392, 168)
        self._entries: list[tuple[int, str]] = []
        self._times: list[int] = []
        self._active = -1
        self._last_ms = 0
        self._playing = False
        self._seeking = False
        self._dragging = False
        self._positioned = False
        self._shutting_down = False
        self._build()
        self._connect()
        self._reset_ui()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(6)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(10)
        self.cover = CoverArt(50, 11)
        top.addWidget(self.cover)
        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(2)
        info.addStretch(1)
        self.title_label = ElidedLabel("未在播放", mode=Qt.TextElideMode.ElideRight)
        self.title_label.setStyleSheet(f"color: {theme.TEXT}; background: transparent;")
        self.title_label.setFont(theme.font(10.5, 700))
        self.artist_label = ElidedLabel("", mode=Qt.TextElideMode.ElideRight)
        self.artist_label.setStyleSheet(f"color: {theme.TEXT_SECONDARY}; background: transparent;")
        self.artist_label.setFont(theme.font(8.5, 400))
        info.addWidget(self.title_label)
        info.addWidget(self.artist_label)
        info.addStretch(1)
        top.addLayout(info, 1)
        self.restore_btn = _icon_button("expand", "返回主窗口", theme.TEXT_SECONDARY, 28, 15, obj="miniBtn")
        self.restore_btn.clicked.connect(self.restore_requested.emit)
        top.addWidget(self.restore_btn, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(top)

        self.lyric_label = ElidedLabel("暂无歌词", mode=Qt.TextElideMode.ElideRight)
        self.lyric_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lyric_label.setStyleSheet(f"color: {theme.ACCENT}; background: transparent;")
        self.lyric_label.setFont(theme.font(9.5, 500))
        root.addWidget(self.lyric_label)

        prog = QHBoxLayout()
        prog.setContentsMargins(0, 0, 0, 0)
        prog.setSpacing(6)
        self.elapsed_label = QLabel("00:00")
        self.elapsed_label.setFont(theme.font(7.5, 400))
        self.elapsed_label.setStyleSheet(f"color: {theme.TEXT_TERTIARY}; background: transparent;")
        self.total_label = QLabel("00:00")
        self.total_label.setFont(theme.font(7.5, 400))
        self.total_label.setStyleSheet(f"color: {theme.TEXT_TERTIARY}; background: transparent;")
        self.seek_slider = SeekSlider()
        self.seek_slider.setFixedHeight(16)
        self.seek_slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        prog.addWidget(self.elapsed_label)
        prog.addWidget(self.seek_slider, 1)
        prog.addWidget(self.total_label)
        root.addLayout(prog)

        ctrl = QHBoxLayout()
        ctrl.setContentsMargins(0, 0, 0, 0)
        ctrl.setSpacing(10)
        self.prev_btn = _icon_button("prev", "上一首", theme.TEXT_SECONDARY, 30, 16, obj="miniBtn")
        self.play_btn = QPushButton()
        self.play_btn.setObjectName("miniPlayBtn")
        self.play_btn.setFixedSize(34, 34)
        self.play_btn.setIcon(_icon("play", theme.ON_ACCENT, 16))
        self.play_btn.setIconSize(QSize(16, 16))
        self.play_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next_btn = _icon_button("next", "下一首", theme.TEXT_SECONDARY, 30, 16, obj="miniBtn")
        ctrl.addStretch(1)
        ctrl.addWidget(self.prev_btn)
        ctrl.addWidget(self.play_btn)
        ctrl.addWidget(self.next_btn)
        ctrl.addStretch(1)
        root.addLayout(ctrl)

    def _connect(self) -> None:
        c = self.controller
        self.restore_btn.clicked.connect(self.restore_requested.emit)
        self.prev_btn.clicked.connect(c.previous)
        self.play_btn.clicked.connect(c.toggle_play)
        self.next_btn.clicked.connect(c.next)
        self.seek_slider.sliderPressed.connect(lambda: setattr(self, "_seeking", True))
        self.seek_slider.sliderMoved.connect(lambda v: self.elapsed_label.setText(format_time(v)))
        self.seek_slider.sliderReleased.connect(self._on_seek_released)
        c.track_changed.connect(self._on_track_changed)
        c.playback_changed.connect(self._on_playback_changed)
        c.position_changed.connect(self._on_position)
        c.cover_changed.connect(self._on_cover)
        c.lyrics_loaded.connect(self._on_lyrics)

    def _reset_ui(self) -> None:
        self.title_label.set_full_text("未在播放")
        self.artist_label.set_full_text("")
        self.lyric_label.set_full_text("暂无歌词")
        self.cover.set_cover(None)
        self.seek_slider.setEnabled(False)
        self.seek_slider.blockSignals(True)
        self.seek_slider.setRange(0, 0)
        self.seek_slider.setValue(0)
        self.seek_slider.blockSignals(False)
        self.elapsed_label.setText("00:00")
        self.total_label.setText("00:00")
        self.prev_btn.setEnabled(False)
        self.play_btn.setEnabled(False)
        self.next_btn.setEnabled(False)
        self._entries = []
        self._times = []
        self._active = -1
        self._playing = False
        self._refresh_play()

    def _refresh_play(self) -> None:
        color = theme.ON_ACCENT if self.play_btn.isEnabled() else theme.TEXT_TERTIARY
        self.play_btn.setIcon(_icon("pause" if self._playing else "play", color, 16))
        self.play_btn.setToolTip("暂停" if self._playing else "播放")

    def _on_track_changed(self, meta) -> None:
        if not isinstance(meta, dict):
            self._reset_ui()
            return
        row = meta.get("row") or {}
        title = str(row.get("歌名") or "未知歌曲")
        artist = str(row.get("歌手") or "未知歌手")
        self.title_label.set_full_text(title)
        self.artist_label.set_full_text(artist)
        total = int(meta.get("total") or 0)
        has_queue = total > 0
        self.prev_btn.setEnabled(has_queue)
        self.next_btn.setEnabled(has_queue)
        self.play_btn.setEnabled(has_queue and not bool(meta.get("loading")))
        if meta.get("loading"):
            self.lyric_label.set_full_text("正在获取播放地址…")
            self.seek_slider.setEnabled(False)
            self.total_label.setText("--:--")
        else:
            dur = int(meta.get("duration_ms") or 0)
            self.seek_slider.setEnabled(dur > 0)
            if dur > 0:
                self.seek_slider.blockSignals(True)
                self.seek_slider.setRange(0, dur)
                self.seek_slider.setValue(min(self._last_ms, dur))
                self.seek_slider.blockSignals(False)
                self.total_label.setText(format_time(dur))
            if not self._entries:
                self.lyric_label.set_full_text("暂无歌词")
        self._refresh_play()

    def _on_playback_changed(self, playing: bool) -> None:
        self._playing = bool(playing)
        self._refresh_play()

    def _on_position(self, ms: int, total: int) -> None:
        ms_i = max(0, int(ms or 0))
        total_i = max(0, int(total or 0))
        self._last_ms = ms_i
        if total_i > 0:
            if not self._seeking:
                self.seek_slider.blockSignals(True)
                if self.seek_slider.maximum() != total_i:
                    self.seek_slider.setRange(0, total_i)
                self.seek_slider.setValue(min(ms_i, total_i))
                self.seek_slider.blockSignals(False)
                self.elapsed_label.setText(format_time(min(ms_i, total_i)))
            self.total_label.setText(format_time(total_i))
        self._refresh_lyric()

    def _on_seek_released(self) -> None:
        self._seeking = False
        value = int(self.seek_slider.value())
        self._last_ms = value
        self.elapsed_label.setText(format_time(value))
        self.controller.seek(value)
        self._refresh_lyric()

    def _on_cover(self, pixmap) -> None:
        self.cover.set_cover(pixmap)

    def _on_lyrics(self, entries) -> None:
        self._entries = [(int(t), str(txt).strip()) for t, txt in (entries or []) if str(txt).strip()]
        self._times = [t for t, _ in self._entries]
        self._active = -1
        self._refresh_lyric(force=True)

    def _refresh_lyric(self, force: bool = False) -> None:
        if not self._entries:
            if not self.lyric_label.full_text().startswith("正在"):
                self.lyric_label.set_full_text("暂无歌词")
            return
        idx = bisect_right(self._times, int(self._last_ms or 0)) - 1
        idx = max(0, min(idx, len(self._entries) - 1))
        if not force and idx == self._active:
            return
        self._active = idx
        self.lyric_label.set_full_text(self._entries[idx][1])

    def place_default(self) -> None:
        if self._positioned:
            return
        self._positioned = True
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            self.move(area.right() - self.width() - 28, area.bottom() - self.height() - 44)
        else:
            self.move(120, 120)

    def show_mini(self) -> None:
        self.place_default()
        self.show()
        self.raise_()

    def _force_close_event(self) -> None:
        self._shutting_down = True
        self.hide()

    def shutdown(self) -> None:
        self._shutting_down = True
        self.hide()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._shutting_down:
            event.accept()
            return
        event.ignore()
        self.restore_requested.emit()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        path = QPainterPath()
        path.addRoundedRect(rect, 20, 20)
        cfg_bg = theme.color_token("SURFACE_SOLID")
        base = QColor(cfg_bg)
        if not base.isValid():
            base = QColor(theme.PANEL_BG)
        base.setAlpha(246)
        p.fillPath(path, base)
        p.setPen(QPen(QColor(theme.color_token("BORDER_STRONG")), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._dragging and hasattr(self, "_drag_offset") and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._dragging:
            self._dragging = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.restore_requested.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)