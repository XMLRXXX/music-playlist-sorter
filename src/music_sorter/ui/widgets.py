from __future__ import annotations

import math
import re

from PySide6.QtCore import (
    QEasingCurve, QPoint, QPointF, QPropertyAnimation, QRectF, QSize, Qt, QTimer,
    QVariantAnimation, Property, Signal,
)
from PySide6.QtGui import (
    QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen, QRegularExpressionValidator,
    QPalette,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFrame, QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListView,
    QPushButton, QSizePolicy, QSpinBox, QStackedWidget, QStyledItemDelegate, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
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
    return label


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
        path.addRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)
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
    """单行省略标签；tooltip 始终保留完整文本。"""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self._full_text = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(40)
        self.setFullText(text or "")

    def fullText(self) -> str:  # noqa: N802
        return self._full_text

    def setFullText(self, text: str) -> None:  # noqa: N802
        self._full_text = str(text or "")
        self.setToolTip(self._full_text)
        self.updateGeometry()
        self.update()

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
        painter.setPen(Qt.PenStyle.NoPen)
        # 轨道
        painter.setBrush(QColor("#E9E9EE"))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 10, 10)
        if not self._keys:
            painter.end()
            return
        # 滑动胶囊
        idx = self._keys.index(self._current) if self._current in self._keys else 0
        rect = self._segment_rect(idx)
        pill = QRectF(self._indicator_x, 3.0, max(rect.width(), self._indicator_w or rect.width()), self.height() - 6.0)
        painter.setBrush(QColor(0, 0, 0, 16))
        painter.drawRoundedRect(pill.translated(0, 1.5), 8, 8)
        painter.setBrush(QColor("#FFFFFF"))
        painter.setPen(QPen(QColor(0, 0, 0, 14), 1))
        painter.drawRoundedRect(pill, 8, 8)
        painter.setPen(Qt.PenStyle.NoPen)
        # 文字
        n = len(self._options)
        for i, (_key, label) in enumerate(self._options):
            seg = self._segment_rect(i)
            selected = i == idx
            font = theme.font(10, 600 if selected else 500)
            painter.setFont(font)
            if selected:
                color = QColor(theme.TEXT)
            elif i == self._hover:
                color = QColor(theme.TEXT)
            else:
                color = QColor(theme.TEXT_SECONDARY)
            if not self.isEnabled():
                color.setAlpha(110)
            painter.setPen(color)
            fm = painter.fontMetrics()
            elided = fm.elidedText(label, Qt.TextElideMode.ElideRight, max(10, int(seg.width()) - 12))
            painter.drawText(seg.adjusted(6, 0, -6, 0),
                             Qt.AlignmentFlag.AlignCenter, elided)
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
        self.caption_label = make_label(caption, "statCaption", wrap=False)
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
        "success": ("#248a3d", "#eaf7ee"),
        "warning": ("#b25000", "#fff4e8"),
        "error": ("#d70015", "#ffeceb"),
        "info": ("#0a84ff", "#eaf4ff"),
    }

    def __init__(self, text: str, kind: str = "info", parent=None):
        super().__init__(parent)
        self.setObjectName("toast")
        self.setProperty("kind", kind)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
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
    """简化玻璃质感面板：半透明白底 + 1px 白描边 + 轻阴影。"""

    def __init__(self, parent=None, radius: int = 14):
        super().__init__(parent)
        self._radius = radius
        self.setObjectName("glassPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        try:
            effect = QGraphicsDropShadowEffect(self)
            effect.setBlurRadius(24)
            effect.setOffset(0, 8)
            effect.setColor(QColor(0, 0, 0, 28))
            self.setGraphicsEffect(effect)
        except Exception:
            pass

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, self._radius, self._radius)
        painter.fillPath(path, QColor(255, 255, 255, 214))
        painter.setPen(QPen(QColor(255, 255, 255, 235), 1))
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
        r = 11
        centers = [margin + i * gap for i in range(n)]
        # connector lines
        for i in range(n - 1):
            x1, x2 = centers[i] + r + 4, centers[i + 1] - r - 4
            if i < self.current:
                color = QColor(theme.ACCENT)
                pen = QPen(color, 1.6)
            else:
                pen = QPen(QColor("#d6d6dc"), 1.4)
            painter.setPen(pen)
            painter.drawLine(int(x1), ys, int(x2), ys)
        for i, label in enumerate(self.STEPS):
            cx = centers[i]
            if i < self.current:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(theme.ACCENT))
                painter.drawEllipse(QRectF(cx - r, ys - r, r * 2, r * 2))
                theme.paint_glyph(painter, "check", QRectF(cx - 7, ys - 7, 14, 14), QColor("#ffffff"))
                text_color = QColor(theme.TEXT_SECONDARY)
                weight = QFont.Weight.Medium
            elif i == self.current:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(theme.ACCENT))
                painter.drawEllipse(QRectF(cx - r, ys - r, r * 2, r * 2))
                painter.setPen(QColor("#ffffff"))
                painter.setFont(theme.font(10, 600))
                painter.drawText(QRectF(cx - r, ys - r, r * 2, r * 2), Qt.AlignmentFlag.AlignCenter, str(i + 1))
                text_color = QColor(theme.TEXT)
                weight = QFont.Weight.DemiBold
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#ececf0"))
                painter.drawEllipse(QRectF(cx - r, ys - r, r * 2, r * 2))
                painter.setPen(QColor(theme.TEXT_TERTIARY))
                painter.setFont(theme.font(10, 500))
                painter.drawText(QRectF(cx - r, ys - r, r * 2, r * 2), Qt.AlignmentFlag.AlignCenter, str(i + 1))
                text_color = QColor(theme.TEXT_TERTIARY)
                weight = QFont.Weight.Normal
            painter.setPen(text_color)
            painter.setFont(theme.font(11, weight))
            painter.drawText(QRectF(cx - 60, ys + r + 7, 120, 20), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, label)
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
        self.genre_check = QCheckBox("按流派")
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
        self.artist_check = QCheckBox("按歌手")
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
        l.addStretch(1)
        self.artist_check.toggled.connect(self._on_artist_toggled)
        return card

    def _build_time_card(self) -> QFrame:
        card = make_card()
        l = vbox(card, (18, 14, 18, 14), 8)
        top = hbox()
        self.time_check = QCheckBox("按上线时间（发行时间）")
        self.time_check.setStyleSheet(f"font-size: {theme.fs(11)}; font-weight: 700;")
        top.addWidget(self.time_check)
        top.addStretch(1)
        self.time_hint = make_label("取不到发行时间的歌曲归入「时间未知」", "tinyMuted")
        top.addWidget(self.time_hint)
        l.addLayout(top)

        grid = QGridLayout()
        grid.setContentsMargins(0, 2, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        self.period_checks: dict[str, QCheckBox] = {}
        for idx, (key, label, _lo, _hi) in enumerate(TIME_PERIODS):
            cb = QCheckBox(label)
            cb.toggled.connect(self._on_time_criterion_changed)
            grid.addWidget(cb, idx // 4, idx % 4)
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
        nt = len(f["time"].get("periods") or [])
        if f["time"].get("custom_start") or f["time"].get("custom_end"):
            nt += 1
        labels = {
            "genres": f"流派 {ng}" if ng else "流派",
            "artists": f"歌手 {na}" if na else "歌手",
            "time": f"上线时间 {nt}" if nt else "上线时间",
        }
        if hasattr(self, "tabs"):
            self.tabs.set_options([(k, labels[k]) for k, _ in self.DIM_OPTIONS])
        total = ng + na + nt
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
