from __future__ import annotations

import copy
import inspect
import json
import os
import platform as pyplatform
import subprocess
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QInputDialog,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton, QScrollArea,
    QSplitter, QStackedWidget, QTableWidget, QTableWidgetItem, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from . import theme
from .dialogs import LabelEditorDialog, ReLikeDialog, RiskControlDialog, TrackPickerDialog
from .widgets import (
    CleanCheckBox, ElidedLabel, MetricCard, RiskBanner, SelectAllHeaderView, SlidingPill, StatCard, TagChip, Toast,
    configure_table, danger_button, ghost_button, hbox, install_auto_hide_scrollbar, make_card, make_label,
    page_header, primary_button, secondary_button, vbox,
)
from .likes_join_dialog import JoinExistingPlaylistDialog
from .transfer_dialog import PlaylistTransferDialog
from .workers import run_task
from .. import APP_NAME, __version__
from ..classifier import count_taxonomy, prepare_classified_fields
from ..labels import is_pending_review, is_unclassified, row_labels
from ..config import PLATFORM_NAMES, load_config, save_config
from ..rules import CATEGORY_DESC, CATEGORY_ORDER, UNKNOWN
from ..storage import (
    SONG_FIELDS, append_operation_log, ensure_song_columns, now_text, read_csv,
    read_json, read_operation_log, safe_filename, song_key, write_csv, write_json,
)
from .. import taxonomy as taxonomy_mod
from ..taxonomy import UNCLASSIFIED_BIG, UNCLASSIFIED_SMALL, default_taxonomy, resolve_row_taxonomy


# =========================================================================
# 歌单管理
def _risk_banner_state(widget) -> None:
    """刷新页面顶部的网易云风控横幅（QQ 始终隐藏）。"""
    banner = getattr(widget, "risk_banner", None)
    if banner is None:
        return
    if getattr(widget, "platform", "") != "netease":
        banner.setVisible(False)
        return
    try:
        info = widget.state.platform("netease").risk_info()
    except Exception:
        info = {}
    banner.set_risk(info, "netease")


def _show_risk_details_for(widget, provider, reason: str = "") -> None:
    try:
        info = provider.risk_info()
    except Exception:
        info = {}
    _risk_banner_state(widget)
    win = widget.window()
    if hasattr(win, "refresh_account_async"):
        try:
            win.refresh_account_async()
        except Exception:
            pass
    if info.get("active") or str(reason):
        RiskControlDialog(widget, info=info, reason=reason).exec()


def _notify_risk_if_blocked(widget, provider, res: dict | None) -> bool:
    res = res or {}
    blocked = bool(res.get("risk_blocked"))
    try:
        blocked = blocked or bool(provider.in_cooldown())
    except Exception:
        pass
    if blocked:
        reason = str(res.get("risk_error") or "")
        if not reason:
            try:
                reason = str(provider.risk_info().get("reason") or "")
            except Exception:
                reason = ""
        _show_risk_details_for(widget, provider, reason)
    return blocked


