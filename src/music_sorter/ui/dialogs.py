from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFrame, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from . import theme
from ..schemes import artist_counts, filter_enabled, primary_artist
from ..storage import song_key
from ..labels import is_pending_review, row_labels
from ..taxonomy import resolve_row_taxonomy


def _dialog_header(layout: QVBoxLayout, title: str, subtitle: str = "") -> None:
    t = QLabel(title)
    t.setStyleSheet(f"font-size: {theme.fs(14)}; font-weight: 700;")
    layout.addWidget(t)
    if subtitle:
        s = QLabel(subtitle)
        s.setObjectName("muted")
        s.setWordWrap(True)
        layout.addWidget(s)


def _setup_table(table: QTableWidget, headers: list[str], stretch_col: int = 1) -> None:
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(38)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setShowGrid(False)
    header = table.horizontalHeader()
    header.setHighlightSections(False)
    header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    header.setSectionResizeMode(stretch_col, QHeaderView.ResizeMode.Stretch)
    table.setColumnWidth(0, 38)
    from .widgets import install_auto_hide_scrollbar, install_clean_check_delegate
    install_clean_check_delegate(table)
    install_auto_hide_scrollbar(table)


class CheckableTableDialog(QDialog):
    def __init__(self, parent, title: str, subtitle: str, headers: list[str], stretch_col: int = 1):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(860, 640)
        self._rows_data: list[dict] = []
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(12)
        _dialog_header(root, title, subtitle)
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索歌名 / 歌手 / 专辑…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_filter)
        self.quick_widget = QWidget()
        self.quick_layout = QHBoxLayout(self.quick_widget)
        self.quick_layout.setContentsMargins(0, 0, 0, 0)
        self.quick_layout.setSpacing(6)
        top.addWidget(self.search, 1)
        top.addWidget(self.quick_widget)
        root.addLayout(top)
        self.table = QTableWidget()
        _setup_table(self.table, headers, stretch_col)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.cellDoubleClicked.connect(lambda *_: self._accept_if_any())
        root.addWidget(self.table, 1)
        footer = QHBoxLayout()
        self.count_label = QLabel("已选 0 项")
        self.count_label.setObjectName("muted")
        footer.addWidget(self.count_label)
        footer.addStretch(1)
        cancel = QPushButton("取消")
        cancel.setObjectName("secondary")
        cancel.clicked.connect(self.reject)
        self.ok_btn = QPushButton("确定")
        self.ok_btn.setObjectName("primary")
        self.ok_btn.clicked.connect(self.accept)
        footer.addWidget(cancel)
        footer.addWidget(self.ok_btn)
        root.addLayout(footer)

    def add_quick_button(self, text: str, callback) -> QPushButton:
        btn = QPushButton(text)
        btn.setObjectName("ghost")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(callback)
        self.quick_layout.addWidget(btn)
        return btn

    def set_rows(self, rows: list[dict], extra_getter=None) -> None:
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(0)
        self._rows_data = rows
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            chk = QTableWidgetItem("")
            chk.setFlags(chk.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            chk.setCheckState(Qt.CheckState.Unchecked)
            chk.setData(Qt.ItemDataRole.UserRole, row)
            self.table.setItem(i, 0, chk)
            self.table.setItem(i, 1, QTableWidgetItem(row.get("歌名", "")))
            self.table.setItem(i, 2, QTableWidgetItem(row.get("歌手", "")))
            self.table.setItem(i, 3, QTableWidgetItem(row.get("专辑", "")))
            self.table.setItem(i, 4, QTableWidgetItem(row.get("发行时间", "") or "—"))
            if extra_getter:
                self.table.setItem(i, 5, QTableWidgetItem(str(extra_getter(row))))
            self.table.setRowHeight(i, 36)
        self.table.setUpdatesEnabled(True)
        self._update_count()

    def _apply_filter(self, text: str) -> None:
        needle = (text or "").strip().lower()
        for i, row in enumerate(self._rows_data):
            hay = " ".join(str(row.get(k, "")) for k in ("歌名", "歌手", "专辑", "发行时间")).lower()
            self.table.setRowHidden(i, bool(needle and needle not in hay))

    def _on_item_changed(self, item) -> None:
        if item.column() == 0:
            self._update_count()

    def _update_count(self) -> None:
        n = sum(1 for r in range(self.table.rowCount())
                if self.table.item(r, 0) and self.table.item(r, 0).checkState() == Qt.CheckState.Checked)
        self.count_label.setText(f"已选 {n} 项")
        self.ok_btn.setEnabled(n > 0)
        return n

    def _accept_if_any(self) -> None:
        if self._update_count():
            self.accept()

    def set_all(self, checked: bool, visible_only: bool = True, predicate=None) -> None:
        self.table.blockSignals(True)
        for i in range(self.table.rowCount()):
            if visible_only and self.table.isRowHidden(i):
                continue
            item = self.table.item(i, 0)
            if item is None:
                continue
            row = self._rows_data[i]
            if predicate is not None and not predicate(row, i):
                continue
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        self.table.blockSignals(False)
        self._update_count()

    def selected_rows(self) -> list[dict]:
        out = []
        for i in range(self.table.rowCount()):
            item = self.table.item(i, 0)
            if item and item.checkState() == Qt.CheckState.Checked:
                out.append(self._rows_data[i])
        return out


class ArtistPickerDialog(QDialog):
    def __init__(self, rows: list[dict], selected: list[str] | None = None, parent=None,
                 title: str = "选择歌手", hint: str | None = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(560, 620)
        counts = artist_counts(rows)
        self._selected = set(selected or [])
        seen = {name for name, _count in counts}
        for name in sorted(self._selected - seen):
            counts.append((name, 0))
        self._counts = counts
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(12)
        subtitle = hint or "按第一主歌手归类。列表按歌曲数排序；勾选多位歌手时，命中任意一位就算。"
        _dialog_header(root, title, subtitle)
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索歌手…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_filter)
        top.addWidget(self.search, 1)
        for text, cb in (
            ("≥3 首", lambda: self._quick(3)),
            ("Top 10", lambda: self._top(10)),
            ("清空", lambda: self._clear()),
        ):
            b = QPushButton(text)
            b.setObjectName("ghost")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(cb)
            top.addWidget(b)
        root.addLayout(top)
        self.table = QTableWidget()
        _setup_table(self.table, ["", "歌手", "歌曲数"], 1)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.cellDoubleClicked.connect(self._toggle_row)
        root.addWidget(self.table, 1)
        footer = QHBoxLayout()
        self.count_label = QLabel("")
        self.count_label.setObjectName("muted")
        footer.addWidget(self.count_label)
        footer.addStretch(1)
        cancel = QPushButton("取消")
        cancel.setObjectName("secondary")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("确定")
        ok.setObjectName("primary")
        ok.clicked.connect(self.accept)
        footer.addWidget(cancel)
        footer.addWidget(ok)
        root.addLayout(footer)
        self._populate()

    def _populate(self) -> None:
        self.table.blockSignals(True)
        self.table.setRowCount(len(self._counts))
        for i, (name, count) in enumerate(self._counts):
            chk = QTableWidgetItem("")
            chk.setFlags(chk.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            chk.setCheckState(Qt.CheckState.Checked if name in self._selected else Qt.CheckState.Unchecked)
            chk.setData(Qt.ItemDataRole.UserRole, name)
            self.table.setItem(i, 0, chk)
            self.table.setItem(i, 1, QTableWidgetItem(name))
            c = QTableWidgetItem(str(count))
            c.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(i, 2, c)
            self.table.setRowHeight(i, 36)
        self.table.blockSignals(False)
        self._update_count()

    def _apply_filter(self, text: str) -> None:
        needle = (text or "").strip().lower()
        for i in range(self.table.rowCount()):
            name = self._counts[i][0].lower()
            self.table.setRowHidden(i, bool(needle and needle not in name))

    def _set_checked(self, i: int, checked: bool) -> None:
        item = self.table.item(i, 0)
        if item is None:
            return
        item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)

    def _quick(self, minimum: int) -> None:
        for i, (_name, count) in enumerate(self._counts):
            if not self.table.isRowHidden(i):
                self._set_checked(i, count >= minimum)
        self._update_count()

    def _top(self, n: int) -> None:
        done = 0
        for i in range(self.table.rowCount()):
            if self.table.isRowHidden(i):
                continue
            self._set_checked(i, True)
            done += 1
            if done >= n:
                break
        self._update_count()

    def _clear(self) -> None:
        for i in range(self.table.rowCount()):
            if self.table.isRowHidden(i):
                self._set_checked(i, False)
        self._update_count()

    def _toggle_row(self, row: int, _col: int) -> None:
        item = self.table.item(row, 0)
        if item:
            item.setCheckState(Qt.CheckState.Unchecked if item.checkState() == Qt.CheckState.Checked else Qt.CheckState.Checked)

    def _on_item_changed(self, item) -> None:
        if item.column() == 0:
            self._update_count()

    def _update_count(self) -> None:
        n = 0
        for i in range(self.table.rowCount()):
            it = self.table.item(i, 0)
            if it and it.checkState() == Qt.CheckState.Checked:
                n += 1
        self.count_label.setText(f"已选 {n} 位歌手")

    def selected_names(self) -> list[str]:
        out = []
        for i in range(self.table.rowCount()):
            it = self.table.item(i, 0)
            if it and it.checkState() == Qt.CheckState.Checked:
                out.append(self._counts[i][0])
        return out


class SchemeFilterDialog(QDialog):
    def __init__(self, taxonomy: list[dict], rows: list[dict], filters: dict, parent=None):
        super().__init__(parent)
        from .widgets import FilterEditorWidget, install_auto_hide_scrollbar  # 延迟导入，避免循环依赖
        self.setWindowTitle("编辑筛选条件")
        self.resize(760, 760)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(12)
        _dialog_header(root, "编辑筛选条件", "同一类多选为“或”，不同类之间为“且”；不勾选的条件不参与筛选。")
        scroll = QScrollArea()
        install_auto_hide_scrollbar(scroll)
        scroll.setWidgetResizable(True)
        self.editor = FilterEditorWidget(taxonomy, rows, filters)
        scroll.setWidget(self.editor)
        root.addWidget(scroll, 1)
        footer = QHBoxLayout()
        legacy_on = bool(((filters or {}).get("legacy") or {}).get("enabled"))
        caution = QLabel("此方案当前使用旧 11 类条件；勾选上方新条件会与旧条件叠加（需同时满足）。"
                         if legacy_on else "至少启用一个筛选条件")
        caution.setObjectName("tinyMuted")
        footer.addWidget(caution)
        footer.addStretch(1)
        cancel = QPushButton("取消")
        cancel.setObjectName("secondary")
        cancel.clicked.connect(self.reject)
        self.ok_btn = QPushButton("保存条件")
        self.ok_btn.setObjectName("primary")
        self.ok_btn.clicked.connect(self.accept)
        footer.addWidget(cancel)
        footer.addWidget(self.ok_btn)
        root.addLayout(footer)
        self.editor.changed.connect(self._refresh_ok)
        self._refresh_ok()

    def _refresh_ok(self) -> None:
        self.ok_btn.setEnabled(filter_enabled(self.editor.get_filter()))

    def result_filter(self) -> dict:
        return self.editor.get_filter()


class TrackPickerDialog(CheckableTableDialog):
    def __init__(self, rows: list[dict], try_keys: set[str] | None = None, parent=None,
                 title: str = "添加歌曲", subtitle: str = "从「我喜欢的音乐」里选择要加入歌单的歌曲（只会加入当前歌单，不会影响喜欢状态）。"):
        super().__init__(parent, title, subtitle,
                         ["", "歌名", "歌手", "专辑", "发行时间", "小类"], stretch_col=1)
        self._rows_all = rows
        self.available = [r for r in rows if not try_keys or song_key(r) not in try_keys]
        self.set_rows(self.available, extra_getter=lambda r: r.get("小类") or r.get("分类") or "—")
        self.add_quick_button("全选当前", lambda: self.set_all(True))
        self.add_quick_button("清空", lambda: self.set_all(False))


class ReLikeDialog(CheckableTableDialog):
    def __init__(self, rows: list[dict], parent=None):
        super().__init__(parent, "重新喜欢",
                         "以下歌曲是之前取消过喜欢的歌曲；勾选后会重新加入「我喜欢的音乐」。",
                         ["", "歌名", "歌手", "专辑", "发行时间", "取消时间"], stretch_col=1)
        self.set_rows(rows, extra_getter=lambda r: r.get("_unliked_at") or "—")
        self.add_quick_button("全选当前", lambda: self.set_all(True))
        self.add_quick_button("清空", lambda: self.set_all(False))


class QuickLookDialog(QDialog):
    play_requested = Signal(object, int)

    def __init__(self, title: str, subtitle: str, rows: list[dict], taxonomy: list[dict], parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(940, 620)
        self._rows = list(rows or [])
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(12)
        _dialog_header(root, title, subtitle)
        table = QTableWidget()
        _setup_table(table, ["歌名", "歌手", "专辑", "发行时间", "分类标签", "置信度", "待复核"], stretch_col=4)
        table.setColumnWidth(0, 190)
        table.setColumnWidth(1, 130)
        table.setColumnWidth(2, 150)
        table.setColumnWidth(3, 88)
        table.setColumnWidth(5, 64)
        table.setColumnWidth(6, 60)
        table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            pairs = row_labels(r, taxonomy)
            tags_text = "、".join(f"{b}/{s}" for b, s in pairs) if pairs else "—"
            values = [r.get("歌名", ""), r.get("歌手", ""), r.get("专辑", ""), r.get("发行时间", "") or "—",
                      tags_text, str(r.get("标签置信度") or "—"), "是" if is_pending_review(r) else "—"]
            for j, v in enumerate(values):
                item = QTableWidgetItem(str(v))
                if j in (5, 6):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if j == 6 and is_pending_review(r):
                    item.setForeground(QColor(theme.WARNING))
                table.setItem(i, j, item)
            table.setRowHeight(i, 38)
        table.cellDoubleClicked.connect(self._on_row_double_clicked)
        root.addWidget(table, 1)
        footer = QHBoxLayout()
        footer.addStretch(1)
        close_btn = QPushButton("关闭")
        close_btn.setObjectName("primary")
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        root.addLayout(footer)


    def _on_row_double_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._rows):
            self.play_requested.emit(list(self._rows), int(row))


class LabelEditorDialog(QDialog):
    """单曲多标签编辑：搜索分类、最多 3 个标签、点标签置为主分类。"""

    MAX_LABELS = 3

    def __init__(self, taxonomy: list[dict], current_labels: list[tuple[str, str]] | None = None,
                 song_title: str = "", parent=None):
        super().__init__(parent)
        from .widgets import TagChip, make_label, primary_button, secondary_button

        self.setWindowTitle("修改分类")
        self.resize(680, 660)
        self.taxonomy = [dict(b, children=list(b.get("children") or [])) for b in (taxonomy or [])]
        self._labels: list[tuple[str, str]] = []
        seen = set()
        for big, small in current_labels or []:
            key = (str(big), str(small))
            if key[0] and key[1] and key not in seen:
                seen.add(key)
                self._labels.append(key)
            if len(self._labels) >= self.MAX_LABELS:
                break
        self._loading = False

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(12)
        title = "修改分类" + (f" · {song_title}" if song_title else "")
        _dialog_header(root, title, "最多选择 3 个标签；第一个标签是主分类，用于只按主分类归入歌单。")

        self.search = QLineEdit()
        self.search.setObjectName("searchInput")
        self.search.setPlaceholderText("搜索大类或小类…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_search)
        root.addWidget(self.search)

        self.chips_host = QFrame()
        self.chips_host.setObjectName("softCard")
        self.chips_layout = QHBoxLayout(self.chips_host)
        self.chips_layout.setContentsMargins(12, 10, 12, 10)
        self.chips_layout.setSpacing(6)
        root.addWidget(self.chips_host)

        self.tree = QTableWidget(0, 2)
        _setup_table(self.tree, ["大类 / 小类", "选择"], stretch_col=0)
        self.tree.setColumnWidth(1, 84)
        self.tree.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.tree.itemChanged.connect(self._on_item_changed)
        root.addWidget(self.tree, 1)
        self._populate_tree()

        self.hint_label = make_label("", "tinyMuted")
        root.addWidget(self.hint_label)

        footer = QHBoxLayout()
        self.clear_btn = secondary_button("清空标签")
        self.clear_btn.clicked.connect(self._clear)
        footer.addWidget(self.clear_btn)
        footer.addStretch(1)
        self.cancel_btn = secondary_button("取消")
        self.cancel_btn.clicked.connect(self.reject)
        self.ok_btn = primary_button("保存分类")
        self.ok_btn.clicked.connect(self.accept)
        footer.addWidget(self.cancel_btn)
        footer.addWidget(self.ok_btn)
        root.addLayout(footer)
        self._refresh_chips()

    def _populate_tree(self) -> None:
        items: list[tuple[str, str, bool]] = []
        for big in self.taxonomy:
            items.append((big["name"], "", True))
            for small in big.get("children") or []:
                items.append((big["name"], small, False))
        self._loading = True
        self.tree.setRowCount(len(items))
        self._items = items
        font_big = self.tree.font()
        font_big.setBold(True)
        for i, (big, small, is_big) in enumerate(items):
            name_item = QTableWidgetItem(big if is_big else f"    {small}")
            name_item.setFlags(name_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            if is_big:
                name_item.setFont(font_big)
            self.tree.setItem(i, 0, name_item)
            chk = QTableWidgetItem("")
            if is_big:
                chk.setFlags(Qt.ItemFlag.NoItemFlags)
            else:
                chk.setFlags(chk.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                chk.setCheckState(Qt.CheckState.Checked if (big, small) in self._labels else Qt.CheckState.Unchecked)
            chk.setData(Qt.ItemDataRole.UserRole, (big, small))
            self.tree.setItem(i, 1, chk)
            self.tree.setRowHeight(i, 32)
        self._loading = False

    def _apply_search(self, text: str) -> None:
        q = (text or "").strip().casefold()
        if not q:
            for i in range(self.tree.rowCount()):
                self.tree.setRowHidden(i, False)
            return
        # 先判断每个大类是否匹配，或其下某个小类匹配
        visible = set()
        current_big = ""
        for i, (big, small, is_big) in enumerate(self._items):
            if is_big:
                current_big = big
                if q in big.casefold():
                    visible.add(i)
            else:
                if q in small.casefold() or q in big.casefold():
                    visible.add(i)
                    # 显示所属大类标题行
                    for j in range(i - 1, -1, -1):
                        if self._items[j][2]:
                            visible.add(j)
                            break
        for i in range(self.tree.rowCount()):
            self.tree.setRowHidden(i, i not in visible)

    def _on_item_changed(self, item) -> None:
        if self._loading or item is None or item.column() != 1:
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data or not data[0] or not data[1]:
            return
        label = (str(data[0]), str(data[1]))
        self._loading = True
        try:
            if item.checkState() == Qt.CheckState.Checked:
                if label not in self._labels:
                    if len(self._labels) >= self.MAX_LABELS:
                        item.setCheckState(Qt.CheckState.Unchecked)
                        self.hint_label.setText(f"最多选择 {self.MAX_LABELS} 个标签；请先取消一个再选。")
                    else:
                        self._labels.append(label)
            else:
                if label in self._labels:
                    self._labels.remove(label)
        finally:
            self._loading = False
        self._refresh_chips()

    def _refresh_chips(self) -> None:
        from .widgets import TagChip

        while self.chips_layout.count():
            it = self.chips_layout.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        if not self._labels:
            self.chips_layout.addWidget(QLabel("还没有选择标签"))
        else:
            for idx, (big, small) in enumerate(self._labels):
                chip = TagChip(f"{big} / {small}" + ("  ★主" if idx == 0 else ""),
                               kind="accent" if idx == 0 else "neutral", removable=True, primary=idx == 0)
                chip.clicked.connect(lambda i=idx: self._set_primary(i))
                chip.removed.connect(lambda i=idx: self._remove_label(i))
                self.chips_layout.addWidget(chip)
            self.chips_layout.addStretch(1)
        self.hint_label.setText(
            f"已选 {len(self._labels)} / {self.MAX_LABELS} 个标签 · 点击标签可设为「主分类」"
            if self._labels else "勾选小类即可添加标签；最多 3 个。"
        )
        self.ok_btn.setEnabled(bool(self._labels))
        self.clear_btn.setEnabled(bool(self._labels))
        # 同步复选框
        self._loading = True
        try:
            for i in range(self.tree.rowCount()):
                chk = self.tree.item(i, 1)
                if chk is None or not (chk.flags() & Qt.ItemFlag.ItemIsUserCheckable):
                    continue
                data = tuple(chk.data(Qt.ItemDataRole.UserRole) or ("", ""))
                chk.setCheckState(Qt.CheckState.Checked if data in self._labels else Qt.CheckState.Unchecked)
        finally:
            self._loading = False

    def _set_primary(self, index: int) -> None:
        if 0 <= index < len(self._labels):
            label = self._labels.pop(index)
            self._labels.insert(0, label)
            self._refresh_chips()

    def _remove_label(self, index: int) -> None:
        if 0 <= index < len(self._labels):
            self._labels.pop(index)
            self._refresh_chips()

    def _clear(self) -> None:
        self._labels = []
        self._refresh_chips()

    def result_labels(self) -> list[tuple[str, str]]:
        return list(self._labels)


class RiskControlDialog(QDialog):
    """网易云风控拦截说明：明确原因、冷却规则与可用替代动作。"""

    def __init__(self, parent=None, info: dict | None = None,
                 reason: str = "", export_callback=None, platform: str = "netease"):
        super().__init__(parent)
        self.setWindowTitle("网易云风控保护已触发")
        self.setModal(True)
        self.resize(600, 430)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        _dialog_header(layout, "已触发网易云风控保护",
                       "这是网易云服务端对账号/环境下发的限制，不是 MusicSorter 界面报错，软件不会绕过它。")
        info = info or {}
        state = info.get("state") if isinstance(info.get("state"), dict) else {}
        hours = float(info.get("remaining_hours") or 0)
        until = state.get("until") or info.get("until") or "约 24 小时后"
        detail = reason or str(info.get("reason") or state.get("reason") or "检测到当前设备环境异常，本次操作已拦截")
        lines = [
            f"拦截信息：{detail}",
            f"冷却截止：{until}" + (f"（约剩 {hours:.1f} 小时）" if hours else "（24 小时冷却）"),
            "冷却期间：所有网易云联网读写（登录、拉取、新建/加歌/删除/改名、喜欢/取消喜欢）都会在本机被拦截，不会发出请求。",
            "仍然可用：本地分类、标签编辑、歌单方案预览/导出、QQ 音乐功能；离线导出不受影响。",
            "建议：先在手机网易云音乐 App 确认账号能否正常使用；不要立刻反复重试或切换接口。若你已在官方 App 确认恢复，可在「设置 → 网易云风控保护」手动解除冷却后再试。",
        ]
        box = QLabel("\n\n".join(lines))
        box.setWordWrap(True)
        box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.setObjectName("muted")
        layout.addWidget(box, 1)
        row = QHBoxLayout()
        if export_callback is not None:
            export_btn = QPushButton("导出歌单方案（离线整理）")
            export_btn.setObjectName("secondaryButton")
            export_btn.clicked.connect(export_callback)
            row.addWidget(export_btn)
        row.addStretch(1)
        ok_btn = QPushButton("我了解")
        ok_btn.setObjectName("primaryButton")
        ok_btn.clicked.connect(self.accept)
        row.addWidget(ok_btn)
        layout.addLayout(row)
