"""桌面端歌词视图：逐行/逐字进度、平滑跟随、点击跳转与加载状态。"""
from __future__ import annotations

import html
import math
import re
import time
from bisect import bisect_right

from PySide6.QtCore import (
    QEasingCurve, QEvent, QPointF, QPropertyAnimation, QRect, QRectF, QSize, Qt, QTimer, Signal,
)
from PySide6.QtGui import (
    QColor, QFont, QFontMetrics, QPainter, QTextCharFormat, QTextLayout, QTextOption,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QListWidget, QListWidgetItem, QPushButton, QStyledItemDelegate, QStyleOptionViewItem,
)

from . import theme
from .widgets import install_auto_hide_scrollbar


ROLE_PROGRESS = int(Qt.ItemDataRole.UserRole) + 1
ROLE_STATE = int(Qt.ItemDataRole.UserRole) + 2
ROLE_KIND = int(Qt.ItemDataRole.UserRole) + 3


class LyricsPayload(list):
    """保持 `[(ms, text), ...]` 兼容性的同时，附带逐字/逐行结构化歌词行。"""

    def __init__(self, entries, lines):
        super().__init__((int(t), str(txt)) for t, txt in entries)
        self.lines = list(lines or [])


_YRC_LINE_RE = re.compile(r"^\s*\[(\d+),(\d+)\](.*)$")
_WORD_RE = re.compile(r"\((\d+),(\d+)(?:,[^)]*)?\)([^(\r\n]*)")
_QRC_CONTENT_RE = re.compile(r'LyricContent\s*=\s*"([^"]*)"')
_LRC_TIME_RE = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]")


def _to_ms(minutes: str, seconds: str, frac: str | None) -> int:
    f = (frac or "").strip()
    if len(f) == 1:
        f = f + "00"
    elif len(f) == 2:
        f = f + "0"
    else:
        f = (f + "000")[:3]
    return int(minutes) * 60000 + int(seconds) * 1000 + (int(f) if f else 0)


def parse_lrc_lines(text: str) -> list[dict]:
    """把 LRC 解析为结构化行（带起止时间，无逐字信息）。"""
    rows: list[tuple[int, str]] = []
    for raw in str(text or "").splitlines():
        tags = list(_LRC_TIME_RE.finditer(raw))
        if not tags:
            continue
        body = _LRC_TIME_RE.sub("", raw).strip()
        if not body:
            continue
        for tag in tags:
            rows.append((_to_ms(tag.group(1), tag.group(2), tag.group(3)), body))
    rows.sort(key=lambda x: x[0])
    lines: list[dict] = []
    for i, (start, body) in enumerate(rows):
        nxt = rows[i + 1][0] if i + 1 < len(rows) else start + 8000
        end = max(start + 500, nxt)
        lines.append({"t": int(start), "end": int(end), "text": body, "words": None})
    return lines


def parse_word_lyrics(text: str) -> list[dict]:
    """解析网易云 YRC / QQ 音乐 QRC（XML 或纯文本）逐字歌词。"""
    raw = str(text or "").strip()
    if not raw:
        return []
    if "LyricContent" in raw:
        m = _QRC_CONTENT_RE.search(raw)
        if not m:
            return []
        raw = html.unescape(m.group(1))
    raw = html.unescape(raw)
    rows: list[dict] = []
    relative: bool | None = None
    for raw_line in raw.splitlines():
        line = raw_line.strip()
        m = _YRC_LINE_RE.match(line)
        if not m:
            continue
        line_start = int(m.group(1))
        line_dur = int(m.group(2))
        body = m.group(3)
        raw_words = [(int(a), int(b), c) for a, b, c in _WORD_RE.findall(body)]
        if relative is None:
            if raw_words:
                relative = raw_words[0][0] + 250 < line_start
            else:
                relative = False
        words: list[dict] = []
        for ws, wd, wt in raw_words:
            s = line_start + ws if relative else ws
            e = s + wd
            txt = wt
            if not txt:
                continue
            words.append({"s": int(s), "e": int(max(e, s + 20)), "text": txt})
        full_text = "".join(w["text"] for w in words).strip()
        if not full_text:
            continue
        # 过滤开头的作词/作曲等元信息行
        if line_start <= 0 and line_dur <= 0:
            continue
        last_end = max((w["e"] for w in words), default=line_start)
        end = line_start + line_dur if line_dur > 0 else last_end
        rows.append({
            "t": int(line_start),
            "end": int(max(line_start + 200, end, last_end)),
            "text": full_text,
            "words": words,
        })
    rows.sort(key=lambda x: x["t"])
    # 修正相邻行重叠的结束时间，并保证 words 落在行区间内
    for i, row in enumerate(rows):
        start = row["t"]
        if i + 1 < len(rows):
            nxt = rows[i + 1]["t"]
            if nxt > start:
                row["end"] = min(row["end"], nxt)
        row["end"] = max(start + 200, row["end"])
        for w in row.get("words") or []:
            w["s"] = max(start, min(w["s"], row["end"]))
            w["e"] = max(w["s"] + 20, min(w["e"], row["end"]))
    return rows