# =========================================================================
class PlaylistPage(QWidget):
    tracks_chunk = Signal(int, object)
    play_requested = Signal(str, object, int, bool)

    def __init__(self, state, platform: str = "qq", parent=None):
        super().__init__(parent)
        self.setObjectName("pageRoot")
        self.state = state
        self.platform = platform
        self._tasks = set()
        self.playlists: list[dict] = []
        self.current: dict | None = None
        self.tracks: list[dict] = []
        self._busy = False
        self._track_token = 0
        self._track_loading = False
        self._track_cache_shown = False
        self._track_expected = 0
        self.tracks_chunk.connect(self._on_tracks_chunk)
        self._build()
        self.set_platform(platform)

    def _build(self) -> None:
        root = vbox(self, (24, 10, 24, 16), 10)
        root.addLayout(page_header("歌单管理", "管理自建歌单、批量增删和移动曲目；喜欢歌单和收藏歌单只读。"))
        self.risk_banner = RiskBanner()
        self.risk_banner.details_clicked.connect(lambda: _show_risk_details_for(self, self.state.platform(self.platform)))
        root.addWidget(self.risk_banner)

        metrics = hbox()
        metrics.setSpacing(10)
        self.playlist_stat = StatCard("歌单总数", "—", "含喜欢与收藏（只读）", accent=True, compact=True)
        self.editable_stat = StatCard("自建歌单", "—", "可增删改曲目", compact=True)
        self.tracks_stat = StatCard("当前歌单曲目", "—", "未选择歌单", compact=True)
        for m in (self.playlist_stat, self.editable_stat, self.tracks_stat):
            metrics.addWidget(m, 1)
        root.addLayout(metrics)

        bar = hbox()
        self.new_btn = primary_button("新建歌单")
        theme.apply_button_icon(self.new_btn, "plus", theme.ON_ACCENT)
        self.new_btn.clicked.connect(self._new_playlist)
        self.rename_btn = secondary_button("重命名")
        theme.apply_button_icon(self.rename_btn, "edit", theme.TEXT, 16)
        self.rename_btn.clicked.connect(self._rename_playlist)
        self.delete_btn = secondary_button("删除")
        theme.apply_button_icon(self.delete_btn, "trash", theme.DANGER, 16)
        self.delete_btn.clicked.connect(self._delete_playlist)
        self.refresh_btn = secondary_button("刷新")
        theme.apply_button_icon(self.refresh_btn, "refresh", theme.TEXT, 16)
        self.refresh_btn.clicked.connect(lambda: self.refresh_playlists_async())
        self.transfer_btn = secondary_button("跨平台搬家")
        theme.apply_button_icon(self.transfer_btn, "shuffle", theme.TEXT, 16)
        self.transfer_btn.clicked.connect(self._open_transfer)
        self.status_label = make_label("", "muted")
        for b in (self.new_btn, self.rename_btn, self.delete_btn, self.refresh_btn, self.transfer_btn):
            bar.addWidget(b)
        bar.addSpacing(4)
        bar.addWidget(self.status_label, 1)
        root.addLayout(bar)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(12)
        splitter.setChildrenCollapsible(False)

        left = make_card()
        left.setMinimumWidth(280)
        left.setMaximumWidth(320)
        ll = vbox(left, (12, 12, 12, 12), 8)
        self.pl_search = QLineEdit()
        self.pl_search.setPlaceholderText("搜索歌单…")
        self.pl_search.setClearButtonEnabled(True)
        self.pl_search.textChanged.connect(self._render_playlist_list)
        ll.addWidget(self.pl_search)
        self.pl_list = QListWidget()
        self.pl_list.setObjectName("playlistList")
        install_auto_hide_scrollbar(self.pl_list)
        self.pl_list.setSpacing(2)
        self.pl_list.currentItemChanged.connect(self._on_selected)
        ll.addWidget(self.pl_list, 1)
        splitter.addWidget(left)

        right = make_card()
        rl = vbox(right, (18, 14, 18, 14), 8)
        head = hbox()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        self.pl_name_label = make_label("请选择歌单", "sectionTitle")
        self.pl_meta_label = make_label("", "muted")
        title_box.addWidget(self.pl_name_label)
        title_box.addWidget(self.pl_meta_label)
        head.addLayout(title_box, 1)
        self.add_track_btn = secondary_button("添加歌曲")
        theme.apply_button_icon(self.add_track_btn, "plus", theme.TEXT, 16)
        self.add_track_btn.clicked.connect(self._add_tracks)
        self.remove_track_btn = secondary_button("移除选中")
        theme.apply_button_icon(self.remove_track_btn, "trash", theme.DANGER, 16)
        self.remove_track_btn.clicked.connect(self._remove_selected)
        self.move_track_btn = secondary_button("移动到…")
        theme.apply_button_icon(self.move_track_btn, "arrow-right", theme.TEXT, 16)
        self.move_track_btn.clicked.connect(self._move_selected)
        for b in (self.add_track_btn, self.remove_track_btn, self.move_track_btn):
            head.addWidget(b)
        rl.addLayout(head)
        self.track_hint = make_label("", "tinyMuted", wrap=True)
        rl.addWidget(self.track_hint)
        self.track_table = QTableWidget()
        configure_table(self.track_table, ["", "歌名", "歌手", "专辑", "发行时间"], stretch_col=1, checkable=True)
        self.track_table.setColumnWidth(0, 42)
        self.track_table.setColumnWidth(1, 220)
        self.track_table.setColumnWidth(2, 160)
        self.track_table.setColumnWidth(4, 96)
        self.track_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.track_table.verticalHeader().setDefaultSectionSize(40)
        self.track_table.itemChanged.connect(self._on_track_item_changed)
        self.track_table.cellDoubleClicked.connect(self._on_track_double_clicked)
        self.track_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        rl.addWidget(self.track_table, 1)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([300, 800])
        root.addWidget(splitter, 1)
        self._update_action_state()

    def _open_transfer(self) -> None:
        dlg = PlaylistTransferDialog(self.state, self.platform, self)
        dlg.exec()

    def set_platform(self, platform: str) -> None:
        self.platform = platform
        self._track_token += 1
        self._track_loading = False
        self._track_cache_shown = False
        self._track_expected = 0
        self.playlists = []
        self.current = None
        self.tracks = []
        self.pl_list.clear()
        self.track_table.setRowCount(0)
        self.pl_name_label.setText("请选择歌单")
        self.pl_meta_label.setText("")
        self.status_label.setText("")
        if hasattr(self, "playlist_stat"):
            self.playlist_stat.set_value("—", "含喜欢与收藏（只读）")
            self.editable_stat.set_value("—", "可增删改曲目")
            self.tracks_stat.set_value("—", "未选择歌单")
        self._update_action_state()
        _risk_banner_state(self)

    def on_show(self) -> None:
        _risk_banner_state(self)
        self.refresh_playlists_async()

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self._busy = busy
        if message:
            self.status_label.setText(message)
        self.refresh_btn.setEnabled(not busy)
        self._update_action_state()

    def refresh_playlists_async(self, select_id: str | None = None, message: str | None = None) -> None:
        if self._busy:
            return
        platform = self.platform
        self.status_label.setText(message or "正在读取账号歌单…")
        self.refresh_btn.setEnabled(False)

        def work(_log):
            return self.state.platform(platform).list_playlists()

        def done(playlists):
            if platform != self.platform:
                return
            self.refresh_btn.setEnabled(True)
            self.playlists = list(playlists or [])
            editable = sum(1 for p in self.playlists if p.get("kind") == "created")
            self.playlist_stat.set_value(str(len(self.playlists)), f"含喜欢与收藏（只读）")
            self.editable_stat.set_value(str(editable), "可增删改曲目")
            self.status_label.setText(message or f"共 {len(self.playlists)} 个歌单（可编辑的自建歌单 {editable} 个）")
            keep_id = select_id or (str(self.current.get("id")) if self.current else "")
            self._render_playlist_list(select_id=keep_id, reload_tracks=bool(select_id))
            if not self.playlists:
                self.pl_name_label.setText("还没有歌单")
                self.pl_meta_label.setText("可从「开始整理」创建歌单，或点击「新建歌单」。")
                self.track_table.setRowCount(0)
                self.tracks = []
                self.current = None
                self._update_action_state()

        def failed(msg):
            if platform != self.platform:
                return
            self.refresh_btn.setEnabled(True)
            self.status_label.setText(f"读取歌单失败：{msg}")
            self.playlist_stat.set_value("—", "读取失败")
            self.editable_stat.set_value("—", "读取失败")
            self.pl_name_label.setText("未能读取歌单")
            self.pl_meta_label.setText("请确认已在「开始整理」登录当前平台，然后点击「刷新」。")
            self._update_action_state()

        run_task(self, work, done, failed)

    def _kind_text(self, p: dict) -> str:
        return {"liked": "喜欢歌单 · 只读", "subscribed": "收藏歌单 · 只读"}.get(p.get("kind"), "自建")

    def _render_playlist_list(self, select_id: str = "", reload_tracks: bool = False) -> None:
        needle = (self.pl_search.text() or "").strip().lower()
        self.pl_list.blockSignals(True)
        self.pl_list.clear()
        row_to_select = -1
        for p in self.playlists:
            if needle and needle not in (p.get("name") or "").lower():
                continue
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, p)
            widget = QWidget()
            wl = QVBoxLayout(widget)
            wl.setContentsMargins(8, 6, 8, 6)
            wl.setSpacing(2)
            name_lbl = QLabel(f"{p.get('name') or '（未命名）'}")
            name_lbl.setStyleSheet(f"font-size: {theme.fs(10)}; font-weight: 700; background: transparent;")
            sub_lbl = QLabel(f"{int(p.get('track_count', 0) or 0)} 首 · {self._kind_text(p)}")
            sub_lbl.setStyleSheet(f"font-size: {theme.fs(9)}; color: {theme.TEXT_SECONDARY}; background: transparent;")
            wl.addWidget(name_lbl)
            wl.addWidget(sub_lbl)
            item.setSizeHint(widget.sizeHint())
            self.pl_list.addItem(item)
            self.pl_list.setItemWidget(item, widget)
            if select_id and str(p.get("id")) == str(select_id):
                row_to_select = self.pl_list.count() - 1
        self.pl_list.blockSignals(False)
        if row_to_select < 0 and self.pl_list.count() > 0:
            row_to_select = 0
        if row_to_select >= 0:
            self.pl_list.blockSignals(True)
            self.pl_list.setCurrentRow(row_to_select)
            item = self.pl_list.item(row_to_select)
            p = item.data(Qt.ItemDataRole.UserRole) if item else None
            self.pl_list.blockSignals(False)
            if p:
                self._select_playlist(p, reload_tracks=reload_tracks)
        elif not self.playlists:
            self.current = None
            self.tracks = []
            self.track_table.setRowCount(0)
            self._update_action_state()

    def _on_selected(self, current: QListWidgetItem | None, _previous) -> None:
        if current is None:
            return
        p = current.data(Qt.ItemDataRole.UserRole)
        if p:
            self._select_playlist(p, reload_tracks=True)

    def _select_playlist(self, p: dict, reload_tracks: bool = True) -> None:
        same = self.current and str(self.current.get("id")) == str(p.get("id"))
        self.current = p
        count = int(p.get("track_count", 0) or 0)
        self.pl_name_label.setText(p.get("name") or "（未命名）")
        self.pl_meta_label.setText(f"{count} 首 · {self._kind_text(p)}")
        if hasattr(self, "tracks_stat"):
            self.tracks_stat.set_value(str(count), p.get("name") or "（未命名）")
        kind = p.get("kind")
        if kind == "liked":
            self.track_hint.setText("喜欢歌单为只读；双击任意歌曲可直接播放。需要批量取消或重新喜欢，请到「喜欢管理」。")
        elif kind == "subscribed":
            self.track_hint.setText("收藏/订阅歌单为只读，双击任意歌曲可直接播放。")
        else:
            self.track_hint.setText("双击任意歌曲可直接播放；勾选左侧方框可批量移除或移动到其他歌单，操作前会自动备份当前曲目清单。")
        if reload_tracks or not same:
            self._load_tracks_async(p)

    def _load_tracks_async(self, p: dict) -> None:
        self._track_token += 1
        token = self._track_token
        platform = self.platform
        pid = str(p.get("id"))
        provider = self.state.platform(platform)
        self._track_loading = True
        self._track_cache_shown = False
        self._track_expected = int(p.get("track_count", 0) or 0)
        self.tracks = []
        self.track_table.setRowCount(0)
        self.track_hint.setText("正在读取曲目…")
        cached: list[dict] = []
        try:
            cached = list(provider.cached_tracks(pid) or [])
        except Exception:
            cached = []
        if cached:
            # 本地已有喜欢快照：先秒开显示，再用账号数据逐页刷新
            self.tracks = cached
            self._track_cache_shown = True
            self._fill_tracks(preserve_checked=False, update_hint=False)
            if self.current:
                self.pl_meta_label.setText(f"本地快照 {len(self.tracks)} 首 · {self._kind_text(self.current)}")
            self.tracks_stat.set_value(str(len(self.tracks)), (self.current or {}).get("name") or "本地快照")
            self.track_hint.setText(f"已先显示本地快照 {len(cached)} 首，正在从账号刷新最新曲目…")
        self._update_action_state()

        def emit_chunk(chunk, loaded, total) -> None:
            try:
                self.tracks_chunk.emit(token, {
                    "chunk": list(chunk or []),
                    "loaded": int(loaded or 0),
                    "total": total,
                })
            except RuntimeError:
                pass

        def work(_log):
            fn = provider.list_tracks
            try:
                params = inspect.signature(fn).parameters
            except (TypeError, ValueError):
                params = {}
            if "on_partial" in params:
                return fn(pid, on_partial=emit_chunk)
            return fn(pid)

        def done(rows):
            if token != self._track_token or platform != self.platform:
                return
            self._track_loading = False
            self._track_cache_shown = False
            self.tracks = list(rows or [])
            self._fill_tracks(preserve_checked=True)
            if self.current:
                p2 = next((x for x in self.playlists if str(x.get("id")) == pid), self.current)
                self.current = p2
            self.tracks_stat.set_value(str(len(self.tracks)), (self.current or {}).get("name") or "")
            self._update_action_state()

        def failed(msg):
            if token != self._track_token or platform != self.platform:
                return
            self._track_loading = False
            cache_was_shown = self._track_cache_shown
            self._track_cache_shown = False
            if self.tracks:
                if cache_was_shown:
                    self.track_hint.setText(f"刷新最新曲目失败：{msg}（当前显示的是本地快照 {len(self.tracks)} 首）")
                else:
                    self.track_hint.setText(f"读取曲目失败：{msg}（已保留已读取的 {len(self.tracks)} 首）")
            else:
                self.track_table.setRowCount(0)
                self.track_hint.setText(f"读取曲目失败：{msg}")
            self._update_action_state()

        run_task(self, work, done, failed)

    def _on_tracks_chunk(self, token: int, payload: object) -> None:
        if token != self._track_token or not isinstance(payload, dict):
            return
        chunk = list(payload.get("chunk") or [])
        loaded = int(payload.get("loaded") or 0)
        total = payload.get("total")
        if total not in (None, "", 0):
            try:
                self._track_expected = int(total)
            except (TypeError, ValueError):
                pass
        if self._track_cache_shown:
            # 服务端第一批数据到达，用刷新后的列表替换快照
            self._track_cache_shown = False
            self.tracks = []
            self.track_table.setRowCount(0)
        if chunk:
            start = len(self.tracks)
            self.tracks.extend(chunk)
            self.track_table.blockSignals(True)
            self.track_table.setRowCount(len(self.tracks))
            for i in range(start, len(self.tracks)):
                self._write_track_row(i, self.tracks[i], checked=False)
            self.track_table.blockSignals(False)
        shown = max(loaded, len(self.tracks))
        self.tracks_stat.set_value(str(shown), (self.current or {}).get("name") or "正在读取…")
        progress = f"已读取 {shown} / {self._track_expected} 首" if self._track_expected else f"已读取 {shown} 首"
        self.track_hint.setText(f"正在读取曲目… {progress}（已显示的歌曲可以先浏览）")

    def _on_track_double_clicked(self, row: int, col: int) -> None:
        if col == 0 or row < 0 or row >= len(self.tracks) or not self.tracks:
            return
        liked_all = bool(self.current and self.current.get("kind") == "liked")
        self.play_requested.emit(self.platform, list(self.tracks), int(row), liked_all)

    def _write_track_row(self, i: int, r: dict, checked: bool = False) -> None:
        chk = QTableWidgetItem("")
        chk.setFlags(chk.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
        chk.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        self.track_table.setItem(i, 0, chk)
        for j, val in enumerate([r.get("歌名", ""), r.get("歌手", ""), r.get("专辑", ""), r.get("发行时间", "") or "—"], 1):
            self.track_table.setItem(i, j, QTableWidgetItem(str(val)))
        self.track_table.setRowHeight(i, 36)

    def _checked_keys(self) -> set[str]:
        keys: set[str] = set()
        for i, r in enumerate(self.tracks):
            if i >= self.track_table.rowCount():
                break
            it = self.track_table.item(i, 0)
            if it and it.checkState() == Qt.CheckState.Checked:
                keys.add(song_key(r))
        return keys

    def _fill_tracks(self, preserve_checked: bool = False, update_hint: bool = True) -> None:
        checked = self._checked_keys() if preserve_checked else set()
        self.track_table.blockSignals(True)
        self.track_table.setRowCount(len(self.tracks))
        for i, r in enumerate(self.tracks):
            self._write_track_row(i, r, checked=song_key(r) in checked)
        self.track_table.blockSignals(False)
        if update_hint and self.current:
            self.pl_meta_label.setText(f"{len(self.tracks)} 首 · {self._kind_text(self.current)}")
            kind = self.current.get("kind")
            if kind == "liked":
                self.track_hint.setText("喜欢歌单为只读；双击任意歌曲可直接播放。需要批量取消或重新喜欢，请到「喜欢管理」。")
            elif kind == "subscribed":
                self.track_hint.setText("收藏/订阅歌单为只读，双击任意歌曲可直接播放。")
            else:
                self.track_hint.setText("双击任意歌曲可直接播放；勾选左侧方框可批量移除或移动到其他歌单，操作前会自动备份当前曲目清单。")

    def _on_track_item_changed(self, item) -> None:
        if item.column() == 0:
            self._update_action_state()

    def _checked_tracks(self) -> list[dict]:
        out = []
        for i, r in enumerate(self.tracks):
            if i >= self.track_table.rowCount():
                break
            it = self.track_table.item(i, 0)
            if it and it.checkState() == Qt.CheckState.Checked:
                out.append(r)
        return out

    def _update_action_state(self) -> None:
        editable = bool(self.current and self.current.get("kind") == "created")
        provider = self.state.platform(self.platform) if self.platform in self.state.providers else None
        supports_rename = bool(getattr(provider, "supports_rename", False))
        checked = len(self._checked_tracks())
        tracks_busy = self._busy or self._track_loading
        self.new_btn.setEnabled(not self._busy)
        self.rename_btn.setEnabled(editable and supports_rename and not tracks_busy)
        self.rename_btn.setToolTip("" if supports_rename else "QQ 音乐接口暂不支持歌单重命名，请在手机 QQ 音乐里修改。")
        del_on = editable and not tracks_busy
        self.delete_btn.setEnabled(del_on)
        self.delete_btn.setStyleSheet(f"color: {theme.DANGER};" if del_on else "")
        theme.apply_button_icon(self.delete_btn, "trash", theme.DANGER if del_on else theme.TEXT_TERTIARY, 16)
        self.add_track_btn.setEnabled(editable and not tracks_busy)
        rm_on = editable and checked > 0 and not tracks_busy
        self.remove_track_btn.setEnabled(rm_on)
        self.remove_track_btn.setStyleSheet(f"color: {theme.DANGER};" if rm_on else "")
        theme.apply_button_icon(self.remove_track_btn, "trash", theme.DANGER if rm_on else theme.TEXT_TERTIARY, 16)
        self.remove_track_btn.setText(f"移除选中（{checked}）" if checked else "移除选中")
        other_targets = [p for p in self.playlists if p.get("kind") == "created" and self.current
                         and str(p.get("id")) != str(self.current.get("id"))]
        self.move_track_btn.setEnabled(editable and checked > 0 and bool(other_targets) and not tracks_busy)

    def _backup(self, label: str, payload: dict) -> Path:
        paths = self.state.paths(self.platform)
        backups = paths["backups"]
        backups.mkdir(parents=True, exist_ok=True)
        stamp = now_text().replace("-", "").replace(":", "").replace(" ", "_")
        path = backups / f"{label}_{stamp}.json"
        write_json(path, payload)
        return path

    def _after_edit(self, select_id: str | None, message: str) -> None:
        self._set_busy(False, message)
        self.refresh_playlists_async(select_id=select_id, message=message)

    # ---------- 歌单操作 ----------
    def _new_playlist(self) -> None:
        if self._busy:
            return
        name, ok = QInputDialog.getText(self, "新建歌单", "给歌单起个名字（自己命名）：")
        if not ok:
            return
        name = (name or "").strip()
        if not name:
            QMessageBox.information(self, "名称为空", "歌单名称不能为空。")
            return
        if any(p.get("kind") == "created" and (p.get("name") or "") == name for p in self.playlists):
            QMessageBox.information(self, "已有同名歌单", "账号里已经有同名歌单，请换一个名字；或直接在左侧选择它添加歌曲。")
            return
        self._set_busy(True, f"正在新建歌单「{name}」…")
        platform = self.platform

        def work(_log):
            return self.state.platform(platform).create_playlist(name)

        def done(res):
            if platform != self.platform:
                return
            append_operation_log(self.state.data_dir, platform, "新建歌单", {"name": name, "id": res.get("id")})
            self._after_edit(str(res.get("id")), f"已新建歌单「{name}」")

        def failed(msg):
            if platform != self.platform:
                return
            self._set_busy(False, "新建歌单失败")
            QMessageBox.warning(self, "新建歌单失败", msg)

        run_task(self, work, done, failed)

    def _rename_playlist(self) -> None:
        if self._busy or not self.current:
            return
        if self.current.get("kind") != "created":
            return
        provider = self.state.platform(self.platform)
        if not getattr(provider, "supports_rename", False):
            QMessageBox.information(self, "暂不支持重命名", "QQ 音乐接口暂不支持歌单重命名，请在手机 QQ 音乐里修改。")
            return
        old_name = self.current.get("name") or ""
        new_name, ok = QInputDialog.getText(self, "重命名歌单", "新的歌单名称：", text=old_name)
        if not ok:
            return
        new_name = (new_name or "").strip()
        if not new_name or new_name == old_name:
            return
        if any(p.get("kind") == "created" and p.get("name") == new_name and str(p.get("id")) != str(self.current.get("id"))
               for p in self.playlists):
            QMessageBox.information(self, "已有同名歌单", "已经有同名歌单，请换一个名字。")
            return
        pid = str(self.current.get("id"))
        backup = self._backup("rename", {"playlist": self.current, "tracks": self.tracks, "time": now_text()})
        self._set_busy(True, f"正在重命名为「{new_name}」…")
        platform = self.platform

        def work(_log):
            return provider.rename_playlist(pid, new_name)

        def done(res):
            if platform != self.platform:
                return
            append_operation_log(self.state.data_dir, platform, "重命名歌单",
                                 {"id": pid, "old_name": old_name, "new_name": new_name, "backup": str(backup)})
            self._after_edit(pid, f"已重命名为「{new_name}」")

        def failed(msg):
            if platform != self.platform:
                return
            self._set_busy(False, "重命名失败")
            QMessageBox.warning(self, "重命名失败", msg)

        run_task(self, work, done, failed)

    def _delete_playlist(self) -> None:
        if self._busy or not self.current or self.current.get("kind") != "created":
            return
        name = self.current.get("name") or ""
        count = int(self.current.get("track_count", 0) or 0)
        text = f"确定删除歌单「{name}」吗？"
        if count:
            text += f"\n\n歌单里有 {count} 首歌。删除前会自动把当前曲目清单备份到本地数据目录，但平台上的歌单删除后不可恢复。"
        if QMessageBox.question(self, "删除歌单", text + "\n\n确认继续？",
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        pid = str(self.current.get("id"))
        backup = self._backup("delete", {"playlist": dict(self.current), "tracks": self.tracks, "time": now_text()})
        self._set_busy(True, f"正在删除歌单「{name}」…")
        platform = self.platform
        provider = self.state.platform(platform)

        def work(_log):
            return provider.delete_playlist(pid, force=True)

        def done(res):
            if platform != self.platform:
                return
            append_operation_log(self.state.data_dir, platform, "删除歌单",
                                 {"id": pid, "name": name, "track_count": count, "backup": str(backup)})
            self._after_edit(None, f"已删除歌单「{name}」（已备份到本地）")

        def failed(msg):
            if platform != self.platform:
                return
            self._set_busy(False, "删除失败")
            QMessageBox.warning(self, "删除失败", msg)

        run_task(self, work, done, failed)

    def _add_tracks(self) -> None:
        if self._busy or not self.current or self.current.get("kind") != "created":
            return
        data = self.state.get_songs(self.platform)
        rows = data.get("rows") or []
        if not rows:
            QMessageBox.information(self, "没有可添加的歌曲", "还没有「我喜欢的音乐」数据，请先到「开始整理」同步喜欢歌曲。")
            return
        existing_keys = {song_key(r) for r in self.tracks}
        dlg = TrackPickerDialog(rows, existing_keys, self, title=f"添加到「{self.current.get('name')}」")
        if not dlg.exec():
            return
        selected = dlg.selected_rows()
        if not selected:
            return
        pid = str(self.current.get("id"))
        name = self.current.get("name") or ""
        platform = self.platform
        provider = self.state.platform(platform)
        batch = 50 if platform == "qq" else 20
        sleep = 0.6 if platform == "qq" else 2.5
        self._set_busy(True, f"正在添加 {len(selected)} 首到「{name}」…")

        def work(log):
            return provider.add_tracks(pid, selected, batch=batch, sleep=sleep, progress=log)

        def done(res):
            if platform != self.platform:
                return
            failed = res.get("failed") or []
            if res.get("risk_blocked"):
                append_operation_log(self.state.data_dir, platform, "歌单添加歌曲",
                                     {"playlist": name, "id": pid, "requested": len(selected),
                                      "ok": res.get("ok", 0), "failed": len(failed), "risk_blocked": True})
                self._set_busy(False, f"已触发网易云风控，任务中止（已成功 {res.get('ok', 0)} 首）")
                _risk_banner_state(self)
                _notify_risk_if_blocked(self, provider, res)
                return
            append_operation_log(self.state.data_dir, platform, "歌单添加歌曲",
                                 {"playlist": name, "id": pid, "requested": len(selected),
                                  "ok": res.get("ok", 0), "failed": len(failed)})
            msg = f"已向「{name}」添加 {res.get('ok', 0)} 首" + (f"，失败/跳过 {len(failed)} 首" if failed else "")
            self._after_edit(pid, msg)
            if failed:
                details = "\n".join(f"• {x.get('歌名', '')} — {x.get('歌手', '')}：{x.get('原因', '')}" for x in failed[:5])
                QMessageBox.warning(self, "部分歌曲未添加", msg + "\n\n" + details + ("\n…" if len(failed) > 5 else ""))

        def failed(msg):
            if platform != self.platform:
                return
            self._set_busy(False, "添加歌曲失败")
            _risk_banner_state(self)
            if platform == "netease" and provider.in_cooldown():
                _show_risk_details_for(self, provider, msg)
            else:
                QMessageBox.warning(self, "添加歌曲失败", msg)

        run_task(self, work, done, failed, on_log=None)

    def _remove_selected(self) -> None:
        if self._busy or not self.current or self.current.get("kind") != "created":
            return
        selected = self._checked_tracks()
        if not selected:
            return
        name = self.current.get("name") or ""
        if QMessageBox.question(
            self, "从歌单移除歌曲",
            f"将从「{name}」移除 {len(selected)} 首歌。\n\n"
            "只会移出当前歌单，不会取消喜欢，也不会删除平台曲库；操作前会自动备份当前曲目清单。\n确认继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        pid = str(self.current.get("id"))
        backup = self._backup("remove", {"playlist": dict(self.current), "removed": selected, "all_tracks": self.tracks, "time": now_text()})
        platform = self.platform
        provider = self.state.platform(platform)
        batch = 50 if platform == "qq" else 20
        sleep = 0.6 if platform == "qq" else 2.5
        self._set_busy(True, f"正在从「{name}」移除 {len(selected)} 首…")

        def work(log):
            return provider.remove_tracks(pid, selected, batch=batch, sleep=sleep, progress=log)

        def done(res):
            if platform != self.platform:
                return
            failed = res.get("failed") or []
            if res.get("risk_blocked"):
                append_operation_log(self.state.data_dir, platform, "歌单移除歌曲",
                                     {"playlist": name, "id": pid, "requested": len(selected),
                                      "ok": res.get("ok", 0), "failed": len(failed),
                                      "backup": str(backup), "risk_blocked": True})
                self._set_busy(False, f"已触发网易云风控，任务中止（已成功 {res.get('ok', 0)} 首）")
                _risk_banner_state(self)
                _notify_risk_if_blocked(self, provider, res)
                return
            append_operation_log(self.state.data_dir, platform, "歌单移除歌曲",
                                 {"playlist": name, "id": pid, "requested": len(selected),
                                  "ok": res.get("ok", 0), "failed": len(failed), "backup": str(backup)})
            msg = f"已从「{name}」移除 {res.get('ok', 0)} 首" + (f"，失败/跳过 {len(failed)} 首" if failed else "")
            self._after_edit(pid, msg)
            if failed:
                details = "\n".join(f"• {x.get('歌名', '')} — {x.get('歌手', '')}：{x.get('原因', '')}" for x in failed[:5])
                QMessageBox.warning(self, "部分歌曲未移除", msg + "\n\n" + details)

        def failed(msg):
            if platform != self.platform:
                return
            self._set_busy(False, "移除失败")
            _risk_banner_state(self)
            if platform == "netease" and provider.in_cooldown():
                _show_risk_details_for(self, provider, msg)
            else:
                QMessageBox.warning(self, "移除失败", msg)

        run_task(self, work, done, failed)

    def _move_selected(self) -> None:
        if self._busy or not self.current or self.current.get("kind") != "created":
            return
        selected = self._checked_tracks()
        if not selected:
            return
        targets = [p for p in self.playlists if p.get("kind") == "created"
                   and str(p.get("id")) != str(self.current.get("id"))]
        if not targets:
            QMessageBox.information(self, "没有其他歌单", "至少需要另一个自建歌单才能移动；可以先点击「新建歌单」。")
            return
        labels = [f"{p.get('name') or '（未命名）'}（{int(p.get('track_count', 0) or 0)} 首）" for p in targets]
        choice, ok = QInputDialog.getItem(self, "移动歌曲", f"把选中的 {len(selected)} 首歌移动到：", labels, 0, False)
        if not ok:
            return
        try:
            target = targets[labels.index(choice)]
        except ValueError:
            return
        src_name = self.current.get("name") or ""
        dst_name = target.get("name") or ""
        if QMessageBox.question(
            self, "移动歌曲",
            f"将 {len(selected)} 首歌从「{src_name}」移动到「{dst_name}」。\n\n"
            "程序会先添加到目标歌单，成功后再从当前歌单移除；操作前自动备份当前曲目清单。\n确认继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        pid = str(self.current.get("id"))
        target_id = str(target.get("id"))
        backup = self._backup("move", {"from": dict(self.current), "to": target, "moved": selected, "time": now_text()})
        platform = self.platform
        provider = self.state.platform(platform)
        batch = 50 if platform == "qq" else 20
        sleep = 0.6 if platform == "qq" else 2.5
        self._set_busy(True, f"正在移动 {len(selected)} 首到「{dst_name}」…")

        def work(log):
            add_res = provider.add_tracks(target_id, selected, batch=batch, sleep=sleep, progress=log)
            failed = add_res.get("failed") or []
            failed_ta = {(x.get("歌名", ""), x.get("歌手", "")) for x in failed}
            ok_rows = [r for r in selected if (r.get("歌名", ""), r.get("歌手", "")) not in failed_ta]
            rem_res = {"submitted": 0, "ok": 0, "failed": [], "cancelled": False}
            if ok_rows:
                rem_res = provider.remove_tracks(pid, ok_rows, batch=batch, sleep=sleep, progress=log)
            return {"add": add_res, "remove": rem_res, "rows_ready": len(ok_rows)}

        def done(res):
            if platform != self.platform:
                return
            add_res, rem_res = res["add"], res["remove"]
            if add_res.get("risk_blocked") or rem_res.get("risk_blocked"):
                append_operation_log(self.state.data_dir, platform, "移动歌曲",
                                     {"from": src_name, "to": dst_name, "requested": len(selected),
                                      "added": add_res.get("ok", 0), "removed": rem_res.get("ok", 0),
                                      "risk_blocked": True, "backup": str(backup)})
                self._set_busy(False, "已触发网易云风控，移动任务中止")
                _risk_banner_state(self)
                _notify_risk_if_blocked(self, provider, add_res if add_res.get("risk_blocked") else rem_res)
                return
            append_operation_log(self.state.data_dir, platform, "移动歌曲",
                                 {"from": src_name, "to": dst_name, "requested": len(selected),
                                  "added": add_res.get("ok", 0), "removed": rem_res.get("ok", 0),
                                  "failed": len(add_res.get("failed") or []) + len(rem_res.get("failed") or []),
                                  "backup": str(backup)})
            msg = (f"移动完成：已添加到「{dst_name}」{add_res.get('ok', 0)} 首，"
                   f"已从「{src_name}」移除 {rem_res.get('ok', 0)} 首")
            self._after_edit(pid, msg)
            failed = (add_res.get("failed") or []) + (rem_res.get("failed") or [])
            if failed:
                details = "\n".join(f"• {x.get('歌名', '')} — {x.get('歌手', '')}：{x.get('原因', '')}" for x in failed[:5])
                QMessageBox.warning(self, "部分歌曲未移动", msg + "\n\n" + details)

        def failed(msg):
            if platform != self.platform:
                return
            self._set_busy(False, "移动失败")
            _risk_banner_state(self)
            if platform == "netease" and provider.in_cooldown():
                _show_risk_details_for(self, provider, msg)
            else:
                QMessageBox.warning(self, "移动失败", msg)

        run_task(self, work, done, failed)


# =========================================================================
# 喜欢管理
# =========================================================================
class LikesPage(QWidget):
    play_requested = Signal(str, object, int, bool)

    def __init__(self, state, platform: str = "qq", parent=None):
        super().__init__(parent)
        self.setObjectName("pageRoot")
        self.state = state
        self.platform = platform
        self._tasks = set()
        self.rows: list[dict] = []
        self._filtered: list[dict] = []
        self._busy = False
        self.filter_mode = "all"
        self._select_keys_after_refresh: set[str] = set()
        self._build()

    def _build(self) -> None:
        root = vbox(self, (24, 10, 24, 16), 10)
        root.addLayout(page_header("喜欢管理", "批量取消喜欢、重新喜欢、批量改分类；执行前自动保存本地快照，可从历史里恢复。"))
        self.risk_banner = RiskBanner()
        self.risk_banner.details_clicked.connect(lambda: _show_risk_details_for(self, self.state.platform(self.platform)))
        root.addWidget(self.risk_banner)

        metrics = hbox()
        metrics.setSpacing(10)
        self.liked_metric = StatCard("当前喜欢", "—", "当前账号「我喜欢的音乐」", accent=True, compact=True)
        self.review_metric = StatCard("待复核", "—", "置信度偏低，建议人工确认", compact=True)
        self.unliked_metric = StatCard("可恢复记录", "—", "之前取消过、且当前未喜欢", compact=True)
        self.last_metric = StatCard("最近一次喜欢操作", "—", "暂无记录", compact=True)
        for m in (self.liked_metric, self.review_metric, self.unliked_metric, self.last_metric):
            metrics.addWidget(m, 1)
        root.addLayout(metrics)

        bar = hbox()
        bar.setSpacing(8)
        self.search = QLineEdit()
        self.search.setObjectName("searchInput")
        self.search.setPlaceholderText("搜索歌名 / 歌手 / 专辑 / 分类标签…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._fill_table)
        bar.addWidget(self.search, 1)
        self.mode_tabs = SlidingPill([("all", "全部"), ("unclassified", "未分类"), ("pending", "待复核")])
        self.mode_tabs.setFixedWidth(312)
        self.mode_tabs.changed.connect(self._on_filter_mode_changed)
        bar.addWidget(self.mode_tabs)
        root.addLayout(bar)

        actions = hbox()
        actions.setSpacing(8)
        self.batch_edit_btn = secondary_button("批量改分类")
        theme.apply_button_icon(self.batch_edit_btn, "tags", theme.TEXT, 16)
        self.batch_edit_btn.clicked.connect(self._batch_edit_labels)
        actions.addWidget(self.batch_edit_btn)
        self.join_btn = secondary_button("加入已有歌单…")
        theme.apply_button_icon(self.join_btn, "playlist", theme.TEXT, 16)
        self.join_btn.clicked.connect(self._join_selected_to_existing)
        actions.addWidget(self.join_btn)
        self.restore_btn = ghost_button("恢复规则分类")
        self.restore_btn.clicked.connect(self._reset_selected_labels)
        actions.addWidget(self.restore_btn)
        self.refresh_btn = secondary_button("刷新")
        theme.apply_button_icon(self.refresh_btn, "refresh", theme.TEXT, 16)
        self.refresh_btn.clicked.connect(self.on_show)
        actions.addWidget(self.refresh_btn)
        self.relike_btn = secondary_button("重新喜欢…")
        self.relike_btn.clicked.connect(self._relike)
        self.unlike_btn = danger_button("取消喜欢选中")
        self.unlike_btn.clicked.connect(self._unlike_selected)
        actions.addStretch(1)
        actions.addWidget(self.relike_btn)
        actions.addWidget(self.unlike_btn)
        root.addLayout(actions)

        self.hint_label = make_label(
            "提示：双击任意歌曲可直接播放；切到「未分类」筛出待补分类的歌曲，勾选后批量改分类（最多 3 个标签），"
            "再点「加入已有歌单…」按小类追加到账号已有歌单；取消喜欢会保存快照，可在「重新喜欢…」里恢复。",
            "tinyMuted", wrap=True)
        root.addWidget(self.hint_label)

        card = make_card()
        cl = vbox(card, (12, 8, 12, 8), 6)
        self.table = QTableWidget()
        self.table.setHorizontalHeader(SelectAllHeaderView(self.table))
        configure_table(self.table, ["", "歌名", "歌手", "专辑", "发行时间", "标签", "待复核"], stretch_col=1, checkable=True)
        self.table.setColumnWidth(0, 44)
        hdr0 = self.table.horizontalHeaderItem(0)
        if hdr0 is not None:
            hdr0.setFlags(hdr0.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            hdr0.setCheckState(Qt.CheckState.Unchecked)
            hdr0.setToolTip("全选 / 取消当前列表")
        self.table.horizontalHeader().sectionClicked.connect(self._on_header_clicked)
        self.table.setColumnWidth(1, 176)
        self.table.setColumnWidth(2, 118)
        self.table.setColumnWidth(4, 104)
        self.table.setColumnWidth(5, 160)
        self.table.setColumnWidth(6, 60)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.cellDoubleClicked.connect(self._on_double_clicked)
        cl.addWidget(self.table)
        self.status_label = make_label("", "muted")
        cl.addWidget(self.status_label)
        root.addWidget(card, 1)

    def set_platform(self, platform: str) -> None:
        self.platform = platform
        self.rows = []
        self._filtered = []
        self.filter_mode = "all"
        if hasattr(self, "mode_tabs"):
            self.mode_tabs.set_current("all", emit=False)
        self.taxonomy = self.state.get_taxonomy()
        self._fill_table()
        _risk_banner_state(self)

    def _on_filter_mode_changed(self, key: str) -> None:
        self.filter_mode = key if key in ("all", "unclassified", "pending") else "all"
        self._fill_table()

    def on_show(self) -> None:
        _risk_banner_state(self)
        self.refresh_data()

    def refresh_data(self) -> None:
        data = self.state.get_songs(self.platform)
        self.rows = list(data.get("rows") or [])
        self.taxonomy = self.state.get_taxonomy()
        self._fill_table()

    def _unliked_all(self) -> list[dict]:
        paths = self.state.paths(self.platform)
        history = read_json(paths["unliked_history"], [])
        if not isinstance(history, list):
            return []
        current_keys = {song_key(r) for r in self.rows}
        out: list[dict] = []
        seen: set[str] = set()
        for rec in reversed(history):
            if not isinstance(rec, dict):
                continue
            when = rec.get("time") or "—"
            for row in rec.get("songs") or []:
                k = song_key(row)
                if k in current_keys or k in seen:
                    continue
                seen.add(k)
                item = dict(row)
                item["_unliked_at"] = when
                out.append(item)
        return out

    def _fill_table(self) -> None:
        needle = (self.search.text() or "").strip().lower()
        taxonomy = getattr(self, "taxonomy", None) or self.state.get_taxonomy()
        pending_n = sum(1 for r in self.rows if is_pending_review(r))
        unclassified_n = sum(1 for r in self.rows if is_unclassified(r, taxonomy))
        mode = self.filter_mode if self.filter_mode in ("all", "unclassified", "pending") else "all"
        if hasattr(self, "mode_tabs"):
            self.mode_tabs.set_options([
                ("all", f"全部 {len(self.rows)}"),
                ("unclassified", f"未分类 {unclassified_n}"),
                ("pending", f"待复核 {pending_n}"),
            ])
            self.mode_tabs.set_current(mode, emit=False)
        restore_keys = set(getattr(self, "_select_keys_after_refresh", set()) or set())
        self._filtered = []
        for r in self.rows:
            if mode == "pending" and not is_pending_review(r):
                continue
            if mode == "unclassified" and not is_unclassified(r, taxonomy):
                continue
            label_pairs = row_labels(r, taxonomy)
            label_text = "；".join(f"{b}/{s}" for b, s in label_pairs)
            hay = " ".join(str(r.get(k, "")) for k in ("歌名", "歌手", "专辑", "发行时间", "分类", "小类", "小类标签")) + " " + label_text
            hay = hay.lower()
            if not needle or needle in hay:
                self._filtered.append(r)
        self.table.blockSignals(True)
        self.table.setRowCount(len(self._filtered))
        for i, r in enumerate(self._filtered):
            chk = QTableWidgetItem("")
            chk.setFlags(chk.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            chk.setCheckState(Qt.CheckState.Checked if song_key(r) in restore_keys else Qt.CheckState.Unchecked)
            self.table.setItem(i, 0, chk)
            label_pairs = row_labels(r, taxonomy)
            if label_pairs:
                tag_text = "、".join(s for _b, s in label_pairs[:2])
                if len(label_pairs) > 2:
                    tag_text += f" +{len(label_pairs) - 2}"
            else:
                tag_text = "—"
            pending = is_pending_review(r)
            values = [r.get("歌名", ""), r.get("歌手", ""), r.get("专辑", ""),
                      r.get("发行时间", "") or "—", tag_text, "是" if pending else "—"]
            for j, v in enumerate(values, 1):
                item = QTableWidgetItem(str(v))
                if j == 5:
                    item.setToolTip("；".join(f"{b}/{s}" for b, s in label_pairs) or "未分类")
                    item.setForeground(QColor(theme.TEXT))
                if j == 6 and pending:
                    item.setForeground(QColor(theme.WARNING))
                if j == 6:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(i, j, item)
            self.table.setRowHeight(i, 40)
        self.table.blockSignals(False)
        self._select_keys_after_refresh = set()
        self._sync_header_check()
        unliked = self._unliked_all()
        self.liked_metric.set_value(str(len(self.rows)), "当前账号「我喜欢的音乐」")
        review_sub = f"其中未分类 {unclassified_n} 首" if unclassified_n else (
            "置信度偏低，建议人工确认" if pending_n else "全部达到可信阈值")
        self.review_metric.set_value(str(pending_n), review_sub)
        self.unliked_metric.set_value(str(len(unliked)), "之前取消过、且当前未喜欢")
        logs = [x for x in read_operation_log(self.state.data_dir)
                if x.get("platform") == self.platform and "喜欢" in (x.get("action") or "")]
        if logs:
            last = logs[-1]
            self.last_metric.set_value(last.get("action", "—"), last.get("time", ""))
        else:
            self.last_metric.set_value("暂无记录", "取消或恢复喜欢后会显示在这里")
        self._update_actions()

    def _on_double_clicked(self, row: int, col: int) -> None:
        if col == 0 or row < 0 or row >= len(self._filtered) or not self._filtered:
            return
        self.play_requested.emit(self.platform, list(self._filtered), int(row), True)

    def _checked_rows(self) -> list[dict]:
        out = []
        for i, r in enumerate(self._filtered):
            it = self.table.item(i, 0)
            if it and it.checkState() == Qt.CheckState.Checked:
                out.append(r)
        return out

    def _sync_header_check(self) -> None:
        hdr = self.table.horizontalHeaderItem(0)
        if hdr is None:
            return
        n = self.table.rowCount()
        checked = 0
        for i in range(n):
            it = self.table.item(i, 0)
            if it is not None and it.checkState() == Qt.CheckState.Checked:
                checked += 1
        state = Qt.CheckState.Checked if (n and checked == n) else (
            Qt.CheckState.PartiallyChecked if checked else Qt.CheckState.Unchecked)
        self.table.blockSignals(True)
        try:
            hdr.setCheckState(state)
        finally:
            self.table.blockSignals(False)
        self.table.horizontalHeader().viewport().update()

    def _on_header_clicked(self, col: int) -> None:
        if col != 0:
            return
        if not self._filtered:
            return
        n = self.table.rowCount()
        checked = sum(
            1 for i in range(n)
            if (it := self.table.item(i, 0)) is not None and it.checkState() == Qt.CheckState.Checked
        )
        want_checked = not (n > 0 and checked == n)
        self.table.blockSignals(True)
        try:
            for i in range(n):
                it = self.table.item(i, 0)
                if it is not None:
                    it.setCheckState(Qt.CheckState.Checked if want_checked else Qt.CheckState.Unchecked)
        finally:
            self.table.blockSignals(False)
        self._sync_header_check()
        self._update_actions()

    def _on_item_changed(self, item) -> None:
        if item.column() == 0:
            self._sync_header_check()
            self._update_actions()

    def _row_index(self, row: dict) -> int:
        for i, r in enumerate(self.rows):
            if r is row:
                return i
        try:
            return self.rows.index(row)
        except ValueError:
            return -1

    def _batch_edit_labels(self) -> None:
        if self._busy:
            return
        selected = self._checked_rows()
        if not selected:
            return
        indexes = [self._row_index(r) for r in selected]
        indexes = [i for i in indexes if i >= 0]
        if not indexes:
            return
        taxonomy = getattr(self, "taxonomy", None) or self.state.get_taxonomy()
        # 未分类占位标签不当作初始已选标签，避免批量补分类时还要手动取消「待定」
        first_labels = [lab for lab in row_labels(selected[0], taxonomy) if lab[0] != UNCLASSIFIED_BIG]
        if len(selected) > 1:
            others = [[lab for lab in row_labels(r, taxonomy) if lab[0] != UNCLASSIFIED_BIG] for r in selected[1:]]
            common = [lab for lab in first_labels if all(lab in o for o in others)]
            initial = common or first_labels
        else:
            initial = first_labels
        dlg = LabelEditorDialog(taxonomy, initial, f"已选 {len(selected)} 首", self)
        if not dlg.exec():
            return
        labels = dlg.result_labels()
        if not labels:
            return
        try:
            self.state.set_song_labels(self.platform, indexes, labels, primary=labels[0])
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "修改分类失败", str(e))
            return
        self._select_keys_after_refresh = {song_key(r) for r in selected}
        if self.filter_mode != "all":
            self.filter_mode = "all"
            if hasattr(self, "mode_tabs"):
                self.mode_tabs.set_current("all", emit=False)
        self.refresh_data()
        Toast.show_message(self, f"已更新 {len(indexes)} 首歌的分类并已选中，可直接点「加入已有歌单…」", "success")

    def _reset_selected_labels(self) -> None:
        if self._busy:
            return
        selected = self._checked_rows()
        if not selected:
            return
        indexes = [self._row_index(r) for r in selected]
        indexes = [i for i in indexes if i >= 0]
        if not indexes:
            return
        if QMessageBox.question(
            self, "恢复规则分类",
            f"将清除这 {len(indexes)} 首歌的手动纠错记录，并按规则重新分类。确认继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        try:
            self.state.clear_song_labels(self.platform, indexes)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "恢复分类失败", str(e))
            return
        self._select_keys_after_refresh = {song_key(r) for r in selected}
        self.refresh_data()
        Toast.show_message(self, f"已恢复 {len(indexes)} 首歌的规则分类", "info")

    def _join_selected_to_existing(self) -> None:
        if self._busy:
            return
        selected = self._checked_rows()
        if not selected:
            return
        taxonomy = getattr(self, "taxonomy", None) or self.state.get_taxonomy()
        if all(is_unclassified(r, taxonomy) for r in selected):
            QMessageBox.information(
                self, "还没有分类",
                "选中的歌曲都还是未分类；请先用「批量改分类」补好分类，再加入已有歌单。")
            return
        dlg = JoinExistingPlaylistDialog(self.state, self.platform, selected, taxonomy, self)
        accepted = bool(dlg.exec())
        summary = dict(getattr(dlg, "result_summary", {}) or {})
        self.refresh_data()
        if accepted and summary:
            Toast.show_message(
                self, f"已加入已有歌单：成功 {int(summary.get('total_ok', 0) or 0)} 首", "success")

    def _update_actions(self) -> None:
        checked = len(self._checked_rows())
        self.unlike_btn.setEnabled(checked > 0 and not self._busy)
        self.unlike_btn.setText(f"取消喜欢选中（{checked}）" if checked else "取消喜欢选中")
        if hasattr(self, "batch_edit_btn"):
            self.batch_edit_btn.setEnabled(checked > 0 and not self._busy)
            self.batch_edit_btn.setText(f"批量改分类（{checked}）" if checked else "批量改分类")
            self.restore_btn.setEnabled(checked > 0 and not self._busy)
            self.join_btn.setEnabled(checked > 0 and not self._busy)
            self.join_btn.setText(f"加入已有歌单（{checked}）" if checked else "加入已有歌单…")
        self.relike_btn.setEnabled(not self._busy)
        self.refresh_btn.setEnabled(not self._busy)

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self._busy = busy
        if message:
            self.status_label.setText(message)
        self._update_actions()

    def _backup(self, label: str, payload: dict) -> Path:
        paths = self.state.paths(self.platform)
        backups = paths["backups"]
        backups.mkdir(parents=True, exist_ok=True)
        stamp = now_text().replace("-", "").replace(":", "").replace(" ", "_")
        path = backups / f"{label}_{stamp}.json"
        write_json(path, payload)
        return path

    def _unlike_selected(self) -> None:
        if self._busy:
            return
        selected = self._checked_rows()
        if not selected:
            return
        if QMessageBox.question(
            self, "取消喜欢",
            f"将取消喜欢 {len(selected)} 首歌，它们会从「我喜欢的音乐」移除。\n\n"
            "不会删除平台曲库或其他歌单；操作前会自动保存快照，之后可以在「重新喜欢…」里恢复。\n确认继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        backup = self._backup("liked", {"time": now_text(), "songs": selected, "count": len(selected)})
        platform = self.platform
        provider = self.state.platform(platform)
        self._set_busy(True, f"正在取消喜欢 {len(selected)} 首…")

        def work(log):
            return provider.unlike_tracks(selected, progress=log)

        def done(res):
            if platform != self.platform:
                return
            failed = res.get("failed") or []
            failed_ta = {(x.get("歌名", ""), x.get("歌手", "")) for x in failed}
            ok_rows = [r for r in selected if (r.get("歌名", ""), r.get("歌手", "")) not in failed_ta]
            ok_keys = {song_key(r) for r in ok_rows}
            if ok_keys:
                paths = self.state.paths(platform)
                liked = read_csv(paths["liked"])
                liked = [r for r in liked if song_key(r) not in ok_keys]
                write_csv(paths["liked"], liked, SONG_FIELDS)
                classified = read_csv(paths["classified"])
                if classified:
                    classified = [r for r in classified if song_key(r) not in ok_keys]
                    write_csv(paths["classified"], classified, prepare_classified_fields(classified))
                history = read_json(paths["unliked_history"], [])
                if not isinstance(history, list):
                    history = []
                history.append({"time": now_text(), "songs": ok_rows})
                write_json(paths["unliked_history"], history)
            append_operation_log(self.state.data_dir, platform, "取消喜欢",
                                 {"requested": len(selected), "ok": len(ok_rows), "failed": len(failed),
                                  "backup": str(backup)})
            self._set_busy(False, f"已取消喜欢 {len(ok_rows)} 首" + (f"，失败 {len(failed)} 首" if failed else ""))
            self.refresh_data()
            _risk_banner_state(self)
            if _notify_risk_if_blocked(self, provider, res):
                return
            if failed:
                details = "\n".join(f"• {x.get('歌名', '')} — {x.get('歌手', '')}：{x.get('原因', '')}" for x in failed[:5])
                QMessageBox.warning(self, "部分歌曲未取消喜欢", f"成功 {len(ok_rows)} 首，失败 {len(failed)} 首。\n\n" + details)

        def failed_cb(msg):
            if platform != self.platform:
                return
            self._set_busy(False, "取消喜欢失败")
            _risk_banner_state(self)
            if platform == "netease" and provider.in_cooldown():
                _show_risk_details_for(self, provider, msg)
            else:
                QMessageBox.warning(self, "取消喜欢失败", msg)

        run_task(self, work, done, failed_cb)

    def _relike(self) -> None:
        if self._busy:
            return
        rows = self._unliked_all()
        if not rows:
            QMessageBox.information(self, "没有可恢复的歌曲", "还没有通过本软件取消过喜欢的歌曲记录。")
            return
        dlg = ReLikeDialog(rows, self)
        if not dlg.exec():
            return
        selected = dlg.selected_rows()
        if not selected:
            return
        if QMessageBox.question(
            self, "重新喜欢",
            f"将把 {len(selected)} 首歌重新加入「我喜欢的音乐」。确认继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        platform = self.platform
        provider = self.state.platform(platform)
        self._set_busy(True, f"正在重新喜欢 {len(selected)} 首…")

        def work(log):
            return provider.like_tracks(selected, progress=log)

        def done(res):
            if platform != self.platform:
                return
            failed = res.get("failed") or []
            failed_ta = {(x.get("歌名", ""), x.get("歌手", "")) for x in failed}
            ok_rows = [dict(r) for r in selected if (r.get("歌名", ""), r.get("歌手", "")) not in failed_ta]
            for r in ok_rows:
                r.pop("_unliked_at", None)
            if ok_rows:
                paths = self.state.paths(platform)
                liked = read_csv(paths["liked"])
                existing = {song_key(r) for r in liked}
                for r in ok_rows:
                    if song_key(r) not in existing:
                        liked.append({k: str(r.get(k, "") or "") for k in SONG_FIELDS})
                write_csv(paths["liked"], liked, SONG_FIELDS)
                classified = read_csv(paths["classified"])
                if classified:
                    ckeys = {song_key(r) for r in classified}
                    fields = prepare_classified_fields(classified)
                    for r in ok_rows:
                        if song_key(r) not in ckeys:
                            classified.append({k: str(r.get(k, "") or "") for k in fields})
                    write_csv(paths["classified"], classified, fields)
            append_operation_log(self.state.data_dir, platform, "重新喜欢",
                                 {"requested": len(selected), "ok": len(ok_rows), "failed": len(failed)})
            self._set_busy(False, f"已重新喜欢 {len(ok_rows)} 首" + (f"，失败 {len(failed)} 首" if failed else ""))
            self.refresh_data()
            _risk_banner_state(self)
            if _notify_risk_if_blocked(self, provider, res):
                return
            if failed:
                details = "\n".join(f"• {x.get('歌名', '')} — {x.get('歌手', '')}：{x.get('原因', '')}" for x in failed[:5])
                QMessageBox.warning(self, "部分歌曲未重新喜欢", f"成功 {len(ok_rows)} 首，失败 {len(failed)} 首。\n\n" + details)

        def failed_cb(msg):
            if platform != self.platform:
                return
            self._set_busy(False, "重新喜欢失败")
            _risk_banner_state(self)
            if platform == "netease" and provider.in_cooldown():
                _show_risk_details_for(self, provider, msg)
            else:
                QMessageBox.warning(self, "重新喜欢失败", msg)

        run_task(self, work, done, failed_cb)


# =========================================================================
# 分类与命名
# =========================================================================
class TaxonomyPage(QWidget):
    taxonomy_changed = Signal()
    navigate_requested = Signal(str)

    def __init__(self, state, platform: str = "qq", parent=None):
        super().__init__(parent)
        self.setObjectName("pageRoot")
        self.state = state
        self.platform = platform
        self._tasks = set()
        self.taxonomy: list[dict] = default_taxonomy()
        self._saved_taxonomy: list[dict] = default_taxonomy()
        self.rows: list[dict] = []
        self._dirty = False
        self._undo_stack: list[tuple[list[dict], list[str]]] = []
        self._change_log: list[str] = []
        self._inline_edit = None
        self._inline_item = None
        self._preview_filter: tuple[str, str] | None = None
        self._build()
        self.reload()

    def _build(self) -> None:
        root = vbox(self, (24, 10, 24, 16), 10)
        root.addLayout(page_header("分类与命名", "「大类 → 小类」两级词库；只是筛选用的分类，不会自动创建歌单，所有名称都可以自定义。"))

        self.sync_banner = QFrame()
        self.sync_banner.setObjectName("banner")
        sb = hbox(self.sync_banner, (14, 10, 14, 10), 10)
        self.sync_banner_label = make_label(
            "检测到旧版分类树（含已下线的「喊麦」或缺少「另类 / 地下说唱」）。同步会先备份，保留你的自定义改名。",
            "muted", wrap=True)
        sb.addWidget(self.sync_banner_label, 1)
        self.sync_v3_btn = primary_button("同步到 v3（先备份）")
        self.sync_v3_btn.clicked.connect(lambda: self._sync_v3())
        sb.addWidget(self.sync_v3_btn)
        self.sync_later_btn = ghost_button("暂不")
        self.sync_later_btn.clicked.connect(lambda: self.sync_banner.setVisible(False))
        sb.addWidget(self.sync_later_btn)
        self.sync_banner.setVisible(False)
        root.addWidget(self.sync_banner)

        bar = hbox()
        self.add_big_btn = secondary_button("新增大类")
        theme.apply_button_icon(self.add_big_btn, "plus", theme.TEXT, 16)
        self.add_big_btn.clicked.connect(lambda: self._add_big())
        self.add_small_btn = secondary_button("新增小类")
        theme.apply_button_icon(self.add_small_btn, "plus", theme.TEXT, 16)
        self.add_small_btn.clicked.connect(lambda: self._add_small())
        self.rename_btn = secondary_button("重命名")
        theme.apply_button_icon(self.rename_btn, "edit", theme.TEXT, 16)
        self.rename_btn.clicked.connect(lambda: self._rename())
        self.delete_btn = secondary_button("删除")
        theme.apply_button_icon(self.delete_btn, "trash", theme.DANGER, 16)
        self.delete_btn.setStyleSheet(f"color: {theme.DANGER};")
        self.delete_btn.clicked.connect(lambda: self._delete())
        self.undo_btn = ghost_button("撤销")
        self.undo_btn.clicked.connect(self._undo)
        self.undo_btn.setEnabled(False)
        self.discard_btn = ghost_button("放弃更改")
        self.discard_btn.clicked.connect(self._discard_changes)
        self.discard_btn.setEnabled(False)
        self.more_btn = ghost_button("更多")
        more_menu = QMenu(self)
        self.reset_btn = more_menu.addAction("恢复默认词库…")
        self.reset_btn.triggered.connect(lambda _=False: self._reset_default())
        self.more_btn.setMenu(more_menu)
        self.save_btn = primary_button("保存并应用")
        self.save_btn.clicked.connect(lambda: self._save())
        self.dirty_label = make_label("", "warningText")
        for b in (self.add_big_btn, self.add_small_btn, self.rename_btn, self.delete_btn,
                  self.undo_btn, self.discard_btn):
            bar.addWidget(b)
        bar.addWidget(self.more_btn)
        bar.addStretch(1)
        bar.addWidget(self.dirty_label)
        bar.addWidget(self.save_btn)
        root.addLayout(bar)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(12)
        splitter.setChildrenCollapsible(False)
        left = make_card()
        left.setMinimumWidth(380)
        ll = vbox(left, (14, 12, 14, 12), 8)
        ll.addWidget(make_label("分类树", "cardTitle"))
        ll.addWidget(make_label(
            "双击行内重命名；右键可新增小类、上移/下移或删除。兜底分组「其他 / 未分类」与「待定」固定在末尾，不能改名或删除。",
            "tinyMuted", wrap=True))
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("taxSearch")
        self.search_edit.setPlaceholderText("搜索大类或小类…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._on_search_changed)
        ll.addWidget(self.search_edit)
        self.search_hint = make_label("没有匹配的分类，请调整关键词。", "muted")
        self.search_hint.setVisible(False)
        ll.addWidget(self.search_hint)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(20)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_tree_menu)
        install_auto_hide_scrollbar(self.tree)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        ll.addWidget(self.tree, 1)
        splitter.addWidget(left)

        right = make_card()
        rl = vbox(right, (18, 14, 18, 14), 8)
        rl.addWidget(make_label("当前分布", "cardTitle"))
        self.overview_caption = make_label("", "muted")
        rl.addWidget(self.overview_caption)

        self.preview_panel = QFrame()
        self.preview_panel.setObjectName("softCard")
        pl = vbox(self.preview_panel, (12, 8, 12, 10), 6)
        ph = hbox()
        self.preview_label = make_label("", "cardTitle")
        ph.addWidget(self.preview_label, 1)
        self.preview_close_btn = ghost_button("关闭")
        self.preview_close_btn.clicked.connect(lambda: self._close_preview())
        ph.addWidget(self.preview_close_btn)
        pl.addLayout(ph)
        self.preview_list = QListWidget()
        self.preview_list.setMaximumHeight(170)
        self.preview_list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        install_auto_hide_scrollbar(self.preview_list)
        pl.addWidget(self.preview_list)
        self.preview_panel.setVisible(False)
        rl.addWidget(self.preview_panel)

        scroll = QScrollArea()
        install_auto_hide_scrollbar(scroll)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.overview_holder = QWidget()
        self.overview_holder.setObjectName("pageRoot")
        self.overview_layout = vbox(self.overview_holder, (0, 0, 6, 6), 10)
        scroll.setWidget(self.overview_holder)
        self.overview_scroll = scroll
        rl.addWidget(scroll, 1)
        splitter.addWidget(right)
        splitter.setSizes([470, 520])
        root.addWidget(splitter, 1)
        self.status_label = make_label("", "muted")
        root.addWidget(self.status_label)

    def set_platform(self, platform: str) -> None:
        self.platform = platform
        self.reload()

    def on_show(self) -> None:
        if not self._dirty:
            self.reload()

    def reload(self) -> None:
        self.taxonomy = copy.deepcopy(self.state.get_taxonomy())
        if not isinstance(self.taxonomy, list):
            self.taxonomy = default_taxonomy()
        self._saved_taxonomy = copy.deepcopy(self.taxonomy)
        self._dirty = False
        self._undo_stack = []
        self._change_log = []
        self._cancel_inline_rename()
        self._preview_filter = None
        if hasattr(self, "preview_panel"):
            self.preview_panel.setVisible(False)
        data = self.state.get_songs(self.platform)
        self.rows = list(data.get("rows") or [])
        if hasattr(self, "sync_banner"):
            self.sync_banner.setVisible(bool(data.get("taxonomy_needs_sync")))
        self._populate()

    def _counts(self) -> tuple[dict[str, int], dict[str, int]]:
        big_counts: dict[str, int] = {}
        small_counts: dict[str, int] = {}
        for r in self.rows:
            big, small = resolve_row_taxonomy(r, self.taxonomy)
            if not big:
                continue
            big_counts[big] = big_counts.get(big, 0) + 1
            if small:
                small_counts[small] = small_counts.get(small, 0) + 1
        return big_counts, small_counts

    def _on_search_changed(self, _text: str = "") -> None:
        self._populate()

    def _populate(self) -> None:
        big_counts, small_counts = self._counts()
        query = self.search_edit.text().strip().casefold() if hasattr(self, "search_edit") else ""
        selected = self._selected() if hasattr(self, "tree") else None
        selected_key = tuple(selected) if selected else None
        selected_item = None
        matched_any = False
        self.tree.blockSignals(True)
        self.tree.clear()
        for big in self.taxonomy:
            big_name = str(big.get("name") or "")
            children = list(big.get("children") or [])
            if query:
                big_match = query in big_name.casefold()
                child_matches = [c for c in children if query in str(c).casefold()]
                show_big = big_match or bool(child_matches)
                show_children = children if big_match else child_matches
            else:
                show_big = True
                show_children = children
            if not show_big:
                continue
            matched_any = True
            top = QTreeWidgetItem([f"{big_name}    {big_counts.get(big_name, 0)} 首"])
            # 分类树只做选择/行内编辑，不是勾选清单；去掉默认的 ItemIsUserCheckable，
            # 避免 Windows 样式在行首画出一个无字的空勾选框。
            top.setFlags(top.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            font = top.font(0)
            font.setWeight(QFont.Weight.DemiBold)
            top.setFont(0, font)
            top.setData(0, Qt.ItemDataRole.UserRole, ("big", big_name))
            if selected_key == ("big", big_name):
                selected_item = top
            for small in show_children:
                child = QTreeWidgetItem([f"{small}    {small_counts.get(small, 0)} 首"])
                child.setFlags(child.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
                child.setData(0, Qt.ItemDataRole.UserRole, ("small", big_name, small))
                top.addChild(child)
                if selected_key == ("small", big_name, small):
                    selected_item = child
            self.tree.addTopLevelItem(top)
            top.setExpanded(True)
        if selected_item is not None:
            self.tree.setCurrentItem(selected_item)
        self.tree.blockSignals(False)
        if hasattr(self, "search_hint"):
            self.search_hint.setVisible(bool(query) and not matched_any)
        if hasattr(self, "dirty_label"):
            if self._dirty:
                n = len(self._change_log)
                self.dirty_label.setText(f"有未保存修改（{n} 项）" if n else "有未保存修改")
            else:
                self.dirty_label.setText("")
            self.save_btn.setEnabled(self._dirty)
            self.discard_btn.setEnabled(self._dirty)
            self.undo_btn.setEnabled(bool(self._undo_stack))
        self._render_overview()
        self.status_label.setText(
            f"共 {len(self.taxonomy)} 个大类、{sum(len(b.get('children') or []) for b in self.taxonomy)} 个小类；"
            f"当前歌曲 {len(self.rows)} 首。" + ("（当前为搜索结果）" if query else "")
        )

    def _render_overview(self) -> None:
        while self.overview_layout.count():
            item = self.overview_layout.takeAt(0)
            w = item.widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        counts = count_taxonomy(self.rows)
        if not counts:
            self.overview_layout.addWidget(make_label(
                "还没有歌曲分类数据。先到「开始整理」同步并分类，这里会按大类 / 小类显示分布。", "muted", wrap=True))
            go_btn = primary_button("去开始整理")
            go_btn.clicked.connect(lambda: self.navigate_requested.emit("wizard"))
            self.overview_layout.addWidget(go_btn)
            self.overview_layout.addStretch(1)
            self.overview_caption.setText("")
            if hasattr(self, "preview_panel"):
                self.preview_panel.setVisible(False)
            return
        self.overview_caption.setText("按当前平台歌曲数据实时统计；点击小类可预览匹配歌曲，修改词库并保存后会重新映射。")
        for entry in counts:
            card = QFrame()
            card.setObjectName("softCard")
            l = vbox(card, (14, 10, 14, 10), 4)
            row = hbox()
            row.addWidget(make_label(entry["big"], "cardTitle"), 1)
            total = make_label(f"{entry['total']} 首", "accentText")
            row.addWidget(total)
            l.addLayout(row)
            children = entry.get("children") or []
            if not children:
                l.addWidget(make_label("该大类下暂无歌曲分布。", "muted", wrap=True))
            for c in children:
                bit = f"{c['small']}    {c['count']} 首"
                primary = int(c.get("primary", c["count"]) or 0)
                if primary and primary != int(c["count"]):
                    bit += f"（主 {primary}）"
                review = int(c.get("review", 0) or 0)
                if review:
                    bit += f" · 待复核 {review}"
                btn = QPushButton(bit)
                btn.setObjectName("taxPreviewBtn")
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setToolTip("点击预览该小类下的歌曲")
                btn.setAccessibleName(f"预览 {entry['big']} / {c['small']} 的歌曲")
                btn.clicked.connect(
                    lambda _=False, b=entry["big"], s=c["small"]: self._show_songs_preview(b, s))
                l.addWidget(btn)
            self.overview_layout.addWidget(card)
        self.overview_layout.addStretch(1)
        if self._preview_filter:
            self._refresh_preview_list()

    def _show_songs_preview(self, big: str, small: str) -> None:
        self._preview_filter = (big, small)
        self._refresh_preview_list()

    def _refresh_preview_list(self) -> None:
        if not self._preview_filter or not hasattr(self, "preview_list"):
            return
        big, small = self._preview_filter
        rows = [r for r in self.rows if resolve_row_taxonomy(r, self.taxonomy) == (big, small)]
        self.preview_list.clear()
        for r in rows[:50]:
            title = str(r.get("歌名") or r.get("标题") or "未知歌曲").strip()
            artist = str(r.get("歌手") or r.get("艺人") or "").strip()
            album = str(r.get("专辑") or "").strip()
            line = title
            if artist:
                line += f" — {artist}"
            if album:
                line += f" · {album}"
            self.preview_list.addItem(line)
        if not rows:
            self.preview_list.addItem("该分类下暂无歌曲")
        suffix = "（显示前 50 首）" if len(rows) > 50 else ""
        self.preview_label.setText(f"「{big} / {small}」共 {len(rows)} 首{suffix}")
        self.preview_panel.setVisible(True)

    def _close_preview(self) -> None:
        self._preview_filter = None
        if hasattr(self, "preview_panel"):
            self.preview_panel.setVisible(False)

    def _sync_v3(self) -> None:
        try:
            res = self.state.sync_taxonomy_v3()
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "同步失败", str(e))
            return
        self.reload()
        migrated = int(res.get("migrated", 0) or 0) if isinstance(res, dict) else 0
        Toast.show_message(self, "分类树已同步到 v3" + (f"，迁移 {migrated} 首歌" if migrated else ""), "success")

    def _selected(self):
        item = self.tree.currentItem()
        return item.data(0, Qt.ItemDataRole.UserRole) if item else None

    # ---------- 未保存状态 / 撤销 / 离开拦截 ----------
    def _push_undo(self) -> None:
        self._undo_stack.append((copy.deepcopy(self.taxonomy), list(self._change_log)))
        if len(self._undo_stack) > 30:
            self._undo_stack.pop(0)

    def _commit_change(self, label: str) -> None:
        self._change_log.append(label)
        self._dirty = self.taxonomy != self._saved_taxonomy
        self._populate()

    def _undo(self, _checked: bool = False) -> None:
        if not self._undo_stack:
            return
        tax, log = self._undo_stack.pop()
        self.taxonomy = copy.deepcopy(tax)
        self._change_log = list(log)
        self._dirty = self.taxonomy != self._saved_taxonomy
        self._populate()
        self.status_label.setText("已撤销上一步词库修改。")
        Toast.show_message(self, "已撤销上一步修改", "info")

    def _discard_changes(self, _checked: bool = False) -> None:
        if not self._dirty and not self._undo_stack:
            return
        self.taxonomy = copy.deepcopy(self._saved_taxonomy)
        self._undo_stack = []
        self._change_log = []
        self._dirty = False
        self._close_preview()
        self._populate()
        self.status_label.setText("已放弃未保存修改，恢复为上次保存的词库。")
        Toast.show_message(self, "已放弃未保存修改", "info")

    def _impact_stats(self) -> tuple[int, int]:
        changed = 0
        to_pending = 0
        for r in self.rows:
            old_big = str(r.get("大类") or "").strip()
            old_small = str(r.get("小类") or "").strip()
            new_big, new_small = resolve_row_taxonomy(r, self.taxonomy)
            if (new_big, new_small) != (old_big, old_small):
                changed += 1
            if new_small == UNCLASSIFIED_SMALL and old_small != UNCLASSIFIED_SMALL:
                to_pending += 1
        return changed, to_pending

    def _confirm_save(self, parent=None) -> bool:
        changed, to_pending = self._impact_stats()
        lines: list[str] = []
        if self._change_log:
            lines.append("本次词库修改：")
            for entry in self._change_log[:10]:
                lines.append(f"  • {entry}")
            if len(self._change_log) > 10:
                lines.append(f"  …另有 {len(self._change_log) - 10} 项")
        else:
            lines.append("词库将按当前内容保存。")
        lines.append("")
        lines.append(f"保存后会重新映射当前平台 {len(self.rows)} 首歌曲，预计 {changed} 首的分类会变化。")
        if to_pending:
            lines.append(f"其中 {to_pending} 首会落入「{UNCLASSIFIED_SMALL}」，需要之后重新分类。")
        lines.append("确认保存并应用？")
        box = QMessageBox(parent or self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("保存前确认")
        box.setText("\n".join(lines))
        save_btn = box.addButton("保存并应用", QMessageBox.ButtonRole.AcceptRole)
        cancel_btn = box.addButton("继续编辑", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel_btn)
        box.exec()
        return box.clickedButton() is save_btn

    def confirm_leave(self, parent=None) -> bool:
        if not self._dirty:
            return True
        box = QMessageBox(parent or self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("有未保存的分类修改")
        box.setText("分类词库还有未保存的修改。离开前要保存并应用吗？")
        save_btn = box.addButton("保存并应用", QMessageBox.ButtonRole.AcceptRole)
        discard_btn = box.addButton("放弃修改", QMessageBox.ButtonRole.DestructiveRole)
        cancel_btn = box.addButton("继续编辑", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel_btn)
        box.exec()
        clicked = box.clickedButton()
        if clicked is save_btn:
            return bool(self._save(silent=True, confirm=True, parent=parent))
        if clicked is discard_btn:
            self._discard_changes()
            return True
        return False

    # ---------- 行内重命名 ----------
    def _cancel_inline_rename(self) -> None:
        edit = getattr(self, "_inline_edit", None)
        if edit is not None:
            self._inline_edit = None
            self._inline_item = None
            try:
                edit.hide()
                edit.deleteLater()
            except Exception:
                pass

    def _on_item_double_clicked(self, item, _column: int = 0) -> None:
        self._start_inline_rename(item)

    def _start_inline_rename(self, item) -> None:
        if item is None:
            QMessageBox.information(self, "先选择分类", "请先在左侧选择一个要重命名的大类或小类。")
            return
        sel = item.data(0, Qt.ItemDataRole.UserRole)
        if not sel:
            return
        if sel[0] == "big":
            old = sel[1]
            if old == UNCLASSIFIED_BIG:
                Toast.show_message(self, "「其他 / 未分类」是兜底大类，不能改名", "warning")
                return
        else:
            old = sel[2]
            if old == UNCLASSIFIED_SMALL:
                Toast.show_message(self, "「待定」是兜底小类，不能改名", "warning")
                return
        self._cancel_inline_rename()
        rect = self.tree.visualItemRect(item)
        if rect.isEmpty():
            return
        edit = QLineEdit(self.tree.viewport())
        edit.setObjectName("taxInlineEdit")
        edit.setText(str(old))
        edit.setGeometry(rect.adjusted(4, 0, -4, 0))
        edit.installEventFilter(self)
        edit.returnPressed.connect(lambda: self._finish_inline_rename(edit, commit=True))
        edit.editingFinished.connect(lambda: self._finish_inline_rename(edit, commit=True))
        self._inline_edit = edit
        self._inline_item = item
        edit.show()
        edit.setFocus(Qt.FocusReason.MouseFocusReason)
        edit.selectAll()

    def _finish_inline_rename(self, edit, commit: bool = True) -> None:
        if getattr(self, "_inline_edit", None) is not edit:
            return
        item = self._inline_item
        text = edit.text().strip()
        self._inline_edit = None
        self._inline_item = None
        try:
            edit.hide()
            edit.deleteLater()
        except Exception:
            pass
        if not commit or item is None:
            return
        sel = item.data(0, Qt.ItemDataRole.UserRole)
        if not sel:
            return
        old = sel[1] if sel[0] == "big" else sel[2]
        if not text or text == old:
            return
        self._rename_target(sel, text)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is getattr(self, "_inline_edit", None) and event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape:
                self._finish_inline_rename(obj, commit=False)
                return True
        return super().eventFilter(obj, event)

    def _rename_target(self, sel, new_name: str) -> None:
        self._push_undo()
        try:
            if sel[0] == "big":
                old = sel[1]
                new_tax = taxonomy_mod.rename_big(self.taxonomy, old, new_name)
                label = f"重命名大类：「{old}」→「{new_name}」"
            else:
                _, big, old = sel
                new_tax = taxonomy_mod.rename_small(self.taxonomy, big, old, new_name)
                label = f"重命名小类：「{big} / {old}」→「{new_name}」"
        except Exception as e:  # noqa: BLE001
            if self._undo_stack:
                self._undo_stack.pop()
            QMessageBox.warning(self, "无法重命名", str(e))
            self._populate()
            return
        if self._preview_filter:
            fb, fs = self._preview_filter
            if sel[0] == "big" and fb == sel[1]:
                self._preview_filter = (new_name, fs)
            elif sel[0] == "small" and fb == sel[1] and fs == sel[2]:
                self._preview_filter = (fb, new_name)
        self.taxonomy = new_tax
        self._commit_change(label)

    # ---------- 增删改与排序 ----------
    def _add_big(self, _checked: bool = False) -> None:
        name, ok = QInputDialog.getText(self, "新增大类", "新大类名称：")
        if not ok:
            return
        try:
            new_tax = taxonomy_mod.add_big(self.taxonomy, name)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "无法新增大类", str(e))
            return
        self._push_undo()
        self.taxonomy = new_tax
        self._commit_change(f"新增大类：「{str(name).strip()}」")

    def _add_small(self, _checked: bool = False) -> None:
        sel = self._selected()
        if not sel:
            QMessageBox.information(self, "先选择大类", "请先在左侧选中一个大类（或它下面的小类），再新增小类。")
            return
        big_name = sel[1]
        name, ok = QInputDialog.getText(self, "新增小类", f"在「{big_name}」下新增小类：")
        if not ok:
            return
        try:
            new_tax = taxonomy_mod.add_small(self.taxonomy, big_name, name)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "无法新增小类", str(e))
            return
        self._push_undo()
        self.taxonomy = new_tax
        self._commit_change(f"新增小类：「{big_name} / {str(name).strip()}」")

    def _rename(self, _checked: bool = False) -> None:
        item = self.tree.currentItem()
        if item is None:
            QMessageBox.information(self, "先选择分类", "请先在左侧选择一个要重命名的大类或小类。")
            return
        self._start_inline_rename(item)

    def _delete(self, _checked: bool = False) -> None:
        sel = self._selected()
        if not sel:
            QMessageBox.information(self, "先选择分类", "请先在左侧选择要删除的大类或小类。")
            return
        if sel[0] == "big":
            name = sel[1]
            if name == UNCLASSIFIED_BIG:
                Toast.show_message(self, "「其他 / 未分类」是兜底分组，不能删除", "warning")
                return
            target = next((b for b in self.taxonomy if b["name"] == name), None)
            child_count = len(target.get("children") or []) if target else 0
            if QMessageBox.question(
                self, "删除大类",
                f"删除大类「{name}」会同时移除它下面的 {child_count} 个小类。\n"
                "已归入这些分类的歌曲在保存后会重新映射到其他分类或「待定」。\n确认删除？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            self._push_undo()
            try:
                new_tax = taxonomy_mod.delete_big(self.taxonomy, name)
            except Exception as e:  # noqa: BLE001
                self._undo_stack.pop()
                QMessageBox.warning(self, "无法删除", str(e))
                return
            label = f"删除大类：「{name}」（含 {child_count} 个小类）"
        else:
            _, big, name = sel
            if name == UNCLASSIFIED_SMALL:
                Toast.show_message(self, "「待定」是兜底小类，不能删除", "warning")
                return
            if QMessageBox.question(
                self, "删除小类",
                f"删除小类「{name}」（属于「{big}」）？保存后，原来归入它的歌曲会重新映射。",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            self._push_undo()
            try:
                new_tax = taxonomy_mod.delete_small(self.taxonomy, big, name)
            except Exception as e:  # noqa: BLE001
                self._undo_stack.pop()
                QMessageBox.warning(self, "无法删除", str(e))
                return
            label = f"删除小类：「{big} / {name}」"
        self.taxonomy = new_tax
        self._commit_change(label)

    def _move_selected(self, delta: int) -> None:
        sel = self._selected()
        if not sel:
            return
        if sel[0] == "big":
            name = sel[1]
            if name == UNCLASSIFIED_BIG:
                Toast.show_message(self, "兜底大类固定在末尾，不能移动", "warning")
                return
            idx = next((i for i, b in enumerate(self.taxonomy) if b["name"] == name), -1)
            target = idx + int(delta)
            if idx < 0 or target < 0 or target >= len(self.taxonomy):
                return
            if self.taxonomy[target]["name"] == UNCLASSIFIED_BIG:
                return
            self._push_undo()
            self.taxonomy[idx], self.taxonomy[target] = self.taxonomy[target], self.taxonomy[idx]
            self._commit_change(f"{'上移' if delta < 0 else '下移'}大类：「{name}」")
        else:
            _, big, small = sel
            if small == UNCLASSIFIED_SMALL:
                Toast.show_message(self, "兜底小类「待定」固定在末尾，不能移动", "warning")
                return
            target_big = next((b for b in self.taxonomy if b["name"] == big), None)
            if target_big is None:
                return
            children = target_big.get("children") or []
            idx = children.index(small) if small in children else -1
            target = idx + int(delta)
            if idx < 0 or target < 0 or target >= len(children) or children[target] == UNCLASSIFIED_SMALL:
                return
            self._push_undo()
            children[idx], children[target] = children[target], children[idx]
            self._commit_change(f"{'上移' if delta < 0 else '下移'}小类：「{big} / {small}」")

    def _show_tree_menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        if item is not None:
            self.tree.setCurrentItem(item)
        sel = item.data(0, Qt.ItemDataRole.UserRole) if item is not None else None
        menu = QMenu(self)
        menu.addAction("新增大类…", lambda: self._add_big())
        if sel is not None:
            menu.addSeparator()
            if sel[0] == "big":
                big = sel[1]
                menu.addAction("新增小类…", lambda: self._add_small())
                if big != UNCLASSIFIED_BIG:
                    menu.addAction("重命名…", lambda: self._rename())
                    menu.addAction("上移", lambda: self._move_selected(-1))
                    menu.addAction("下移", lambda: self._move_selected(1))
                    menu.addAction("删除…", lambda: self._delete())
            else:
                _, big, small = sel
                menu.addAction("新增小类…", lambda: self._add_small())
                if small != UNCLASSIFIED_SMALL:
                    menu.addAction("重命名…", lambda: self._rename())
                    menu.addAction("上移", lambda: self._move_selected(-1))
                    menu.addAction("下移", lambda: self._move_selected(1))
                    menu.addAction("删除…", lambda: self._delete())
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _reset_default(self) -> None:
        if QMessageBox.question(
            self, "恢复默认词库",
            "恢复默认的 9 个大类 / 33 个小类？你自定义的大类、小类名称会被覆盖；可用「撤销」找回，点击「保存并应用」后才会生效。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self._push_undo()
        self.taxonomy = default_taxonomy()
        self._commit_change("恢复默认词库")

    def _save(self, silent: bool = False, confirm: bool = True, parent=None):
        if not self._dirty:
            if not silent:
                Toast.show_message(self, "没有需要保存的修改", "info")
            return True
        if confirm and not self._confirm_save(parent):
            return False
        old_rows = list(self.rows)
        try:
            self.taxonomy = self.state.save_taxonomy(self.taxonomy)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "保存失败", str(e))
            return False
        self._saved_taxonomy = copy.deepcopy(self.taxonomy)
        self._dirty = False
        self._undo_stack = []
        self._change_log = []
        data = self.state.get_songs(self.platform)
        self.rows = list(data.get("rows") or [])
        self.taxonomy = copy.deepcopy(self.state.get_taxonomy())
        self._saved_taxonomy = copy.deepcopy(self.taxonomy)
        self._populate()
        self.status_label.setText("已保存分类词库，并重新映射了现有歌曲。筛选方案在预览时会按新词库匹配。")
        self.taxonomy_changed.emit()
        append_operation_log(self.state.data_dir, self.platform, "更新分类词库",
                             {"big": len(self.taxonomy),
                              "small": sum(len(b.get("children") or []) for b in self.taxonomy)})
        if not silent:
            Toast.show_message(self, "分类词库已保存并应用", "success")
        _ = old_rows
        return True


# =========================================================================
# 设置
# =========================================================================
class SettingsPage(QWidget):
    def __init__(self, state, platform: str = "qq", parent=None):
        super().__init__(parent)
        self.setObjectName("pageRoot")
        self.state = state
        self.platform = platform
        self._build()

    def _build(self) -> None:
        root = vbox(self, (24, 12, 24, 16), 12)
        root.addLayout(page_header("设置", "数据目录、外观与动效、账号与 LLM 兜底；所有改动只保存在本机。"))
        scroll = QScrollArea()
        install_auto_hide_scrollbar(scroll)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        holder = QWidget()
        holder.setObjectName("pageRoot")
        layout = vbox(holder, (0, 0, 6, 12), 14)

        def make_section(title: str, desc: str = "") -> tuple[QFrame, QVBoxLayout]:
            frame = QFrame()
            frame.setObjectName("settingsSection")
            lay = vbox(frame, (20, 16, 20, 16), 6)
            lay.addWidget(make_label(title, "settingsSectionTitle"))
            if desc:
                lay.addWidget(make_label(desc, "muted", wrap=True))
            return frame, lay

        def add_divider(lay: QVBoxLayout) -> None:
            line = QFrame()
            line.setObjectName("settingsDivider")
            line.setFixedHeight(1)
            lay.addWidget(line)

        def add_row(lay: QVBoxLayout, label_text: str, desc_text: str, control, control_width: int = 0) -> None:
            row = QFrame()
            row.setObjectName("settingsRow")
            rl = hbox(row, (2, 6, 2, 6), 16)
            text_box = QVBoxLayout()
            text_box.setContentsMargins(0, 0, 0, 0)
            text_box.setSpacing(2)
            text_box.addWidget(make_label(label_text, "rowLabel"))
            if desc_text:
                text_box.addWidget(make_label(desc_text, "rowDesc", wrap=True))
            rl.addLayout(text_box, 1)
            if control_width:
                control.setFixedWidth(control_width)
            rl.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
            lay.addWidget(row)

        def add_action_row(lay: QVBoxLayout, widgets: list, hint: str = "") -> None:
            row = QFrame()
            row.setObjectName("settingsRow")
            rl = hbox(row, (2, 6, 2, 6), 10)
            for w in widgets:
                rl.addWidget(w)
            if hint:
                lbl = make_label(hint, "rowDesc")
                rl.addWidget(lbl)
            rl.addStretch(1)
            lay.addWidget(row)

        # 数据与版本
        card, cl = make_section("数据与版本")
        self.data_dir_label = make_label("", "rowDesc", wrap=True)
        self.data_dir_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        cl.addWidget(self.data_dir_label)
        cl.addWidget(make_label(
            f"MusicSorter {__version__} · PySide6 桌面应用 · 界面为原生控件，网易云登录使用内嵌官方网页窗口（不依赖系统 WebView2）",
            "tinyMuted", wrap=True))
        add_divider(cl)
        open_dir_btn = secondary_button("打开数据目录")
        theme.apply_button_icon(open_dir_btn, "external-link", theme.TEXT, 16)
        open_dir_btn.clicked.connect(self._open_data_dir)
        transfer_btn = secondary_button("跨平台歌单搬家")
        theme.apply_button_icon(transfer_btn, "shuffle", theme.TEXT, 16)
        transfer_btn.clicked.connect(self._open_transfer)
        repo_btn = ghost_button("打开 GitHub 仓库")
        repo_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://github.com/XMLRXXX/music-playlist-sorter")))
        add_action_row(cl, [open_dir_btn, transfer_btn, repo_btn])
        layout.addWidget(card)

        # 外观与动效
        anim_card, ac = make_section("外观与动效", "默认跟随系统深浅色；切换后立即生效，偏好只保存在本机。")
        self.theme_combo = QComboBox()
        self.theme_combo.addItem("跟随系统", "system")
        self.theme_combo.addItem("浅色", "light")
        self.theme_combo.addItem("深色", "dark")
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        self.theme_status = make_label("", "rowDesc")
        theme_ctrl = QWidget()
        tl = hbox(theme_ctrl, (0, 0, 0, 0), 10)
        tl.addWidget(self.theme_status)
        tl.addWidget(self.theme_combo)
        add_row(ac, "外观主题", "浅色、深色，或跟随 Windows 系统设置自动切换。", theme_ctrl)
        add_divider(ac)
        self.reduce_motion_check = CleanCheckBox("减少动效")
        self.reduce_motion_check.toggled.connect(self._on_reduce_motion_toggled)
        self.motion_status = make_label("", "rowDesc")
        motion_ctrl = QWidget()
        ml = hbox(motion_ctrl, (0, 0, 0, 0), 10)
        ml.addWidget(self.motion_status)
        ml.addWidget(self.reduce_motion_check)
        add_row(ac, "动效", "关闭按钮涟漪、分段控件滑动等轻动效，低配设备建议开启。", motion_ctrl)
        add_divider(ac)
        self.ui_scale_combo = QComboBox()
        self.ui_scale_combo.addItem("跟随系统 DPI", "auto")
        self.ui_scale_combo.addItem("100%", "1.0")
        self.ui_scale_combo.addItem("125%", "1.25")
        self.ui_scale_combo.addItem("150%", "1.5")
        self.ui_scale_combo.currentIndexChanged.connect(self._on_ui_scale_changed)
        self.ui_scale_status = make_label("", "rowDesc")
        scale_ctrl = QWidget()
        sl = hbox(scale_ctrl, (0, 0, 0, 0), 10)
        sl.addWidget(self.ui_scale_status)
        sl.addWidget(self.ui_scale_combo)
        add_row(ac, "界面缩放", "重启后生效；支持 100% / 125% / 150% 或跟随系统 DPI。", scale_ctrl)
        layout.addWidget(anim_card)

        # 桌面歌词浮窗外观
        lyrics_card, lyc = make_section(
            "桌面歌词",
            "调整悬浮歌词的配色、透明度、圆角、边框、宽度、字号与自动隐藏；保存后立即生效并用于下次启动。",
        )
        self.lyrics_settings_btn = secondary_button("打开桌面歌词设置…")
        theme.apply_button_icon(self.lyrics_settings_btn, "settings", theme.TEXT, 16)
        self.lyrics_settings_btn.clicked.connect(self._open_lyrics_settings)
        add_action_row(lyc, [self.lyrics_settings_btn])
        layout.addWidget(lyrics_card)

        # QQ 音乐登录
        qq_card, qc = make_section("QQ 音乐登录")
        self.qq_login_label = make_label("", "muted", wrap=True)
        qc.addWidget(self.qq_login_label)
        add_divider(qc)
        self.qq_logout_btn = ghost_button("退出 QQ 音乐登录")
        self.qq_logout_btn.clicked.connect(self._logout_qq)
        add_action_row(qc, [self.qq_logout_btn])
        layout.addWidget(qq_card)

        # 网易云登录与风控保护
        net_card, nc = make_section("网易云登录与风控保护")
        nc.addWidget(make_label(
            "网易云登录默认使用内嵌官方网页登录窗口；若触发平台风控，软件会按平台提示暂停当前操作，"
            "不会绕过风控。本地分类、歌单方案与离线导出始终可用。", "muted", wrap=True))
        self.netease_risk_label = make_label("", "muted", wrap=True)
        nc.addWidget(self.netease_risk_label)
        add_divider(nc)
        self.clear_risk_btn = secondary_button("解除冷却…")
        self.clear_risk_btn.clicked.connect(self._clear_netease_risk)
        self.netease_logout_btn = ghost_button("退出网易云登录")
        self.netease_logout_btn.clicked.connect(self._logout_netease)
        add_action_row(nc, [self.clear_risk_btn, self.netease_logout_btn])
        layout.addWidget(net_card)

        # LLM
        llm_card, lc = make_section("待定歌曲 LLM 兜底（可选）", "不配置也能正常使用规则分类；只有规则未命中的歌曲才会在勾选 LLM 兜底时使用。密钥只保存在本机 config.json。")
        grid = hbox()
        grid.setSpacing(12)
        self.base_url_edit = QLineEdit()
        self.base_url_edit.setPlaceholderText("https://api.deepseek.com/v1")
        self.model_edit = QLineEdit()
        self.model_edit.setPlaceholderText("deepseek-chat")
        self.api_key_edit = QLineEdit()
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("可选；也可用环境变量提供")
        self.api_key_edit.setToolTip("也可用环境变量 MUSIC_SORTER_API_KEY 提供")
        for label, w in (("接口地址", self.base_url_edit), ("模型", self.model_edit), ("API Key", self.api_key_edit)):
            col = QVBoxLayout()
            col.setSpacing(4)
            col.addWidget(make_label(label, "rowDesc"))
            col.addWidget(w)
            grid.addLayout(col, 1)
        lc.addLayout(grid)
        srow = hbox()
        srow.setSpacing(10)
        self.llm_status = make_label("", "muted")
        save_btn = primary_button("保存设置")
        save_btn.clicked.connect(self._save_llm)
        srow.addWidget(self.llm_status, 1)
        srow.addWidget(save_btn)
        lc.addLayout(srow)
        layout.addWidget(llm_card)

        # 操作记录
        log_card, lg = make_section("操作记录")
        refresh_btn = ghost_button("刷新")
        refresh_btn.clicked.connect(self.refresh_logs)
        add_action_row(lg, [refresh_btn])
        self.log_table = QTableWidget()
        configure_table(self.log_table, ["时间", "平台", "操作", "结果", "详情"], stretch_col=4)
        self.log_table.setColumnWidth(0, 164)
        self.log_table.setColumnWidth(1, 90)
        self.log_table.setColumnWidth(2, 130)
        self.log_table.setColumnWidth(3, 64)
        self.log_table.verticalHeader().setDefaultSectionSize(34)
        self.log_table.setMinimumHeight(220)
        lg.addWidget(self.log_table)
        layout.addWidget(log_card)
        layout.addStretch(1)
        scroll.setWidget(holder)
        root.addWidget(scroll, 1)

    def _open_lyrics_settings(self) -> None:
        win = self.window()
        if win is not None and hasattr(win, "open_desktop_lyrics_settings"):
            win.open_desktop_lyrics_settings()

    def on_show(self) -> None:
        self.data_dir_label.setText(f"数据目录：{self.state.data_dir}")
        cfg = load_config(self.state.data_dir)
        llm = cfg.get("llm") or {}
        self.base_url_edit.setText(str(llm.get("base_url") or ""))
        self.model_edit.setText(str(llm.get("model") or ""))
        self.api_key_edit.setText(str(llm.get("api_key") or ""))
        if hasattr(self, "reduce_motion_check"):
            self.reduce_motion_check.blockSignals(True)
            self.reduce_motion_check.setChecked(bool(cfg.get("reduce_motion", False)))
            self.reduce_motion_check.blockSignals(False)
            self.motion_status.setText("当前：减少动效" if self.reduce_motion_check.isChecked() else "当前：默认轻动效")
        if hasattr(self, "theme_combo"):
            ui_cfg = cfg.get("ui") if isinstance(cfg.get("ui"), dict) else {}
            pref = str(ui_cfg.get("theme") or "system").strip().lower()
            if pref not in ("system", "light", "dark"):
                pref = "system"
            idx = self.theme_combo.findData(pref)
            if idx >= 0:
                self.theme_combo.blockSignals(True)
                self.theme_combo.setCurrentIndex(idx)
                self.theme_combo.blockSignals(False)
            self.theme_status.setText("当前：" + self.theme_combo.currentText() + ("" if pref != "system" else f"（{ '深色' if theme.current_mode() == 'dark' else '浅色' }）"))
        if hasattr(self, "ui_scale_combo"):
            ui_cfg = cfg.get("ui") if isinstance(cfg.get("ui"), dict) else {}
            val = str(ui_cfg.get("scale") or "auto")
            idx = self.ui_scale_combo.findData(val)
            if idx >= 0:
                self.ui_scale_combo.blockSignals(True)
                self.ui_scale_combo.setCurrentIndex(idx)
                self.ui_scale_combo.blockSignals(False)
            self.ui_scale_status.setText("当前：" + (self.ui_scale_combo.currentText() if val != "auto" else "跟随系统"))
        self._refresh_qq_login_ui()
        self._refresh_netease_risk_ui()
        self.refresh_logs()

    def _refresh_qq_login_ui(self) -> None:
        if not hasattr(self, "qq_login_label"):
            return
        try:
            p = self.state.platform("qq")
            logged = bool(p.has_session())
        except Exception:
            logged = False
        if logged:
            self.qq_login_label.setText(
                "本机已保存 QQ 音乐登录凭证。退出时会向 QQ 音乐注销当前设备，释放这台设备的登录名额。"
            )
            self.qq_logout_btn.setEnabled(True)
        else:
            self.qq_login_label.setText("本机尚未登录 QQ 音乐。")
            self.qq_logout_btn.setEnabled(False)

    def _logout_qq(self) -> None:
        if QMessageBox.question(
            self, "退出 QQ 音乐登录",
            "将向 QQ 音乐注销本机当前登录设备，并删除本机保存的 QQ 音乐凭证（不会影响账号里的歌单和喜欢数据）。\n"
            "注销后可释放这台设备的登录名额。确认退出？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            p = self.state.platform("qq")
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "退出失败", str(e))
            return
        self.qq_logout_btn.setEnabled(False)
        self.qq_login_label.setText("正在注销本机设备并清理本地凭证…")

        def work(_log):
            p.clear_login()
            return True

        def done(_res):
            self._refresh_qq_login_ui()
            win = self.window()
            if hasattr(win, "refresh_account_async"):
                win.refresh_account_async()
            QMessageBox.information(self, "已退出 QQ 音乐登录", "已注销本机当前登录设备，并清除本地 QQ 音乐凭证。")

        def failed(msg):
            self._refresh_qq_login_ui()
            QMessageBox.warning(self, "退出失败", msg)

        run_task(self, work, done, failed)

    def _on_theme_changed(self, _idx: int) -> None:
        pref = str(self.theme_combo.currentData() or "system")
        win = self.window()
        try:
            if win is not None and hasattr(win, "wizard") and win.wizard.is_busy():
                raise RuntimeError("busy")
        except RuntimeError:
            QMessageBox.information(self, "任务正在运行", "有任务正在进行（同步或核对），请等待完成或先停止，再切换外观。")
            idx = self.theme_combo.findData(theme.preferred_mode())
            if idx >= 0:
                self.theme_combo.blockSignals(True)
                self.theme_combo.setCurrentIndex(idx)
                self.theme_combo.blockSignals(False)
            return
        except Exception:
            pass
        cfg = load_config(self.state.data_dir)
        ui_cfg = cfg.get("ui") if isinstance(cfg.get("ui"), dict) else {}
        ui_cfg["theme"] = pref
        cfg["ui"] = ui_cfg
        try:
            save_config(cfg, self.state.data_dir)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "保存失败", str(e))
            return
        self.theme_status.setText("已切换：" + self.theme_combo.currentText())
        if win is not None and hasattr(win, "apply_theme_preference"):
            QTimer.singleShot(0, lambda p=pref: win.apply_theme_preference(p))

    def _on_ui_scale_changed(self, _idx: int) -> None:
        val = str(self.ui_scale_combo.currentData() or "auto")
        cfg = load_config(self.state.data_dir)
        ui_cfg = cfg.get("ui") if isinstance(cfg.get("ui"), dict) else {}
        ui_cfg["scale"] = val
        cfg["ui"] = ui_cfg
        try:
            save_config(cfg, self.state.data_dir)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "保存失败", str(e))
            return
        self.ui_scale_status.setText("已保存，下次重启生效：" + self.ui_scale_combo.currentText())

    def _refresh_netease_risk_ui(self) -> None:
        if not hasattr(self, "netease_risk_label"):
            return
        try:
            p = self.state.platform("netease")
            info = p.risk_info()
        except Exception:
            p, info = None, {}
        if info.get("active"):
            state = info.get("state") or {}
            until = state.get("until") or info.get("until") or "约 24 小时后"
            reason = str(info.get("reason") or state.get("reason") or "").strip()
            self.netease_risk_label.setText(
                f"当前状态：风控冷却中，截止 {until}（约剩 {float(info.get('remaining_hours') or 0):.1f} 小时）。"
                + (f"原因：{reason}" if reason else "")
            )
            self.clear_risk_btn.setEnabled(True)
            self.clear_risk_btn.setText("解除冷却…")
        else:
            logged = bool(p and p.has_session()) if p is not None else False
            self.netease_risk_label.setText(
                "当前状态：未处于风控冷却。" + ("本机已保存网易云登录会话。" if logged else "本机尚未登录网易云。")
            )
            self.clear_risk_btn.setEnabled(False)
            self.clear_risk_btn.setText("解除冷却")

    def _clear_netease_risk(self) -> None:
        try:
            p = self.state.platform("netease")
            info = p.risk_info()
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "无法读取风控状态", str(e))
            return
        if not info.get("active"):
            self._refresh_netease_risk_ui()
            return
        if QMessageBox.question(
            self, "手动解除网易云风控冷却",
            "请先在手机网易云音乐 App 里确认账号已经可以正常使用，并等待足够时间。\n\n"
            "现在手动解除冷却后，软件会允许下一次联网请求；如果账号仍处于平台风控中，可能再次被拦截并重新进入 24 小时冷却。\n\n确认解除？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        p.clear_risk_state()
        self._refresh_netease_risk_ui()
        win = self.window()
        if hasattr(win, "refresh_account_async"):
            win.refresh_account_async()
        QMessageBox.information(self, "已解除冷却", "已清除本地风控冷却状态。请先只做少量操作，观察账号是否恢复正常。")

    def _logout_netease(self) -> None:
        if QMessageBox.question(
            self, "退出网易云登录",
            "将删除本机保存的网易云 Cookie 与官方网页登录窗口会话（不会影响账号里的歌单和喜欢数据）。\n确认退出？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            self.state.platform("netease").clear_login()
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "退出失败", str(e))
            return
        self._refresh_netease_risk_ui()
        win = self.window()
        if hasattr(win, "refresh_account_async"):
            win.refresh_account_async()
        QMessageBox.information(self, "已退出网易云登录", "本机网易云登录会话已清除。")

    def _on_reduce_motion_toggled(self, checked: bool) -> None:
        cfg = load_config(self.state.data_dir)
        cfg["reduce_motion"] = bool(checked)
        try:
            save_config(cfg, self.state.data_dir)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "保存失败", str(e))
            return
        theme.set_reduce_motion(bool(checked))
        self.motion_status.setText("当前：减少动效（已关闭涟漪/滑动过渡）" if checked else "当前：默认轻动效")

    def _open_transfer(self) -> None:
        dlg = PlaylistTransferDialog(self.state, self.platform, self)
        dlg.exec()

    def _open_data_dir(self) -> None:
        path = str(self.state.data_dir)
        try:
            if pyplatform.system() == "Windows":
                os.startfile(path)  # type: ignore[attr-defined]
            elif pyplatform.system() == "Darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "无法打开目录", f"{e}\n\n路径：{path}")

    def _save_llm(self) -> None:
        cfg = load_config(self.state.data_dir)
        cfg["llm"] = {
            "base_url": self.base_url_edit.text().strip(),
            "model": self.model_edit.text().strip(),
            "api_key": self.api_key_edit.text().strip(),
        }
        try:
            save_config(cfg, self.state.data_dir)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "保存失败", str(e))
            return
        self.llm_status.setText("已保存。")

    def refresh_logs(self) -> None:
        logs = list(reversed(read_operation_log(self.state.data_dir)))[:100]
        self.log_table.setRowCount(len(logs))
        for i, rec in enumerate(logs):
            detail = rec.get("detail") or {}
            labels = {"playlist": "歌单", "requested": "请求", "ok": "成功", "failed": "失败",
                      "from": "来源", "to": "目标", "added": "新增", "removed": "移除",
                      "big": "大类", "small": "小类", "backup": "备份", "name": "名称",
                      "id": "编号", "old_name": "旧名", "new_name": "新名", "count": "数量"}
            detail_text = "，".join(f"{labels.get(k, k)}：{v}" for k, v in detail.items() if v not in (None, ""))
            values = [rec.get("time", ""), PLATFORM_NAMES.get(rec.get("platform", ""), rec.get("platform", "")),
                      rec.get("action", ""), "成功" if rec.get("ok", True) else "失败", detail_text]
            for j, v in enumerate(values):
                item = QTableWidgetItem(str(v))
                if j == 3:
                    item.setForeground(QColor(theme.SUCCESS if rec.get("ok", True) else theme.DANGER))
                self.log_table.setItem(i, j, item)
            self.log_table.setRowHeight(i, 34)
