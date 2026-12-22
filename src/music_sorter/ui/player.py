from __future__ import annotations

import html as html_mod
import json
import os
import random
import re
import time
from bisect import bisect_right
from pathlib import Path
from urllib.parse import urlparse

import requests
from PySide6.QtCore import (
    QEasingCurve, QElapsedTimer, QEvent, QObject, QPoint, QPointF, QPropertyAnimation, QRect, QRectF, QSize, Qt,
    QTimer, QUrl, Signal,
)
from PySide6.QtGui import (
    QColor, QDesktopServices, QFontMetrics, QGuiApplication, QLinearGradient,
    QPainter, QPainterPath, QPen, QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton, QSizePolicy,
    QSlider, QTextBrowser, QToolTip, QVBoxLayout, QWidget,
)

from . import theme
from .widgets import install_auto_hide_scrollbar, make_label, secondary_button
from .lyrics_view import LyricsPayload, LyricListWidget, build_lyrics_payload
from .workers import run_task
from ..config import load_config, save_config
from ..providers.base import format_comment_count
from ..quality import (
    QUALITY_DESCS, QUALITY_LABELS, QUALITY_RANK, format_quality_size, normalize_available_qualities,
    normalize_quality,
)
from ..storage import read_csv, song_key

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    MULTIMEDIA_AVAILABLE = True
except Exception:  # pragma: no cover - 缺少 QtMultimedia 时界面仍可打开，只禁用播放
    QAudioOutput = None
    QMediaPlayer = None
    MULTIMEDIA_AVAILABLE = False


# =========================================================================
# 纯函数工具
# =========================================================================
_LRC_TIME_RE = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]")
_LRC_TAG_RE = re.compile(r"<[^>]+>")

# 播放模式：与 QQ 音乐桌面端一致的四项；顺序 / 随机沿用同一颗主按钮展示当前模式
PLAY_MODE_RANDOM = "random"
PLAY_MODE_ORDER = "order"
PLAY_MODE_SINGLE = "single"
PLAY_MODE_LOOP = "loop"
PLAY_MODES = (PLAY_MODE_RANDOM, PLAY_MODE_ORDER, PLAY_MODE_SINGLE, PLAY_MODE_LOOP)
PLAY_MODE_LABELS = {
    PLAY_MODE_RANDOM: "随机播放",
    PLAY_MODE_ORDER: "顺序播放",
    PLAY_MODE_SINGLE: "单曲循环",
    PLAY_MODE_LOOP: "列表循环",
}
PLAY_MODE_ICONS = {
    PLAY_MODE_RANDOM: "shuffle",
    PLAY_MODE_ORDER: "play_order",
    PLAY_MODE_SINGLE: "single_loop",
    PLAY_MODE_LOOP: "list_loop",
}

# 播放淡入淡出：与安卓端共用同一套节奏
FADE_IN_MS = 220
FADE_OUT_MS = 140
FADE_TICK_MS = 16
SESSION_FILE = "player_session.json"
SUPPORTED_PLATFORMS = ("qq", "netease")


def _session_path(data_dir) -> Path | None:
    if data_dir is None:
        return None
    try:
        return Path(data_dir) / SESSION_FILE
    except Exception:
        return None


def read_player_session(data_dir) -> dict | None:
    """读取上次播放会话（只含公开曲目信息与进度，不含账号凭据）。"""
    path = _session_path(data_dir)
    if path is None:
        return None
    try:
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def load_last_platform(data_dir) -> str:
    """上次播放会话所属平台；没有有效会话时返回空串。"""
    data = read_player_session(data_dir)
    if not isinstance(data, dict):
        return ""
    platform = str(data.get("platform") or "")
    if platform not in SUPPORTED_PLATFORMS:
        return ""
    rows = data.get("queue")
    try:
        idx = int(data.get("index", -1))
    except (TypeError, ValueError):
        return ""
    if not isinstance(rows, list) or not rows or not (0 <= idx < len(rows)):
        return ""
    return platform


def smoothstep(t: float) -> float:
    """0..1 平滑插值曲线，用于音量淡变。"""
    try:
        t = max(0.0, min(1.0, float(t)))
    except (TypeError, ValueError):
        return 1.0
    return t * t * (3.0 - 2.0 * t)


def normalize_play_mode(value, default: str = PLAY_MODE_ORDER) -> str:
    text = str(value or "").strip().lower()
    if text == "shuffle":
        text = PLAY_MODE_RANDOM
    if text == "repeat":
        text = PLAY_MODE_LOOP
    if text == "repeat_one":
        text = PLAY_MODE_SINGLE
    if text == "sequential":
        text = PLAY_MODE_ORDER
    return text if text in PLAY_MODES else default


def play_mode_from_config(player_cfg) -> str:
    """读取播放模式；旧版只有布尔 shuffle（false=顺序，true=随机）。"""
    cfg = player_cfg if isinstance(player_cfg, dict) else {}
    if "play_mode" in cfg:
        mode = normalize_play_mode(cfg.get("play_mode"), "")
        if mode:
            return mode
    return PLAY_MODE_RANDOM if bool(cfg.get("shuffle", False)) else PLAY_MODE_ORDER


def format_time(ms) -> str:
    try:
        total = max(0, int(float(ms or 0) // 1000))
    except (TypeError, ValueError):
        total = 0
    return f"{total // 60:02d}:{total % 60:02d}"


def parse_lrc(text: str) -> list[tuple[int, str]]:
    """把 LRC 歌词解析成按时间排序的 [(毫秒, 文本)]。"""
    if not text:
        return []
    entries: list[tuple[int, str]] = []
    raw_text = str(text).replace("\r\n", "\n").replace("\r", "\n")
    for raw in raw_text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        matches = list(_LRC_TIME_RE.finditer(line))
        if not matches:
            continue
        lyric = _LRC_TIME_RE.sub("", line)
        lyric = _LRC_TAG_RE.sub("", lyric).strip()
        if not lyric:
            continue
        for m in matches:
            mm = int(m.group(1))
            ss = int(m.group(2))
            frac = m.group(3) or "0"
            if len(frac) == 1:
                ms = int(frac) * 100
            elif len(frac) == 2:
                ms = int(frac) * 10
            else:
                ms = int(frac[:3])
            entries.append((mm * 60000 + ss * 1000 + ms, lyric))
    entries.sort(key=lambda x: x[0])
    out: list[tuple[int, str]] = []
    for item in entries:
        if out and out[-1] == item:
            continue
        out.append(item)
    return out


def _rounded_cover(src: QPixmap | None, size: int = 52, radius: int = 10, dpr: float = 1.0) -> QPixmap:
    dpr = max(1.0, float(dpr or 1.0))
    w = int(round(size * dpr))
    h = w
    out = QPixmap(w, h)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, w, h), radius * dpr, radius * dpr)
    p.setClipPath(path)
    if src is not None and not src.isNull():
        sw, sh = max(1, src.width()), max(1, src.height())
        scale = max(w / sw, h / sh)
        dw, dh = sw * scale, sh * scale
        p.drawPixmap(QRectF((w - dw) / 2, (h - dh) / 2, dw, dh), src, QRectF(0, 0, sw, sh))
    else:
        p.fillRect(0, 0, w, h, theme.color_token("SURFACE_ALT"))
        gsize = w * 0.54
        theme.paint_glyph(p, "wizard", QRectF((w - gsize) / 2, (h - gsize) / 2, gsize, gsize), theme.color_token("TEXT_TERTIARY"))
    p.end()
    out.setDevicePixelRatio(dpr)
    return out


class ElidedLabel(QLabel):
    """自动省略过长的文本，同时保留完整文本在 tooltip 里。"""

    def __init__(self, text: str = "", parent=None, mode=Qt.TextElideMode.ElideRight):
        super().__init__(parent)
        self._full_text = str(text or "")
        self._mode = mode
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(0)
        self._apply()

    def set_full_text(self, text: str) -> None:
        self._full_text = str(text or "")
        self.setToolTip(self._full_text)
        self.updateGeometry()
        self._apply()

    def full_text(self) -> str:
        return self._full_text

    def sizeHint(self) -> QSize:  # noqa: N802
        fm = self.fontMetrics()
        ideal = min(232, fm.horizontalAdvance(self._full_text) + 4)
        return QSize(max(20, ideal), super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(20, super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply()

    def _apply(self) -> None:
        fm = self.fontMetrics()
        width = max(0, self.width() - 2)
        if width > 0:
            self.setText(fm.elidedText(self._full_text, self._mode, width))
        else:
            self.setText(self._full_text)


class SeekSlider(QSlider):
    """支持点击任意位置直接跳转的进度条（自绘轨道，避免禁用态出现粗灰框）。"""

    TRACK_HEIGHT = 4
    KNOB_SIZE = 12
    TRACK_INSET = 6

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setObjectName("seekSlider")
        self.setRange(0, 0)
        self.setSingleStep(1000)
        self.setPageStep(10000)
        self.setFixedHeight(20)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def _set_from_x(self, x: float) -> None:
        span_value = self.maximum() - self.minimum()
        if span_value <= 0:
            return
        usable = max(1.0, float(self.width()) - 2.0 * self.TRACK_INSET)
        ratio = (float(x) - self.TRACK_INSET) / usable
        ratio = min(1.0, max(0.0, ratio))
        value = int(self.minimum() + ratio * span_value)
        self.setValue(value)
        self.sliderMoved.emit(value)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        inset = float(self.TRACK_INSET)
        track_h = float(self.TRACK_HEIGHT)
        track = QRectF(inset, (h - track_h) / 2.0, max(0.0, w - 2.0 * inset), track_h)
        enabled = self.isEnabled()
        dark = theme.current_mode() == "dark"
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.TRACK_BG if enabled else theme.TRACK_OFF))
        p.drawRoundedRect(track, track_h / 2.0, track_h / 2.0)

        span = self.maximum() - self.minimum()
        ratio = 0.0
        if span > 0:
            ratio = min(1.0, max(0.0, (self.value() - self.minimum()) / float(span)))
        if ratio > 0.0:
            active = QRectF(track.x(), track.y(), max(track_h, track.width() * ratio), track_h)
            p.setBrush(QColor(theme.ACCENT_FILL if enabled else theme.TRACK_OFF))
            p.drawRoundedRect(active, track_h / 2.0, track_h / 2.0)

        knob = float(self.KNOB_SIZE) if (enabled and self.isSliderDown()) else float(self.KNOB_SIZE - 2)
        cx = track.x() + track.width() * ratio
        cy = h / 2.0
        knob_rect = QRectF(cx - knob / 2.0, cy - knob / 2.0, knob, knob)
        if enabled:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.KNOB_BG))
            p.drawEllipse(knob_rect.adjusted(-1, -1, 1, 1))
            p.setBrush(QColor(theme.ACCENT_FILL if theme.current_mode() == "light" else theme.ACCENT))
            p.drawEllipse(knob_rect.adjusted(1.5, 1.5, -1.5, -1.5))
        else:
            p.setBrush(QColor(theme.TRACK_OFF))
            p.setPen(QPen(QColor(theme.KNOB_BORDER), 1.2))
            p.drawEllipse(knob_rect)
        p.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.maximum() > self.minimum():
            self.setSliderDown(True)
            self._set_from_x(event.position().x())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self.isSliderDown():
            self._set_from_x(event.position().x())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self.isSliderDown() and event.button() == Qt.MouseButton.LeftButton:
            self._set_from_x(event.position().x())
            self.setSliderDown(False)
            event.accept()
            return
        super().mouseReleaseEvent(event)