def build_lyrics_payload(lrc_text: str, word_text: str = "") -> LyricsPayload:
    lines = parse_word_lyrics(word_text)
    if not lines:
        lines = parse_lrc_lines(lrc_text)
    return LyricsPayload([(line["t"], line["text"]) for line in lines], lines)


def lines_from_entries(entries) -> list[dict]:
    if hasattr(entries, "lines"):
        return list(getattr(entries, "lines") or [])
    items = [(int(t), str(txt).strip()) for t, txt in (entries or []) if str(txt).strip()]
    items.sort(key=lambda x: x[0])
    lines: list[dict] = []
    for i, (start, body) in enumerate(items):
        nxt = items[i + 1][0] if i + 1 < len(items) else start + 8000
        lines.append({
            "t": int(start), "end": int(max(start + 500, nxt)), "text": body, "words": None,
        })
    return lines


def lyrics_line_progress(line: dict, ms: int) -> float:
    """返回当前行 0~1 的进度；有逐字时间时按字符数折算，否则按行起止时间线性折算。"""
    start = int(line.get("t") or 0)
    end = max(start + 120, int(line.get("end") or (start + 3000)))
    cur = int(ms or 0)
    if cur <= start:
        return 0.0
    if cur >= end:
        return 1.0
    words = line.get("words") or []
    total = len(str(line.get("text") or ""))
    if words and total > 0:
        filled = 0.0
        for word in words:
            wtxt = str(word.get("text") or "")
            n = len(wtxt)
            ws = int(word.get("s") or start)
            we = max(ws + 20, int(word.get("e") or ws + 20))
            if cur >= we:
                filled += n
            elif cur > ws:
                filled += n * min(1.0, (cur - ws) / max(1, we - ws))
                break
            else:
                break
        return max(0.0, min(1.0, filled / max(1, total)))
    return max(0.0, min(1.0, (cur - start) / max(1, end - start)))


def _layout_text(text: str, font: QFont, width: float, center: bool,
                 base_color: QColor, fill_color: QColor | None = None, progress: float = 0.0) -> QTextLayout:
    layout = QTextLayout(text, font)
    opt = QTextOption()
    opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    # 对齐由 delegate 逐行手工定位，避免 QTextOption 对齐与手工 x 叠加造成双重居中
    layout.setTextOption(opt)
    total = len(text)
    fmt_full = QTextCharFormat()
    fmt_full.setForeground(base_color)
    if fill_color is not None and total > 0:
        n = max(0, min(total, int(round(max(0.0, min(1.0, progress)) * total))))
        ranges = []
        if n > 0:
            fill_fmt = QTextCharFormat()
            fill_fmt.setForeground(fill_color)
            r = QTextLayout.FormatRange()
            r.start = 0
            r.length = n
            r.format = fill_fmt
            ranges.append(r)
        if n < total:
            rest_fmt = QTextCharFormat()
            rest_fmt.setForeground(base_color)
            r = QTextLayout.FormatRange()
            r.start = n
            r.length = total - n
            r.format = rest_fmt
            ranges.append(r)
        layout.setFormats(ranges)
    else:
        r = QTextLayout.FormatRange()
        r.start = 0
        r.length = max(1, total)
        r.format = fmt_full
        layout.setFormats([r])
    layout.beginLayout()
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(max(20.0, float(width)))
    layout.endLayout()
    return layout


