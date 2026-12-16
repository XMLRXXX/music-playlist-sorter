from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout,
    QHeaderView, QLabel, QListView, QPushButton, QSizePolicy, QSpinBox, QStackedWidget,
    QStyledItemDelegate, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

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


def primary_button(text: str) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("primary")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def secondary_button(text: str) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("secondary")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def ghost_button(text: str) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("ghost")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def danger_button(text: str) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("danger")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def configure_table(table, headers: list[str], stretch_col: int = 1, checkable: bool = False) -> None:
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(38)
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


class SegmentedControl(QFrame):
    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        self.setObjectName("segmented")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)
        self.buttons: dict[str, QPushButton] = {}
        self._current = ""
        for key, label in options:
            btn = QPushButton(label)
            btn.setObjectName("segBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, k=key: self._select(k, emit=True))
            layout.addWidget(btn)
            self.buttons[key] = btn
        if options:
            self._select(options[0][0], emit=False)

    def current(self) -> str:
        return self._current

    def set_current(self, key: str, emit: bool = True) -> None:
        if key in self.buttons:
            self._select(key, emit=emit)

    def _select(self, key: str, emit: bool = False) -> None:
        if key == self._current and not emit:
            self.buttons[key].setChecked(True)
            return
        changed = key != self._current
        self._current = key
        for k, btn in self.buttons.items():
            btn.setChecked(k == key)
        if emit and changed:
            self.changed.emit(key)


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
    """可复用的三条件筛选编辑器：流派（大类→小类）、歌手、上线时间。

    交互约定：子项始终可操作；勾选任意子项会自动启用对应总开关，
    总开关只负责暂停/恢复该维度，不再锁住下面的控件。
    """

    changed = Signal()

    def __init__(self, taxonomy: list[dict], rows: list[dict], filters: dict | None = None, parent=None):
        super().__init__(parent)
        self.taxonomy = normalize_taxonomy(taxonomy)
        self.rows = rows
        self._loading = False
        self._legacy = {"enabled": False, "names": []}
        self._artist_names: list[str] = []
        if isinstance(filters, dict) and isinstance(filters.get("legacy"), dict):
            self._legacy = {
                "enabled": bool(filters["legacy"].get("enabled")),
                "names": [str(x) for x in (filters["legacy"].get("names") or [])],
            }
        layout = vbox(self, (0, 0, 0, 0), 10)
        layout.addWidget(self._build_genre_card())
        layout.addWidget(self._build_artist_card())
        layout.addWidget(self._build_time_card())
        self.set_filter(filters or {})

    # ---------- UI 构建 ----------
    def _build_genre_card(self) -> QFrame:
        card = make_card()
        l = vbox(card, (18, 12, 18, 10), 6)
        top = hbox()
        self.genre_check = QCheckBox("按流派")
        self.genre_check.setStyleSheet("font-size: 11pt; font-weight: 600;")
        self.genre_hint = make_label("直接点小类就会启用按流派，所属大类显示半选；勾大类表示整类都算", "muted", wrap=True)
        top.addWidget(self.genre_check)
        top.addSpacing(8)
        top.addWidget(self.genre_hint, 1)
        l.addLayout(top)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(20)
        self.tree.setMinimumHeight(176)
        self.tree.setMaximumHeight(176)
        self.tree.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.tree.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.tree.setUniformRowHeights(True)
        self.tree.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.tree.setAnimated(True)
        self.tree.itemChanged.connect(self._on_tree_changed)
        l.addWidget(self.tree)
        self.genre_check.toggled.connect(self._on_genre_toggled)
        return card

    def _build_artist_card(self) -> QFrame:
        card = make_card()
        l = vbox(card, (18, 12, 18, 12), 6)
        top = hbox()
        self.artist_check = QCheckBox("按歌手")
        self.artist_check.setStyleSheet("font-size: 11pt; font-weight: 600;")
        self.artist_summary = make_label("未选择歌手", "muted", wrap=True)
        self.artist_btn = secondary_button("选择歌手…")
        self.artist_btn.clicked.connect(self._pick_artists)
        top.addWidget(self.artist_check)
        top.addSpacing(8)
        top.addWidget(self.artist_summary, 1)
        top.addWidget(self.artist_btn)
        l.addLayout(top)
        self.artist_hint = make_label("可直接点右侧「选择歌手…」，选好后会自动启用按歌手；按第一主歌手归类，多选为“或”。", "tinyMuted", wrap=True)
        l.addWidget(self.artist_hint)
        self.artist_check.toggled.connect(self._on_artist_toggled)
        return card

    def _build_time_card(self) -> QFrame:
        card = make_card()
        l = vbox(card, (18, 12, 18, 12), 6)
        top = hbox()
        self.time_check = QCheckBox("按上线时间（发行时间）")
        self.time_check.setStyleSheet("font-size: 11pt; font-weight: 600;")
        top.addWidget(self.time_check)
        top.addStretch(1)
        self.time_hint = make_label("取不到发行时间的歌曲归入「时间未知」，不会猜测年份", "tinyMuted")
        top.addWidget(self.time_hint)
        l.addLayout(top)
        grid = QGridLayout()
        grid.setContentsMargins(0, 2, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(5)
        self.period_checks: dict[str, QCheckBox] = {}
        for idx, (key, label, _lo, _hi) in enumerate(TIME_PERIODS):
            cb = QCheckBox(label)
            cb.toggled.connect(self._on_time_criterion_changed)
            grid.addWidget(cb, idx // 4, idx % 4)
            self.period_checks[key] = cb
        l.addLayout(grid)
        custom_row = hbox()
        custom_row.addWidget(make_label("自定义年份：", "muted"))
        self.start_year = QSpinBox()
        self.start_year.setRange(0, 2100)
        self.start_year.setSpecialValueText("不限")
        self.start_year.setValue(0)
        self.start_year.setFixedWidth(100)
        self.end_year = QSpinBox()
        self.end_year.setRange(0, 2100)
        self.end_year.setSpecialValueText("不限")
        self.end_year.setValue(0)
        self.end_year.setFixedWidth(100)
        self.start_year.valueChanged.connect(self._on_time_criterion_changed)
        self.end_year.valueChanged.connect(self._on_time_criterion_changed)
        self.range_hint = make_label("", "warningText")
        custom_row.addWidget(self.start_year)
        custom_row.addWidget(make_label("至"))
        custom_row.addWidget(self.end_year)
        custom_row.addSpacing(10)
        custom_row.addWidget(self.range_hint, 1)
        l.addLayout(custom_row)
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
            self._tree_items: list[tuple[dict, QTreeWidgetItem, list[QTreeWidgetItem]]] = []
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
                # 初始勾选（不触发自动联动）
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
            self._update_range_hint()
        finally:
            self._loading = False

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

    # ---------- 事件 ----------
    def _emit_changed(self, *_args) -> None:
        if self._loading:
            return
        self._update_range_hint()
        self.changed.emit()

    def _on_genre_toggled(self, checked: bool) -> None:
        if self._loading:
            return
        self.changed.emit()

    def _on_artist_toggled(self, checked: bool) -> None:
        if self._loading:
            return
        self.changed.emit()

    def _on_time_toggled(self, checked: bool) -> None:
        if self._loading:
            return
        self._update_range_hint()
        self.changed.emit()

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
        self._update_range_hint()
        self.changed.emit()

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
        self.changed.emit()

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
        start = self.start_year.value() or None
        end = self.end_year.value() or None
        if start is not None and end is not None and start > end:
            self.range_hint.setText("起始年份不能大于结束年份")
        else:
            self.range_hint.setText("")

    def _apply_artist_selection(self, names: list[str]) -> None:
        self._loading = True
        try:
            self._artist_names = [str(x) for x in (names or []) if str(x).strip()]
            self.artist_check.setChecked(bool(self._artist_names))
        finally:
            self._loading = False
        self._update_artist_summary()
        self.changed.emit()

    def _pick_artists(self) -> None:
        dialog = ArtistPickerDialog(self.rows, self._artist_names, self.window())
        if dialog.exec():
            self._apply_artist_selection(dialog.selected_names())