# =========================================================================
# 播放控制器
# =========================================================================
class PlayerController(QObject):
    track_changed = Signal(object)
    playback_changed = Signal(bool)
    loading_changed = Signal(bool)
    position_changed = Signal(int, int)
    volume_changed = Signal(int)
    quality_changed = Signal(str, str)
    qualities_changed = Signal(object)
    liked_changed = Signal(bool)
    comments_ready = Signal(object)
    cover_changed = Signal(object)
    lyrics_loaded = Signal(object)
    queue_changed = Signal(object)
    shuffle_changed = Signal(bool)
    play_mode_changed = Signal(str)
    vip_corrected = Signal(str, bool)
    message = Signal(str)
    error = Signal(str)

    def __init__(self, state, parent=None):
        super().__init__(parent)
        self.state = state
        self.platform = "qq"
        self.queue: list[dict] = []
        self.index = -1
        self._liked_all = False
        self.quality_mode = "standard"
        self.available_qualities: list[dict] = []
        self.actual_quality_mode = ""
        self.play_mode = PLAY_MODE_ORDER
        self._shuffle_history: list[int] = []
        self._resolve_token = 0
        self._current_row: dict | None = None
        self._current_platform = ""
        self._info: dict | None = None
        self._loading = False
        self._pending_autoplay = True
        self._resume_ms = 0
        self._duration_ms = 0
        self._player = None
        self._audio = None
        self._fallback_for_token = -1
        self._like_busy = False
        self._last_volume = 70
        self._volume = 70
        self._fade_gain = 1.0
        self._fade_from = 1.0
        self._fade_to = 1.0
        self._fade_epoch = 0
        self._fade_clock = QElapsedTimer()
        self._fade_duration = 0
        self._fade_done_cb = None
        self._fade_timer = QTimer(self)
        self._fade_timer.setInterval(FADE_TICK_MS)
        self._fade_timer.timeout.connect(self._on_fade_tick)
        self._pending_fade_in = False
        self._pending_pause = False
        self._liked_sets: dict[str, set[str]] = {}
        self._lyrics_cache: dict[tuple, list] = {}
        self._comment_cache: dict[tuple, dict] = {}
        self._info_cache: dict[tuple, tuple] = {}
        self._cover_cache: dict[str, QPixmap] = {}
        self._tasks = set()

        cfg = {}
        try:
            cfg = load_config(state.data_dir) or {}
        except Exception:
            cfg = {}
        player_cfg = cfg.get("player") if isinstance(cfg.get("player"), dict) else {}
        self.quality_mode = normalize_quality(player_cfg.get("quality"))
        self.play_mode = play_mode_from_config(player_cfg)
        try:
            self._volume = int(player_cfg.get("volume", 70))
        except (TypeError, ValueError):
            self._volume = 70
        self._volume = max(0, min(100, self._volume))
        self._last_volume = self._volume or 70
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(self._write_settings)
        self._restore_session = read_player_session(getattr(state, "data_dir", None))
        self._last_position_ms = 0
        self._last_session_save = 0.0
        self._session_timer = QTimer(self)
        self._session_timer.setSingleShot(True)
        self._session_timer.setInterval(1200)
        self._session_timer.timeout.connect(self._save_session)

    # ---------- 播放会话持久化（重启恢复） ----------
    def _session_snapshot(self) -> dict:
        row = self._current_row
        index = self.index
        if row is None and isinstance(index, int) and 0 <= index < len(self.queue):
            row = self.queue[index]
        pos = self._last_position_ms
        if self._player is not None and row is not None:
            try:
                if self._player.source().isValid():
                    current = int(self._player.position() or 0)
                    if current > 0:
                        pos = current
            except Exception:
                pass
        return {
            "version": 1,
            "platform": self.platform,
            "queue": [dict(r) for r in self.queue if isinstance(r, dict)],
            "index": int(index) if row is not None else -1,
            "position_ms": max(0, int(pos or 0)),
            "duration_ms": max(0, int(self._duration_ms or 0)),
            "liked_all": bool(self._liked_all),
            "saved_at": int(time.time()),
        }

    def _schedule_session_save(self) -> None:
        try:
            if not self._session_timer.isActive():
                self._session_timer.start()
        except Exception:
            pass

    def _save_session(self, force: bool = False) -> None:
        path = _session_path(getattr(self.state, "data_dir", None))
        if path is None:
            return
        now = time.time()
        if not force and now - self._last_session_save < 1.0:
            return
        self._last_session_save = now
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(json.dumps(self._session_snapshot(), ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, path)
        except Exception:
            pass

    def restore_last_session(self) -> bool:
        """恢复上次播放的队列、歌曲与进度（不自动出声）。"""
        session = self._restore_session
        if not isinstance(session, dict):
            return False
        platform = str(session.get("platform") or "")
        if platform != self.platform:
            return False
        rows = session.get("queue")
        try:
            idx = int(session.get("index", -1))
            pos = max(0, int(session.get("position_ms", 0) or 0))
        except (TypeError, ValueError):
            return False
        if not isinstance(rows, list) or not rows or not (0 <= idx < len(rows)):
            return False
        clean_rows = [dict(r) for r in rows if isinstance(r, dict)]
        if len(clean_rows) != len(rows):
            return False
        self._restore_session = None
        self.stop()
        self.queue = clean_rows
        self.index = idx
        self._current_row = dict(clean_rows[idx])
        self._liked_all = bool(session.get("liked_all"))
        self._shuffle_history = []
        self._last_position_ms = pos
        if self._liked_all:
            self._liked_set(platform).update(song_key(r) for r in clean_rows)
        self.queue_changed.emit(list(self.queue))
        self._load_current(autoplay=False, resume_ms=pos)
        if pos > 0:
            self.message.emit(f"已恢复上次播放进度：{format_time(pos)}")
        return True

    # ---------- 基础状态 ----------
    def current_row(self) -> dict | None:
        return self._current_row

    def current_info(self) -> dict | None:
        return self._info

    def emit_ui_state(self) -> None:
        """主题换肤重建视图后，把当前播放器状态重放给新控件，不触碰音频输出。"""
        row = self._current_row
        queue = list(self.queue)
        self.queue_changed.emit(queue)
        self.play_mode_changed.emit(self.play_mode)
        self.volume_changed.emit(int(self._volume))
        self.quality_changed.emit(self.quality_mode, str((self._info or {}).get("quality_label") or ""))
        info = self._info or {}
        self.qualities_changed.emit({
            "available": list(self.available_qualities),
            "actual_mode": self.actual_quality_mode,
            "actual_label": str(info.get("quality_label") or ""),
            "requested": self.quality_mode,
            "loading": bool(self._loading),
        })
        if not isinstance(row, dict):
            self.track_changed.emit(None)
            self.playback_changed.emit(False)
            self.loading_changed.emit(False)
            self.position_changed.emit(0, 0)
            self.lyrics_loaded.emit(LyricsPayload([], []))
            self.comments_ready.emit({"count": 0, "display": "", "loading": False})
            self.cover_changed.emit(None)
            self.liked_changed.emit(False)
            return

        platform = getattr(self, "_current_platform", "") or self._row_platform(row)
        loading = bool(self._loading)
        if loading:
            meta = {
                "row": dict(row), "index": self.index, "total": len(queue),
                "loading": True, "quality_mode": self.quality_mode, "platform": platform,
            }
        else:
            meta = {
                "row": dict(row), "index": self.index, "total": len(queue),
                "loading": False, "quality_mode": self.quality_mode, "platform": platform,
                "vip": bool(info.get("vip")), "trial": bool(info.get("trial")),
                "quality_label": str(info.get("quality_label") or ""),
                "duration_ms": int(self._duration_ms or 0),
            }
        self.track_changed.emit(meta)
        self.loading_changed.emit(loading)
        self.liked_changed.emit(self.is_liked(row))

        key = song_key(row)
        cover_url = str(info.get("cover_url") or "")
        self.cover_changed.emit(self._cover_cache.get(cover_url) if cover_url else None)

        lyr_key = (platform, key)
        cached_lyrics = self._lyrics_cache.get(lyr_key)
        if isinstance(cached_lyrics, LyricsPayload):
            self.lyrics_loaded.emit(LyricsPayload(list(cached_lyrics), cached_lyrics.lines))
        elif cached_lyrics is not None:
            self.lyrics_loaded.emit(list(cached_lyrics))
        else:
            self.lyrics_loaded.emit(LyricsPayload([], []))

        comments_key = (platform, key, self.quality_mode, "comments")
        cached_comments = self._comment_cache.get(comments_key)
        if isinstance(cached_comments, dict):
            payload = dict(cached_comments)
            payload["loading"] = False
            self.comments_ready.emit(payload)
        else:
            self.comments_ready.emit({"count": 0, "display": "", "loading": False})

        playing = False
        pos = int(self._last_position_ms or 0)
        dur = int(self._duration_ms or 0)
        if self._player is not None:
            try:
                if QMediaPlayer is not None:
                    playing = self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
                if self._player.source().isValid():
                    current = int(self._player.position() or 0)
                    if current > 0:
                        pos = current
                    player_dur = int(self._player.duration() or 0)
                    if player_dur > 0:
                        dur = player_dur
            except Exception:
                pass
        self.playback_changed.emit(bool(playing))
        self.position_changed.emit(pos, dur)

    def volume(self) -> int:
        return int(self._volume)

    def _row_platform(self, row: dict | None) -> str:
        if isinstance(row, dict):
            p = str(row.get("_platform") or row.get("sourcePlatform") or "").strip()
            if p in ("qq", "netease"):
                return p
        return self.platform

    def active_platform(self) -> str:
        return self._row_platform(self._current_row if self._current_row is not None else None)

    def provider(self):
        return self.state.platform(self.active_platform())

    def _ensure_player(self) -> bool:
        if self._player is not None:
            return True
        if not MULTIMEDIA_AVAILABLE or QMediaPlayer is None or QAudioOutput is None:
            return False
        self._audio = QAudioOutput(self)
        self._apply_audio_volume()
        self._player = QMediaPlayer(self)
        self._player.setAudioOutput(self._audio)
        self._player.positionChanged.connect(self._on_player_position)
        self._player.durationChanged.connect(self._on_player_duration)
        self._player.playbackStateChanged.connect(self._on_playback_state)
        self._player.mediaStatusChanged.connect(self._on_media_status)
        self._player.errorOccurred.connect(self._on_player_error)
        return True

    # ---------- 音量淡入淡出 ----------
    def _apply_audio_volume(self) -> None:
        if self._audio is None:
            return
        try:
            base = max(0, min(100, int(self._volume))) / 100.0
            gain = max(0.0, min(1.0, float(self._fade_gain)))
            self._audio.setVolume(base * gain)
        except Exception:
            pass

    def _cancel_fade(self, clear_pending: bool = True) -> None:
        self._fade_epoch += 1
        try:
            self._fade_timer.stop()
        except Exception:
            pass
        self._fade_done_cb = None
        self._fade_duration = 0
        if clear_pending:
            self._pending_pause = False

    def _start_fade(self, target: float, duration_ms: int, done=None) -> None:
        target = 1.0 if float(target) >= 0.5 else 0.0
        if getattr(theme, "REDUCE_MOTION", False):
            duration_ms = 0
        self._cancel_fade(clear_pending=False)
        self._fade_from = float(self._fade_gain)
        self._fade_to = float(target)
        if int(duration_ms) <= 0 or self._audio is None:
            self._fade_gain = target
            self._apply_audio_volume()
            self._fade_done_cb = None
            if done is not None:
                try:
                    done()
                except Exception:
                    pass
            return
        self._fade_duration = max(1, int(duration_ms))
        self._fade_epoch += 1
        epoch = self._fade_epoch
        self._fade_done_cb = (epoch, done) if done is not None else None
        self._fade_clock.restart()
        self._fade_timer.start()
        self._on_fade_tick()

    def _on_fade_tick(self) -> None:
        if self._fade_duration <= 0:
            try:
                self._fade_timer.stop()
            except Exception:
                pass
            return
        elapsed = max(0, int(self._fade_clock.elapsed())) if self._fade_clock.isValid() else self._fade_duration
        raw = min(1.0, elapsed / float(self._fade_duration))
        eased = smoothstep(raw)
        self._fade_gain = self._fade_from + (self._fade_to - self._fade_from) * eased
        self._apply_audio_volume()
        if raw >= 1.0:
            self._fade_gain = self._fade_to
            self._apply_audio_volume()
            try:
                self._fade_timer.stop()
            except Exception:
                pass
            self._fade_duration = 0
            pending = self._fade_done_cb
            self._fade_done_cb = None
            if pending is not None:
                epoch, cb = pending
                if epoch == self._fade_epoch and cb is not None:
                    try:
                        cb()
                    except Exception:
                        pass

    def _fade_out_then(self, callback) -> None:
        """先淡出到 0 再执行下一步；无音频输出时直接执行。"""
        if self._audio is None or self._fade_gain <= 0.001:
            self._fade_gain = 0.0
            self._apply_audio_volume()
            try:
                callback()
            except Exception:
                pass
            return
        self._start_fade(0.0, FADE_OUT_MS, callback)

    def _prepare_fade_in(self) -> None:
        """切源/重播前把增益归零，等播放真正开始后淡入。"""
        self._cancel_fade()
        self._pending_fade_in = True
        self._fade_gain = 0.0
        self._apply_audio_volume()

    def _begin_fade_in(self) -> None:
        self._pending_fade_in = False
        self._start_fade(1.0, FADE_IN_MS)

    def _maybe_start_pending_fade(self) -> None:
        if not self._pending_fade_in or self._player is None:
            return
        try:
            if self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                self._begin_fade_in()
        except Exception:
            pass

    def _switch_with_fade_out(self, callback) -> None:
        """手动切歌/切音质：正在有声播放时先淡出 140ms 再执行切换。"""
        self._pending_pause = False
        if self._audio is not None and self._player is not None and self._fade_gain > 0.001:
            try:
                playing = self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
            except Exception:
                playing = False
            if playing:
                self._fade_out_then(callback)
                return
        try:
            callback()
        except Exception:
            pass

    # ---------- 配置 ----------
    def _save_settings_later(self) -> None:
        try:
            self._save_timer.start(400)
        except Exception:
            pass

    def _write_settings(self) -> None:
        try:
            cfg = load_config(self.state.data_dir) or {}
            cfg["player"] = {
                "quality": self.quality_mode,
                "play_mode": self.play_mode,
                # 保留旧字段，方便回退旧版本时仍知道当时是否为随机播放
                "shuffle": self.play_mode == PLAY_MODE_RANDOM,
                "volume": int(self._volume),
            }
            save_config(cfg, self.state.data_dir)
        except Exception:
            pass

    # ---------- 平台与队列 ----------
    def set_platform(self, platform: str) -> None:
        platform = str(platform or "qq")
        if platform == self.platform and not self.queue and self._current_row is None:
            return
        self.platform = platform
        self.stop()
        self.queue = []
        self.index = -1
        self._current_row = None
        self._info = None
        self._liked_all = False
        self._shuffle_history = []
        self._duration_ms = 0
        self._resume_ms = 0
        self.queue_changed.emit([])
        self.track_changed.emit(None)
        self.position_changed.emit(0, 0)
        self.comments_ready.emit({"count": 0, "display": "", "loading": False})
        self.cover_changed.emit(None)
        self.liked_changed.emit(False)
        self.quality_changed.emit(self.quality_mode, "")
        self.play_mode_changed.emit(self.play_mode)
        self.shuffle_changed.emit(self.shuffle)
        self.playback_changed.emit(False)
        self._save_session(force=True)

    def play_queue(self, platform: str, rows, index: int, liked_all: bool = False) -> None:
        rows_list = [dict(r) for r in (rows or []) if isinstance(r, dict)]
        try:
            idx = int(index)
        except (TypeError, ValueError):
            return
        if not rows_list or idx < 0 or idx >= len(rows_list):
            return
        target_platform = str(platform or self.platform)

        def start():
            self.platform = target_platform
            self.stop()
            for r in rows_list:
                if not str(r.get("_platform") or "").strip():
                    r["_platform"] = target_platform
            self.queue = rows_list
            self.index = idx
            self._liked_all = bool(liked_all)
            if liked_all:
                self._liked_set(self.platform).update(song_key(r) for r in rows_list)
            self._shuffle_history = []
            self._last_position_ms = 0
            self.queue_changed.emit(list(self.queue))
            self._load_current(autoplay=True, resume_ms=0)

        self._switch_with_fade_out(start)

    def play_index(self, index: int, autoplay: bool = True) -> None:
        try:
            idx = int(index)
        except (TypeError, ValueError):
            return
        if 0 <= idx < len(self.queue):
            def start():
                if self.play_mode == PLAY_MODE_RANDOM and self.index != idx and self.index >= 0:
                    self._shuffle_history.append(self.index)
                self.index = idx
                self._last_position_ms = 0
                self._load_current(autoplay=autoplay, resume_ms=0)
            self._switch_with_fade_out(start)

    # ---------- 正在播放页的队列操作 ----------
    def play_next(self, index: int) -> bool:
        """把队列中的某一首移到当前歌曲之后，作为下一首播放。"""
        try:
            idx = int(index)
        except (TypeError, ValueError):
            return False
        if not (0 <= idx < len(self.queue)) or idx == self.index:
            return False
        row = self.queue.pop(idx)
        if self.index >= 0 and idx < self.index:
            self.index -= 1
        if self.index >= 0:
            insert_at = min(len(self.queue), self.index + 1)
        else:
            insert_at = 0
        self.queue.insert(insert_at, row)
        self._shuffle_history = []
        self.queue_changed.emit(list(self.queue))
        self._schedule_session_save()
        return True

    def remove_from_queue(self, index: int) -> bool:
        """从队列移除一首；移除正在播放的歌曲时自动切到下一首（若还有）。"""
        try:
            idx = int(index)
        except (TypeError, ValueError):
            return False
        if not (0 <= idx < len(self.queue)):
            return False
        if idx != self.index:
            self.queue.pop(idx)
            if self.index > idx:
                self.index -= 1
                self._last_position_ms = 0
            self.queue_changed.emit(list(self.queue))
            self._schedule_session_save()
            return True
        if len(self.queue) <= 1:
            self.clear_queue()
            return True
        remaining = self.queue[:idx] + self.queue[idx + 1:]

        def start():
            self.queue = remaining
            self.index = min(idx, len(remaining) - 1)
            self._shuffle_history = []
            self._last_position_ms = 0
            self.queue_changed.emit(list(self.queue))
            self._load_current(autoplay=True, resume_ms=0)

        self._switch_with_fade_out(start)
        return True

    def clear_queue(self) -> None:
        """清空播放队列并停止当前播放。"""
        try:
            self.stop()
        except Exception:
            pass
        self.queue = []
        self.index = -1
        self._current_row = None
        self._info = None
        self._liked_all = False
        self._shuffle_history = []
        self._duration_ms = 0
        self._resume_ms = 0
        self._last_position_ms = 0
        self.queue_changed.emit([])
        self.lyrics_loaded.emit([])
        self.track_changed.emit(None)
        self.position_changed.emit(0, 0)
        self.comments_ready.emit({"count": 0, "display": "", "loading": False})
        self.cover_changed.emit(None)
        self.liked_changed.emit(False)
        self._save_session(force=True)

    def _next_random_index(self) -> int:
        if len(self.queue) <= 1:
            return 0 if self.queue else -1
        choices = [i for i in range(len(self.queue)) if i != self.index]
        return random.choice(choices) if choices else 0

    def next(self) -> None:
        """手动「下一首」：任何模式都立即切歌；顺序模式仅影响自然播完的末尾行为。"""
        if not self.queue:
            return
        if self.play_mode == PLAY_MODE_RANDOM:
            if self.index >= 0:
                self._shuffle_history.append(self.index)
            nxt = self._next_random_index()
        else:
            nxt = (self.index + 1) % len(self.queue)

        def start():
            self.index = nxt
            self._load_current(autoplay=True, resume_ms=0)

        self._switch_with_fade_out(start)

    def previous(self) -> None:
        if not self.queue:
            return
        if self.play_mode == PLAY_MODE_RANDOM and self._shuffle_history:
            prev = self._shuffle_history.pop()
        else:
            prev = (self.index - 1) % len(self.queue)

        def start():
            self.index = prev
            self._load_current(autoplay=True, resume_ms=0)

        self._switch_with_fade_out(start)

    def _replay_current(self) -> None:
        """单曲循环自然播完：当前音频从头再播，不重新请求播放地址。"""
        player = self._player
        if player is not None:
            try:
                player.setPosition(0)
                self._prepare_fade_in()
                player.play()
                QTimer.singleShot(0, self._maybe_start_pending_fade)
                return
            except Exception:
                pass
        self._load_current(autoplay=True, resume_ms=0)

    def _on_track_finished(self) -> None:
        """自然播完一首后的动作：单曲重播 / 顺序停住 / 其余交给 next()。"""
        if not self.queue or self.index < 0 or self.index >= len(self.queue):
            return
        mode = self.play_mode
        if mode == PLAY_MODE_SINGLE:
            self._replay_current()
            return
        if mode == PLAY_MODE_ORDER and self.index >= len(self.queue) - 1:
            self.stop()
            return
        self.next()

    # ---------- 播放 ----------
    def _load_current(self, autoplay: bool = True, resume_ms: int = 0) -> None:
        if self.index < 0 or self.index >= len(self.queue):
            return
        row = dict(self.queue[self.index])
        self._current_row = row
        self._resolve_token += 1
        token = self._resolve_token
        self._info = None
        self._pending_autoplay = bool(autoplay)
        self._resume_ms = max(0, int(resume_ms or 0))
        self._last_position_ms = self._resume_ms
        self._duration_ms = 0
        self._fallback_for_token = -1
        self._loading = True
        self.available_qualities = []
        self.actual_quality_mode = ""
        platform = self._row_platform(row)
        self._current_platform = platform
        quality = self.quality_mode
        provider = self.state.platform(platform)
        key = song_key(row)

        self.track_changed.emit({
            "row": row, "index": self.index, "total": len(self.queue),
            "loading": True, "quality_mode": quality, "platform": platform,
        })
        self.loading_changed.emit(True)
        self.cover_changed.emit(None)
        self.liked_changed.emit(self.is_liked(row))
        self.comments_ready.emit({"count": 0, "display": "", "loading": True})
        self.quality_changed.emit(quality, "")
        self.qualities_changed.emit({
            "available": [], "actual_mode": "", "actual_label": "",
            "requested": quality, "loading": True,
        })
        self.position_changed.emit(self._resume_ms, 0)
        self._schedule_session_save()

        info_key = (platform, key, quality)
        cached_info = self._info_cache.get(info_key)
        if cached_info and time.time() - cached_info[0] < 600:
            self._on_info_ready(token, row, platform, dict(cached_info[1]))
        else:
            def work(_log):
                return provider.play_url(row, quality=quality)

            def done(info):
                if token != self._resolve_token:
                    return
                if isinstance(info, dict):
                    self._info_cache[info_key] = (time.time(), dict(info))
                self._on_info_ready(token, row, platform, info)

            def failed(msg):
                if token != self._resolve_token:
                    return
                self._loading = False
                self.loading_changed.emit(False)
                if self._player is not None:
                    try:
                        self._player.stop()
                    except Exception:
                        pass
                self.error.emit(self._enrich_play_error(str(msg), platform))

            run_task(self, work, done, failed)

        # 歌词异步加载（同时取逐字歌词，无逐字时自动回落逐行 LRC）
        lyr_key = (platform, key)
        if lyr_key in self._lyrics_cache:
            cached = self._lyrics_cache[lyr_key]
            if isinstance(cached, LyricsPayload):
                self.lyrics_loaded.emit(LyricsPayload(list(cached), cached.lines))
            else:
                self.lyrics_loaded.emit(list(cached))
        else:
            def lwork(_log):
                doc_fn = getattr(provider, "lyrics_document", None)
                doc = {}
                if callable(doc_fn):
                    try:
                        doc = doc_fn(row) or {}
                    except Exception:
                        doc = {}
                lrc = str(doc.get("lrc") or "") if isinstance(doc, dict) else ""
                word = str(doc.get("word") or "") if isinstance(doc, dict) else ""
                if not lrc and not word:
                    lrc = provider.lyrics(row)
                return build_lyrics_payload(lrc, word)

            def ldone(entries):
                if token != self._resolve_token:
                    return
                if not isinstance(entries, LyricsPayload):
                    entries = LyricsPayload([], [])
                self._lyrics_cache[lyr_key] = entries
                self.lyrics_loaded.emit(entries)

            def lfailed(_msg):
                if token != self._resolve_token:
                    return
                empty = LyricsPayload([], [])
                self._lyrics_cache[lyr_key] = empty
                self.lyrics_loaded.emit(LyricsPayload([], []))

            run_task(self, lwork, ldone, lfailed)

        # 评论数异步加载
        if info_key + ("comments",) in self._comment_cache:
            payload = dict(self._comment_cache[info_key + ("comments",)])
            payload["loading"] = False
            self.comments_ready.emit(payload)
        else:
            def cwork(_log):
                return provider.comment_count(row)

            def cdone(res):
                if token != self._resolve_token:
                    return
                payload = dict(res or {})
                payload.setdefault("count", 0)
                payload.setdefault("display", format_comment_count(payload.get("count", 0)))
                self._comment_cache[info_key + ("comments",)] = dict(payload)
                payload["loading"] = False
                self.comments_ready.emit(payload)

            def cfailed(_msg):
                if token != self._resolve_token:
                    return
                self.comments_ready.emit({"count": 0, "display": "", "loading": False})

            run_task(self, cwork, cdone, cfailed)

    def _enrich_play_error(self, message: str, platform: str) -> str:
        other = "netease" if platform == "qq" else "qq"
        other_name = "网易云音乐" if other == "netease" else "QQ 音乐"
        text = str(message or "")
        keywords = ("VIP", "会员", "版权", "付费", "受限", "下架", "地区", "试听", "无法播放", "登录")
        if any(k in text for k in keywords):
            return f"{text}。可切换到{other_name}搜索同一歌曲，不会自动跨平台播放或借用资料。"
        return text

    def _on_info_ready(self, token: int, row: dict, platform: str, info) -> None:
        if token != self._resolve_token:
            return
        if not isinstance(info, dict) or not info.get("url"):
            self._loading = False
            self.loading_changed.emit(False)
            self.error.emit("没有获取到可播放的音频地址")
            return
        self._info = dict(info)
        self._loading = False
        self.loading_changed.emit(False)
        try:
            self._duration_ms = int(info.get("duration_ms") or 0)
        except (TypeError, ValueError):
            self._duration_ms = 0
        quality_label = str(info.get("quality_label") or "")
        available = normalize_available_qualities(info.get("available_qualities"))
        actual_mode = normalize_quality(info.get("quality_level") or self.quality_mode)
        if not available and quality_label:
            available = normalize_available_qualities([{
                "mode": actual_mode, "label": quality_label,
                "size_bytes": 0, "vip": bool(info.get("vip")),
            }])
        self.available_qualities = available
        self.actual_quality_mode = actual_mode
        self.quality_changed.emit(self.quality_mode, quality_label)
        self.qualities_changed.emit({
            "available": list(available), "actual_mode": actual_mode,
            "actual_label": quality_label, "requested": self.quality_mode, "loading": False,
        })
        self.track_changed.emit({
            "row": row, "index": self.index, "total": len(self.queue),
            "loading": False, "quality_mode": self.quality_mode, "platform": platform,
            "vip": bool(info.get("vip")), "trial": bool(info.get("trial")),
            "quality_label": quality_label, "duration_ms": self._duration_ms,
        })
        if info.get("trial"):
            # 试听片段是账号没有会员权益的直接证据：同步校正 provider 与顶栏/登录卡片状态
            provider = self.state.platform(platform)
            try:
                if hasattr(provider, "mark_vip_status"):
                    provider.mark_vip_status(False)
                self.vip_corrected.emit(platform, False)
            except Exception:
                pass
        if QUALITY_RANK.get(actual_mode, 0) < QUALITY_RANK.get(self.quality_mode, 0) and quality_label:
            wanted = QUALITY_DESCS.get(self.quality_mode, self.quality_mode)
            self.message.emit(f"当前歌曲没有可用的 {QUALITY_LABELS.get(self.quality_mode, self.quality_mode)} 音质，已自动降级为 {quality_label} 播放")

        cover_url = str(info.get("cover_url") or "")
        if cover_url:
            if cover_url in self._cover_cache:
                self.cover_changed.emit(self._cover_cache[cover_url])
            else:
                referer = "https://y.qq.com/" if platform == "qq" else "https://music.163.com/"

                def cover_work(_log):
                    resp = requests.get(cover_url, timeout=8, headers={"User-Agent": "Mozilla/5.0", "Referer": referer})
                    resp.raise_for_status()
                    return resp.content if len(resp.content) > 100 else b""

                def cover_done(data):
                    if token != self._resolve_token or not data:
                        return
                    pix = QPixmap()
                    if pix.loadFromData(data):
                        self._cover_cache[cover_url] = pix
                        self.cover_changed.emit(pix)

                run_task(self, cover_work, cover_done, lambda _msg: None)
        else:
            self.cover_changed.emit(None)

        if not self._ensure_player():
            self.error.emit("当前环境缺少音频播放组件（QtMultimedia），无法播放")
            return

        cache_path = self._cache_path(info, row, platform, self.quality_mode)
        try:
            use_cache = cache_path.exists() and cache_path.stat().st_size > 100 * 1024
        except Exception:
            use_cache = False
        source = QUrl.fromLocalFile(str(cache_path)) if use_cache else QUrl(str(info["url"]))
        try:
            if self._duration_ms > 0:
                self._resume_ms = min(self._resume_ms, self._duration_ms)
            self._prepare_fade_in()
            self._player.setSource(source)
            if self._pending_autoplay:
                self._player.play()
                QTimer.singleShot(0, self._maybe_start_pending_fade)
            self.position_changed.emit(self._resume_ms, self._duration_ms)
        except Exception as e:  # noqa: BLE001
            self.error.emit(f"播放器启动失败：{e}")
        self._schedule_session_save()

    def toggle_play(self) -> None:
        if not self.queue or self.index < 0:
            return
        if self._player is None or self._info is None or not self._player.source().isValid():
            self._load_current(autoplay=True, resume_ms=0)
            return
        if self._pending_pause:
            # 淡出期间再次点击：取消暂停并淡回当前音量
            self._pending_pause = False
            self._pending_fade_in = False
            self._start_fade(1.0, FADE_IN_MS)
            return
        if self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            def pause_now():
                self._pending_pause = False
                self._fade_gain = 0.0
                self._apply_audio_volume()
                if self._player is not None:
                    try:
                        self._player.pause()
                    except Exception:
                        pass
            if self._audio is not None and self._fade_gain > 0.001:
                self._pending_pause = True
                self._fade_out_then(pause_now)
            else:
                pause_now()
        else:
            self._pending_pause = False
            self._prepare_fade_in()
            self._player.play()
            QTimer.singleShot(0, self._maybe_start_pending_fade)

    def stop(self) -> None:
        self._resolve_token += 1
        self._cancel_fade()
        self._pending_fade_in = False
        self._loading = False
        self.loading_changed.emit(False)
        if self._player is not None:
            try:
                self._player.stop()
                self._player.setSource(QUrl())
            except Exception:
                pass
        self._fade_gain = 0.0
        self._apply_audio_volume()
        self._resume_ms = 0
        self.playback_changed.emit(False)

    def seek(self, ms: int) -> None:
        if self._player is None or not self._player.source().isValid():
            return
        try:
            self._player.setPosition(max(0, int(ms)))
        except Exception:
            pass

    def set_volume(self, value: int) -> None:
        try:
            v = max(0, min(100, int(value)))
        except (TypeError, ValueError):
            v = 0
        self._volume = v
        if v > 0:
            self._last_volume = v
        self._apply_audio_volume()
        self.volume_changed.emit(v)
        self._save_settings_later()

    def toggle_mute(self) -> None:
        if self._volume > 0:
            self.set_volume(0)
        else:
            self.set_volume(self._last_volume or 70)

    @property
    def shuffle(self) -> bool:
        """旧接口兼容：随机播放是四种模式之一。"""
        return self.play_mode == PLAY_MODE_RANDOM

    @shuffle.setter
    def shuffle(self, enabled: bool) -> None:
        self.play_mode = PLAY_MODE_RANDOM if bool(enabled) else PLAY_MODE_ORDER

    def set_play_mode(self, mode: str) -> None:
        mode = normalize_play_mode(mode, "")
        if not mode:
            return
        if mode == self.play_mode:
            self.play_mode_changed.emit(self.play_mode)
            self.shuffle_changed.emit(self.shuffle)
            return
        self.play_mode = mode
        self._shuffle_history = []
        self.play_mode_changed.emit(self.play_mode)
        self.shuffle_changed.emit(self.shuffle)
        self._save_settings_later()

    def set_shuffle(self, enabled: bool) -> None:
        self.set_play_mode(PLAY_MODE_RANDOM if bool(enabled) else PLAY_MODE_ORDER)

    def set_quality(self, mode: str) -> None:
        mode = normalize_quality(mode)
        if mode == self.quality_mode:
            self.quality_changed.emit(self.quality_mode, str((self._info or {}).get("quality_label") or ""))
            return
        self.quality_mode = mode
        self._save_settings_later()
        self.quality_changed.emit(self.quality_mode, "")
        if self._current_row is not None and self.index >= 0:
            was_playing = False
            pos = 0
            if self._player is not None:
                try:
                    was_playing = self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
                    pos = int(self._player.position() or 0)
                except Exception:
                    was_playing, pos = False, 0
            if was_playing:
                self._switch_with_fade_out(lambda: self._load_current(autoplay=True, resume_ms=pos))
            else:
                self._load_current(autoplay=False, resume_ms=pos)

    # ---------- 媒体信号 ----------
    def _on_player_position(self, ms) -> None:
        total = 0
        if self._player is not None:
            try:
                total = int(self._player.duration() or 0)
            except Exception:
                total = 0
        if total <= 0:
            total = self._duration_ms
        self._last_position_ms = int(ms or 0)
        self.position_changed.emit(self._last_position_ms, max(0, total))
        self._schedule_session_save()

    def _on_player_duration(self, dur) -> None:
        try:
            d = int(dur or 0)
        except (TypeError, ValueError):
            d = 0
        if d > 0:
            self._duration_ms = d
            pos = 0
            if self._player is not None:
                try:
                    pos = int(self._player.position() or 0)
                except Exception:
                    pos = 0
            self.position_changed.emit(pos, d)

    def _on_playback_state(self, state) -> None:
        playing = QMediaPlayer is not None and state == QMediaPlayer.PlaybackState.PlayingState
        if playing and self._pending_fade_in:
            self._begin_fade_in()
        self.playback_changed.emit(bool(playing))
        self._schedule_session_save()

    def _on_media_status(self, status) -> None:
        if QMediaPlayer is None:
            return
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            QTimer.singleShot(0, self._on_track_finished)
        elif status in (QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.BufferedMedia):
            if self._player is not None and self._resume_ms > 0:
                resume = int(self._resume_ms)
                self._resume_ms = 0
                try:
                    self._player.setPosition(resume)
                except Exception:
                    pass
        elif status == QMediaPlayer.MediaStatus.InvalidMedia:
            self._handle_media_failure("播放器无法打开该音频")

    def _on_player_error(self, error, error_string="") -> None:
        if QMediaPlayer is None:
            return
        try:
            if error == QMediaPlayer.Error.NoError:
                return
        except Exception:
            pass
        self._handle_media_failure(str(error_string or error))

    def _handle_media_failure(self, msg: str) -> None:
        token = self._resolve_token
        info = self._info
        row = self._current_row
        if not info or not row:
            self.error.emit(f"播放失败：{msg}")
            return
        url = str(info.get("url") or "")
        playing_local = False
        if self._player is not None:
            try:
                playing_local = bool(self._player.source().isLocalFile())
            except Exception:
                playing_local = False
        if url.startswith("http") and not playing_local:
            if self._fallback_for_token == token:
                # 在线地址失败后已经触发过缓存兜底，忽略随后重复的 InvalidMedia 信号
                return
            self._start_local_fallback(token, info, row)
            return
        self._loading = False
        self.loading_changed.emit(False)
        self.error.emit(f"播放失败：{msg}")

    # ---------- 本地缓存兜底 ----------
    def _cache_dir(self):
        path = self.state.data_dir / "player_cache"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _cache_path(self, info: dict, row: dict, platform: str, mode: str):
        url = str((info or {}).get("url") or "")
        ext = os.path.splitext(urlparse(url).path)[1].lower()
        if ext not in (".mp3", ".flac", ".m4a", ".aac", ".ogg", ".wav"):
            ext = ".mp3"
        sid = re.sub(r"[^0-9A-Za-z_-]", "_", str((row or {}).get("song_id") or ""))[:40] or "track"
        level = re.sub(r"[^0-9A-Za-z]", "", str((info or {}).get("quality_level") or mode))
        return self._cache_dir() / f"{platform}_{sid}_{mode}_{level}{ext}"

    def _download_to_cache(self, url: str, path, platform: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".part")
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Referer": "https://y.qq.com/" if platform == "qq" else "https://music.163.com/",
        }
        with requests.get(url, headers=headers, stream=True, timeout=(10, 60)) as resp:
            resp.raise_for_status()
            with open(tmp, "wb") as fh:
                for chunk in resp.iter_content(chunk_size=64 * 1024):
                    if chunk:
                        fh.write(chunk)
        try:
            size = tmp.stat().st_size
        except Exception:
            size = 0
        if size < 4096:
            try:
                tmp.unlink()
            except Exception:
                pass
            raise RuntimeError("下载的音频文件为空")
        os.replace(tmp, path)

    def _start_local_fallback(self, token: int, info: dict, row: dict) -> None:
        self._fallback_for_token = token
        self._loading = True
        self.loading_changed.emit(True)
        self.message.emit("在线播放失败，正在缓存到本地后重试…")
        platform = self._row_platform(row)
        mode = self.quality_mode
        url = str(info.get("url") or "")
        cache_path = self._cache_path(info, row, platform, mode)
        old_resume = int(self._resume_ms or 0)

        def work(_log):
            try:
                if cache_path.exists() and cache_path.stat().st_size > 100 * 1024:
                    return str(cache_path)
            except Exception:
                pass
            self._download_to_cache(url, cache_path, platform)
            return str(cache_path)

        def done(path):
            if token != self._resolve_token:
                return
            self._loading = False
            self.loading_changed.emit(False)
            if not self._ensure_player():
                self.error.emit("当前环境缺少音频播放组件（QtMultimedia），无法播放")
                return
            self._resume_ms = old_resume
            try:
                self._prepare_fade_in()
                self._player.setSource(QUrl.fromLocalFile(path))
                if self._pending_autoplay:
                    self._player.play()
                    QTimer.singleShot(0, self._maybe_start_pending_fade)
            except Exception as e:  # noqa: BLE001
                self.error.emit(f"播放失败：{e}")

        def failed(msg):
            if token != self._resolve_token:
                return
            self._loading = False
            self.loading_changed.emit(False)
            self.error.emit(f"播放失败：{msg}")

        run_task(self, work, done, failed)

    # ---------- 喜欢 / 更多 / 评论 ----------
    def _liked_set(self, platform: str) -> set[str]:
        if platform not in self._liked_sets:
            keys: set[str] = set()
            try:
                paths = self.state.paths(platform)
                for r in read_csv(paths["liked"]):
                    keys.add(song_key(r))
            except Exception:
                pass
            self._liked_sets[platform] = keys
        return self._liked_sets[platform]

    def is_liked(self, row: dict | None) -> bool:
        if not row:
            return False
        return song_key(row) in self._liked_set(self.active_platform())

    def toggle_like(self) -> None:
        row = self._current_row
        if not row or self._like_busy:
            return
        platform = self.active_platform()
        key = song_key(row)
        target = not self.is_liked(row)
        self._like_busy = True

        def work(_log):
            provider = self.state.platform(platform)
            if target:
                return provider.like_tracks([dict(row)], batch=1)
            return provider.unlike_tracks([dict(row)], batch=1)

        def done(res):
            self._like_busy = False
            try:
                ok = int((res or {}).get("ok", 0) or 0)
            except (TypeError, ValueError):
                ok = 0
            if ok <= 0:
                failed_list = (res or {}).get("failed") or []
                reason = str(failed_list[0].get("原因") or "") if failed_list else "平台没有确认成功"
                self.message.emit(f"喜欢操作未成功：{reason or '平台没有确认成功'}")
                return
            liked_set = self._liked_set(platform)
            if target:
                liked_set.add(key)
            else:
                liked_set.discard(key)
            current = self._current_row
            if current is not None and song_key(current) == key and self.active_platform() == platform:
                self.liked_changed.emit(bool(target))
            self.message.emit("已加入喜欢" if target else "已取消喜欢")

        def failed(msg):
            self._like_busy = False
            self.message.emit(f"喜欢操作失败：{msg}")

        run_task(self, work, done, failed)

    def copy_current_info(self) -> None:
        row = self._current_row
        if not row:
            return
        text = f"{row.get('歌名', '')} - {row.get('歌手', '')}".strip(" -")
        try:
            QGuiApplication.clipboard().setText(text)
            self.message.emit("已复制歌名和歌手")
        except Exception:
            pass

    def open_current_in_browser(self) -> None:
        row = self._current_row
        if not row:
            return
        try:
            url = self.provider().web_url(row) or ""
            if url:
                QDesktopServices.openUrl(QUrl(url))
        except Exception as e:  # noqa: BLE001
            self.message.emit(f"打开网页失败：{e}")

    def fetch_hot_comments(self, row: dict, owner, on_done, on_error) -> None:
        platform = self._row_platform(row)
        provider = self.state.platform(platform)
        row_copy = dict(row)
        run_task(owner, lambda _log: provider.hot_comments(row_copy, 30), on_done, on_error)

    def shutdown(self) -> None:
        """关闭窗口时完整停止并销毁播放器，避免 QtMultimedia / FFmpeg 线程拖住进程退出。"""
        self._save_session(force=True)
        try:
            self.stop()
        except Exception:
            pass
        try:
            if self._fade_timer.isActive():
                self._fade_timer.stop()
        except Exception:
            pass
        try:
            if self._save_timer.isActive():
                self._save_timer.stop()
            if self._session_timer.isActive():
                self._session_timer.stop()
        except Exception:
            pass
        try:
            self._write_settings()
        except Exception:
            pass
        player, audio = self._player, self._audio
        self._player = None
        self._audio = None
        if player is not None:
            try:
                player.blockSignals(True)
            except Exception:
                pass
            for action in (
                lambda: player.stop(),
                lambda: player.setSource(QUrl()),
                lambda: player.setAudioOutput(None),
                lambda: player.deleteLater(),
            ):
                try:
                    action()
                except Exception:
                    pass
        if audio is not None:
            try:
                audio.deleteLater()
            except Exception:
                pass
        try:
            from PySide6.QtCore import QCoreApplication, QEvent
            app = QCoreApplication.instance()
            if app is not None:
                app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        except Exception:
            pass