def _measure_height(text: str, font: QFont, width: float) -> int:
    layout = QTextLayout(text, font)
    opt = QTextOption()
    opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(opt)
    layout.beginLayout()
    total = 0.0
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(max(20.0, float(width)))
        total += line.height()
    layout.endLayout()
    return max(1, int(math.ceil(total)))


class _LyricsDelegate(QStyledItemDelegate):
    def __init__(self, center: bool = True, margin: int = 10, vpad: int = 6, parent=None):
        super().__init__(parent)
        self.center = bool(center)
        self.margin = int(margin)
        self.vpad = int(vpad)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        kind = index.data(ROLE_KIND)
        if kind == "spacer":
            return
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        if not text:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = option.rect
        font = index.data(Qt.ItemDataRole.FontRole)
        if not isinstance(font, QFont):
            font = option.font
        width = max(20, rect.width() - self.margin * 2)
        if kind == "placeholder":
            color = QColor(theme.TEXT_TERTIARY)
            layout = _layout_text(text, font, width, True, color)
            h = sum(layout.lineAt(i).height() for i in range(layout.lineCount()))
            y = rect.top() + max(0.0, (rect.height() - h) / 2.0)
            for i in range(layout.lineCount()):
                line = layout.lineAt(i)
                x = rect.left() + self.margin + max(0.0, (width - line.naturalTextWidth()) / 2.0)
                line.setPosition(QPointF(x, y))
                y += line.height()
            layout.draw(painter, QPointF(0.0, 0.0))
            painter.restore()
            return
        state = str(index.data(ROLE_STATE) or "future")
        progress_raw = index.data(ROLE_PROGRESS)
        progress = 0.0
        try:
            progress = float(progress_raw) if progress_raw is not None else 0.0
        except (TypeError, ValueError):
            progress = 0.0
        if state == "active":
            base_color = QColor(theme.TEXT_SECONDARY)
            fill_color = QColor(theme.ACCENT)
            layout = _layout_text(text, font, width, self.center, base_color, fill_color, progress)
        elif state == "past":
            layout = _layout_text(text, font, width, self.center, QColor(theme.TEXT_TERTIARY))
        else:
            layout = _layout_text(text, font, width, self.center, QColor(theme.TEXT_SECONDARY))
        y = float(rect.top() + self.vpad)
        for i in range(layout.lineCount()):
            line = layout.lineAt(i)
            if self.center:
                x = rect.left() + self.margin + max(0.0, (width - line.naturalTextWidth()) / 2.0)
            else:
                x = float(rect.left() + self.margin)
            line.setPosition(QPointF(x, y))
            y += line.height()
        layout.draw(painter, QPointF(0.0, 0.0))
        painter.restore()


