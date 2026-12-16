from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFrame, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from . import theme
from ..schemes import artist_counts, filter_enabled, primary_artist
from ..storage import song_key
from ..taxonomy import resolve_row_taxonomy


def _dialog_header(layout: QVBoxLayout, title: str, subtitle: str = "") -> None:
    t = QLabel(title)
    t.setStyleSheet("font-size: 14pt; font-weight: 700;")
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
    def __init__(self, rows: list[dict], selected: list[str] | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("选择歌手")
        self.resize(560, 620)
        self._counts = artist_counts(rows)
        self._selected = set(selected or [])
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(12)
        _dialog_header(root, "选择歌手", "按第一主歌手归类。列表按歌曲数排序；勾选多位歌手时，命中任意一位就算。")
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
        from .widgets import FilterEditorWidget  # 延迟导入，避免循环依赖
        self.setWindowTitle("编辑筛选条件")
        self.resize(760, 760)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(12)
        _dialog_header(root, "编辑筛选条件", "同一类多选为“或”，不同类之间为“且”；不勾选的条件不参与筛选。")
        scroll = QScrollArea()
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
    def __init__(self, title: str, subtitle: str, rows: list[dict], taxonomy: list[dict], parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(940, 620)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(12)
        _dialog_header(root, title, subtitle)
        table = QTableWidget()
        _setup_table(table, ["歌名", "歌手", "专辑", "发行时间", "大类", "小类"], stretch_col=2)
        table.setColumnWidth(0, 230)
        table.setColumnWidth(1, 170)
        table.setColumnWidth(3, 96)
        table.setColumnWidth(4, 130)
        table.setColumnWidth(5, 130)
        table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            big, small = resolve_row_taxonomy(r, taxonomy)
            values = [r.get("歌名", ""), r.get("歌手", ""), r.get("专辑", ""), r.get("发行时间", "") or "—",
                      big or "—", small or "—"]
            for j, v in enumerate(values):
                table.setItem(i, j, QTableWidgetItem(str(v)))
            table.setRowHeight(i, 34)
        root.addWidget(table, 1)
        footer = QHBoxLayout()
        footer.addStretch(1)
        close_btn = QPushButton("关闭")
        close_btn.setObjectName("primary")
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        root.addLayout(footer)