# =========================================================================
# 底部播放栏
# =========================================================================
class QualityItem(QFrame):
    """音质小窗中的单个档位行。"""

    clicked = Signal(str)

    def __init__(self, item: dict, selected: bool = False, parent=None):
        super().__init__(parent)
        self.mode = normalize_quality(item.get("mode") or item.get("label"))
        self.setObjectName("qualityItem")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(50)
        hl = QHBoxLayout(self)
        hl.setContentsMargins(8, 6, 10, 6)
        hl.setSpacing(10)

        mark = QLabel("✓" if selected else "")
        mark.setFixedSize(18, 18)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if selected:
            mark.setStyleSheet(
                f"background: {theme.ACCENT}; color: {theme.ON_ACCENT}; border-radius: 9px; "
                f"font-size: {theme.fs(8)}; font-weight: 700;"
            )
        else:
            mark.setStyleSheet(f"background: transparent; border: 1.5px solid {theme.BORDER_STRONG}; border-radius: 9px;")
        mark.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        hl.addWidget(mark, 0, Qt.AlignmentFlag.AlignVCenter)

        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(1)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)
        label = QLabel(str(item.get("label") or QUALITY_LABELS.get(self.mode, self.mode)))
        label.setStyleSheet(
            f"color: {theme.TEXT}; font-size: {theme.fs(10)}; font-weight: 700; background: transparent;"
        )
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        top.addWidget(label)
        if item.get("vip") and self.mode != "standard":
            badge = QLabel("VIP")
            badge.setObjectName("qualityVip")
            badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            top.addWidget(badge)
        top.addStretch(1)
        info.addLayout(top)

        desc = str(item.get("desc") or QUALITY_DESCS.get(self.mode, ""))
        size_text = format_quality_size(item.get("size_bytes"))
        sub_text = f"{desc}（{size_text}）" if size_text else desc
        sub = QLabel(sub_text)
        sub.setObjectName("qualityDesc")
        sub.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        info.addWidget(sub)
        hl.addLayout(info, 1)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit(self.mode)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class QualityPopup(QFrame):
    """类似 QQ 音乐的浅色音质选择小窗，只展示当前歌曲真实拥有的档位。"""

    quality_selected = Signal(str)

    def __init__(self, items: list[dict], current_mode: str = "", loading: bool = False,
                 empty_text: str = "", parent=None):
        super().__init__(
            parent,
            Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setObjectName("qualityPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.item_widgets: list[QualityItem] = []
        self._fade_anim: QPropertyAnimation | None = None

        # 外层透明留白承接自绘柔和阴影；卡片改为自绘毛玻璃，避免 QSS 圆角描边出现硬边框/方角。
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)
        self.card = GlassPopupCard(self)
        self.card.setObjectName("qualityGlassCard")
        outer.addWidget(self.card)

        cl = QVBoxLayout(self.card)
        cl.setContentsMargins(6, 6, 6, 6)
        cl.setSpacing(1)
        ordered = sorted(items or [], key=lambda it: -QUALITY_RANK.get(normalize_quality(it.get("mode")), 0))
        if ordered:
            for item in ordered:
                mode = normalize_quality(item.get("mode"))
                w = QualityItem(item, selected=(mode == normalize_quality(current_mode)), parent=self.card)
                w.clicked.connect(self._choose)
                cl.addWidget(w)
                self.item_widgets.append(w)
        else:
            msg = QLabel(empty_text or ("正在读取这首歌的音质…" if loading else "暂无这首歌的音质信息"))
            msg.setObjectName("qualityDesc")
            msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
            msg.setContentsMargins(14, 14, 14, 14)
            cl.addWidget(msg)
        self.setFixedWidth(240)

    def _capture_backdrop(self) -> None:
        """显示前抓主窗口同位置画面并缓存为模糊底图；失败时回退渐变底。"""
        self.card.set_backdrop(None)
        try:
            host = self.parentWidget()
            win = host.window() if host is not None else None
            if win is None or win is self or not win.isVisible():
                return
            shot = win.grab()
            if shot.isNull():
                return
            dpr = float(shot.devicePixelRatio() or 1.0)
            win_origin = win.mapToGlobal(QPoint(0, 0))
            lx = int(round((self.x() - win_origin.x()) * dpr))
            ly = int(round((self.y() - win_origin.y()) * dpr))
            pw = max(1, int(round(self.width() * dpr)))
            ph = max(1, int(round(self.height() * dpr)))
            region = shot.copy(QRect(lx, ly, pw, ph))
            if region.isNull() or region.width() < 4 or region.height() < 4:
                return
            blurred = _blur_backdrop_pixmap(region, QSize(pw, ph))
            if blurred is not None:
                blurred.setDevicePixelRatio(dpr)
                self.card.set_backdrop(blurred)
        except Exception:
            self.card.set_backdrop(None)

    def showEvent(self, event) -> None:  # noqa: N802
        self._capture_backdrop()
        super().showEvent(event)
        theme.apply_windows_popup_chrome(self)
        if not getattr(theme, "REDUCE_MOTION", False):
            try:
                self.setWindowOpacity(0.0)
                anim = QPropertyAnimation(self, b"windowOpacity", self)
                anim.setDuration(120)
                anim.setStartValue(0.0)
                anim.setEndValue(1.0)
                anim.setEasingCurve(QEasingCurve.Type.OutCubic)
                anim.start()
                self._fade_anim = anim
            except Exception:
                pass

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        geo = QRectF(self.card.geometry())
        painter.setPen(Qt.PenStyle.NoPen)
        for spread, dy, alpha in ((4.0, 4.0, 10), (2.5, 2.5, 16), (1.0, 1.0, 24)):
            shadow_rect = geo.adjusted(-spread, -spread + dy, spread, spread + dy)
            path = QPainterPath()
            path.addRoundedRect(shadow_rect, GlassPopupCard.RADIUS + spread * 0.5,
                                GlassPopupCard.RADIUS + spread * 0.5)
            painter.setBrush(QColor(0, 0, 0, alpha))
            painter.drawPath(path)
        painter.end()

    def _choose(self, mode: str) -> None:
        self.quality_selected.emit(normalize_quality(mode))
        self.close()


class ModeGlyph(QWidget):
    """播放模式矢量小图标；直接实时绘制，任意 DPI 都清晰。"""

    def __init__(self, mode: str, color: str, size: int = 18, parent=None):
        super().__init__(parent)
        self._mode = normalize_play_mode(mode)
        self._color = str(color)
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_color(self, color: str) -> None:
        if str(color) != self._color:
            self._color = str(color)
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        theme.paint_glyph(
            painter, PLAY_MODE_ICONS.get(self._mode, "shuffle"),
            QRectF(0, 0, self.width(), self.height()), QColor(self._color),
        )
        painter.end()


class PlayModeButton(QPushButton):
    """底部播放栏的播放模式主按钮：常态灰色，悬停变主题蓝并显示当前模式名，点击打开菜单。"""

    def __init__(self, icon_provider, parent=None):
        super().__init__(parent)
        self._icon_provider = icon_provider
        self._mode = PLAY_MODE_ORDER
        self._hovered = False
        self._icon_color = ""
        self.setObjectName("playerModeBtn")
        self.setFixedSize(30, 30)
        self.setIconSize(QSize(18, 18))
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh()

    def mode(self) -> str:
        return self._mode

    def set_mode(self, mode: str) -> None:
        self._mode = normalize_play_mode(mode)
        self._refresh()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self._refresh()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self._refresh()
        super().leaveEvent(event)

    def _refresh(self) -> None:
        label = PLAY_MODE_LABELS.get(self._mode, "顺序播放")
        kind = PLAY_MODE_ICONS.get(self._mode, "play_order")
        if not self.isEnabled():
            color = theme.TEXT_TERTIARY
        elif self._mode == PLAY_MODE_ORDER:
            # 顺序播放是默认态，保持次级灰；悬停才亮主题色。其余三模式常态用强调色。
            color = theme.ACCENT if self._hovered else theme.TEXT_SECONDARY
        else:
            color = theme.ACCENT
        self._icon_color = color
        self.setIcon(self._icon_provider(kind, color, 18))
        self.setToolTip(label)


class PlayModeItem(QFrame):
    """播放模式菜单单行：图标 + 文字，当前模式主题蓝高亮，悬停同样高亮。"""

    clicked = Signal(str)

    def __init__(self, mode: str, selected: bool = False, parent=None):
        super().__init__(parent)
        self.mode = normalize_play_mode(mode)
        self.selected = bool(selected)
        self._hovered = False
        self.setObjectName("playModeItem")
        self.setProperty("selected", "true" if self.selected else "false")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(40)
        hl = QHBoxLayout(self)
        hl.setContentsMargins(12, 0, 12, 0)
        hl.setSpacing(10)
        self.icon = ModeGlyph(self.mode, theme.TEXT_SECONDARY, 18, self)
        self.label = QLabel(PLAY_MODE_LABELS.get(self.mode, self.mode))
        self.label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        hl.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignVCenter)
        hl.addWidget(self.label, 1, Qt.AlignmentFlag.AlignVCenter)
        self._apply_colors()

    def _apply_colors(self) -> None:
        active = self.selected or self._hovered
        color = theme.ACCENT if active else theme.TEXT
        icon_color = theme.ACCENT if active else theme.TEXT_SECONDARY
        self.icon.set_color(icon_color)
        weight = 700 if self.selected else 400
        self.label.setStyleSheet(
            f"background: transparent; color: {color}; font-size: {theme.fs(10)}; "
            f"font-weight: {weight};"
        )
        self.setProperty("selected", "true" if self.selected else "false")
        self.setProperty("hovered", "true" if self._hovered else "false")
        style = self.style()
        if style is not None:
            style.unpolish(self)
            style.polish(self)
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self._apply_colors()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self._apply_colors()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit(self.mode)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class GlassPopupCard(QFrame):
    """播放模式弹层卡片：自绘应用内取样模糊背景、半透明染色、描边和顶部高光。"""

    RADIUS = 14

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("playModePopupCard")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._backdrop: QPixmap | None = None

    def set_backdrop(self, pixmap: QPixmap | None) -> None:
        self._backdrop = pixmap if isinstance(pixmap, QPixmap) and not pixmap.isNull() else None
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        r = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), self.RADIUS, self.RADIUS)
        painter.save()
        painter.setClipPath(path)
        dark = theme.current_mode() == "dark"
        if self._backdrop is not None:
            painter.drawPixmap(self.rect(), self._backdrop)
        else:
            # 抓图失败兜底：半透明渐变底
            grad = QLinearGradient(0, 0, 0, r.height())
            if dark:
                grad.setColorAt(0.0, QColor(36, 36, 40, 235))
                grad.setColorAt(1.0, QColor(24, 24, 28, 235))
            else:
                grad.setColorAt(0.0, QColor(255, 255, 255, 245))
                grad.setColorAt(1.0, QColor(248, 248, 250, 240))
            painter.fillRect(r, grad)
        # 半透明染色：浅色近白，深色中性灰（浮层保留轻磨砂）
        tint = QColor(255, 255, 255, 190) if not dark else QColor(24, 24, 28, 190)
        painter.fillRect(r, tint)
        # 顶部高光
        sheen = QLinearGradient(0, r.top(), 0, r.top() + r.height() * 0.46)
        sheen.setColorAt(0.0, QColor(255, 255, 255, 34 if dark else 80))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillRect(r, sheen)
        painter.restore()
        # 1px 玻璃描边
        border = QColor(theme.color_token("GLASS_LINE"))
        if not dark:
            border = QColor(255, 255, 255, 205)
        else:
            border = QColor(255, 255, 255, 42)
        painter.setPen(QPen(border, 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        # 顶部细亮边
        edge = QColor(theme.color_token("GLASS_EDGE"))
        edge.setAlpha(110 if dark else 235)
        painter.setPen(QPen(edge, 1.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(self.RADIUS, 1.0), QPointF(r.width() - self.RADIUS, 1.0))
        painter.end()


def _blur_backdrop_pixmap(pixmap: QPixmap, target_size: QSize) -> QPixmap | None:
    """把抓到的背景图降采样 4 倍、模糊后放大到目标尺寸，供毛玻璃弹层使用。"""
    try:
        if pixmap is None or pixmap.isNull():
            return None
        image = pixmap.toImage()
        if image.isNull():
            return None
        w = max(4, int(target_size.width()))
        h = max(4, int(target_size.height()))
        small_w = max(1, w // 4)
        small_h = max(1, h // 4)
        small = image.scaled(small_w, small_h, Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        # 再做一次极小缩放往返增强模糊，避免 4x 降采样后仍能看清文字边缘。
        blur = small.scaled(max(1, small_w // 2), max(1, small_h // 2),
                            Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        blur = blur.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
        out = QPixmap.fromImage(blur)
        return out if not out.isNull() else None
    except Exception:
        return None


class PlayModePopup(QFrame):
    """类似 QQ 音乐桌面端的播放模式菜单：四项、当前高亮、点选即切换，卡片为毛玻璃。"""

    mode_selected = Signal(str)

    def __init__(self, current_mode: str = PLAY_MODE_ORDER, parent=None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("playModePopup")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.item_widgets: dict[str, PlayModeItem] = {}
        self._fade_anim: QPropertyAnimation | None = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)
        self.card = GlassPopupCard(self)
        outer.addWidget(self.card)
        cl = QVBoxLayout(self.card)
        cl.setContentsMargins(5, 5, 5, 5)
        cl.setSpacing(2)
        current = normalize_play_mode(current_mode)
        for mode in PLAY_MODES:
            item = PlayModeItem(mode, selected=(mode == current), parent=self.card)
            item.clicked.connect(self._choose)
            cl.addWidget(item)
            self.item_widgets[mode] = item
        self.setFixedWidth(180)

    def _choose(self, mode: str) -> None:
        self.mode_selected.emit(normalize_play_mode(mode))
        self.close()

    def _capture_backdrop(self) -> None:
        """显示前抓主窗口同位置画面并缓存为模糊底图；失败时回退渐变底。"""
        self.card.set_backdrop(None)
        try:
            host = self.parentWidget()
            win = host.window() if host is not None else None
            if win is None or win is self or not win.isVisible():
                return
            shot = win.grab()
            if shot.isNull():
                return
            dpr = float(shot.devicePixelRatio() or 1.0)
            win_origin = win.mapToGlobal(QPoint(0, 0))
            lx = int(round((self.x() - win_origin.x()) * dpr))
            ly = int(round((self.y() - win_origin.y()) * dpr))
            pw = max(1, int(round(self.width() * dpr)))
            ph = max(1, int(round(self.height() * dpr)))
            region = shot.copy(QRect(lx, ly, pw, ph))
            if region.isNull() or region.width() < 4 or region.height() < 4:
                return
            blurred = _blur_backdrop_pixmap(region, QSize(pw, ph))
            if blurred is not None:
                blurred.setDevicePixelRatio(dpr)
                self.card.set_backdrop(blurred)
        except Exception:
            self.card.set_backdrop(None)

    def showEvent(self, event) -> None:  # noqa: N802
        self._capture_backdrop()
        super().showEvent(event)
        theme.apply_windows_popup_chrome(self)
        if not getattr(theme, "REDUCE_MOTION", False):
            try:
                self.setWindowOpacity(0.0)
                anim = QPropertyAnimation(self, b"windowOpacity", self)
                anim.setDuration(120)
                anim.setStartValue(0.0)
                anim.setEndValue(1.0)
                anim.setEasingCurve(QEasingCurve.Type.OutCubic)
                anim.start()
                self._fade_anim = anim
            except Exception:
                pass

    def paintEvent(self, event) -> None:  # noqa: N802
        # 在卡片外侧画柔和阴影（顶部弹层用透明 margin 承接）
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        geo = QRectF(self.card.geometry())
        painter.setPen(Qt.PenStyle.NoPen)
        for spread, dy, alpha in ((4.0, 4.0, 10), (2.5, 2.5, 16), (1.0, 1.0, 24)):
            shadow_rect = geo.adjusted(-spread, -spread + dy, spread, spread + dy)
            path = QPainterPath()
            path.addRoundedRect(shadow_rect, GlassPopupCard.RADIUS + spread * 0.5,
                                GlassPopupCard.RADIUS + spread * 0.5)
            painter.setBrush(QColor(0, 0, 0, alpha))
            painter.drawPath(path)
        painter.end()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)


class PlayerBar(QFrame):
    toggle_lyrics_requested = Signal()
    toggle_queue_requested = Signal()
    open_now_playing_requested = Signal()
    mini_mode_requested = Signal()

    _TABLER = {
        "play": "player-play", "pause": "player-pause", "prev": "player-track-prev",
        "next": "player-track-next", "shuffle": "shuffle", "volume": "volume-2",
        "mute": "volume-off", "heart": "heart", "heart_filled": "heart-filled",
        "queue": "playlist", "comment": "message-circle",
        "expand": "maximize", "mini": "pip",
    }

    def __init__(self, controller: PlayerController, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setObjectName("playerBar")
        self.setFixedHeight(theme.PLAYER_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._seeking = False
        self._loading = False
        self._playing = False
        self._meta: dict | None = None
        self._for_row = False
        self._syncing_volume = False
        self._duration_ms = 0
        self._comment_dialog: CommentsDialog | None = None
        self._quality_state: dict = {}
        self._quality_popup: QualityPopup | None = None
        self._mode_popup: PlayModePopup | None = None
        self._build()
        self._connect()
        self._apply_initial_state()
        self._on_cover(None)

    def _icon(self, kind: str, color: str = theme.TEXT_SECONDARY, size: int = 18):
        """统一使用 Tabler 图标（missing 项回退内置绘制）。"""
        name = self._TABLER.get(kind)
        if name:
            return theme.tabler_icon(name, color, size)
        return theme.make_icon(kind, color, size)

    def _icon_button(self, kind: str, tooltip: str, icon_size: int = 19, checkable: bool = False) -> QPushButton:
        btn = QPushButton()
        btn.setObjectName("playerIconBtn")
        btn.setFixedSize(30, 30)
        btn.setIcon(self._icon(kind, theme.TEXT_SECONDARY, icon_size))
        btn.setIconSize(QSize(icon_size, icon_size))
        btn.setToolTip(tooltip)
        btn.setCheckable(checkable)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        return btn

    def _build(self) -> None:
        root = QGridLayout(self)
        # 玻璃描边占 1px，上下边距收到 6，保证中间「控制行 + 4px 间距 + 进度行」总高 68px 完整显示
        root.setContentsMargins(20, 6, 20, 6)
        root.setHorizontalSpacing(14)
        root.setVerticalSpacing(0)

        # ---------- 左：封面 + 歌名/歌手 + 喜欢/评论/更多 ----------
        # 两侧容器都用 Ignored：Grid 只按 stretch 平分左右两列，保证中间 460px 严格居中；
        # 同时容器本身不覆盖中区，左侧整块点击区都能命中。
        left = QWidget()
        self._left_click_area = left
        left.setMinimumWidth(0)
        left.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        left.setCursor(Qt.CursorShape.PointingHandCursor)
        left.setToolTip("点击展开正在播放页")
        left.installEventFilter(self)
        ll = QHBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(10)
        self.cover_label = QLabel()
        self.cover_label.setFixedSize(48, 48)
        self.cover_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        ll.addWidget(self.cover_label, 0, Qt.AlignmentFlag.AlignVCenter)
        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(2)
        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(5)
        self.title_label = ElidedLabel("未在播放")
        self.title_label.setObjectName("playerTitle")
        self.title_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.vip_badge = QLabel("VIP")
        self.vip_badge.setObjectName("vipBadge")
        self.vip_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.vip_badge.hide()
        title_row.addWidget(self.title_label, 0)
        title_row.addWidget(self.vip_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        title_row.addStretch(1)
        info.addLayout(title_row)
        mini_row = QHBoxLayout()
        mini_row.setContentsMargins(0, 0, 0, 0)
        mini_row.setSpacing(2)
        self.heart_btn = self._icon_button("heart", "喜欢", 18)
        self.comment_btn = QPushButton("")
        self.comment_btn.setObjectName("playerMiniBtn")
        self.comment_btn.setIcon(self._icon("comment", theme.TEXT_SECONDARY, 16))
        self.comment_btn.setIconSize(QSize(16, 16))
        self.comment_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.comment_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.comment_btn.setToolTip("查看热门评论")
        self.more_btn = self._icon_button("more", "更多", 18)
        mini_row.addWidget(self.heart_btn)
        mini_row.addWidget(self.comment_btn)
        mini_row.addWidget(self.more_btn)
        mini_row.addStretch(1)
        info.addLayout(mini_row)
        info.addStretch(1)
        ll.addLayout(info, 1)

        # ---------- 中：播放模式/上一首/播放/下一首 + 进度 ----------
        # 固定宽度 + 左右等弹性列，保证整个中区严格居中于播放栏；播放键与进度条共用同一中轴。
        center = QWidget()
        self._center_panel = center
        center.setFixedWidth(460)
        center.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        cl = QVBoxLayout(center)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(4)

        ctrl_wrap = QWidget()
        ctrl_wrap.setFixedHeight(44)
        ctrl = QHBoxLayout(ctrl_wrap)
        ctrl.setContentsMargins(0, 0, 0, 0)
        ctrl.setSpacing(10)
        # 顺序/随机/单曲/列表共用这一颗模式按钮；旧属性名 shuffle_btn 保留兼容
        self.mode_btn = PlayModeButton(self._icon)
        self.shuffle_btn = self.mode_btn
        self.prev_btn = self._icon_button("prev", "上一首", 19)
        self.play_btn = QPushButton()
        self.play_btn.setObjectName("playBtn")
        self.play_btn.setFixedSize(44, 44)
        self.play_btn.setIcon(self._icon("play", theme.ON_ACCENT, 20))
        self.play_btn.setIconSize(QSize(20, 20))
        self.play_btn.setToolTip("播放")
        self.play_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next_btn = self._icon_button("next", "下一首", 19)
        # 右侧等宽占位，使播放键精确落在中轴上，而不是被左侧多出的模式按钮推偏。
        self._mode_balance = QWidget()
        # 与模式按钮实际宽度一致（主题样式可能给按钮加 padding），避免播放键相对中轴偏 1px。
        self._mode_balance.setFixedSize(self.mode_btn.sizeHint().width(), 30)
        self._shuffle_balance = self._mode_balance
        ctrl.addStretch(1)
        ctrl.addWidget(self.mode_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        ctrl.addWidget(self.prev_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        ctrl.addWidget(self.play_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        ctrl.addWidget(self.next_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        ctrl.addWidget(self._mode_balance, 0, Qt.AlignmentFlag.AlignVCenter)
        ctrl.addStretch(1)
        cl.addWidget(ctrl_wrap)

        prog_wrap = QWidget()
        prog_wrap.setFixedHeight(20)
        prog = QHBoxLayout(prog_wrap)
        prog.setContentsMargins(0, 0, 0, 0)
        prog.setSpacing(8)
        self.elapsed_label = QLabel("00:00")
        self.elapsed_label.setObjectName("timeLabel")
        self.elapsed_label.setFixedWidth(36)
        self.elapsed_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.seek_slider = SeekSlider()
        self.total_label = QLabel("00:00")
        self.total_label.setObjectName("timeLabel")
        self.total_label.setFixedWidth(36)
        self.total_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        prog.addWidget(self.elapsed_label)
        prog.addWidget(self.seek_slider, 1)
        prog.addWidget(self.total_label)
        cl.addWidget(prog_wrap)
        root.addWidget(left, 0, 0, 1, 1)
        root.addWidget(center, 0, 1, 1, 1, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)

        # ---------- 右：音量 + 音质 + 歌词 + 队列 ----------
        right = QWidget()
        right.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        rl = QHBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(3)
        rl.addStretch(1)
        self.volume_btn = self._icon_button("volume", "静音", 18)
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setObjectName("volumeSlider")
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setFixedWidth(56)
        self.volume_slider.setFixedHeight(20)
        self.volume_slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.volume_slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self.volume_slider.setToolTip("音量")
        sep = QFrame()
        sep.setObjectName("playerSep")
        sep.setFixedSize(1, 22)
        self.quality_btn = QPushButton("标准")
        self.quality_btn.setObjectName("qualityBtn")
        self.quality_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.quality_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.quality_btn.setFixedSize(40, 26)
        self.lyrics_btn = QPushButton("词")
        self.lyrics_btn.setObjectName("lyricsBtn")
        self.lyrics_btn.setCheckable(True)
        self.lyrics_btn.setFixedSize(30, 28)
        self.lyrics_btn.setToolTip("显示 / 隐藏歌词")
        self.lyrics_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.lyrics_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.queue_btn = self._icon_button("queue", "播放队列", 18, checkable=True)
        self.expand_btn = self._icon_button("expand", "展开正在播放页", 17)
        self.expand_btn.setFixedSize(28, 28)
        self.mini_btn = self._icon_button("mini", "迷你播放模式", 17)
        self.mini_btn.setFixedSize(28, 28)
        for w in (self.volume_btn, self.volume_slider, sep, self.quality_btn, self.lyrics_btn,
                  self.queue_btn, self.expand_btn, self.mini_btn):
            rl.addWidget(w)
        root.addWidget(right, 0, 2, 1, 1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        root.setColumnStretch(0, 1)
        root.setColumnStretch(1, 0)
        root.setColumnStretch(2, 1)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_responsive()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is getattr(self, "_left_click_area", None):
            if event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
                if self._for_row:
                    self.open_now_playing_requested.emit()
                    return True
        return super().eventFilter(obj, event)

    def _apply_responsive(self) -> None:
        """窄窗（<1040px）折叠音量滑条，仅保留静音按钮；加宽后恢复。"""
        if not hasattr(self, "volume_slider"):
            return
        narrow = self.width() < 1040
        self.volume_slider.setVisible(not narrow)

    def _connect(self) -> None:
        c = self.controller
        self.mode_btn.clicked.connect(lambda _checked=False: self._open_mode_popup())
        self.prev_btn.clicked.connect(c.previous)
        self.play_btn.clicked.connect(c.toggle_play)
        self.next_btn.clicked.connect(c.next)
        self.heart_btn.clicked.connect(c.toggle_like)
        self.comment_btn.clicked.connect(self._open_comments)
        self.more_btn.clicked.connect(self._show_more_menu)
        self.seek_slider.sliderPressed.connect(self._on_seek_pressed)
        self.seek_slider.sliderMoved.connect(self._on_seek_moved)
        self.seek_slider.sliderReleased.connect(self._on_seek_released)
        self.volume_btn.clicked.connect(c.toggle_mute)
        self.volume_slider.valueChanged.connect(self._on_volume_slider_changed)
        self.quality_btn.clicked.connect(self._open_quality_popup)
        self.lyrics_btn.clicked.connect(self.toggle_lyrics_requested.emit)
        self.queue_btn.clicked.connect(self.toggle_queue_requested.emit)
        self.expand_btn.clicked.connect(self.open_now_playing_requested.emit)
        self.mini_btn.clicked.connect(self.mini_mode_requested.emit)

        c.track_changed.connect(self._on_track_changed)
        c.playback_changed.connect(self._on_playback_changed)
        c.loading_changed.connect(self._on_loading)
        c.position_changed.connect(self._on_position)
        c.volume_changed.connect(self._on_volume_changed)
        c.quality_changed.connect(self._on_quality_changed)
        if hasattr(c, "qualities_changed"):
            c.qualities_changed.connect(self._on_qualities_changed)
        c.liked_changed.connect(self._on_liked_changed)
        c.comments_ready.connect(self._on_comments_ready)
        c.cover_changed.connect(self._on_cover)
        if hasattr(c, "play_mode_changed"):
            c.play_mode_changed.connect(self._on_play_mode_changed)
        else:
            c.shuffle_changed.connect(self._on_shuffle_changed)
        c.message.connect(self._toast)
        c.error.connect(self._on_error)

    def _apply_initial_state(self) -> None:
        c = self.controller
        self.volume_slider.blockSignals(True)
        self.volume_slider.setValue(c.volume())
        self.volume_slider.blockSignals(False)
        self._on_volume_changed(c.volume())
        self._on_quality_changed(c.quality_mode, "")
        self._on_play_mode_changed(self._controller_play_mode())
        self._reset_ui()

    def _controller_play_mode(self) -> str:
        c = self.controller
        mode = getattr(c, "play_mode", None)
        if mode:
            return normalize_play_mode(mode)
        return PLAY_MODE_RANDOM if bool(getattr(c, "shuffle", False)) else PLAY_MODE_ORDER

    def _reset_ui(self) -> None:
        self._close_mode_popup()
        self._meta = None
        self._for_row = False
        self._duration_ms = 0
        self.title_label.set_full_text("未在播放")
        self.title_label.setToolTip("在歌单管理中双击歌曲即可播放")
        self.vip_badge.hide()
        self.heart_btn.setEnabled(False)
        self.comment_btn.setEnabled(False)
        self.comment_btn.setText("")
        self.comment_btn.setToolTip("查看热门评论")
        self.more_btn.setEnabled(False)
        self.prev_btn.setEnabled(False)
        self.next_btn.setEnabled(False)
        self._playing = False
        self.mode_btn.setEnabled(False)
        self.play_btn.setEnabled(False)
        self._refresh_play_icon()
        self.play_btn.setToolTip("播放")
        self.lyrics_btn.setEnabled(False)
        self.queue_btn.setEnabled(False)
        self.expand_btn.setEnabled(False)
        self.mini_btn.setEnabled(False)
        self.seek_slider.setEnabled(False)
        self.seek_slider.blockSignals(True)
        self.seek_slider.setRange(0, 0)
        self.seek_slider.setValue(0)
        self.seek_slider.blockSignals(False)
        self.elapsed_label.setText("00:00")
        self.total_label.setText("00:00")
        self._on_liked_changed(False)

    # ---------- 控制器信号处理 ----------
    def _on_track_changed(self, meta) -> None:
        if not isinstance(meta, dict):
            self._reset_ui()
            return
        self._meta = dict(meta)
        self._for_row = True
        row = meta.get("row") or {}
        title = str(row.get("歌名") or "未知歌曲")
        artist = str(row.get("歌手") or "未知歌手")
        self.title_label.set_full_text(f"{title} - {artist}")
        parts = [f"歌名：{title}", f"歌手：{artist}"]
        if row.get("专辑"):
            parts.append(f"专辑：{row.get('专辑')}")
        if row.get("发行时间"):
            parts.append(f"发行时间：{row.get('发行时间')}")
        self.title_label.setToolTip("\n".join(parts))
        # 徽标在歌曲信息返回后再显示
        if meta.get("loading"):
            self.vip_badge.hide()
        else:
            if meta.get("trial"):
                self.vip_badge.setText("试听片段")
                self.vip_badge.setToolTip("当前账号无会员，仅播放试听片段")
                self.vip_badge.show()
            elif meta.get("vip"):
                self.vip_badge.setText("VIP")
                self.vip_badge.setToolTip("会员歌曲")
                self.vip_badge.show()
            else:
                self.vip_badge.hide()
                self.vip_badge.setToolTip("")
        total = int(meta.get("total") or 0)
        has_queue = total > 0
        self.prev_btn.setEnabled(has_queue)
        self.next_btn.setEnabled(has_queue)
        self.play_btn.setEnabled(has_queue and not bool(meta.get("loading")))
        self._refresh_play_icon()
        self.mode_btn.setEnabled(has_queue)
        self.heart_btn.setEnabled(True)
        self.comment_btn.setEnabled(True)
        self.more_btn.setEnabled(True)
        self.lyrics_btn.setEnabled(True)
        self.queue_btn.setEnabled(True)
        self.expand_btn.setEnabled(True)
        self.mini_btn.setEnabled(True)
        if meta.get("loading"):
            self.comment_btn.setText("")
            self.comment_btn.setToolTip("正在读取评论数…")
            self.elapsed_label.setText("00:00")
            self.total_label.setText("--:--")
            self.seek_slider.setEnabled(False)
            self.seek_slider.blockSignals(True)
            self.seek_slider.setRange(0, 0)
            self.seek_slider.setValue(0)
            self.seek_slider.blockSignals(False)
            self._refresh_play_icon()
        else:
            self._duration_ms = int(meta.get("duration_ms") or 0)
            self.seek_slider.setEnabled(self._duration_ms > 0)
            if self._duration_ms > 0:
                self.seek_slider.blockSignals(True)
                self.seek_slider.setRange(0, self._duration_ms)
                self.seek_slider.setValue(0)
                self.seek_slider.blockSignals(False)
                self.total_label.setText(format_time(self._duration_ms))

    def _refresh_play_icon(self) -> None:
        kind = "pause" if self._playing else "play"
        color = theme.ON_ACCENT if self.play_btn.isEnabled() else theme.TEXT_TERTIARY
        self.play_btn.setIcon(self._icon(kind, color, 20))

    def _on_playback_changed(self, playing: bool) -> None:
        self._playing = bool(playing)
        self._refresh_play_icon()
        self.play_btn.setToolTip("暂停" if playing else "播放")

    def _on_loading(self, loading: bool) -> None:
        self._loading = bool(loading)
        if self._for_row:
            self.play_btn.setEnabled(not self._loading and bool(self._meta and int(self._meta.get("total") or 0) > 0))
            self._refresh_play_icon()
        if self._loading:
            self.play_btn.setToolTip("正在获取播放地址…")
        elif self._meta is not None:
            self.play_btn.setToolTip("播放")

    def _on_position(self, ms: int, total: int) -> None:
        try:
            total_i = int(total or 0)
            ms_i = int(ms or 0)
        except (TypeError, ValueError):
            total_i, ms_i = 0, 0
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

    def _on_seek_pressed(self) -> None:
        self._seeking = True

    def _on_seek_moved(self, value: int) -> None:
        self.elapsed_label.setText(format_time(value))

    def _on_seek_released(self) -> None:
        self._seeking = False
        value = int(self.seek_slider.value())
        self.elapsed_label.setText(format_time(value))
        self.controller.seek(value)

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
        muted = int(value) <= 0
        self.volume_btn.setIcon(self._icon("mute" if muted else "volume", theme.TEXT_SECONDARY, 18))
        self.volume_btn.setToolTip("取消静音" if muted else "静音")

    def _set_quality_active(self, active: bool) -> None:
        self.quality_btn.setProperty("active", "true" if active else "false")
        style = self.quality_btn.style()
        if style is not None:
            style.unpolish(self.quality_btn)
            style.polish(self.quality_btn)
        self.quality_btn.update()

    def _display_quality_label(self, actual_label: str, mode: str) -> str:
        if actual_label in ("标准", "HQ", "SQ"):
            return actual_label
        return QUALITY_LABELS.get(normalize_quality(mode), "标准")

    def _on_quality_changed(self, mode: str, actual: str) -> None:
        mode = normalize_quality(mode)
        self.quality_btn.setText(self._display_quality_label(actual, mode))
        active = bool(actual) and actual in ("SQ", "HQ")
        self._set_quality_active(active)
        if actual:
            self.quality_btn.setToolTip(f"当前音质：{actual}；点击选择音质")
        else:
            self.quality_btn.setToolTip("点击选择音质（标准 / HQ / SQ）")

    def _on_qualities_changed(self, payload) -> None:
        if not isinstance(payload, dict):
            return
        data = dict(payload)
        data["available"] = normalize_available_qualities(data.get("available"))
        self._quality_state = data
        loading = bool(data.get("loading"))
        requested = normalize_quality(data.get("requested") or self.controller.quality_mode)
        actual_mode = str(data.get("actual_mode") or "")
        actual_label = str(data.get("actual_label") or "")
        if loading:
            text = QUALITY_LABELS.get(requested, "标准")
            tooltip = "正在读取这首歌的音质信息…" if requested != "standard" else "点击选择音质（标准 / HQ / SQ）"
            self._set_quality_active(False)
            if self._quality_popup is not None:
                try:
                    self._quality_popup.close()
                except Exception:
                    pass
        else:
            text = self._display_quality_label(actual_label, actual_mode or requested)
            tooltip = f"当前音质：{actual_label or text}；点击选择音质"
            self._set_quality_active((actual_mode or requested) in ("hq", "sq") or actual_label in ("HQ", "SQ"))
        self.quality_btn.setText(text)
        self.quality_btn.setToolTip(tooltip)

    def _open_quality_popup(self) -> None:
        if self._quality_popup is not None:
            try:
                self._quality_popup.close()
            except Exception:
                pass
            self._quality_popup = None
        state = dict(self._quality_state or {})
        available = normalize_available_qualities(state.get("available"))
        loading = bool(state.get("loading"))
        requested = normalize_quality(state.get("requested") or self.controller.quality_mode)
        actual_mode = str(state.get("actual_mode") or "")
        actual_label = str(state.get("actual_label") or "")
        if not available and actual_label and not loading:
            available = normalize_available_qualities([{
                "mode": actual_mode or requested, "label": actual_label, "size_bytes": 0,
            }])
        empty_text = "正在读取这首歌的音质…" if loading else "暂无这首歌的音质信息"
        popup = QualityPopup(available, current_mode=actual_mode or requested,
                             loading=loading, empty_text=empty_text, parent=self)
        popup.quality_selected.connect(self.controller.set_quality)
        self._quality_popup = popup
        popup.adjustSize()
        btn = self.quality_btn
        pos = btn.mapToGlobal(QPoint(0, 0))
        w, h = popup.width(), popup.height()
        x = pos.x() + btn.width() - w + 10
        y = pos.y() - h + 6
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            x = max(geo.left() + 6, min(x, geo.right() - w - 6))
            if y < geo.top() + 6:
                y = pos.y() + btn.height() - 2
        popup.move(int(x), int(y))
        popup.show()
        popup.raise_()

    def _on_liked_changed(self, liked: bool) -> None:
        if liked:
            self.heart_btn.setIcon(self._icon("heart_filled", "#ff3b30", 18))
            self.heart_btn.setToolTip("已喜欢（点击取消喜欢）")
        else:
            self.heart_btn.setIcon(self._icon("heart", theme.TEXT_SECONDARY, 18))
            self.heart_btn.setToolTip("喜欢（加入「我喜欢的音乐」）")

    def _on_comments_ready(self, payload) -> None:
        if not isinstance(payload, dict):
            return
        if payload.get("loading"):
            self.comment_btn.setText("…")
            self.comment_btn.setToolTip("正在读取评论数…")
            return
        count = int(payload.get("count") or 0)
        display = str(payload.get("display") or "") or format_comment_count(count)
        self.comment_btn.setText(display)
        if count > 0:
            self.comment_btn.setToolTip(f"查看热门评论（共 {count} 条）")
        else:
            self.comment_btn.setToolTip("查看热门评论")
        try:
            self.comment_btn.adjustSize()
        except Exception:
            pass

    def _on_cover(self, pixmap) -> None:
        try:
            dpr = float(self.devicePixelRatioF() or 1.0)
        except Exception:
            dpr = 1.0
        src = pixmap if isinstance(pixmap, QPixmap) and not pixmap.isNull() else None
        self.cover_label.setPixmap(_rounded_cover(src, 48, 10, dpr))

    def _on_play_mode_changed(self, mode: str) -> None:
        mode = normalize_play_mode(mode)
        self.mode_btn.set_mode(mode)
        if self._mode_popup is not None:
            try:
                if self._mode_popup.isVisible():
                    self._mode_popup.close()
            except RuntimeError:
                pass
            self._mode_popup = None

    def _on_shuffle_changed(self, enabled: bool) -> None:
        """兼容旧版只有布尔 shuffle 信号的测试桩。"""
        self._on_play_mode_changed(PLAY_MODE_RANDOM if enabled else PLAY_MODE_ORDER)

    def _close_mode_popup(self) -> None:
        popup, self._mode_popup = self._mode_popup, None
        if popup is not None:
            try:
                popup.close()
            except RuntimeError:
                pass

    def _open_mode_popup(self) -> None:
        if not self.mode_btn.isEnabled():
            return
        self._close_mode_popup()
        popup = PlayModePopup(self._controller_play_mode(), parent=self)
        popup.mode_selected.connect(self._select_play_mode)
        self._mode_popup = popup
        popup.adjustSize()
        self._position_mode_popup(popup)
        popup.show()
        popup.raise_()

    def _position_mode_popup(self, popup: PlayModePopup) -> None:
        btn = self.mode_btn
        pos = btn.mapToGlobal(QPoint(0, 0))
        w, h = popup.width(), popup.height()
        x = pos.x() + (btn.width() - w) // 2
        y = pos.y() - h + 8
        win = self.window()
        if win is not None:
            win_pos = win.mapToGlobal(QPoint(0, 0))
            win_w, win_h = win.width(), win.height()
            x = max(win_pos.x() + 6, min(x, win_pos.x() + win_w - w - 6))
            if y < win_pos.y() + 6:
                below_y = pos.y() + btn.height() - 6
                y = below_y if below_y + h <= win_pos.y() + win_h - 6 else win_pos.y() + 6
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            x = max(geo.left() + 6, min(x, geo.right() - w - 6))
            y = max(geo.top() + 6, min(y, geo.bottom() - h - 6))
        popup.move(int(x), int(y))

    def _select_play_mode(self, mode: str) -> None:
        mode = normalize_play_mode(mode, "")
        if not mode:
            return
        c = self.controller
        if hasattr(c, "set_play_mode"):
            c.set_play_mode(mode)
        else:
            c.set_shuffle(mode == PLAY_MODE_RANDOM)
        self._on_play_mode_changed(self._controller_play_mode())

    def _toast(self, msg: str) -> None:
        if not msg:
            return
        try:
            QToolTip.showText(self.mapToGlobal(QPoint(max(20, self.width() // 2 - 60), 4)), str(msg), self)
        except Exception:
            pass

    def _on_error(self, msg: str) -> None:
        self._loading = False
        if self._for_row and self._meta is not None:
            self.play_btn.setEnabled(bool(int(self._meta.get("total") or 0) > 0))
            self.play_btn.setToolTip("播放")
        QMessageBox.warning(self.window(), "无法播放", str(msg))

    # ---------- 按钮操作 ----------
    def _open_comments(self) -> None:
        row = self.controller.current_row()
        if not row:
            return
        if self._comment_dialog is not None:
            try:
                if self._comment_dialog.isVisible():
                    self._comment_dialog.raise_()
                    self._comment_dialog.activateWindow()
                    return
            except RuntimeError:
                self._comment_dialog = None
        dlg = CommentsDialog(self.controller, row, self.window())
        self._comment_dialog = dlg
        dlg.show()

    def _show_more_menu(self) -> None:
        if not self.controller.current_row():
            return
        menu = QMenu(self)
        act_copy = menu.addAction("复制歌名 - 歌手")
        act_lyrics = menu.addAction("显示 / 隐藏歌词")
        act_web = menu.addAction("在网页中打开")
        chosen = menu.exec(self.more_btn.mapToGlobal(QPoint(0, self.more_btn.height())))
        if chosen is act_copy:
            self.controller.copy_current_info()
        elif chosen is act_lyrics:
            self.toggle_lyrics_requested.emit()
        elif chosen is act_web:
            self.controller.open_current_in_browser()

    def set_external_toggle(self, kind: str, checked: bool) -> None:
        btn = self.lyrics_btn if kind == "lyrics" else self.queue_btn
        btn.blockSignals(True)
        btn.setChecked(bool(checked))
        btn.blockSignals(False)


# =========================================================================
# 歌词浮层
# =========================================================================
class LyricsPanel(QFrame):
    closed = Signal()

    def __init__(self, controller: PlayerController, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setObjectName("lyricsPanel")
        self.setFixedSize(440, 420)
        self.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 10)
        layout.setSpacing(6)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(8)
        self.title_label = make_label("歌词", "panelTitle")
        self.sub_label = ElidedLabel("")
        self.sub_label.setObjectName("panelSub")
        close_btn = QPushButton()
        close_btn.setObjectName("panelClose")
        close_btn.setFixedSize(24, 24)
        close_btn.setIcon(theme.make_icon("close", theme.TEXT_SECONDARY, 15))
        close_btn.setIconSize(QSize(15, 15))
        close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setToolTip("关闭歌词")
        close_btn.clicked.connect(self._close)
        head.addWidget(self.title_label)
        head.addWidget(self.sub_label, 1)
        head.addWidget(close_btn)
        layout.addLayout(head)

        self.list = LyricListWidget(
            self,
            object_name="lyricsList",
            base_pt=10,
            active_pt=11,
            min_height=28,
            vpad=5,
            margin=10,
            spacer=False,
            placeholder_height=40,
            placeholder_text="在歌单中双击歌曲即可播放并显示歌词",
        )
        self.list.seek_requested.connect(self._on_seek_requested)
        layout.addWidget(self.list, 1)

        self._entries: list[tuple[int, str]] = []
        self._times: list[int] = []
        self._active = -1
        self._last_ms = 0
        controller.lyrics_loaded.connect(self._on_lyrics)
        controller.track_changed.connect(self._on_track_changed)
        controller.position_changed.connect(self._on_position)
        if hasattr(controller, "playback_changed"):
            controller.playback_changed.connect(self.list.set_playing)

    def _close(self) -> None:
        self.hide()
        self.closed.emit()

    def _on_track_changed(self, meta) -> None:
        if not isinstance(meta, dict):
            self.sub_label.set_full_text("")
            self._set_placeholder("在歌单中双击歌曲即可播放并显示歌词")
            return
        row = meta.get("row") or {}
        self.sub_label.set_full_text(f"{row.get('歌名', '')} - {row.get('歌手', '')}".strip(" -"))
        if meta.get("loading"):
            self._set_placeholder("正在加载歌词…")

    def _set_placeholder(self, text: str) -> None:
        self._entries = []
        self._times = []
        self._active = -1
        self.list.set_placeholder(text)

    def _on_lyrics(self, entries) -> None:
        self.list.set_entries(entries, "纯音乐或暂无歌词")
        self._entries = list(self.list._entries)
        self._times = list(self.list._times)
        self._active = -1
        self.list.set_position(self._last_ms)

    def _refresh_highlight(self, ms: int, force: bool = False) -> None:
        self.list._refresh_highlight(ms, force=force)

    def _on_position(self, ms: int, _total: int) -> None:
        self._last_ms = int(ms or 0)
        self.list.set_position(self._last_ms)
        self._active = self.list._active

    def _on_seek_requested(self, ms: int) -> None:
        self._last_ms = int(ms or 0)
        self.controller.seek(self._last_ms)
        self.list.set_position(self._last_ms)
        self._active = self.list._active

    def _on_item_clicked(self, item) -> None:
        self.list._on_item_clicked(item)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        QTimer.singleShot(0, lambda: self._refresh_highlight(self._last_ms, force=True))


# =========================================================================
# 播放队列浮层
# =========================================================================
class QueuePanel(QFrame):
    closed = Signal()

    def __init__(self, controller: PlayerController, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setObjectName("queuePanel")
        self.setFixedSize(390, 440)
        self.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 10)
        layout.setSpacing(6)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(8)
        self.title_label = make_label("播放队列", "panelTitle")
        self.sub_label = make_label("0 首", "panelSub")
        close_btn = QPushButton()
        close_btn.setObjectName("panelClose")
        close_btn.setFixedSize(24, 24)
        close_btn.setIcon(theme.make_icon("close", theme.TEXT_SECONDARY, 15))
        close_btn.setIconSize(QSize(15, 15))
        close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setToolTip("关闭队列")
        close_btn.clicked.connect(self._close)
        head.addWidget(self.title_label)
        head.addWidget(self.sub_label, 1)
        head.addWidget(close_btn)
        layout.addLayout(head)

        self.hint_label = make_label("双击任意歌曲即可切换播放", "tinyMuted")
        layout.addWidget(self.hint_label)

        self.list = QListWidget()
        self.list.setObjectName("queueList")
        install_auto_hide_scrollbar(self.list)
        self.list.setWordWrap(False)
        self.list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.itemDoubleClicked.connect(self._activate)
        self.list.itemActivated.connect(self._activate)
        layout.addWidget(self.list, 1)

        self._rows: list[dict] = []
        self._current_index = -1
        self._play_mode = "random" if bool(getattr(controller, "shuffle", False)) else PLAY_MODE_ORDER
        if getattr(controller, "play_mode", None):
            self._play_mode = normalize_play_mode(controller.play_mode)
        controller.queue_changed.connect(self._on_queue)
        controller.track_changed.connect(self._on_track)
        if hasattr(controller, "play_mode_changed"):
            controller.play_mode_changed.connect(self._on_play_mode_changed)
        elif hasattr(controller, "shuffle_changed"):
            controller.shuffle_changed.connect(self._on_shuffle_changed)
        self._on_queue(controller.queue)

    def _close(self) -> None:
        self.hide()
        self.closed.emit()

    def _subtitle_text(self) -> str:
        return f"{len(self._rows)} 首 · {PLAY_MODE_LABELS.get(self._play_mode, '顺序播放')}"

    def _on_play_mode_changed(self, mode: str) -> None:
        self._play_mode = normalize_play_mode(mode)
        self.sub_label.setText(self._subtitle_text())

    def _on_shuffle_changed(self, enabled: bool) -> None:
        self._on_play_mode_changed(PLAY_MODE_RANDOM if enabled else PLAY_MODE_ORDER)

    def _on_queue(self, rows) -> None:
        self._rows = list(rows or [])
        self.sub_label.setText(self._subtitle_text())
        self.list.clear()
        if not self._rows:
            item = QListWidgetItem("当前没有播放队列\n在歌单管理中双击歌曲即可开始播放")
            item.setForeground(QColor(theme.TEXT_TERTIARY))
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.list.addItem(item)
            return
        for i, r in enumerate(self._rows):
            title = str(r.get("歌名") or "未知歌曲")
            artist = str(r.get("歌手") or "")
            text = f"{i + 1}. {title}" + (f" — {artist}" if artist else "")
            item = QListWidgetItem(text)
            item.setToolTip(text)
            item.setData(Qt.ItemDataRole.UserRole, i)
            item.setSizeHint(QSize(340, 34))
            self.list.addItem(item)
        self._highlight(self._current_index, scroll=False)

    def _on_track(self, meta) -> None:
        if not isinstance(meta, dict):
            self._current_index = -1
            self._highlight(-1, scroll=False)
            return
        try:
            self._current_index = int(meta.get("index"))
        except (TypeError, ValueError):
            self._current_index = -1
        self._highlight(self._current_index, scroll=True)

    def _highlight(self, index: int, scroll: bool = True) -> None:
        if not self._rows:
            return
        for i in range(self.list.count()):
            item = self.list.item(i)
            if i == index:
                item.setForeground(QColor(theme.ACCENT))
                item.setFont(theme.font(10, 700))
            else:
                item.setForeground(QColor(theme.TEXT))
                item.setFont(theme.font(10, 400))
        if scroll and 0 <= index < self.list.count():
            item = self.list.item(index)
            self.list.scrollToItem(item, QAbstractItemView.ScrollHint.EnsureVisible)

    def _activate(self, item) -> None:
        if item is None or not self._rows:
            return
        idx = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(idx, int) and 0 <= idx < len(self._rows):
            self.controller.play_index(idx)


# =========================================================================
# 热门评论弹窗
# =========================================================================
class CommentsDialog(QDialog):
    def __init__(self, controller: PlayerController, row: dict, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.row = dict(row)
        self.setObjectName("commentsDialog")
        self.setWindowTitle("热门评论")
        self.resize(540, 600)
        self.setModal(False)
        self._tasks = set()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(8)
        title = f"热门评论 · {self.row.get('歌名', '')} - {self.row.get('歌手', '')}".strip(" - ")
        self.title_label = make_label(title, "sectionTitle")
        self.title_label.setWordWrap(True)
        layout.addWidget(self.title_label)
        self.status_label = make_label("正在加载评论…", "tinyMuted")
        layout.addWidget(self.status_label)
        self.view = QTextBrowser()
        self.view.setObjectName("commentsView")
        self.view.setOpenExternalLinks(False)
        layout.addWidget(self.view, 1)
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        close_btn = secondary_button("关闭")
        close_btn.clicked.connect(self.close)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

        controller.fetch_hot_comments(self.row, self, self._done, self._failed)

    def _done(self, items) -> None:
        items = list(items or [])
        if not items:
            self.status_label.setText("暂无热评")
            self.view.setHtml(f"<p style='color:{theme.TEXT_TERTIARY}; font-size:{theme.fs(10.5)};'>这首歌暂时没有可展示的热评。</p>")
            return
        self.status_label.setText(f"已加载 {len(items)} 条热评")
        blocks = []
        for i, it in enumerate(items, 1):
            user = html_mod.escape(str(it.get("user") or "匿名用户"))
            content = html_mod.escape(str(it.get("content") or "")).replace("\n", "<br>")
            try:
                likes = int(it.get("likes") or 0)
            except (TypeError, ValueError):
                likes = 0
            blocks.append(
                f"<div style='padding:9px 2px 11px 2px; border-bottom:1px solid {theme.SEPARATOR};'>"
                f"<div style='color:{theme.TEXT_SECONDARY}; font-size:{theme.fs(10)};'>{i}. {user}"
                f"<span style='color:{theme.TEXT_TERTIARY};'>&nbsp;&nbsp;赞 {likes}</span></div>"
                f"<div style='color:{theme.TEXT}; font-size:{theme.fs(10.5)}; line-height:150%; margin-top:4px;'>{content}</div>"
                "</div>"
            )
        self.view.setHtml("".join(blocks))

    def _failed(self, msg: str) -> None:
        self.status_label.setText("评论加载失败")
        self.view.setHtml(
            f"<p style='color:{theme.DANGER}; font-size:{theme.fs(10.5)};'>"
            + html_mod.escape(str(msg or "请稍后重试"))
            + "</p>"
        )