class LyricListWidget(QListWidget):
    """共享歌词列表：固定行高防抖、逐行/逐字填充、平滑滚动跟随、手动滚动与回到当前。"""

    seek_requested = Signal(int)

    def __init__(
        self,
        parent=None,
        *,
        object_name: str = "lyricsList",
        base_pt: float = 10,
        active_pt: float = 11,
        min_height: int = 28,
        vpad: int = 5,
        margin: int = 10,
        spacer: bool = False,
        placeholder_height: int = 40,
        placeholder_text: str = "纯音乐或暂无歌词",
    ):
        super().__init__(parent)
        self.setObjectName(object_name)
        install_auto_hide_scrollbar(self)
        self.setWordWrap(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setItemDelegate(_LyricsDelegate(True, margin=margin, vpad=vpad, parent=self))
        self.itemClicked.connect(self._on_item_clicked)

        self._base_pt = float(base_pt)
        self._active_pt = float(active_pt)
        self._min_height = int(min_height)
        self._vpad = int(vpad)
        self._margin = int(margin)
        self._spacer = bool(spacer)
        self._placeholder_height = int(placeholder_height)

        self._entries: list[tuple[int, str]] = []
        self._lines: list[dict] = []
        self._times: list[int] = []
        self._active = -1
        self._last_ms = 0
        self._pad = 0
        self._line_progress = 0.0
        self._playing = False
        self._manual = False
        self._prog_until = 0.0
        self._setting_entries = False
        self._scroll_anim: QPropertyAnimation | None = None
        self._follow_timer = QTimer(self)
        self._follow_timer.setSingleShot(True)
        self._follow_timer.setInterval(4200)
        self._follow_timer.timeout.connect(lambda: self._resume_follow(animate=True))

        self.return_btn = QPushButton("回到当前歌词", self)
        self.return_btn.setObjectName("lyricReturnBtn")
        self.return_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.return_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.return_btn.setFixedHeight(32)
        self.return_btn.setStyleSheet(
            f"QPushButton#lyricReturnBtn {{ padding: 0 16px; border-radius: 16px;"
            f" border: 1px solid {theme.BORDER}; background: {theme.SURFACE_ALT};"
            f" color: {theme.TEXT}; font-weight: 600; }}"
            f" QPushButton#lyricReturnBtn:hover {{ background: {theme.SURFACE_HOVER}; }}"
        )
        self.return_btn.clicked.connect(lambda: self._resume_follow(animate=True))
        self.return_btn.hide()

        vbar = self.verticalScrollBar()
        vbar.sliderPressed.connect(self._mark_user_scroll)
        vbar.sliderMoved.connect(lambda _v: self._mark_user_scroll())
        vbar.actionTriggered.connect(lambda _a: self._mark_user_scroll())

        self.set_placeholder(placeholder_text)

    # ---------- 对外接口 ----------
    def set_placeholder(self, text: str) -> None:
        self._stop_anim()
        self._follow_timer.stop()
        self._manual = False
        self.return_btn.hide()
        self._entries = []
        self._lines = []
        self._times = []
        self._active = -1
        self._pad = 0
        self._line_progress = 0.0
        self.clear()
        item = QListWidgetItem(str(text))
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item.setFont(theme.font(self._base_pt, 400))
        item.setForeground(QColor(theme.TEXT_TERTIARY))
        item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        item.setData(Qt.ItemDataRole.UserRole, None)
        item.setData(ROLE_KIND, "placeholder")
        item.setData(ROLE_PROGRESS, -1.0)
        item.setData(ROLE_STATE, "placeholder")
        item.setSizeHint(QSize(max(120, self.viewport().width() or 360), self._placeholder_height))
        self.addItem(item)

    def set_entries(self, entries, empty_text: str = "纯音乐或暂无歌词") -> None:
        lines = [line for line in lines_from_entries(entries) if str(line.get("text") or "").strip()]
        if not lines:
            self.set_placeholder(empty_text)
            return
        self._setting_entries = True
        try:
            self._stop_anim()
            self._follow_timer.stop()
            self._manual = False
            self.return_btn.hide()
            self._entries = [(int(line["t"]), str(line["text"])) for line in lines]
            self._lines = lines
            self._times = [int(line["t"]) for line in lines]
            self._active = -1
            self._line_progress = 0.0
            self._pad = 1 if self._spacer else 0
            self._prog_until = time.monotonic() + 0.6
            self.clear()
            if self._spacer:
                self.addItem(self._make_spacer())
            base_font = theme.font(self._base_pt, 500)
            for i, (ms, text) in enumerate(self._entries):
                item = QListWidgetItem(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item.setData(Qt.ItemDataRole.UserRole, ms)
                item.setData(ROLE_KIND, "line")
                item.setData(ROLE_PROGRESS, -1.0)
                item.setData(ROLE_STATE, "future")
                item.setFont(base_font)
                item.setForeground(QColor(theme.TEXT_SECONDARY))
                self.addItem(item)
            if self._spacer:
                self.addItem(self._make_spacer())
            self._apply_size_hints()
        finally:
            self._setting_entries = False
        self._refresh_highlight(self._last_ms, force=True)

    def set_position(self, ms) -> None:
        self._last_ms = int(ms or 0)
        if self.isVisible():
            self._refresh_highlight(self._last_ms)

    def set_playing(self, playing: bool) -> None:
        self._playing = bool(playing)
        if self._playing and self._manual and self._entries:
            self._arm_follow_timer()
        elif not self._playing:
            self._follow_timer.stop()

    def clear_manual_follow(self) -> None:
        self._manual = False
        self._follow_timer.stop()
        self.return_btn.hide()

    # ---------- 行高与占位 ----------
    def _spacer_height(self) -> int:
        h = self.viewport().height()
        if h < 80:
            h = 420
        return max(24, h // 2 - 34)

    def _make_spacer(self) -> QListWidgetItem:
        item = QListWidgetItem("")
        item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        item.setData(Qt.ItemDataRole.UserRole, None)
        item.setData(ROLE_KIND, "spacer")
        item.setSizeHint(QSize(10, self._spacer_height()))
        return item

    def _update_spacers(self) -> None:
        if not self._entries or not self._spacer:
            return
        h = self._spacer_height()
        top = self.item(0)
        bottom = self.item(self.count() - 1)
        if top is not None:
            top.setSizeHint(QSize(10, h))
        if bottom is not None:
            bottom.setSizeHint(QSize(10, h))

    def _text_width(self) -> int:
        vw = self.viewport().width()
        if vw < 60:
            vw = 460
        return max(160, vw - self._margin * 2 - 8)

    def _apply_size_hints(self) -> None:
        if not self._entries:
            return
        width = self._text_width()
        active_font = theme.font(self._active_pt, 700)
        for i, (_, text) in enumerate(self._entries):
            item = self.item(self._pad + i)
            if item is None:
                continue
            h = _measure_height(text, active_font, width)
            item.setSizeHint(QSize(width, max(self._min_height, h + self._vpad * 2 + 4)))

    # ---------- 高亮与进度 ----------
    def _update_progress(self, idx: int, ms: int) -> None:
        if idx < 0 or idx >= len(self._lines):
            return
        line = self._lines[idx]
        progress = lyrics_line_progress(line, ms)
        self._line_progress = float(progress)
        item = self.item(self._pad + idx)
        if item is not None:
            item.setData(ROLE_PROGRESS, float(progress))
            rect = self.visualItemRect(item)
            if rect.isValid():
                self.viewport().update(rect)

    def _refresh_highlight(self, ms: int, force: bool = False, scroll: bool = True) -> None:
        if not self._entries:
            return
        idx = bisect_right(self._times, int(ms or 0)) - 1
        idx = max(0, min(idx, len(self._entries) - 1))
        self._update_progress(idx, int(ms or 0))
        if not force and idx == self._active:
            return
        old = self._active
        self._active = idx
        active_font = theme.font(self._active_pt, 700)
        base_font = theme.font(self._base_pt, 500)
        passed_font = theme.font(self._base_pt, 400)
        for i in range(len(self._entries)):
            item = self.item(self._pad + i)
            if item is None:
                continue
            if i == idx:
                item.setFont(active_font)
                item.setForeground(QColor(theme.ACCENT))
                item.setData(ROLE_STATE, "active")
            elif i < idx:
                item.setFont(passed_font)
                item.setForeground(QColor(theme.TEXT_TERTIARY))
                item.setData(ROLE_STATE, "past")
                item.setData(ROLE_PROGRESS, -1.0)
            else:
                item.setFont(base_font)
                item.setForeground(QColor(theme.TEXT_SECONDARY))
                item.setData(ROLE_STATE, "future")
                item.setData(ROLE_PROGRESS, -1.0)
        self._update_progress(idx, int(ms or 0))
        self.viewport().update()
        if idx != old or force:
            if not self._manual and scroll:
                animate = (not force) and old >= 0 and not theme.REDUCE_MOTION
                self._scroll_to_index(idx, animate=animate)

    def _stop_anim(self) -> None:
        if self._scroll_anim is not None:
            try:
                self._scroll_anim.stop()
            except Exception:
                pass
            self._scroll_anim = None

    def _scroll_to_index(self, idx: int, animate: bool = True) -> None:
        if idx < 0 or not self._entries:
            return
        item = self.item(self._pad + idx)
        if item is None:
            return
        vbar = self.verticalScrollBar()
        rect = self.visualItemRect(item)
        if not rect.isValid() or rect.width() <= 0:
            self._prog_until = time.monotonic() + 0.5
            self.scrollToItem(item, QAbstractItemView.ScrollHint.PositionAtCenter)
            return
        target = vbar.value() + rect.center().y() - self.viewport().height() // 2 + 20
        target = max(vbar.minimum(), min(vbar.maximum(), target))
        self._prog_until = time.monotonic() + 0.55
        self._stop_anim()
        if not animate or theme.REDUCE_MOTION or not self.isVisible():
            vbar.setValue(target)
            return
        anim = QPropertyAnimation(vbar, b"value", self)
        anim.setStartValue(vbar.value())
        anim.setEndValue(target)
        anim.setDuration(260)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.start()
        self._scroll_anim = anim

    # ---------- 手动滚动与回到当前 ----------
    def _arm_follow_timer(self) -> None:
        self._follow_timer.stop()
        if self._playing:
            self._follow_timer.start()

    def _mark_user_scroll(self) -> None:
        if not self._entries or self._setting_entries:
            return
        if not self._manual:
            self._manual = True
        self._position_return_button()
        self.return_btn.show()
        self.return_btn.raise_()
        self._arm_follow_timer()

    def _resume_follow(self, animate: bool = True) -> None:
        self._manual = False
        self._follow_timer.stop()
        self.return_btn.hide()
        if self._active >= 0:
            self._scroll_to_index(self._active, animate=bool(animate and not theme.REDUCE_MOTION))

    def _position_return_button(self) -> None:
        self.return_btn.adjustSize()
        vp = self.viewport().geometry()
        w = max(112, self.return_btn.width())
        self.return_btn.setFixedWidth(w)
        x = vp.x() + max(0, (vp.width() - self.return_btn.width()) // 2)
        y = vp.y() + max(0, vp.height() - self.return_btn.height() - 16)
        self.return_btn.move(x, y)

    # ---------- 事件 ----------
    def wheelEvent(self, event) -> None:  # noqa: N802
        self._mark_user_scroll()
        super().wheelEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (
            Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown,
            Qt.Key.Key_Home, Qt.Key.Key_End, Qt.Key.Key_Space,
        ):
            self._mark_user_scroll()
        super().keyPressEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._entries:
            self._update_spacers()
            self._apply_size_hints()
            if self._manual:
                self._position_return_button()
            self._refresh_highlight(self._last_ms, force=True, scroll=not self._manual)
        else:
            if self.count() > 0:
                item = self.item(0)
                if item is not None and item.data(ROLE_KIND) == "placeholder":
                    item.setSizeHint(QSize(max(120, self.viewport().width()), self._placeholder_height))
            self._position_return_button()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        QTimer.singleShot(0, self._on_shown)

    def _on_shown(self) -> None:
        if self._entries:
            self._update_spacers()
            self._apply_size_hints()
            if self._manual:
                self._position_return_button()
            self._refresh_highlight(self._last_ms, force=True, scroll=not self._manual)

    def _on_item_clicked(self, item) -> None:
        if not self._entries or item is None:
            return
        if item.data(ROLE_KIND) != "line":
            return
        ms = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(ms, (int, float)):
            self._manual = False
            self._follow_timer.stop()
            self.return_btn.hide()
            self._last_ms = int(ms)
            self._refresh_highlight(self._last_ms, force=True, scroll=True)
            self.seek_requested.emit(int(ms))
