from __future__ import annotations

import math
import re

from PySide6.QtCore import (
    QEasingCurve, QEvent, QPoint, QPointF, QPropertyAnimation, QRectF, QSize, Qt, QTimer,
    QVariantAnimation, Property, Signal,
)
from PySide6.QtGui import (
    QColor, QFont, QGuiApplication, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
    QRegularExpressionValidator, QPalette,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QFrame, QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListView,
    QPushButton, QSizePolicy, QSpinBox, QStackedWidget, QStyle, QStyledItemDelegate,
    QStyleOptionViewItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)
from PySide6.QtCore import QRegularExpression

from . import theme
from .dialogs import ArtistPickerDialog
from ..taxonomy import PERIOD_LABELS, TIME_PERIODS, normalize_taxonomy


def vbox(parent=None, margins=(20, 18, 20, 18), spacing=12) -> QVBoxLayout:
    layout = QVBoxLayout(parent) if parent is not None else QVBoxLayout()
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return layout


def hbox(parent=None, margins=(0, 0, 0, 0), spacing=8) -> QHBoxLayout:
    layout = QHBoxLayout(parent) if parent is not None else QHBoxLayout()
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return layout


class AmbientBackground(QWidget):
    """窗口底层：绘制蓝白柔光渐变背景，子控件透明叠在其上。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ambientRoot")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        theme.paint_ambient_background(self, painter)
        painter.end()


def make_card(parent=None, soft: bool = False) -> QFrame:
    card = QFrame(parent)
    card.setObjectName("softCard" if soft else "card")
    return card


def make_label(text: str = "", obj: str = "", wrap: bool = False) -> QLabel:
    label = QLabel(text)
    if obj:
        label.setObjectName(obj)
    if wrap:
        label.setWordWrap(True)
        # 自动换行标签不应把整句宽度当作最小宽度，否则窄窗口下会把相邻控件挤出/重叠。
        label.setMinimumWidth(0)
        label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return label


_ACTIVE_HOVER_TIP = None


def hide_hover_tip(anchor=None) -> None:
    """隐藏当前浅色悬浮提示；传入 anchor 时只隐藏属于该控件的提示。"""
    global _ACTIVE_HOVER_TIP
    tip = _ACTIVE_HOVER_TIP
    if tip is None:
        return
    if anchor is not None and getattr(tip, "_anchor", None) is not anchor:
        return
    _ACTIVE_HOVER_TIP = None
    try:
        tip.hide()
        tip.deleteLater()
    except Exception:
        pass


class HoverTip(QFrame):
    """自绘浅色文本提示：只在文字被省略时出现，避免 Windows 原生 QToolTip 的黑块与方角。"""

    MAX_TEXT_WIDTH = 320

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("hoverTip")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._anchor = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(0)
        self.label = QLabel("")
        self.label.setObjectName("hoverTipText")
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setStyleSheet(
            f"color: {theme.TEXT}; font-size: {theme.fs(10)}; background: transparent;"
        )
        layout.addWidget(self.label)

    def present(self, anchor: QWidget, text: str) -> None:
        window = anchor.window()
        if window is None:
            return
        if self.parent() is not window:
            self.setParent(window)
        self._anchor = anchor
        self.label.setFont(theme.font(10))
        fm = self.label.fontMetrics()
        want = max(20, fm.horizontalAdvance(text) + 2)
        text_w = min(self.MAX_TEXT_WIDTH, want)
        self.label.setFixedWidth(text_w)
        self.label.setText(text)
        flags = Qt.TextFlag.TextWordWrap if want > self.MAX_TEXT_WIDTH else Qt.TextFlag.TextSingleLine
        br = fm.boundingRect(0, 0, text_w, 2000, flags, text)
        self.label.setFixedHeight(max(fm.height(), br.height()) + 2)
        self.adjustSize()
        w, h = max(1, self.width()), max(1, self.height())
        pos = anchor.mapTo(window, QPoint(0, 0))
        x = pos.x() + (anchor.width() - w) // 2
        x = max(8, min(x, max(8, window.width() - w - 8)))
        y = pos.y() - h - 6
        if y < 8:
            y = pos.y() + anchor.height() + 6
        y = max(8, min(y, max(8, window.height() - h - 8)))
        self.move(x, y)
        self.show()
        self.raise_()


def show_hover_tip(anchor: QWidget, text: str) -> HoverTip | None:
    global _ACTIVE_HOVER_TIP
    window = anchor.window()
    if window is None or not text:
        return None
    if _ACTIVE_HOVER_TIP is not None and getattr(_ACTIVE_HOVER_TIP, "_anchor", None) is anchor:
        tip = _ACTIVE_HOVER_TIP
    else:
        hide_hover_tip()
        tip = HoverTip(window)
        _ACTIVE_HOVER_TIP = tip
    tip._anchor = anchor
    tip.present(anchor, text)
    return tip


def page_header(title: str, subtitle: str = "") -> QVBoxLayout:
    layout = QVBoxLayout()
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(4)
    layout.addWidget(make_label(title, "pageTitle"))
    if subtitle:
        layout.addWidget(make_label(subtitle, "pageSubtitle", wrap=True))
    return layout


# =====================================================================
# v2.2 基础组件
# =====================================================================
class RippleButton(QPushButton):
    """带点击涟漪的主/次/幽灵/危险按钮；减少动效时退化为普通按钮。"""

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self._ripple_progress = -1.0
        self._ripple_origin = QPoint(0, 0)
        self._ripple_radius = 10.0
        self._ripple_anim: QVariantAnimation | None = None

    def mousePressEvent(self, event):  # noqa: N802
        if self.isEnabled() and not getattr(theme, "REDUCE_MOTION", False):
            self._start_ripple(event.position().toPoint())
        super().mousePressEvent(event)

    def _start_ripple(self, pos: QPoint) -> None:
        self._ripple_origin = pos
        w, h = max(1, self.width()), max(1, self.height())
        self._ripple_radius = math.hypot(max(pos.x(), w - pos.x()), max(pos.y(), h - pos.y())) + 4
        if self._ripple_anim is not None:
            try:
                self._ripple_anim.stop()
            except Exception:
                pass
        anim = QVariantAnimation(self)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(int(getattr(theme, "ANIM_RIPPLE_MS", 600)))
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.valueChanged.connect(self._on_ripple_value)
        anim.finished.connect(self._on_ripple_finished)
        self._ripple_anim = anim
        anim.start()

    def _on_ripple_value(self, value) -> None:
        try:
            self._ripple_progress = float(value)
        except (TypeError, ValueError):
            self._ripple_progress = 1.0
        self.update()

    def _on_ripple_finished(self) -> None:
        self._ripple_progress = -1.0
        self.update()

    def paintEvent(self, event):  # noqa: N802
        super().paintEvent(event)
        if self._ripple_progress < 0 or getattr(theme, "REDUCE_MOTION", False):
            return
        p = max(0.0, min(1.0, self._ripple_progress))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 10, 10)
        painter.setClipPath(path)
        name = self.objectName()
        if name in ("primary", "danger"):
            color = QColor(255, 255, 255, int(95 * (1 - p)))
        elif name == "ghost":
            color = QColor(theme.ACCENT)
            color.setAlpha(int(75 * (1 - p)))
        else:
            color = QColor(theme.ACCENT)
            color.setAlpha(int(55 * (1 - p)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        r = self._ripple_radius * p
        painter.drawEllipse(QPointF(self._ripple_origin), r, r)
        painter.end()


class YearInput(QLineEdit):
    """四位数年份输入框：清空=不限；合法 1900–2100；失焦修正非法内容。"""

    valueChanged = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("yearInput")
        self.setFixedSize(104, 36)
        self.setPlaceholderText("不限")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMaxLength(4)
        self.setClearButtonEnabled(True)
        self.setValidator(QRegularExpressionValidator(QRegularExpression(r"^\d{0,4}$"), self))
        self.setToolTip("输入 1900–2100 之间的四位年份；清空表示不限")
        self._last_emitted = 0
        self.textChanged.connect(self._on_text_changed)
        self.editingFinished.connect(self._on_editing_finished)

    def _parse(self) -> int | None:
        text = self.text().strip()
        if not text:
            return 0
        if len(text) == 4 and text.isdigit():
            year = int(text)
            if 1900 <= year <= 2100:
                return year
        return None

    def value(self) -> int:
        parsed = self._parse()
        return int(parsed) if parsed is not None else 0

    def isValid(self) -> bool:  # noqa: N802
        return self._parse() is not None

    def setValue(self, value) -> None:  # noqa: N802
        try:
            v = int(value or 0)
        except (TypeError, ValueError):
            v = 0
        text = str(v) if 1900 <= v <= 2100 else ""
        if self.text() != text:
            self.setText(text)
        self._update_valid_state()
        self._emit_if_changed()

    def setSpecialValueText(self, _text: str) -> None:  # 兼容 QSpinBox 调用
        return

    def setRange(self, _lo, _hi) -> None:  # 兼容 QSpinBox 调用
        return

    def _update_valid_state(self) -> None:
        valid = self.isValid()
        if self.property("invalid") != (not valid):
            self.setProperty("invalid", not valid)
            try:
                self.style().unpolish(self)
                self.style().polish(self)
                self.update()
            except Exception:
                pass
        if not valid:
            self.setToolTip("年份必须是 1900–2100 的四位数字")
        else:
            self.setToolTip("输入 1900–2100 之间的四位年份；清空表示不限")

    def _emit_if_changed(self) -> None:
        v = self.value() if self.isValid() else self._last_emitted
        if v != self._last_emitted:
            self._last_emitted = v
            self.valueChanged.emit(v)

    def _on_text_changed(self, _text: str) -> None:
        self._update_valid_state()
        if self.isValid():
            self._emit_if_changed()

    def _on_editing_finished(self) -> None:
        if not self.isValid():
            self.setText("")
            self._update_valid_state()

    def focusOutEvent(self, event):  # noqa: N802
        super().focusOutEvent(event)
        self._on_editing_finished()


class ElidedLabel(QLabel):
    """单行省略标签；只有文字真的被省略时才在悬停 400ms 后显示浅色提示。"""

    HOVER_DELAY_MS = 400

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self._full_text = ""
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.timeout.connect(self._maybe_show_tip)
        self._tip_shown = False
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(40)
        self.setFullText(text or "")

    def fullText(self) -> str:  # noqa: N802
        return self._full_text

    def setFullText(self, text: str) -> None:  # noqa: N802
        self._full_text = str(text or "")
        if self._tip_shown:
            hide_hover_tip(self)
            self._tip_shown = False
        self.updateGeometry()
        self.update()

    def _is_elided(self) -> bool:
        if not self._full_text:
            return False
        width = max(0, self.width() - 2)
        if width <= 0:
            return False
        return self.fontMetrics().horizontalAdvance(self._full_text) > width

    def _maybe_show_tip(self) -> None:
        if not self.isVisible() or not self._full_text or not self._is_elided():
            self._tip_shown = False
            return
        show_hover_tip(self, self._full_text)
        self._tip_shown = True

    def enterEvent(self, event):  # noqa: N802
        if self._is_elided():
            self._hover_timer.start(self.HOVER_DELAY_MS)
        super().enterEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        self._hover_timer.stop()
        if self._tip_shown:
            hide_hover_tip(self)
            self._tip_shown = False
        super().leaveEvent(event)

    def hideEvent(self, event):  # noqa: N802
        self._hover_timer.stop()
        if self._tip_shown:
            hide_hover_tip(self)
            self._tip_shown = False
        super().hideEvent(event)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if self._tip_shown and not self._is_elided():
            hide_hover_tip(self)
            self._tip_shown = False

    def setText(self, text: str) -> None:  # noqa: N802
        self.setFullText(text)

    def text(self) -> str:
        return self._full_text

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setFont(self.font())
        painter.setPen(self.palette().color(QPalette.ColorRole.WindowText))
        fm = self.fontMetrics()
        elided = fm.elidedText(self._full_text, Qt.TextElideMode.ElideRight, max(0, self.width() - 2))
        rect = self.rect().adjusted(0, 0, -2, 0)
        painter.drawText(rect, int(self.alignment()), elided)
        painter.end()


class TagChip(QFrame):
    clicked = Signal()
    removed = Signal()

    def __init__(self, text: str, kind: str = "neutral", removable: bool = False,
                 primary: bool = False, parent=None):
        super().__init__(parent)
        self.setObjectName("tagChip")
        self.setProperty("kind", kind)
        self.setProperty("primary", bool(primary))
        self._text = str(text or "")
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 3, 8 if not removable else 4, 3)
        layout.setSpacing(3)
        self.label = QLabel(self._text)
        self.label.setObjectName("tagChipText")
        layout.addWidget(self.label)
        self.close_btn = None
        if removable:
            self.close_btn = QPushButton("×")
            self.close_btn.setObjectName("chipClose")
            self.close_btn.setFixedSize(18, 18)
            self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.close_btn.clicked.connect(self.removed.emit)
            layout.addWidget(self.close_btn)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class SlidingPill(QWidget):
    """分段控件/导航胶囊：选中态 180ms 滑动，支持键盘左右切换。"""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        self.setObjectName("segmented")
        self._options = [(str(k), str(v)) for k, v in options]
        self._keys = [k for k, _ in self._options]
        self._current = self._keys[0] if self._keys else ""
        self._indicator_x = 0.0
        self._indicator_w = 0.0
        self._hover = -1
        self.setFixedHeight(38)
        self.setMinimumWidth(120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._anim = QPropertyAnimation(self, b"indicatorX", self)
        self._anim.setDuration(int(getattr(theme, "ANIM_PILL_MS", 180)))
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._has_layout_geometry = False

    def get_indicator_x(self) -> float:  # noqa: N802
        return self._indicator_x

    def set_indicator_x(self, x: float) -> None:
        self._indicator_x = float(x)
        self.update()

    indicatorX = Property(float, get_indicator_x, set_indicator_x)

    def current(self) -> str:
        return self._current

    def set_options(self, options: list[tuple[str, str]]) -> None:
        cur = self._current
        self._options = [(str(k), str(v)) for k, v in options]
        self._keys = [k for k, _ in self._options]
        if cur not in self._keys:
            cur = self._keys[0] if self._keys else ""
        self._current = cur
        self._has_layout_geometry = False
        self.updateGeometry()
        self.update()
        if self.width() > 0:
            self._move_indicator(animate=False)

    def set_current(self, key: str, emit: bool = True) -> None:
        if key not in self._keys:
            return
        changed = key != self._current
        self._current = key
        self._move_indicator(animate=True)
        if emit and changed:
            self.changed.emit(key)

    def _segment_rect(self, index: int) -> QRectF:
        n = max(1, len(self._options))
        pad = 3.0
        w = max(1.0, (self.width() - pad * 2) / n)
        return QRectF(pad + index * w, pad, w, max(1.0, self.height() - pad * 2))

    def _move_indicator(self, animate: bool = True) -> None:
        if not self._keys:
            return
        idx = max(0, self._keys.index(self._current)) if self._current in self._keys else 0
        rect = self._segment_rect(idx)
        self._indicator_w = rect.width()
        target_x = rect.x()
        self._has_layout_geometry = True
        if animate and not getattr(theme, "REDUCE_MOTION", False) and abs(self._indicator_x - target_x) > 0.5:
            try:
                self._anim.stop()
                self._anim.setStartValue(float(self._indicator_x))
                self._anim.setEndValue(float(target_x))
                self._anim.start()
            except Exception:
                self.set_indicator_x(target_x)
        else:
            self.set_indicator_x(target_x)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._move_indicator(animate=False)

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self._move_indicator(animate=False)

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or not self._keys:
            return
        x = event.position().x()
        pad = 3.0
        w = max(1.0, (self.width() - pad * 2) / len(self._keys))
        idx = max(0, min(len(self._keys) - 1, int((x - pad) // w)))
        self.set_current(self._keys[idx], emit=True)
        self.setFocus()

    def mouseMoveEvent(self, event):  # noqa: N802
        if not self._keys:
            return
        pad = 3.0
        w = max(1.0, (self.width() - pad * 2) / len(self._keys))
        idx = max(0, min(len(self._keys) - 1, int((event.position().x() - pad) // w)))
        if idx != self._hover:
            self._hover = idx
            self.update()

    def leaveEvent(self, event):  # noqa: N802
        self._hover = -1
        self.update()
        super().leaveEvent(event)

    def keyPressEvent(self, event):  # noqa: N802
        if not self._keys:
            return
        idx = self._keys.index(self._current) if self._current in self._keys else 0
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            delta = -1 if event.key() == Qt.Key.Key_Left else 1
            self.set_current(self._keys[max(0, min(len(self._keys) - 1, idx + delta))], emit=True)
            return
        super().keyPressEvent(event)

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        radius = 10.0
        track = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(theme.color_token("SEG_BORDER"), 1))
        painter.setBrush(theme.color_token("SEG_TRACK"))
        painter.drawRoundedRect(track, radius, radius)
        if not self._keys:
            painter.end()
            return
        idx = self._keys.index(self._current) if self._current in self._keys else 0
        rect = self._segment_rect(idx)
        pill_h = max(1.0, self.height() - 6.0)
        pill = QRectF(self._indicator_x, 3.0, max(rect.width(), self._indicator_w or rect.width()), pill_h)
        pill_r = 8.0
        shadow = QColor(0, 0, 0, 22 if theme.current_mode() == "light" else 40)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(shadow)
        painter.drawRoundedRect(pill.translated(0, 1), pill_r, pill_r)
        painter.setBrush(theme.color_token("SEG_PILL"))
        painter.setPen(QPen(theme.color_token("SEG_BORDER"), 1))
        painter.drawRoundedRect(pill, pill_r, pill_r)
        painter.setPen(Qt.PenStyle.NoPen)
        n = len(self._options)
        for i, (_key, label) in enumerate(self._options):
            seg = self._segment_rect(i)
            selected = i == idx
            font = theme.font(10, 700 if selected else 400)
            painter.setFont(font)
            if selected:
                color = theme.color_token("TEXT")
            elif i == self._hover:
                color = theme.color_token("TEXT")
            else:
                color = theme.color_token("TEXT_SECONDARY")
            if not self.isEnabled():
                color.setAlpha(110)
            painter.setPen(color)
            fm = painter.fontMetrics()
            elided = fm.elidedText(label, Qt.TextElideMode.ElideRight, max(10, int(seg.width()) - 12))
            painter.drawText(seg.adjusted(6, 0, -6, 0), Qt.AlignmentFlag.AlignCenter, elided)
        painter.end()

class SegmentedControl(SlidingPill):
    """兼容旧接口的分段控件。"""

    def __init__(self, options: list[tuple[str, str]], parent=None):
        super().__init__(options, parent)
        self.buttons = {k: v for k, v in self._options}


class StatCard(QFrame):
    """指标卡：标题 / 大数字 / 说明，可带强调色。"""

    def __init__(self, title: str, value: str = "—", caption: str = "",
                 accent: bool = False, compact: bool = False, parent=None):
        super().__init__(parent)
        self.setObjectName("statCard")
        self.setProperty("accent", bool(accent))
        self.setProperty("compact", bool(compact))
        self.setMinimumHeight(76 if compact else 92)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = vbox(self, (12 if compact else 16, 8 if compact else 12,
                             12 if compact else 16, 8 if compact else 12), 1 if compact else 4)
        self.title_label = make_label(title, "statTitle")
        self.value_label = make_label(value, "statValue")
        if compact:
            color = theme.ACCENT if accent else theme.TEXT
            self.value_label.setStyleSheet(f"color: {color}; font-size: {theme.fs(16)}; font-weight: 700; background: transparent;")
        elif accent:
            self.value_label.setStyleSheet(f"color: {theme.ACCENT};")
        self.caption_label = ElidedLabel(caption)
        self.caption_label.setObjectName("statCaption")
        self.caption_label.setMinimumHeight(16)
        layout.addWidget(self.title_label)
        layout.addWidget(self.value_label)
        layout.addWidget(self.caption_label)

    def set_value(self, value: str, caption: str | None = None) -> None:
        self.value_label.setText(str(value))
        if caption is not None:
            self.caption_label.setText(caption)


class Toast(QFrame):
    """轻量全局 toast：成功/警告/失败，3 秒自动消失。"""

    KIND_COLORS = {
        "success": ("#248A3D", "#EAF7EE"),
        "warning": ("#B25000", "#FFF4E8"),
        "error": ("#D70015", "#FFECEB"),
        "info": ("#0A84FF", "#EAF4FF"),
    }

    def __init__(self, text: str, kind: str = "info", parent=None):
        super().__init__(parent)
        self.setObjectName("toast")
        self.setProperty("kind", kind)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        if theme.current_mode() == "dark":
            dark_map = {"success": theme.SUCCESS, "warning": theme.WARNING, "error": theme.DANGER, "info": theme.ACCENT}
            fg = dark_map.get(kind, dark_map["info"])
            bg = theme.GLASS_BG_STRONG
        else:
            fg, bg = self.KIND_COLORS.get(kind, self.KIND_COLORS["info"])
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(8)
        dot = QLabel("●")
        dot.setStyleSheet(f"color: {fg}; font-size: {theme.fs(8)}; background: transparent;")
        label = QLabel(text)
        label.setStyleSheet(f"background: transparent; color: {theme.TEXT}; font-size: {theme.fs(10)};")
        layout.addWidget(dot)
        layout.addWidget(label)
        self.setStyleSheet(
            f"QFrame#toast {{ background: {bg}; border: 1px solid {fg}44; border-radius: 12px; }}"
        )
        self.setMaximumWidth(520)

    @classmethod
    def show_message(cls, parent, text: str, kind: str = "info", duration: int = 3000):
        root = parent.window() if parent is not None else None
        if root is None:
            return None
        old = getattr(root, "_active_toast", None)
        if old is not None:
            try:
                old.close()
                old.deleteLater()
            except Exception:
                pass
        toast = cls(str(text), kind, root)
        toast.adjustSize()
        x = max(12, (root.width() - toast.width()) // 2)
        y = max(12, root.height() - toast.height() - 110)
        toast.move(x, y)
        toast.show()
        toast.raise_()
        root._active_toast = toast
        QTimer.singleShot(max(800, int(duration)), toast.close)
        return toast


class GlassPanel(QFrame):
    """v2.7 不透明纸面面板：正文区域不再用半透明玻璃，磨砂仅留给播放条/弹层/抽屉。"""

    def __init__(self, parent=None, radius: int = 18):
        super().__init__(parent)
        self._radius = radius
        self.setObjectName("glassPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, self._radius, self._radius)
        painter.fillPath(path, theme.color_token("PANEL_BG"))
        painter.setPen(QPen(theme.color_token("SEPARATOR"), 1))
        painter.drawPath(path)
        painter.end()


def primary_button(text: str) -> QPushButton:
    b = RippleButton(text)
    b.setObjectName("primary")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def secondary_button(text: str) -> QPushButton:
    b = RippleButton(text)
    b.setObjectName("secondary")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def ghost_button(text: str) -> QPushButton:
    b = RippleButton(text)
    b.setObjectName("ghost")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def danger_button(text: str) -> QPushButton:
    b = RippleButton(text)
    b.setObjectName("danger")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


class AutoHideScrollBar(QWidget):
    """悬在视口内部的细滚动条：不占布局宽度、不压表头，操作时淡入、闲置后自动淡出。"""

    HIT_WIDTH = 16
    HANDLE_WIDTH = 6
    RIGHT_INSET = 4
    V_MARGIN = 6
    MIN_HANDLE = 28
    SHOW_MS = 120
    HIDE_MS = 220
    IDLE_MS = 1200

    def __init__(self, view):
        super().__init__(view.viewport())
        self.view = view
        self.bar = view.verticalScrollBar()
        self._handle_top = self.V_MARGIN
        self._handle_h = self.MIN_HANDLE
        self._handle_rect = QRectF(0, 0, 0, 0)
        self._dragging = False
        self._drag_offset = 0.0
        self._hover = False
        self._interactive = False
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self._effect = QGraphicsOpacityEffect(self)
        self._effect.setOpacity(0.0)
        self.setGraphicsEffect(self._effect)
        self._anim = QPropertyAnimation(self._effect, b"opacity", self)
        self._anim.finished.connect(self._on_fade_done)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._fade_out)
        self.hide()
        self.bar.rangeChanged.connect(self._on_range_changed)
        self.bar.valueChanged.connect(self._on_value_changed)
        viewport = view.viewport()
        viewport.installEventFilter(self)
        try:
            viewport.setMouseTracking(True)
        except Exception:
            pass
        self.sync_geometry()

    def _can_scroll(self) -> bool:
        try:
            return self.bar.maximum() > self.bar.minimum() and self.view.viewport().height() > 20
        except Exception:
            return False

    def handle_rect(self) -> QRectF:
        return QRectF(self._handle_rect)

    def sync_geometry(self) -> None:
        try:
            viewport = self.view.viewport()
            vw, vh = max(0, viewport.width()), max(0, viewport.height())
        except RuntimeError:
            # 主题换肤销毁旧滚动区后，延迟的同步回调可能晚于底层 C++ 对象释放。
            return
        if not self._can_scroll() or vw <= 0 or vh <= 0:
            self._hide_now()
            return
        self.setGeometry(max(0, vw - self.HIT_WIDTH), 0, self.HIT_WIDTH, vh)
        track_h = max(1, vh - 2 * self.V_MARGIN)
        page = max(1, int(self.bar.pageStep()))
        span = max(1, self.bar.maximum() - self.bar.minimum())
        total = span + page
        ratio = min(1.0, max(0.0, page / float(total)))
        handle_h = max(self.MIN_HANDLE, int(round(track_h * ratio)))
        handle_h = min(track_h, handle_h)
        val = max(0, min(span, self.bar.value() - self.bar.minimum()))
        travel = max(1, track_h - handle_h)
        self._handle_h = handle_h
        self._handle_top = self.V_MARGIN + (travel * val / float(span))
        x = self.HIT_WIDTH - self.RIGHT_INSET - self.HANDLE_WIDTH
        self._handle_rect = QRectF(x, self._handle_top, self.HANDLE_WIDTH, handle_h)
        self.update()
        if self.isVisible():
            self.raise_()

    def _on_range_changed(self, *_args) -> None:
        self.sync_geometry()
        if self._can_scroll():
            self.show_bar()

    def _on_value_changed(self, *_args) -> None:
        self.sync_geometry()
        if self._can_scroll() and self.isVisible():
            self._reset_timer()

    def eventFilter(self, obj, event):  # noqa: N802
        try:
            if obj is self.view.viewport():
                et = event.type()
                if et in (QEvent.Type.Resize, QEvent.Type.Show):
                    QTimer.singleShot(0, self.sync_geometry)
                elif et == QEvent.Type.Wheel:
                    if self._can_scroll():
                        self.show_bar()
                elif et == QEvent.Type.MouseMove:
                    try:
                        pos = event.position()
                        if pos.x() >= max(0, obj.width() - self.HIT_WIDTH - 2) and self._can_scroll():
                            self.show_bar()
                    except Exception:
                        pass
                elif et == QEvent.Type.Leave:
                    if not self._dragging:
                        self._fade_out()
        except Exception:
            pass
        return super().eventFilter(obj, event)

    def _reset_timer(self) -> None:
        try:
            self._hide_timer.start(self.IDLE_MS)
        except Exception:
            pass

    def show_bar(self) -> None:
        if not self._can_scroll():
            return
        self.sync_geometry()
        self._reset_timer()
        try:
            self._anim.stop()
        except Exception:
            pass
        if getattr(theme, "REDUCE_MOTION", False):
            self._effect.setOpacity(1.0)
            self.setVisible(True)
            self._set_interactive(True)
            self.raise_()
            return
        self.setVisible(True)
        self._set_interactive(True)
        self.raise_()
        cur = float(self._effect.opacity())
        if cur >= 0.99:
            return
        self._anim.setDuration(self.SHOW_MS)
        self._anim.setStartValue(cur)
        self._anim.setEndValue(1.0)
        self._anim.start()

    def _set_interactive(self, on: bool) -> None:
        self._interactive = bool(on)
        self.setCursor(Qt.CursorShape.PointingHandCursor if on else Qt.CursorShape.ArrowCursor)

    def _fade_out(self) -> None:
        if self._dragging:
            return
        if not self.isVisible():
            return
        try:
            self._anim.stop()
        except Exception:
            pass
        if getattr(theme, "REDUCE_MOTION", False):
            self._hide_now()
            return
        self._anim.setDuration(self.HIDE_MS)
        self._anim.setStartValue(float(self._effect.opacity()))
        self._anim.setEndValue(0.0)
        self._anim.start()

    def _on_fade_done(self) -> None:
        try:
            if float(self._effect.opacity()) <= 0.01 and not self._dragging:
                self._hide_now()
        except Exception:
            pass

    def _hide_now(self) -> None:
        try:
            self._anim.stop()
        except Exception:
            pass
        self._hide_timer.stop()
        self._dragging = False
        self._hover = False
        self._effect.setOpacity(0.0)
        self.setVisible(False)

    def paintEvent(self, _event):  # noqa: N802
        if not self.isVisible():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        alpha = 118 if (self._hover or self._dragging) else 72
        painter.setBrush(QColor(60, 60, 67, alpha))
        painter.drawRoundedRect(self._handle_rect, self.HANDLE_WIDTH / 2.0, self.HANDLE_WIDTH / 2.0)
        painter.end()

    def enterEvent(self, event):  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def _handle_center(self) -> float:
        return self._handle_top + self._handle_h / 2.0

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or not self._can_scroll():
            return super().mousePressEvent(event)
        self._hide_timer.stop()
        y = float(event.position().y())
        if self._handle_rect.adjusted(-4, -4, 4, 4).contains(event.position()):
            self._drag_offset = y - self._handle_top
        else:
            self._drag_offset = self._handle_h / 2.0
            self._set_value_from_y(y)
        self._dragging = True
        self.show_bar()
        event.accept()

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._dragging:
            self._set_value_from_y(float(event.position().y()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if self._dragging:
            self._dragging = False
            self._reset_timer()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _set_value_from_y(self, y: float) -> None:
        vh = max(1, self.view.viewport().height())
        track_h = max(1, vh - 2 * self.V_MARGIN)
        travel = max(1, track_h - self._handle_h)
        top = y - self._drag_offset
        ratio = max(0.0, min(1.0, (top - self.V_MARGIN) / float(travel)))
        vmin, vmax = self.bar.minimum(), self.bar.maximum()
        self.bar.setValue(int(round(vmin + ratio * (vmax - vmin))))
        self.sync_geometry()


_SCROLLBAR_ATTR = "_auto_hide_scrollbar"


def install_auto_hide_scrollbar(view):
    """给 QAbstractScrollArea（表格/列表/滚动区）接入悬层自动隐藏竖向滚动条。"""
    existing = getattr(view, _SCROLLBAR_ATTR, None)
    if existing is not None:
        try:
            existing.sync_geometry()
            return existing
        except Exception:
            pass
    try:
        view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    except Exception:
        pass
    overlay = AutoHideScrollBar(view)
    setattr(view, _SCROLLBAR_ATTR, overlay)
    return overlay


class SelectAllHeaderView(QHeaderView):
    """表头首列自绘全选框：QHeaderView 原生不会绘制表头项的 CheckState。"""

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setHighlightSections(False)
        self.setSectionsClickable(True)
        self.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    def paintSection(self, painter, rect, logicalIndex):  # noqa: N802
        super().paintSection(painter, rect, logicalIndex)
        if logicalIndex != 0:
            return
        state = None
        model = self.model()
        if model is not None:
            state = model.headerData(0, Qt.Orientation.Horizontal, Qt.ItemDataRole.CheckStateRole)
        try:
            state = Qt.CheckState(state) if state is not None else Qt.CheckState.Unchecked
        except Exception:
            state = Qt.CheckState.Unchecked
        # 和曲目表复选框共用同一绘制器，高 DPI 下底框与对勾都不发虚。
        size = 16.0
        box = QRectF(rect.x() + (rect.width() - size) / 2.0,
                     rect.y() + (rect.height() - size) / 2.0, size, size)
        paint_clean_check_indicator(painter, box, state, enabled=self.isEnabled())


def configure_table(table, headers: list[str], stretch_col: int = 1, checkable: bool = False) -> None:
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(int(getattr(theme, "TABLE_ROW_HEIGHT", 44)))
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setShowGrid(False)
    table.setAlternatingRowColors(False)
    table.setWordWrap(False)
    header = table.horizontalHeader()
    header.setHighlightSections(False)
    header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    if 0 <= stretch_col < len(headers):
        header.setSectionResizeMode(stretch_col, QHeaderView.ResizeMode.Stretch)
    if checkable:
        table.setColumnWidth(0, 38)
    # 所有曲目表/可勾选表统一挂同一个清晰复选框委托：QSS 只保留 16px 点击热区，
    # 底框和勾选态按设备像素自绘，避免 125%/150% 缩放下拉伸 16px 位图。
    install_clean_check_delegate(table)
    install_auto_hide_scrollbar(table)


def install_clean_check_delegate(table) -> None:
    """给 QTableWidget / QTreeWidget 安装统一清晰复选框绘制。"""
    try:
        table.setProperty("cleanCheck", True)
        delegate = table.itemDelegate()
        if not isinstance(delegate, CleanCheckDelegate):
            table.setItemDelegate(CleanCheckDelegate(table))
        style = table.style()
        if style is not None:
            style.unpolish(table)
            style.polish(table)
        table.update()
    except Exception:
        pass


class _ComboRowDelegate(QStyledItemDelegate):
    def __init__(self, row_height: int = 36, parent=None):
        super().__init__(parent)
        self.row_height = row_height

    def sizeHint(self, option, index):  # noqa: N802
        hint = super().sizeHint(option, index)
        return QSize(hint.width(), self.row_height)


class StableComboBox(QComboBox):
    """固定行高、展开前重新计算尺寸的下拉框，修复首次展开只露出一条横线的问题。"""

    ROW_HEIGHT = 36
    MAX_VISIBLE = 12

    def __init__(self, parent=None):
        super().__init__(parent)
        view = QListView(self)
        view.setUniformItemSizes(True)
        view.setSpacing(0)
        view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        view.setTextElideMode(Qt.TextElideMode.ElideRight)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        view.setItemDelegate(_ComboRowDelegate(self.ROW_HEIGHT, view))
        self.setView(view)
        self.setMaxVisibleItems(self.MAX_VISIBLE)
        self.setMinimumHeight(self.ROW_HEIGHT)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)

    def items_changed(self) -> None:
        """选项重建后刷新视图布局，但不打扰已经显示的选择。"""
        self.hidePopup()
        try:
            self.view().doItemsLayout()
        except Exception:
            pass

    def _preferred_popup_width(self) -> int:
        fm = self.fontMetrics()
        widths = [fm.horizontalAdvance(self.itemText(i)) for i in range(self.count())]
        return max(self.width(), max(widths or [0]) + 58)

    def _apply_popup_geometry(self) -> None:
        popup = self.view().window()
        if popup is None or popup is self or not self.count():
            return
        rows = min(self.count(), self.MAX_VISIBLE)
        width = int(min(max(self.width(), self._preferred_popup_width()), 560))
        height = rows * self.ROW_HEIGHT + 12
        popup.setFixedSize(width, height)
        screen = self.screen() or QGuiApplication.screenAt(self.mapToGlobal(self.rect().center()))
        if screen is None:
            return
        avail = screen.availableGeometry()
        pos = popup.pos()
        x = max(avail.left(), min(pos.x(), avail.right() - width + 1))
        y = pos.y()
        if y + height > avail.bottom() + 1:
            y = self.mapToGlobal(QPoint(0, 0)).y() - height - 2
            if y < avail.top():
                y = max(avail.top(), avail.bottom() - height + 1)
        popup.move(x, y)

    def showPopup(self):  # noqa: N802
        super().showPopup()
        self._apply_popup_geometry()
        QTimer.singleShot(0, self._apply_popup_geometry_if_visible)

    def _apply_popup_geometry_if_visible(self) -> None:
        popup = self.view().window()
        if popup is not None and popup is not self and popup.isVisible():
            self._apply_popup_geometry()


class StepRail(QWidget):
    STEPS = ["登录平台", "同步我喜欢", "分类与筛选", "歌单命名", "预览并同步", "核对与维护"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(64)
        self.current = 0
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_step(self, index: int) -> None:
        self.current = max(0, min(len(self.STEPS) - 1, index))
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        n = len(self.STEPS)
        margin = 44
        gap = (w - margin * 2) / max(1, n - 1) if n > 1 else 0
        ys = 20
        r = 12
        centers = [margin + i * gap for i in range(n)]
        # 连接线：走过段用品牌蓝，未走段用半透明分隔色
        for i in range(n - 1):
            x1, x2 = centers[i] + r + 6, centers[i + 1] - r - 6
            done = i < self.current
            pen = QPen(theme.color_token("ACCENT") if done else theme.color_token("SEPARATOR"), 2 if done else 1.5)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawLine(QPointF(x1, ys), QPointF(x2, ys))
        for i, label in enumerate(self.STEPS):
            cx = centers[i]
            circle = QRectF(cx - r, ys - r, r * 2, r * 2)
            if i < self.current:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(theme.color_token("ACCENT_FILL"))
                painter.drawEllipse(circle)
                theme.paint_glyph(painter, "check", QRectF(cx - 7, ys - 7, 14, 14), theme.color_token("ON_ACCENT"))
                text_color = theme.color_token("TEXT_SECONDARY")
                weight = 400
            elif i == self.current:
                painter.setPen(QPen(theme.color_token("ACCENT"), 2))
                painter.setBrush(theme.color_token("ACCENT_SOFT"))
                painter.drawEllipse(circle)
                painter.setPen(theme.color_token("ACCENT"))
                painter.setFont(theme.font(10, 700))
                painter.drawText(circle, Qt.AlignmentFlag.AlignCenter, str(i + 1))
                text_color = theme.color_token("TEXT")
                weight = 700
            else:
                painter.setPen(QPen(theme.color_token("SEPARATOR"), 1))
                painter.setBrush(theme.color_token("PANEL_BG"))
                painter.drawEllipse(circle)
                painter.setPen(theme.color_token("TEXT_TERTIARY"))
                painter.setFont(theme.font(10, 400))
                painter.drawText(circle, Qt.AlignmentFlag.AlignCenter, str(i + 1))
                text_color = theme.color_token("TEXT_TERTIARY")
                weight = 400
            painter.setPen(text_color)
            painter.setFont(theme.font(11, weight))
            painter.drawText(QRectF(cx - 60, ys + r + 8, 120, 22), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, label)
        painter.end()

class MetricCard(QFrame):
    def __init__(self, title: str, value: str = "—", caption: str = "", accent: bool = False, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        layout = vbox(self, (18, 14, 18, 14), 4)
        self.title_label = make_label(title, "muted")
        self.value_label = make_label(value, "metricNumber")
        if accent:
            self.value_label.setStyleSheet(f"color: {theme.ACCENT};")
        self.caption_label = make_label(caption, "tinyMuted", wrap=True)
        layout.addWidget(self.title_label)
        layout.addWidget(self.value_label)
        layout.addWidget(self.caption_label)

    def set_value(self, value: str, caption: str | None = None) -> None:
        self.value_label.setText(value)
        if caption is not None:
            self.caption_label.setText(caption)


_CHECK_PIXMAP_CACHE: dict[str, QPixmap] = {}


def _check_indicator_pixmap(kind: str) -> QPixmap:
    path = theme.indicator_icon_path(kind)
    pixmap = _CHECK_PIXMAP_CACHE.get(path)
    if pixmap is None:
        pixmap = QPixmap(path)
        _CHECK_PIXMAP_CACHE[path] = pixmap
    return pixmap


def paint_clean_check_indicator(painter: QPainter, rect, state, *, enabled: bool = True,
                                hovered: bool = False) -> None:
    """按整数设备像素绘制 16px 复选框，避免 QSS 小数边框在 125%/150% 下发虚。

    底框、对勾和半选横杠全部按当前 dpr 用矢量路径绘制，任意缩放下保持清晰。
    """
    try:
        state = Qt.CheckState(state)
    except Exception:
        return
    try:
        dpr = max(1.0, float(painter.device().devicePixelRatioF()))
    except Exception:
        dpr = 1.0

    side_px = max(8, int(math.floor(16.0 * dpr + 0.5)))
    cx = float(rect.x()) + float(rect.width()) / 2.0
    cy = float(rect.y()) + float(rect.height()) / 2.0
    x0_px = int(math.floor(cx * dpr - side_px / 2.0 + 0.5))
    y0_px = int(math.floor(cy * dpr - side_px / 2.0 + 0.5))
    box = QRectF(x0_px / dpr, y0_px / dpr, side_px / dpr, side_px / dpr)
    radius_px = max(2.0, float(math.floor(4.0 * dpr + 0.5)))
    radius_px = min(radius_px, side_px / 2.0)
    stroke_px = max(1, int(math.floor(1.25 * dpr + 0.5)))

    accent = theme.color_token("ACCENT")
    if not enabled:
        fill = QColor(theme.SURFACE_ALT)
        border = QColor(theme.SEPARATOR)
    elif state in (Qt.CheckState.Checked, Qt.CheckState.PartiallyChecked):
        fill = QColor(accent)
        border = QColor(accent)
    else:
        fill = QColor(theme.INPUT_BG)
        border = QColor(accent) if hovered else QColor(theme.BORDER_STRONG)

    painter.save()
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        outer_radius = radius_px / dpr
        fill_path = QPainterPath()
        fill_path.addRoundedRect(box, outer_radius, outer_radius)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawPath(fill_path)

        stroke = stroke_px / dpr
        inset = stroke / 2.0
        border_rect = box.adjusted(inset, inset, -inset, -inset)
        inner_radius = max(0.0, (radius_px - stroke_px / 2.0) / dpr)
        border_path = QPainterPath()
        border_path.addRoundedRect(border_rect, inner_radius, inner_radius)
        pen = QPen(border, stroke)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(border_path)

        if state in (Qt.CheckState.Checked, Qt.CheckState.PartiallyChecked):
            # 全部按 16px 逻辑网格换算到当前 box，避免位图拉伸产生毛边。
            sx = box.width() / 16.0
            sy = box.height() / 16.0
            def _pt(px: float, py: float) -> QPointF:
                return QPointF(box.x() + px * sx, box.y() + py * sy)
            mark_pen = QPen(QColor("#FFFFFF"), max(1.0, 1.75 * min(sx, sy)),
                            Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(mark_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if state == Qt.CheckState.Checked:
                path = QPainterPath()
                path.moveTo(_pt(3.6, 8.1))
                path.lineTo(_pt(6.6, 11.0))
                path.lineTo(_pt(12.4, 5.0))
                painter.drawPath(path)
            else:
                painter.drawLine(_pt(4.0, 8.0), _pt(12.0, 8.0))
    finally:
        painter.restore()


class CleanCheckBox(QCheckBox):
    """全应用统一复选框：与表格、流派树共用同一设备像素自绘指示器。"""

    BOX_SLOT = 18
    GAP = 8

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self._hovered = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def sizeHint(self) -> QSize:  # noqa: N802
        fm = self.fontMetrics()
        width = self.BOX_SLOT + (self.GAP if self.text() else 0) + fm.horizontalAdvance(self.text()) + 2
        height = max(24, fm.height() + 4)
        return QSize(width, height)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect())
        enabled = self.isEnabled()
        rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
        box_x = rect.width() - self.BOX_SLOT if rtl else 0.0
        indicator = QRectF(box_x, (rect.height() - self.BOX_SLOT) / 2.0, self.BOX_SLOT, self.BOX_SLOT)
        paint_clean_check_indicator(
            painter, indicator, self.checkState(), enabled=enabled,
            hovered=self._hovered and enabled,
        )
        text = self.text()
        if text:
            gap = self.GAP
            if rtl:
                text_rect = QRectF(0.0, 0.0, max(0.0, rect.width() - self.BOX_SLOT - gap), rect.height())
                align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            else:
                text_rect = QRectF(self.BOX_SLOT + gap, 0.0,
                                   max(0.0, rect.width() - self.BOX_SLOT - gap), rect.height())
                align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            painter.setFont(self.font())
            painter.setPen(theme.color_token("TEXT") if enabled else theme.color_token("TEXT_TERTIARY"))
            elided = self.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(text_rect.width()))
            painter.drawText(text_rect, int(align), elided)
        if self.hasFocus():
            focus_pen = QPen(theme.color_token("ACCENT"))
            focus_pen.setWidthF(1.0)
            painter.setPen(focus_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 6.0, 6.0)
        painter.end()


class CleanCheckDelegate(QStyledItemDelegate):
    """表格/树统一复选框委托：保留 Qt 的 16px 勾选热区，按设备像素自绘清晰底框与矢量对勾。"""

    def paint(self, painter, option, index):  # noqa: N802
        super().paint(painter, option, index)
        if index.data(Qt.ItemDataRole.CheckStateRole) is None:
            return
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        widget = opt.widget
        style = widget.style() if widget is not None else QApplication.style()
        check_rect = style.subElementRect(QStyle.SubElement.SE_ItemViewItemCheckIndicator, opt, widget)
        if not check_rect.isValid() or check_rect.isEmpty():
            return
        enabled = bool(opt.state & QStyle.StateFlag.State_Enabled)
        hovered = bool(opt.state & QStyle.StateFlag.State_MouseOver)
        paint_clean_check_indicator(painter, check_rect, opt.checkState, enabled=enabled, hovered=hovered)


# 兼容旧测试与旧调用方：第 3 步流派树继续用同一个委托类。
GenreCheckDelegate = CleanCheckDelegate


class FilterEditorWidget(QWidget):
    """按维度分段的筛选编辑器：流派 / 歌手 / 上线时间。

    流派树自身不滚动，由外层左侧栏唯一滚动容器负责滚动；
    子项始终可操作，勾选子项会自动启用对应维度，取消全部自动关闭。
    """

    changed = Signal()
    validity_changed = Signal(bool)

    DIM_OPTIONS = [("genres", "流派"), ("artists", "歌手"), ("time", "上线时间")]

    def __init__(self, taxonomy: list[dict], rows: list[dict], filters: dict | None = None, parent=None):
        super().__init__(parent)
        self.taxonomy = normalize_taxonomy(taxonomy)
        self.rows = rows
        self._loading = False
        self._legacy = {"enabled": False, "names": []}
        self._artist_names: list[str] = []
        self._exclude_artist_names: list[str] = []
        self._tree_items: list[tuple[dict, QTreeWidgetItem, list[QTreeWidgetItem]]] = []
        if isinstance(filters, dict) and isinstance(filters.get("legacy"), dict):
            self._legacy = {
                "enabled": bool(filters["legacy"].get("enabled")),
                "names": [str(x) for x in (filters["legacy"].get("names") or [])],
            }
        layout = vbox(self, (0, 0, 0, 0), 10)

        top = hbox()
        self.tabs = SlidingPill(self.DIM_OPTIONS)
        self.tabs.setFixedWidth(320)
        self.tabs.setFixedHeight(40)
        self.tabs.changed.connect(self._on_tab_changed)
        self.selected_summary = make_label("未选择条件", "muted")
        top.addWidget(self.tabs)
        top.addSpacing(8)
        top.addWidget(self.selected_summary, 1)
        layout.addLayout(top)

        self.dim_stack = QStackedWidget()
        self.dim_stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        for builder in (self._build_genre_card, self._build_artist_card, self._build_time_card):
            card = builder()
            page = QWidget()
            pl = vbox(page, (0, 0, 0, 0), 0)
            pl.addWidget(card)
            self.dim_stack.addWidget(page)
        layout.addWidget(self.dim_stack)
        self.set_filter(filters or {})

    # ---------- UI 构建 ----------
    def _build_genre_card(self) -> QFrame:
        card = make_card()
        l = vbox(card, (18, 14, 18, 14), 8)
        top = hbox()
        self.genre_check = CleanCheckBox("按流派")
        self.genre_check.setStyleSheet(f"font-size: {theme.fs(11)}; font-weight: 700;")
        self.genre_hint = make_label("小类多选为“或”，大类自动半选；点大类 = 整类", "muted", wrap=True)
        top.addWidget(self.genre_check)
        top.addSpacing(8)
        top.addWidget(self.genre_hint, 1)
        l.addLayout(top)

        chips_row = hbox()
        self.chips_host = QWidget()
        self.chips_layout = QHBoxLayout(self.chips_host)
        self.chips_layout.setContentsMargins(0, 0, 0, 0)
        self.chips_layout.setSpacing(6)
        self.genre_clear_btn = ghost_button("清空")
        self.genre_clear_btn.setFixedHeight(28)
        self.genre_clear_btn.clicked.connect(self._clear_genres)
        chips_row.addWidget(self.chips_host, 1)
        chips_row.addWidget(self.genre_clear_btn, 0, Qt.AlignmentFlag.AlignRight)
        l.addLayout(chips_row)

        self.genre_search = QLineEdit()
        self.genre_search.setObjectName("searchInput")
        self.genre_search.setPlaceholderText("搜索小类…")
        self.genre_search.setClearButtonEnabled(True)
        self.genre_search.setFixedHeight(34)
        self.genre_search.textChanged.connect(self._on_genre_search)
        l.addWidget(self.genre_search)

        self.tree = QTreeWidget()
        self.tree.setObjectName("genreTree")
        self.tree.setItemDelegate(GenreCheckDelegate(self.tree))
        self.tree.setMouseTracking(True)
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(18)
        self.tree.setMinimumHeight(0)
        self.tree.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tree.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.tree.setUniformRowHeights(True)
        self.tree.setAnimated(False)
        self.tree.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.tree.itemChanged.connect(self._on_tree_changed)
        self.tree.itemExpanded.connect(lambda _i: self._fit_tree_height())
        self.tree.itemCollapsed.connect(lambda _i: self._fit_tree_height())
        l.addWidget(self.tree)
        self.genre_check.toggled.connect(self._on_genre_toggled)
        return card

    def _build_artist_card(self) -> QFrame:
        card = make_card()
        l = vbox(card, (18, 14, 18, 14), 8)
        top = hbox()
        self.artist_check = CleanCheckBox("按歌手")
        self.artist_check.setStyleSheet(f"font-size: {theme.fs(11)}; font-weight: 700;")
        self.artist_summary = make_label("未选择歌手", "muted", wrap=True)
        self.artist_btn = secondary_button("选择歌手…")
        self.artist_btn.clicked.connect(self._pick_artists)
        top.addWidget(self.artist_check)
        top.addSpacing(8)
        top.addWidget(self.artist_summary, 1)
        top.addWidget(self.artist_btn)
        l.addLayout(top)
        self.artist_hint = make_label("选好后会自动启用按歌手；按第一主歌手归类，多选为“或”。", "tinyMuted", wrap=True)
        l.addWidget(self.artist_hint)
        l.addSpacing(4)

        exclude_head = hbox()
        exclude_head.setSpacing(8)
        exclude_title = make_label("剔除这些歌手（选填）", "muted")
        exclude_title.setStyleSheet(f"font-size: {theme.fs(11)}; font-weight: 700;")
        exclude_head.addWidget(exclude_title)
        self.exclude_artist_summary = make_label("未剔除歌手", "muted", wrap=True)
        exclude_head.addWidget(self.exclude_artist_summary, 1)
        self.exclude_artist_clear_btn = ghost_button("清空")
        self.exclude_artist_clear_btn.setFixedHeight(28)
        self.exclude_artist_clear_btn.clicked.connect(self._clear_exclude_artists)
        exclude_head.addWidget(self.exclude_artist_clear_btn)
        self.exclude_artist_btn = secondary_button("选择要剔除的歌手…")
        self.exclude_artist_btn.clicked.connect(self._pick_exclude_artists)
        exclude_head.addWidget(self.exclude_artist_btn)
        l.addLayout(exclude_head)
        self.exclude_artist_hint = make_label(
            "先按流派 / 歌手 / 时间筛选，再减掉这里选中的歌手；按第一主歌手匹配，命中任意一位即剔除。",
            "tinyMuted", wrap=True,
        )
        l.addWidget(self.exclude_artist_hint)
        l.addStretch(1)
        self.artist_check.toggled.connect(self._on_artist_toggled)
        return card

    def _build_time_card(self) -> QFrame:
        card = make_card()
        l = vbox(card, (18, 14, 18, 14), 8)
        top = hbox()
        self.time_check = CleanCheckBox("按上线时间（发行时间）")
        self.time_check.setStyleSheet(f"font-size: {theme.fs(11)}; font-weight: 700;")
        top.addWidget(self.time_check)
        top.addStretch(1)
        self.time_hint = make_label("无发行时间归入「时间未知」", "tinyMuted")
        top.addWidget(self.time_hint)
        l.addLayout(top)

        grid = QGridLayout()
        grid.setContentsMargins(0, 2, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        self.period_checks: dict[str, CleanCheckBox] = {}
        for idx, (key, label, _lo, _hi) in enumerate(TIME_PERIODS):
            cb = CleanCheckBox(label)
            cb.toggled.connect(self._on_time_criterion_changed)
            grid.addWidget(cb, idx // 3, idx % 3)
            self.period_checks[key] = cb
        l.addLayout(grid)

        custom_row = hbox()
        custom_row.setSpacing(8)
        custom_row.addWidget(make_label("自定义年份", "muted"))
        self.start_year = YearInput()
        self.end_year = YearInput()
        self.start_year.valueChanged.connect(self._on_time_criterion_changed)
        self.end_year.valueChanged.connect(self._on_time_criterion_changed)
        custom_row.addWidget(self.start_year)
        custom_row.addWidget(make_label("至", "muted"))
        custom_row.addWidget(self.end_year)
        custom_row.addSpacing(8)
        self.range_hint = make_label("", "warningText")
        self.range_hint.setStyleSheet(f"color: {theme.DANGER}; font-size: {theme.fs(9)};")
        custom_row.addWidget(self.range_hint, 1)
        l.addLayout(custom_row)
        l.addStretch(1)
        self.time_check.toggled.connect(self._on_time_toggled)
        return card

    # ---------- 数据读写 ----------
    def set_context(self, taxonomy: list[dict], rows: list[dict], filters: dict | None = None) -> None:
        self.taxonomy = normalize_taxonomy(taxonomy)
        self.rows = rows
        if filters is not None:
            self.set_filter(filters)

    def set_filter(self, filters: dict) -> None:
        if not isinstance(filters, dict):
            filters = {}
        self._loading = True
        try:
            genres = filters.get("genres") or {}
            big_sel = set(genres.get("big") or [])
            small_sel = set(genres.get("small") or [])
            self.genre_check.setChecked(bool(genres.get("enabled")))
            self.tree.clear()
            self._tree_items = []
            self.genre_search.blockSignals(True)
            self.genre_search.clear()
            self.genre_search.blockSignals(False)
            for big in self.taxonomy:
                name = big["name"]
                top = QTreeWidgetItem([name])
                top.setFlags(top.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                top.setData(0, Qt.ItemDataRole.UserRole, ("big", name))
                font = top.font(0)
                font.setWeight(QFont.Weight.DemiBold)
                top.setFont(0, font)
                children_items = []
                children = big.get("children") or []
                for small in children:
                    child = QTreeWidgetItem([small])
                    child.setFlags(child.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    child.setData(0, Qt.ItemDataRole.UserRole, ("small", name, small))
                    children_items.append(child)
                self.tree.addTopLevelItem(top)
                for c in children_items:
                    top.addChild(c)
                if name in big_sel:
                    top.setCheckState(0, Qt.CheckState.Checked)
                    for c in children_items:
                        c.setCheckState(0, Qt.CheckState.Checked)
                else:
                    for c, small in zip(children_items, children):
                        c.setCheckState(0, Qt.CheckState.Checked if small in small_sel else Qt.CheckState.Unchecked)
                    self._refresh_parent_state(top, children_items)
                top.setExpanded(True)
                self._tree_items.append((big, top, children_items))
            self.tree.setEnabled(True)
            self.genre_hint.setEnabled(True)
            self._fit_tree_height()

            artists = filters.get("artists") or {}
            self._artist_names = [str(x) for x in (artists.get("names") or []) if str(x).strip()]
            self.artist_check.setChecked(bool(artists.get("enabled")))
            self._update_artist_summary()
            excluded = filters.get("exclude_artists") or {}
            self._exclude_artist_names = []
            for raw_name in (excluded.get("names") or []):
                name = str(raw_name).strip()
                if name and name not in self._exclude_artist_names:
                    self._exclude_artist_names.append(name)
            self._update_exclude_artist_summary()

            time_f = filters.get("time") or {}
            self.time_check.setChecked(bool(time_f.get("enabled")))
            periods = set(time_f.get("periods") or [])
            for key, cb in self.period_checks.items():
                cb.setChecked(key in periods)
            self.start_year.setValue(int(time_f.get("custom_start") or 0))
            self.end_year.setValue(int(time_f.get("custom_end") or 0))
        finally:
            self._loading = False
        self._after_change(emit=False)

    def get_filter(self) -> dict:
        big_sel: list[str] = []
        small_sel: list[str] = []
        for _big, top, children in self._tree_items:
            if not children:
                if top.checkState(0) == Qt.CheckState.Checked:
                    big_sel.append(top.text(0))
                continue
            states = [c.checkState(0) == Qt.CheckState.Checked for c in children]
            if children and all(states):
                big_sel.append(top.text(0))
            else:
                for c, checked in zip(children, states):
                    if checked:
                        small_sel.append(c.text(0))
        periods = [key for key, cb in self.period_checks.items() if cb.isChecked()]
        start = self.start_year.value() or None
        end = self.end_year.value() or None
        return {
            "genres": {"enabled": self.genre_check.isChecked(), "big": big_sel, "small": small_sel},
            "artists": {"enabled": self.artist_check.isChecked(), "names": list(self._artist_names)},
            "exclude_artists": {"enabled": bool(self._exclude_artist_names), "names": list(self._exclude_artist_names)},
            "time": {
                "enabled": self.time_check.isChecked(), "periods": periods,
                "custom_start": start, "custom_end": end,
            },
            "legacy": dict(self._legacy),
        }

    def is_valid(self) -> bool:
        if not self.start_year.isValid() or not self.end_year.isValid():
            return False
        start, end = self.start_year.value() or None, self.end_year.value() or None
        if start is not None and end is not None and start > end:
            return False
        return True

    # ---------- 事件 ----------
    def _after_change(self, emit: bool = True) -> None:
        self._update_range_hint()
        self._refresh_selected_chips()
        self._update_dim_summary()
        valid = self.is_valid()
        if emit:
            self.validity_changed.emit(valid)
            self.changed.emit()

    def _emit_changed(self, *_args) -> None:
        if self._loading:
            return
        self._after_change(emit=True)

    def _on_tab_changed(self, key: str) -> None:
        for i, (k, _label) in enumerate(self.DIM_OPTIONS):
            if k == key:
                self.dim_stack.setCurrentIndex(i)
                return

    def _on_genre_toggled(self, _checked: bool) -> None:
        if self._loading:
            return
        self._after_change(emit=True)

    def _on_artist_toggled(self, _checked: bool) -> None:
        if self._loading:
            return
        self._after_change(emit=True)

    def _on_time_toggled(self, _checked: bool) -> None:
        if self._loading:
            return
        self._after_change(emit=True)

    def _has_genre_selection(self) -> bool:
        for _big, top, children in getattr(self, "_tree_items", []):
            if not children:
                if top.checkState(0) == Qt.CheckState.Checked:
                    return True
            elif any(c.checkState(0) == Qt.CheckState.Checked for c in children):
                return True
        return False

    def _sync_genre_check_from_tree(self) -> None:
        has = self._has_genre_selection()
        if has and not self.genre_check.isChecked():
            self.genre_check.setChecked(True)
        elif not has and self.genre_check.isChecked():
            self.genre_check.setChecked(False)

    def _has_time_selection(self) -> bool:
        return bool(
            any(cb.isChecked() for cb in self.period_checks.values())
            or self.start_year.value() > 0
            or self.end_year.value() > 0
        )

    def _sync_time_check_from_controls(self) -> None:
        has = self._has_time_selection()
        if has and not self.time_check.isChecked():
            self.time_check.setChecked(True)
        elif not has and self.time_check.isChecked():
            self.time_check.setChecked(False)

    def _on_time_criterion_changed(self, *_args) -> None:
        if self._loading:
            return
        self._loading = True
        try:
            self._sync_time_check_from_controls()
        finally:
            self._loading = False
        self._after_change(emit=True)

    def _on_tree_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._loading:
            return
        self._loading = True
        try:
            parent = item.parent()
            if parent is None:
                children = [item.child(i) for i in range(item.childCount())]
                state = Qt.CheckState.Checked if item.checkState(0) != Qt.CheckState.Unchecked else Qt.CheckState.Unchecked
                item.setCheckState(0, state)
                for c in children:
                    c.setCheckState(0, state)
            else:
                children = [parent.child(i) for i in range(parent.childCount())]
                checked = sum(1 for c in children if c.checkState(0) == Qt.CheckState.Checked)
                if checked == 0:
                    parent.setCheckState(0, Qt.CheckState.Unchecked)
                elif checked == len(children):
                    parent.setCheckState(0, Qt.CheckState.Checked)
                else:
                    parent.setCheckState(0, Qt.CheckState.PartiallyChecked)
            self._sync_genre_check_from_tree()
        finally:
            self._loading = False
        self._after_change(emit=True)

    @staticmethod
    def _refresh_parent_state(top: QTreeWidgetItem, children: list[QTreeWidgetItem]) -> None:
        if not children:
            return
        checked = sum(1 for c in children if c.checkState(0) == Qt.CheckState.Checked)
        if checked == 0:
            top.setCheckState(0, Qt.CheckState.Unchecked)
        elif checked == len(children):
            top.setCheckState(0, Qt.CheckState.Checked)
        else:
            top.setCheckState(0, Qt.CheckState.PartiallyChecked)

    def _update_artist_summary(self) -> None:
        names = self._artist_names
        if not names:
            self.artist_summary.setText("未选择歌手")
        elif len(names) <= 5:
            self.artist_summary.setText(f"已选 {len(names)} 位：" + "、".join(names))
        else:
            self.artist_summary.setText(f"已选 {len(names)} 位：" + "、".join(names[:5]) + " 等")

    def _update_exclude_artist_summary(self) -> None:
        if not hasattr(self, "exclude_artist_summary"):
            return
        names = self._exclude_artist_names
        if not names:
            self.exclude_artist_summary.setText("未剔除歌手")
        elif len(names) <= 5:
            self.exclude_artist_summary.setText(f"已剔除 {len(names)} 位：" + "、".join(names))
        else:
            self.exclude_artist_summary.setText(f"已剔除 {len(names)} 位：" + "、".join(names[:5]) + " 等")
        self.exclude_artist_clear_btn.setVisible(bool(names))

    def _update_range_hint(self) -> None:
        start_valid = self.start_year.isValid()
        end_valid = self.end_year.isValid()
        start = self.start_year.value() or None
        end = self.end_year.value() or None
        if not start_valid or not end_valid:
            self.range_hint.setText("年份须为 1900–2100 的四位数字")
        elif start is not None and end is not None and start > end:
            self.range_hint.setText("起始年份不能大于结束年份")
        else:
            self.range_hint.setText("")

    # ---------- 流派树显示 ----------
    def _fit_tree_height(self) -> None:
        if not hasattr(self, "tree"):
            return
        rows = 0
        for _big, top, children in getattr(self, "_tree_items", []):
            if top.isHidden():
                continue
            rows += 1
            if top.isExpanded():
                rows += sum(1 for c in children if not c.isHidden())
        height = max(64, rows * 30 + 10)
        self.tree.setFixedHeight(height)

    def _on_genre_search(self, text: str) -> None:
        if not hasattr(self, "tree"):
            return
        query = (text or "").strip().casefold()
        for big, top, children in self._tree_items:
            big_match = bool(query) and query in top.text(0).casefold()
            visible_children = 0
            for c in children:
                match = (not query) or big_match or query in c.text(0).casefold()
                c.setHidden(not match)
                if match:
                    visible_children += 1
            top.setHidden(bool(query) and not big_match and visible_children == 0)
            if query and visible_children:
                top.setExpanded(True)
        self._fit_tree_height()

    def _refresh_selected_chips(self) -> None:
        if not hasattr(self, "chips_layout"):
            return
        while self.chips_layout.count():
            item = self.chips_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        f = self.get_filter()["genres"]
        selected: list[tuple[str, str, str]] = []
        for big in f.get("big") or []:
            selected.append(("big", big, big))
        for small in f.get("small") or []:
            selected.append(("small", small, small))
        if not selected:
            self.chips_layout.addWidget(make_label("未选择流派", "tinyMuted"))
            self.genre_clear_btn.setVisible(False)
        else:
            self.genre_clear_btn.setVisible(True)
            for kind, key, label in selected[:4]:
                chip = TagChip(label, kind="accent", removable=True, primary=True)
                chip.removed.connect(lambda k=kind, v=key: self._remove_genre_choice(k, v))
                self.chips_layout.addWidget(chip)
            if len(selected) > 4:
                self.chips_layout.addWidget(make_label(f"+{len(selected) - 4}", "tinyMuted"))
            self.chips_layout.addStretch(1)

    def _remove_genre_choice(self, kind: str, value: str) -> None:
        self._loading = True
        try:
            for big, top, children in self._tree_items:
                if kind == "big" and top.text(0) == value:
                    top.setCheckState(0, Qt.CheckState.Unchecked)
                    for c in children:
                        c.setCheckState(0, Qt.CheckState.Unchecked)
                elif kind == "small":
                    for c in children:
                        if c.text(0) == value:
                            c.setCheckState(0, Qt.CheckState.Unchecked)
                    self._refresh_parent_state(top, children)
            self._sync_genre_check_from_tree()
        finally:
            self._loading = False
        self._after_change(emit=True)

    def _clear_genres(self) -> None:
        self._loading = True
        try:
            for _big, top, children in self._tree_items:
                top.setCheckState(0, Qt.CheckState.Unchecked)
                for c in children:
                    c.setCheckState(0, Qt.CheckState.Unchecked)
            self.genre_check.setChecked(False)
        finally:
            self._loading = False
        self._after_change(emit=True)

    def _update_dim_summary(self) -> None:
        f = self.get_filter()
        ng = len(f["genres"].get("big") or []) + len(f["genres"].get("small") or [])
        na = len(f["artists"].get("names") or []) if f["artists"].get("enabled") else 0
        ne = len(f["exclude_artists"].get("names") or [])
        nt = len(f["time"].get("periods") or [])
        if f["time"].get("custom_start") or f["time"].get("custom_end"):
            nt += 1
        labels = {
            "genres": f"流派 {ng}" if ng else "流派",
            "artists": f"歌手 {na + ne}" if (na or ne) else "歌手",
            "time": f"上线时间 {nt}" if nt else "上线时间",
        }
        if hasattr(self, "tabs"):
            self.tabs.set_options([(k, labels[k]) for k, _ in self.DIM_OPTIONS])
        total = ng + na + ne + nt
        self.selected_summary.setText(f"已选 {total} 项" if total else "未选择条件")

    def _apply_artist_selection(self, names: list[str]) -> None:
        self._loading = True
        try:
            self._artist_names = [str(x) for x in (names or []) if str(x).strip()]
            self.artist_check.setChecked(bool(self._artist_names))
        finally:
            self._loading = False
        self._update_artist_summary()
        self._after_change(emit=True)

    def _pick_artists(self) -> None:
        dialog = ArtistPickerDialog(self.rows, self._artist_names, self.window())
        if dialog.exec():
            self._apply_artist_selection(dialog.selected_names())

    def _apply_exclude_artist_selection(self, names: list[str]) -> None:
        cleaned: list[str] = []
        for name in names or []:
            text = str(name).strip()
            if text and text not in cleaned:
                cleaned.append(text)
        self._exclude_artist_names = cleaned
        self._update_exclude_artist_summary()
        self._after_change(emit=True)

    def _clear_exclude_artists(self) -> None:
        if not self._exclude_artist_names:
            return
        self._exclude_artist_names = []
        self._update_exclude_artist_summary()
        self._after_change(emit=True)

    def _pick_exclude_artists(self) -> None:
        dialog = ArtistPickerDialog(
            self.rows, self._exclude_artist_names, self.window(),
            title="选择要剔除的歌手",
            hint="按第一主歌手归类。勾选多位歌手时，命中任意一位就剔除；剔除优先于“按歌手”。",
        )
        if dialog.exec():
            self._apply_exclude_artist_selection(dialog.selected_names())


class RiskBanner(QFrame):
    """网易云风控冷却提示条（各页面共用，按需显示）。"""

    details_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("warnBanner")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 9, 12, 9)
        lay.setSpacing(10)
        self.label = make_label("", "warningText", wrap=True)
        lay.addWidget(self.label, 1)
        self.detail_btn = QPushButton("查看说明")
        self.detail_btn.setObjectName("ghostButton")
        self.detail_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.detail_btn.clicked.connect(self.details_clicked.emit)
        lay.addWidget(self.detail_btn)
        self.setVisible(False)

    def set_risk(self, info: dict | None, platform: str = "netease") -> None:
        info = info or {}
        active = bool(info.get("active"))
        if not active or platform != "netease":
            self.setVisible(False)
            return
        hours = float(info.get("remaining_hours") or 0)
        reason = str(info.get("reason") or "").strip()
        tail = f"（{reason[:48]}）" if reason else ""
        self.label.setText(
            f"网易云风控冷却中：约剩 {hours:.1f} 小时。已暂停网易云联网读写，只保留本地分类、歌单方案与导出。{tail}"
        )
        self.setVisible(True)
