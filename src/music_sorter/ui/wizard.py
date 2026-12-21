from __future__ import annotations

import copy
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
    QPushButton, QScrollArea, QSizePolicy, QSpinBox, QStackedWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import theme
from .dialogs import LabelEditorDialog, QuickLookDialog, RiskControlDialog, SchemeFilterDialog
from .widgets import (
    CleanCheckBox, ElidedLabel, FilterEditorWidget, RiskBanner, SlidingPill, StableComboBox, StatCard, StepRail, TagChip,
    Toast, configure_table, danger_button, ghost_button, hbox, install_auto_hide_scrollbar, make_card,
    make_label, page_header, primary_button, secondary_button, vbox,
)
from .workers import run_task
from .. import schemes as schemes_mod
from ..labels import is_pending_review, row_labels
from ..schemes import (
    cross_playlist_stats, empty_filter, filter_enabled, filter_rows, normalize_scheme,
    preview_scheme, preview_schemes, validate_scheme,
)
from ..storage import now_text
from ..taxonomy import PERIOD_LABELS, TIME_PERIODS, normalize_taxonomy


def _clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
        elif item.layout() is not None:
            _clear_layout(item.layout())


def _make_banner_frame(obj: str = "banner") -> QFrame:
    f = QFrame()
    f.setObjectName(obj)
    return f


class _AutoSizeScrollArea(QScrollArea):
    """内容高度取“视口高度”和“布局最小高度”的较大值：窗口够高时铺满，变矮时滚动，绝不压扁子控件。"""

    def setWidget(self, widget) -> None:  # noqa: N802
        super().setWidget(widget)
        self._sync_widget_size()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._sync_widget_size()

    def _sync_widget_size(self) -> None:
        widget = self.widget()
        if widget is None:
            return
        width = max(1, self.viewport().width())
        viewport_h = max(1, self.viewport().height())
        layout = widget.layout()
        if layout is not None:
            min_h = layout.minimumSize().height()
            if layout.hasHeightForWidth():
                try:
                    min_h = max(min_h, layout.heightForWidth(width))
                except Exception:
                    pass
        else:
            min_h = widget.minimumSizeHint().height()
        widget.resize(width, max(viewport_h, min_h))


class PreviewSongRow(QFrame):
    """第 3 步右侧预览行：单击行空白处试听，按钮点击不冒泡"""

    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class SchemeCard(QFrame):
    changed = Signal()
    removed = Signal(object)

    def __init__(self, index: int, scheme: dict, rows: list[dict], taxonomy: list[dict],
                 playlists: list[dict], parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self.scheme = normalize_scheme(scheme)
        self.rows = rows
        self.taxonomy = taxonomy
        self.playlists = playlists or []
        self.last_preview = None
        layout = vbox(self, (18, 14, 18, 14), 10)

        top = hbox()
        self.badge = make_label(f"歌单 {index}", "accentText")
        self.badge.setStyleSheet(
            f"background: {theme.ACCENT_SOFT}; color: {theme.ACCENT}; border-radius: 8px; "
            f"padding: 3px 9px; font-weight: 700; font-size: {theme.fs(9)};"
        )
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("输入歌单名称，例如：周杰伦精选 / 夜晚通勤")
        self.name_edit.setText(self.scheme.get("name", ""))
        self.name_edit.setMinimumHeight(36)
        self.name_edit.setStyleSheet(f"font-size: {theme.fs(11)}; font-weight: 400;")
        self.name_edit.textEdited.connect(self._on_name_changed)
        remove_btn = ghost_button("移除")
        remove_btn.clicked.connect(lambda: self.removed.emit(self))
        top.addWidget(self.badge)
        top.addWidget(self.name_edit, 1)
        top.addWidget(remove_btn)
        layout.addLayout(top)

        second = hbox()
        second.addWidget(make_label("目标", "muted"))
        self.target_combo = StableComboBox()
        self.target_combo.setMinimumWidth(330)
        self.target_combo.setMinimumHeight(36)
        self._fill_targets()
        self.target_combo.currentIndexChanged.connect(self._on_target_changed)
        self.summary_label = make_label("", "muted", wrap=True)
        self.edit_btn = ghost_button("编辑筛选")
        self.edit_btn.clicked.connect(self._edit_filter)
        second.addWidget(self.target_combo)
        second.addWidget(self.summary_label, 1)
        second.addWidget(self.edit_btn)
        layout.addLayout(second)

        self.info_label = make_label("", "", wrap=True)
        self.info_label.setStyleSheet(f"font-size: {theme.fs(9)};")
        layout.addWidget(self.info_label)
        self.refresh_info()

    def _fill_targets(self) -> None:
        self.target_combo.blockSignals(True)
        self.target_combo.clear()
        self.target_combo.addItem("新建歌单", ("new", ""))
        for p in self.playlists:
            if p.get("kind") != "created":
                continue
            self.target_combo.addItem(f"使用已有：{p.get('name', '')}（{int(p.get('track_count', 0) or 0)} 首）",
                                      ("existing", str(p.get("id", ""))))
        self.target_combo.addItem("跳过此方案", ("skip", ""))
        target = self.scheme.get("target", "new")
        pid = str(self.scheme.get("playlist_id", "") or "")
        wanted = (target, pid) if target in ("new", "skip") else ("existing", pid)
        found = False
        for i in range(self.target_combo.count()):
            if self.target_combo.itemData(i) == wanted:
                self.target_combo.setCurrentIndex(i)
                found = True
                break
        if not found and target == "existing":
            self.target_combo.addItem("原已有歌单已不存在，请重新选择", ("existing", pid))
            self.target_combo.setCurrentIndex(self.target_combo.count() - 1)
        elif not found:
            self.target_combo.setCurrentIndex(0)
        self.target_combo.blockSignals(False)
        self.target_combo.items_changed()

    def refresh_targets(self, playlists: list[dict]) -> None:
        self.playlists = playlists or []
        self._fill_targets()
        self.refresh_info()

    def refresh_rows(self, rows: list[dict], taxonomy: list[dict]) -> None:
        self.rows = rows
        self.taxonomy = taxonomy
        self.refresh_info()

    def _on_name_changed(self, text: str) -> None:
        self.scheme["name"] = text
        self.refresh_info()
        self.changed.emit()

    def _on_target_changed(self, _index: int) -> None:
        data = self.target_combo.currentData() or ("new", "")
        self.scheme["target"] = data[0]
        self.scheme["playlist_id"] = data[1] if data[0] == "existing" else ""
        self.refresh_info()
        self.changed.emit()

    def _edit_filter(self) -> None:
        dlg = SchemeFilterDialog(self.taxonomy, self.rows, self.scheme["filters"], self.window())
        if dlg.exec():
            self.scheme["filters"] = dlg.result_filter()
            self.refresh_info()
            self.changed.emit()

    def refresh_info(self) -> None:
        self.scheme = normalize_scheme(self.scheme)
        self.summary_label.setText(schemes_mod.summarize_filter(self.scheme["filters"]))
        preview = preview_scheme(self.rows, self.scheme, self.taxonomy, self.playlists)
        self.last_preview = preview
        if self.scheme["target"] == "skip":
            text = "已设置为跳过，不会改动任何歌单"
            color = theme.TEXT_SECONDARY
        elif preview.get("error"):
            text = "请先处理：" + preview["error"]
            color = theme.DANGER
        elif preview["matched_count"] == 0:
            text = "命中 0 首：请调整筛选条件，或把目标设为跳过"
            color = theme.WARNING
        else:
            text = f"命中 {preview['matched_count']} 首 · {preview['action_label']}"
            if preview.get("note"):
                text += f" · {preview['note']}"
            if self.scheme.get("dedupe_mode") == "primary_only":
                text += " · 仅按主分类归入"
            color = theme.ACCENT if self.scheme["name"].strip() else theme.WARNING
            if not self.scheme["name"].strip():
                text = "请先填写歌单名称 · " + text
        self.info_label.setText(text)
        self.info_label.setStyleSheet(f"font-size: {theme.fs(9)}; color: {color};")

    def get_scheme(self) -> dict:
        # 确保读取用户当前输入的名称
        self.scheme["name"] = self.name_edit.text()
        return normalize_scheme(self.scheme)


class SuggestionCard(QFrame):
    """第 4 步快捷模板建议卡片。"""

    def __init__(self, title: str, desc: str, badge: str, action_text: str, callback, parent=None):
        super().__init__(parent)
        self.setObjectName("suggestionCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout = vbox(self, (16, 14, 16, 14), 8)
        top = hbox()
        top.addWidget(make_label(title, "cardTitle"), 1)
        self.badge = TagChip(badge, "accent")
        top.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(top)
        self.desc_label = make_label(desc, "muted", wrap=True)
        self.desc_label.setMinimumHeight(38)
        layout.addWidget(self.desc_label)
        self.btn = secondary_button(action_text)
        self.btn.clicked.connect(callback)
        layout.addWidget(self.btn)
        self.setStyleSheet(
            f"QFrame#suggestionCard {{ background: {theme.GLASS_BG_STRONG}; border: 1px solid {theme.GLASS_LINE}; border-radius: 14px; }}"
            f"QFrame#suggestionCard:hover {{ border-color: {theme.ACCENT}; background: {theme.SURFACE_ALT}; }}"
        )

    def set_badge(self, text: str, kind: str = "accent") -> None:
        self.badge.label.setText(text)
        self.badge.setProperty("kind", kind)
        self.badge.style().unpolish(self.badge)
        self.badge.style().polish(self.badge)


class WizardPage(QWidget):
    account_changed = Signal(dict)
    navigate_page = Signal(str)
    play_requested = Signal(str, object, int, bool)

    def __init__(self, state, platform: str = "qq", parent=None):
        super().__init__(parent)
        self.setObjectName("pageRoot")
        self.state = state
        self.platform = platform
        self._tasks = set()
        self.taxonomy = state.get_taxonomy()
        self.rows: list[dict] = []
        self.data: dict = {}
        self.playlists: list[dict] = []
        self.schemes: list[dict] = []
        self.current_filter = empty_filter()
        self.previews: list[dict] = []
        self.existing_tracks_map: dict[str, list[dict]] = {}
        self._scheme_cards: list[SchemeCard] = []
        self.current_step = 0
        self.account_status: dict = {}
        self.login_state_cache: dict = {}
        self._last_qr_version = -1
        self.job_active = False
        self._job_callback = None
        self._job_log_widget: QPlainTextEdit | None = None
        self._job_log_count = 0
        self._job_progress_label: QLabel | None = None
        self._filling_preview = False
        self._filling_verify = False
        self._preview_loading = False
        self._apply_done = False
        self._verify_done = False
        self._verify_result: dict | None = None
        self._result_rows: list[dict] = []
        self._scheme_dedupe_mode = "same_playlist"
        self._risk_notified = False

        root = vbox(self, (24, 12, 24, 14), 10)
        root.addLayout(page_header("开始整理", "把「我喜欢的音乐」整理成你自己的歌单，一步一步来。"))
        self.rail = StepRail()
        root.addWidget(self.rail)
        self.risk_banner = RiskBanner()
        self.risk_banner.details_clicked.connect(self._show_risk_details)
        root.addWidget(self.risk_banner)
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self.stack.addWidget(self._build_login_step())
        self.stack.addWidget(self._build_sync_step())
        self.stack.addWidget(self._build_filter_step())
        self.stack.addWidget(self._build_schemes_step())
        self.stack.addWidget(self._build_preview_step())
        self.stack.addWidget(self._build_verify_step())

        footer = QHBoxLayout()
        footer.setSpacing(10)
        self.footer_hint = make_label("", "muted")
        self.footer_hint.setWordWrap(False)
        self.back_btn = secondary_button("上一步")
        theme.apply_button_icon(self.back_btn, "arrow-left", theme.TEXT)
        self.back_btn.clicked.connect(self._go_back)
        self.cancel_btn = danger_button("停止任务")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self._cancel_job)
        self.next_btn = primary_button("下一步")
        theme.apply_button_icon(self.next_btn, "arrow-right", theme.ON_ACCENT)
        self.next_btn.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.next_btn.clicked.connect(self._go_next)
        footer.addWidget(self.footer_hint, 1)
        footer.addWidget(self.cancel_btn)
        footer.addWidget(self.back_btn)
        footer.addWidget(self.next_btn)
        root.addLayout(footer)

        self.login_timer = QTimer(self)
        self.login_timer.setInterval(700)
        self.login_timer.timeout.connect(self._poll_login)
        self.login_timer.start()
        self.job_timer = QTimer(self)
        self.job_timer.setInterval(300)
        self.job_timer.timeout.connect(self._poll_job)
        self.job_timer.start()
        self._filter_debounce = QTimer(self)
        self._filter_debounce.setSingleShot(True)
        self._filter_debounce.setInterval(80)
        self._filter_debounce.timeout.connect(self._apply_filter_preview)

        self._reset_platform_state()
        self._refresh_status_async()

    def shutdown(self) -> None:
        """窗口关闭前停掉所有定时器、保存方案，并请求取消当前后台任务与扫码登录。"""
        for name in ("login_timer", "job_timer", "_filter_debounce"):
            timer = getattr(self, name, None)
            if timer is not None:
                try:
                    timer.stop()
                except Exception:
                    pass
        try:
            self.flush_schemes()
        except Exception:
            pass
        try:
            self.state.jobs.cancel()
        except Exception:
            pass
        try:
            self.state.providers[self.platform].cancel_login()
        except Exception:
            pass

    # =====================================================================
    # 生命周期
    # =====================================================================
    def set_platform(self, platform: str) -> None:
        if platform == self.platform:
            return
        self.platform = platform
        self._risk_notified = False
        if hasattr(self, "risk_banner"):
            self.risk_banner.setVisible(False)
        self._reset_platform_state()
        self._refresh_status_async()
        self._go_to(0)

    def _reset_platform_state(self) -> None:
        self.taxonomy = self.state.get_taxonomy()
        self.schemes = self.state.get_schemes(self.platform)
        self._scheme_dedupe_mode = (
            "primary_only" if self.schemes and any(s.get("dedupe_mode") == "primary_only" for s in self.schemes)
            else "same_playlist"
        )
        if hasattr(self, "multi_playlist_check"):
            self.multi_playlist_check.blockSignals(True)
            self.multi_playlist_check.setChecked(self._scheme_dedupe_mode == "same_playlist")
            self.multi_playlist_check.blockSignals(False)
            self._on_multi_playlist_toggled(self.multi_playlist_check.isChecked())
        self.current_filter = empty_filter()
        self.playlists = []
        self.previews = []
        self.existing_tracks_map = {}
        self.data = {}
        self.rows = []
        self.account_status = {}
        self.login_state_cache = {}
        self._last_qr_version = -1
        self._apply_done = False
        self._verify_done = False
        self._verify_result = None
        self._result_rows = []
        self._scheme_dedupe_mode = "same_playlist"
        self._reload_data(update_editor=True)
        # 批量默认参数
        self.batch_spin.setValue(50 if self.platform == "qq" else 100)
        self.sleep_spin.setValue(0.6 if self.platform == "qq" else 1.0)
        if hasattr(self, "qr_label"):
            self.qr_label.setPixmap(QPixmap())
            self.qr_label.setText("二维码将在这里显示" if self.platform == "qq" else "官方网页\n登录窗口")
        self._update_login_ui()
        self._update_sync_ui()
        self._update_hit_preview()
        self._clear_preview_table()
        self._clear_verify_table()
        self.current_step = 0
        self.stack.setCurrentIndex(0)
        self.rail.set_step(0)
        self._update_footer()

    def is_busy(self) -> bool:
        return self.job_active

    def flush_schemes(self) -> None:
        self._save_schemes_now()

    def on_show(self) -> None:
        if self.current_step == 0:
            self._refresh_status_async()
        elif self.current_step == 1:
            self._reload_data(update_editor=True)
            self._update_sync_ui()
            self._update_footer()

    def _reload_data(self, update_editor: bool = True) -> None:
        self.data = self.state.get_songs(self.platform)
        self.rows = list(self.data.get("rows") or [])
        self.taxonomy = self.state.get_taxonomy()
        if update_editor and hasattr(self, "filter_editor") and self.filter_editor is not None:
            self.filter_editor.set_context(self.taxonomy, self.rows, self.current_filter)
            self.current_filter = self.filter_editor.get_filter()

    # =====================================================================
    # 顶部进度 / 底部导航
    # =====================================================================
    def _go_to(self, index: int) -> None:
        index = max(0, min(5, index))
        if self.current_step == 3 and index != 3:
            self._save_schemes_now()
        self.current_step = index
        self.stack.setCurrentIndex(index)
        self.rail.set_step(index)
        if index == 0:
            self._update_login_ui()
        elif index == 1:
            self._reload_data(update_editor=True)
            self._update_sync_ui()
        elif index == 2:
            self._reload_data(update_editor=True)
            if self.data.get("has_liked") and not self.data.get("has_classified") and not self.job_active:
                self._start_state_job("classify", {}, self.sync_log, self._on_classify_done, self.footer_hint)
            self.current_filter = self.filter_editor.get_filter() if hasattr(self, "filter_editor") else self.current_filter
            self._update_hit_preview()
            self._refresh_suggestion_cards()
        elif index == 3:
            self._reload_data(update_editor=True)
            if not self.schemes and filter_enabled(self.current_filter):
                ns = normalize_scheme(schemes_mod.new_scheme("", "new", "", copy.deepcopy(self.current_filter)))
                ns["dedupe_mode"] = self._dedupe_mode()
                self.schemes = [ns]
            self._render_schemes()
            self._load_playlists_async()
        elif index == 4:
            self._enter_preview_step()
        elif index == 5:
            self._enter_verify_step()
        self._update_footer()

    def _go_back(self) -> None:
        if self.job_active or self.current_step <= 0:
            return
        self._go_to(self.current_step - 1)

    def _go_next(self) -> None:
        if self.job_active:
            return
        step = self.current_step
        if step == 0:
            if self._is_logged_in():
                self._go_to(1)
        elif step == 1:
            if self.data.get("has_liked"):
                self._go_to(2)
        elif step == 2:
            if not filter_enabled(self.current_filter):
                QMessageBox.information(self, "还缺一个筛选条件", "请至少勾选「按流派」「按歌手」「按上线时间」中的一项。")
                return
            if not filter_rows(self.rows, self.current_filter, self.taxonomy):
                QMessageBox.information(self, "没有命中歌曲", "当前筛选条件没有命中任何歌曲，请放宽条件再继续。")
                return
            self._go_to(3)
        elif step == 3:
            problem = self._scheme_problem()
            if problem:
                QMessageBox.information(self, "歌单方案还不完整", problem)
                return
            self._save_schemes_now()
            self._go_to(4)
        elif step == 4:
            if not self._apply_done:
                return
            self._go_to(5)
        elif step == 5:
            if self._verify_done:
                self.navigate_page.emit("playlist")

    def _is_logged_in(self) -> bool:
        if self.account_status.get("logged_in"):
            return True
        return self.login_state_cache.get("status") == "success"

    def _update_footer(self) -> None:
        step = self.current_step
        self.back_btn.setVisible(step > 0)
        self.back_btn.setEnabled(not self.job_active and step > 0)
        self.cancel_btn.setVisible(self.job_active)
        self.cancel_btn.setEnabled(self.job_active)
        can_next = False
        hint = ""
        if step == 0:
            can_next = self._is_logged_in() and not self.job_active
            hint = "登录状态只保存在本机数据目录，不会上传。" if can_next else "请先扫码登录当前平台。"
        elif step == 1:
            can_next = bool(self.data.get("has_liked")) and not self.job_active
            hint = "已读取本地快照；点击下一步开始设置筛选条件。" if can_next else "请先拉取「我喜欢的音乐」或导入 CSV。"
        elif step == 2:
            matched_n = len(filter_rows(self.rows, self.current_filter, self.taxonomy)) if self.rows and filter_enabled(self.current_filter) else 0
            can_next = bool(self.rows) and filter_enabled(self.current_filter) and matched_n > 0 and not self.job_active
            if not filter_enabled(self.current_filter):
                hint = "勾选至少一个筛选条件后继续。"
            elif not self.rows:
                hint = "还没有可筛选的歌曲，请先在第二步同步。"
            elif matched_n == 0:
                hint = "当前条件命中 0 首，请调整条件。"
            else:
                hint = f"当前条件命中 {matched_n} 首。"
        elif step == 3:
            problem = self._scheme_problem()
            can_next = (not problem) and not self.job_active
            hint = problem if problem else f"已设置 {len(self.schemes)} 个歌单方案，下一步生成预览。"
        elif step == 4:
            can_next = self._apply_done and not self.job_active
            if self.job_active:
                hint = "正在同步，请稍候…"
            elif self._preview_loading:
                hint = "正在生成预览…"
            elif self._apply_done:
                hint = "同步完成，点击下一步核对歌单数量。"
            else:
                hint = "确认预览后点击「开始同步」，完成即可继续。"
        elif step == 5:
            can_next = self._verify_done and not self.job_active
            hint = "核对完成，点击「完成」前往歌单管理。" if can_next else ("正在核对歌单数量…" if self.job_active else "点击「重新核对」检查歌单数量；也可以点「再整理一批」。")
        self.footer_hint.setText(hint)
        if step == 5:
            self.next_btn.setText("完成")
        elif step == 4:
            self.next_btn.setText("下一步：核对")
        else:
            self.next_btn.setText("下一步")
        self.next_btn.setEnabled(can_next)

    # =====================================================================
    # 后台任务（复用 AppState.JobManager）
    # =====================================================================
    def _start_state_job(self, action: str, options: dict, log_widget: QPlainTextEdit,
                         callback, progress_label: QLabel | None = None) -> bool:
        if self.job_active:
            return False
        try:
            self.job_log_widget = log_widget
            self._job_log_widget = log_widget
            self._job_progress_label = progress_label
            log_widget.clear()
            self._job_log_count = 0
            self._job_callback = callback
            self.state.start_job(action, self.platform, options)
            self.job_active = True
            self._update_footer()
            return True
        except Exception as e:  # noqa: BLE001
            self.job_active = False
            self._job_callback = None
            QMessageBox.warning(self, "无法启动任务", str(e))
            return False

    def _cancel_job(self) -> None:
        try:
            self.state.jobs.cancel()
            if self._job_log_widget:
                self._job_log_widget.appendPlainText("正在停止任务…")
        except Exception:
            pass

    def _poll_job(self) -> None:
        if not self.job_active:
            return
        snap = self.state.jobs.snapshot()
        logs = snap.get("logs") or []
        if self._job_log_widget is not None and len(logs) > self._job_log_count:
            new = logs[self._job_log_count:]
            self._job_log_count = len(logs)
            self._job_log_widget.appendPlainText("\n".join(new))
        if self._job_progress_label is not None:
            msg = snap.get("message") or ""
            if msg:
                self._job_progress_label.setText(msg)
        if snap.get("status") != "running":
            self.job_active = False
            cb = self._job_callback
            self._job_callback = None
            self._job_log_widget = None
            self._job_progress_label = None
            if cb is not None:
                cb(snap)
            self._update_footer()
            if snap.get("risk_blocked"):
                res = snap.get("result") or {}
                reason = str(res.get("risk_error") or snap.get("error") or "")
                if not reason:
                    try:
                        reason = str(self.state.platform("netease").risk_info().get("reason") or "")
                    except Exception:
                        reason = ""
                QTimer.singleShot(0, lambda r=reason: self._on_risk_blocked(r))

    # =====================================================================
    # 第 1 步：登录
    # =====================================================================
    def _build_login_step(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 8, 0, 8)
        outer.setSpacing(0)
        card = make_card()
        card.setMinimumWidth(720)
        card.setMaximumWidth(760)
        inner = hbox(card, (26, 24, 26, 24), 26)
        qr_holder = QFrame()
        qr_holder.setObjectName("softCard")
        qr_holder.setFixedSize(232, 232)
        qh = QVBoxLayout(qr_holder)
        qh.setContentsMargins(14, 14, 14, 14)
        self.qr_label = QLabel("二维码将在这里显示")
        self.qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr_label.setWordWrap(True)
        self.qr_label.setStyleSheet(f"color: {theme.TEXT_SECONDARY}; font-size: {theme.fs(10)};")
        qh.addWidget(self.qr_label)
        inner.addWidget(qr_holder, 0, Qt.AlignmentFlag.AlignTop)

        right = QVBoxLayout()
        right.setSpacing(8)
        self.login_platform_title = make_label("登录 QQ 音乐", "sectionTitle")
        self.login_status_title = make_label("未登录", "cardTitle")
        self.login_vip_badge = QLabel("")
        self.login_vip_badge.setObjectName("loginVipBadge")
        self.login_vip_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.login_vip_badge.hide()
        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.setSpacing(8)
        status_row.addWidget(self.login_status_title)
        status_row.addWidget(self.login_vip_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        status_row.addStretch(1)
        self.login_status_msg = make_label(
            "点击「扫码登录」，用手机 QQ 或 QQ 音乐 App 扫描二维码并确认。", "muted", wrap=True)
        self.login_status_msg.setMinimumHeight(40)
        hint = make_label("• 登录凭证只保存在本机数据目录\n• 不会读取密码，也不会向第三方上传\n• 登录成功后即可在桌面窗口内继续操作", "tinyMuted", wrap=True)
        btns = QVBoxLayout()
        btns.setSpacing(8)
        primary_row = hbox()
        primary_row.setSpacing(8)
        self.login_btn = primary_button("扫码登录")
        theme.apply_button_icon(self.login_btn, "message-circle", theme.ON_ACCENT)
        self.login_btn.clicked.connect(self._on_login_primary_clicked)
        self.qr_login_btn = secondary_button("二维码登录（备用）")
        self.qr_login_btn.clicked.connect(self._start_login)
        self.cookie_import_btn = secondary_button("粘贴网页会话")
        self.cookie_import_btn.clicked.connect(self._open_cookie_import_dialog)
        self.cancel_login_btn = secondary_button("取消登录")
        self.cancel_login_btn.clicked.connect(self._cancel_login)
        self.cancel_login_btn.setVisible(False)
        primary_row.addWidget(self.login_btn)
        primary_row.addWidget(self.cancel_login_btn)
        primary_row.addStretch(1)
        alt_row = hbox()
        alt_row.setSpacing(8)
        alt_row.addWidget(self.qr_login_btn)
        alt_row.addWidget(self.cookie_import_btn)
        alt_row.addStretch(1)
        btns.addLayout(primary_row)
        btns.addLayout(alt_row)
        right.addWidget(self.login_platform_title)
        right.addSpacing(2)
        right.addLayout(status_row)
        right.addWidget(self.login_status_msg)
        right.addWidget(hint)
        right.addStretch(1)
        right.addLayout(btns)
        inner.addLayout(right, 1)
        row = hbox()
        row.addStretch(1)
        row.addWidget(card)
        row.addStretch(1)
        outer.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(2)
        self._update_login_ui()
        return page

    def _apply_risk_banner(self, st: dict | None) -> None:
        st = st or {}
        if self.platform == "netease":
            self.risk_banner.set_risk(st.get("risk"), "netease")
        else:
            self.risk_banner.setVisible(False)

    def _show_risk_details(self) -> None:
        info = (self.account_status or {}).get("risk") or {}
        if not info:
            try:
                info = self.state.platform("netease").risk_info()
            except Exception:
                info = {}
        dlg = RiskControlDialog(self, info=info)
        dlg.exec()

    def _on_risk_blocked(self, reason: str = "") -> None:
        try:
            info = self.state.platform("netease").risk_info()
        except Exception:
            info = {}
        self._apply_risk_banner({"risk": info})
        self._refresh_status_async()
        dlg = RiskControlDialog(self, info=info, reason=reason)
        dlg.exec()

    def _refresh_status_async(self) -> None:
        platform = self.platform

        def work(_log):
            return self.state.platform(platform).status()

        def done(st):
            if platform != self.platform:
                return
            self.account_status = st or {}
            self._apply_risk_banner(self.account_status)
            self._update_login_ui()
            self.account_changed.emit(dict(self.account_status))
            self._update_footer()

        def failed(msg):
            if platform != self.platform:
                return
            self.account_status = {"logged_in": False, "account": "", "error": msg}
            self._update_login_ui()
            self.account_changed.emit(dict(self.account_status))
            self._update_footer()

        run_task(self, work, done, failed)

    def _on_login_primary_clicked(self) -> None:
        if self.platform == "netease":
            self._open_netease_web_login()
        else:
            self._start_login()

    def _show_netease_cooldown(self) -> None:
        try:
            info = self.state.platform("netease").risk_info()
        except Exception:
            info = {}
        hours = float(info.get("remaining_hours") or 0)
        msg = (f"网易云账号处于风控冷却中（约剩 {hours:.1f} 小时），暂时不能登录或写入。\n\n"
               "请先在手机网易云音乐 App 确认账号状态，等待冷却结束后再试；"
               "不会自动重试，也不会绕过平台风控。")
        QMessageBox.warning(self, "网易云风控冷却中", msg)

    def _open_netease_web_login(self) -> None:
        p = self.state.platform("netease")
        try:
            if p.in_cooldown():
                self._show_netease_cooldown()
                return
        except Exception:
            pass
        try:
            from .netease_web_login import NeteaseWebLoginDialog
        except Exception:
            # QtWebEngine 不可用时退到系统浏览器 + 粘贴会话。
            QDesktopServices.openUrl(QUrl("https://music.163.com/#/login"))
            self._open_cookie_import_dialog()
            return
        dlg = NeteaseWebLoginDialog(p, self)
        dlg.login_succeeded.connect(self._on_web_login_succeeded)
        try:
            dlg.exec()
        finally:
            # 对话框父对象是向导页，exec() 返回后若不销毁会一直持有 QWebEngineProfile，
            # 导致 QtWebEngineProcess 后台残留；这里先释放网页内核，再删除对话框对象。
            try:
                dlg.shutdown_web()
            except Exception:
                pass
            dlg.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def _open_cookie_import_dialog(self) -> None:
        p = self.state.platform("netease")
        try:
            if p.in_cooldown():
                self._show_netease_cooldown()
                return
        except Exception:
            pass
        try:
            from .netease_web_login import CookieImportDialog
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "无法打开会话导入", str(e))
            return
        dlg = CookieImportDialog(p, self)
        dlg.login_succeeded.connect(self._on_web_login_succeeded)
        dlg.exec()

    def _on_web_login_succeeded(self, info: dict | None) -> None:
        info = info or {}
        self.account_status = {
            "logged_in": True,
            "account": info.get("nickname") or "网易云用户",
            "user_id": info.get("user_id") or "",
            "platform": "netease",
            "pending_profile": bool(info.get("pending_profile", True)),
        }
        self.login_state_cache = {"status": "success", "message": "已保存官方网页登录会话"}
        self.account_changed.emit(dict(self.account_status))
        self._update_login_ui()
        self._update_footer()
        self._refresh_status_async()

    def _poll_login(self) -> None:
        if self.current_step != 0:
            return
        platform = self.platform
        p = self.state.platform(platform)
        try:
            st = p.login_state()
        except Exception:
            return
        self.login_state_cache = st
        if platform == "netease" and hasattr(p, "in_cooldown"):
            try:
                if p.in_cooldown():
                    info = p.risk_info()
                    self.risk_banner.set_risk(info, "netease")
                    if st.get("status") == "error" and not self._risk_notified:
                        self._risk_notified = True
                        self.account_status = {**(self.account_status or {}), "risk": info, "risk_cooldown": True}
                        reason = str(st.get("message") or info.get("reason") or "")
                        QTimer.singleShot(0, lambda r=reason: self._on_risk_blocked(r))
                        return
            except Exception:
                pass
        qr_version = st.get("qr_version")
        logged = bool(self.account_status.get("logged_in"))
        status = st.get("status")
        if qr_version != self._last_qr_version and status in ("starting", "waiting", "scanned", "confirmed"):
            self._last_qr_version = qr_version
            qr_path = self.state.paths(platform)["login_qr"]
            if qr_path.exists():
                pix = QPixmap(str(qr_path))
                if not pix.isNull():
                    self.qr_label.setPixmap(pix.scaled(196, 196, Qt.AspectRatioMode.KeepAspectRatio,
                                                       Qt.TransformationMode.SmoothTransformation))
                    self.qr_label.setText("")
        if st.get("status") == "success" and not self.account_status.get("logged_in"):
            self.account_status = {
                "logged_in": True,
                "account": st.get("account") or "",
                "user_id": st.get("user_id") or "",
                "platform": platform,
            }
            self.account_changed.emit(dict(self.account_status))
            self._refresh_status_async()
        self._update_login_ui()
        self._update_footer()

    def _start_login(self) -> None:
        p = self.state.platform(self.platform)
        try:
            self._last_qr_version = -1
            self.qr_label.setPixmap(QPixmap())
            self.qr_label.setText("正在生成二维码…")
            p.start_login()
        except Exception as e:  # noqa: BLE001
            if self.platform == "netease":
                try:
                    if p.in_cooldown():
                        self._show_netease_cooldown()
                        return
                except Exception:
                    pass
            QMessageBox.warning(self, "无法开始登录", str(e))
            return
        self.login_state_cache = {"status": "starting", "message": "正在生成二维码…"}
        self._update_login_ui()

    def _cancel_login(self) -> None:
        try:
            self.state.platform(self.platform).cancel_login()
        except Exception:
            pass
        self.login_state_cache = {"status": "cancelled", "message": "已取消登录"}
        self._update_login_ui()

    def _update_login_ui(self) -> None:
        if not hasattr(self, "login_platform_title"):
            return
        name = "QQ 音乐" if self.platform == "qq" else "网易云音乐"
        is_netease = self.platform == "netease"
        self.login_platform_title.setText(f"登录 {name}")
        logged = bool(self.account_status.get("logged_in"))
        st = self.login_state_cache or {}
        status = st.get("status", "")
        active = status in ("starting", "waiting", "scanned", "confirmed")
        if hasattr(self, "qr_login_btn"):
            self.qr_login_btn.setVisible(is_netease and not logged)
            self.cookie_import_btn.setVisible(is_netease and not logged)
        if logged and not active:
            self.qr_label.setPixmap(QPixmap())
            self.qr_label.setText("✓\n已登录")
            self.qr_label.setStyleSheet(f"color: {theme.ACCENT}; font-size: {theme.fs(20)}; font-weight: 700;")
            acct = self.account_status.get("account") or f"{name} 已登录"
            if self.account_status.get("pending_profile"):
                acct = f"{acct}（资料稍后刷新）"
            self.login_status_title.setText(acct)
            vip = self.account_status.get("vip")
            if vip is True:
                self.login_vip_badge.setText("VIP")
                self.login_vip_badge.setStyleSheet(
                    f"background: {theme.WARNING_SOFT}; color: {theme.WARNING}; border: 1px solid {theme.WARNING}; "
                    f"border-radius: 8px; padding: 1px 8px; font-size: {theme.fs(8)}; font-weight: 700;"
                )
                self.login_vip_badge.show()
                msg = "当前账号：会员，可完整播放会员歌曲。可以点击右下角「下一步」继续同步「我喜欢的音乐」。"
                tip = "当前账号：会员，可完整播放会员歌曲"
            elif vip is False:
                self.login_vip_badge.setText("非会员")
                self.login_vip_badge.setStyleSheet(
                    f"background: transparent; color: {theme.TEXT_TERTIARY}; border: 1px solid {theme.BORDER_STRONG}; "
                    f"border-radius: 8px; padding: 1px 8px; font-size: {theme.fs(8)}; font-weight: 700;"
                )
                self.login_vip_badge.show()
                msg = "当前账号：非会员，仅可试听会员歌曲。可以点击右下角「下一步」继续同步「我喜欢的音乐」。"
                tip = "当前账号：非会员，仅可试听会员歌曲"
            else:
                self.login_vip_badge.hide()
                self.login_vip_badge.setText("")
                msg = "登录状态有效。可以点击右下角「下一步」继续同步「我喜欢的音乐」。"
                tip = ""
            self.login_status_msg.setText(msg)
            for widget in (self.login_status_title, self.login_vip_badge, self.login_status_msg):
                widget.setToolTip(tip)
            self.login_btn.setText("重新打开官方网页登录" if is_netease else "重新扫码登录")
            self.cancel_login_btn.setVisible(False)
            return
        self.login_vip_badge.hide()
        self.login_vip_badge.setText("")
        for widget in (self.login_status_title, self.login_vip_badge, self.login_status_msg):
            widget.setToolTip("")
        self.qr_label.setStyleSheet(f"color: {theme.TEXT_SECONDARY}; font-size: {theme.fs(10)};")
        default_msg = (
            "点击「打开官方网页登录（推荐）」，在网易云官方页面里扫码，避开接口二维码风控。"
            if is_netease else "点击「扫码登录」，用手机 QQ 或 QQ 音乐 App 扫描二维码并确认。"
        )
        messages = {
            "idle": ("未登录", default_msg),
            "starting": ("正在生成二维码…", "请稍候，二维码生成后会自动显示。"),
            "waiting": ("等待扫码", st.get("message") or "请用手机 App 扫码，并在手机上确认。"),
            "scanned": ("已扫码", st.get("message") or "请在手机上点击确认登录。"),
            "confirmed": ("正在登录…", "已确认，正在保存登录凭证。"),
            "expired": ("二维码已过期", st.get("message") or "请重新点击「扫码登录」。"),
            "refused": ("登录被拒绝", st.get("message") or "手机端拒绝了登录，请重新扫码。"),
            "cancelled": ("已取消登录", "可以重新点击「扫码登录」。" if not is_netease else "可以重新打开官方网页登录或使用二维码登录。"),
            "error": ("登录出错", st.get("message") or "请稍后重试。"),
            "device_limit": ("登录设备超限", st.get("message") or "请先在手机 QQ 音乐设备管理中移除不用的设备，再重新扫码。"),
            "restricted": ("账号受限", st.get("message") or "请在官方 App 查看账号状态。"),
            "rate_limited": ("操作过于频繁", st.get("message") or "请稍等几分钟再重新扫码。"),
            "success": ("登录成功", "正在读取账号信息…"),
        }
        title, msg = messages.get(status, ("未登录", default_msg))
        self.login_status_title.setText(title)
        self.login_status_msg.setText(msg)
        terminal = ("idle", "cancelled", "error", "refused", "expired", "device_limit", "restricted", "rate_limited")
        if is_netease:
            self.login_btn.setText("重新打开官方网页登录" if status and status not in ("idle", "cancelled") else "打开官方网页登录（推荐）")
            self.qr_login_btn.setText("重新生成二维码" if status in ("waiting", "scanned", "expired") else "二维码登录（备用）")
        else:
            self.login_btn.setText("重新扫码登录" if status in ("device_limit", "restricted", "rate_limited") else ("扫码登录" if not status or status in terminal else "重新生成二维码"))
        self.cancel_login_btn.setVisible(status in ("starting", "waiting", "scanned", "confirmed"))
        if status in terminal:
            if is_netease:
                # 网易云主路径是官方网页窗口；未处于备用二维码轮询状态时不要展示旧二维码。
                self.qr_label.setPixmap(QPixmap())
            if not is_netease and status in ("device_limit", "restricted", "rate_limited"):
                # 已扫码但授权失败，旧二维码已经消费，不再继续展示。
                self.qr_label.setPixmap(QPixmap())
                self.qr_label.setText("请先移除旧设备\n再重新扫码" if status == "device_limit" else ("账号受限\n请在官方 App 查看" if status == "restricted" else "操作过于频繁\n请稍后再试"))
            elif is_netease or not self.qr_label.pixmap() or self.qr_label.pixmap().isNull():
                self.qr_label.setText("二维码将在这里显示" if not is_netease else "官方网页\n登录窗口")

    # =====================================================================
    # 第 2 步：同步我喜欢
    # =====================================================================
    def _build_sync_step(self) -> QWidget:
        page = QWidget()
        outer = vbox(page, (0, 0, 0, 0), 10)
        scroll = _AutoSizeScrollArea()
        install_auto_hide_scrollbar(scroll)
        scroll.setWidgetResizable(False)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll, 1)
        holder = QWidget()
        holder.setObjectName("pageRoot")
        layout = vbox(holder, (0, 0, 8, 4), 10)
        metrics = hbox()
        metrics.setSpacing(12)
        self.liked_card = StatCard("我喜欢的音乐", "—", "等待同步或导入", accent=True)
        self.classified_card = StatCard("已分类", "—", "含多标签歌曲 0 首")
        self.review_card = StatCard("待复核", "—", "低置信度建议人工确认")
        self.liked_count_label = self.liked_card.value_label
        metrics.addWidget(self.liked_card, 1)
        metrics.addWidget(self.classified_card, 1)
        metrics.addWidget(self.review_card, 1)
        layout.addLayout(metrics)

        card = make_card()
        c = hbox(card, (22, 10, 22, 10), 16)
        left = QVBoxLayout()
        left.setSpacing(3)
        left.addWidget(make_label("同步或导入「我喜欢的音乐」", "cardTitle"))
        self.sync_meta_label = make_label("还没有同步数据", "muted", wrap=True)
        left.addWidget(self.sync_meta_label)
        c.addLayout(left, 1)
        btn_row = hbox()
        btn_row.setSpacing(10)
        self.sync_btn = primary_button("拉取最新我喜欢")
        theme.apply_button_icon(self.sync_btn, "refresh", theme.ON_ACCENT)
        self.sync_btn.clicked.connect(self._start_sync)
        self.import_btn = secondary_button("导入 CSV")
        theme.apply_button_icon(self.import_btn, "cloud-download", theme.TEXT)
        self.import_btn.clicked.connect(self._import_csv)
        btn_row.addWidget(self.sync_btn)
        btn_row.addWidget(self.import_btn)
        c.addLayout(btn_row, 0)
        layout.addWidget(card)

        self.sync_banner = _make_banner_frame("banner")
        bl = vbox(self.sync_banner, (16, 12, 16, 12), 4)
        self.sync_updates_label = make_label("", "muted", wrap=True)
        bl.addWidget(self.sync_updates_label)
        layout.addWidget(self.sync_banner)

        info = make_card(soft=True)
        il = vbox(info, (16, 8, 16, 8), 4)
        il.addWidget(make_label("说明", "cardTitle"))
        il.addWidget(make_label(
            "拉取只会读取当前账号的「我喜欢的音乐」并保存本地快照，不会修改歌单或喜欢状态。"
            "首次拉取或歌曲有增减时，会自动按分类规则（v3 多标签）分类；旧数据首次读取会先备份再迁移。", "muted", wrap=True))
        layout.addWidget(info)
        scroll.setWidget(holder)
        self.sync_scroll = scroll

        # 同步日志固定在滚动区下方，窗口不够高时只滚动上方内容，日志与操作按钮不贴边、不被裁切。
        log_card = make_card()
        ll = vbox(log_card, (16, 8, 16, 8), 4)
        ll.addWidget(make_label("同步日志", "cardTitle"))
        self.sync_log = QPlainTextEdit()
        self.sync_log.setReadOnly(True)
        self.sync_log.setFixedHeight(56)
        self.sync_log.setPlaceholderText("点击「拉取最新我喜欢」开始；日志会显示在这里。")
        install_auto_hide_scrollbar(self.sync_log)
        ll.addWidget(self.sync_log)
        outer.addWidget(log_card)
        return page

    def _update_sync_ui(self) -> None:
        data = self.data or {}
        meta = data.get("meta") or {}
        updates = data.get("updates") or {}
        has_liked = bool(data.get("has_liked"))
        total = int(data.get("total", 0) or 0) if has_liked else 0
        rows = list(data.get("rows") or [])
        self.liked_count_label.setText(str(total) if has_liked else "—")
        if has_liked:
            src = "导入 CSV" if meta.get("source") == "import" else "账号同步"
            when = meta.get("exported_at") or "未知时间"
            classified = "已分类" if data.get("has_classified") else "尚未分类"
            self.liked_card.caption_label.setText(f"{when} · {src}")
            self.sync_meta_label.setText(f"上次同步：{when} · {src} · {classified}")
            classified_n = sum(1 for r in rows if row_labels(r, self.taxonomy)) if data.get("has_classified") else 0
            multi_n = sum(1 for r in rows if len(row_labels(r, self.taxonomy)) > 1) if data.get("has_classified") else 0
            self.classified_card.set_value(
                str(classified_n) if data.get("has_classified") else "—",
                f"占全部 {round(classified_n * 100 / total, 1) if total and classified_n else 0}% · 多标签 {multi_n} 首"
                if data.get("has_classified") else "分类后可查看标签分布",
            )
            pending_n = int(data.get("pending_count", 0) or 0)
            self.review_card.set_value(
                str(pending_n) if data.get("has_classified") else "—",
                "置信度偏低，最后一步可逐首核对" if pending_n else ("全部达到可信阈值" if data.get("has_classified") else "分类后可查看"),
            )
            added = int(updates.get("added", 0) or 0)
            removed = int(updates.get("removed", 0) or 0)
            self.sync_updates_label.setText(f"与上次快照相比：新增 {added} 首，减少 {removed} 首。同步后会在第 3 步按新分类整理。")
            if data.get("taxonomy_needs_sync"):
                self.sync_updates_label.setText(self.sync_updates_label.text() + " 当前自定义分类树需要同步到 v3（设置页可处理）。")
            self.sync_banner.setObjectName("banner")
        else:
            self.liked_card.caption_label.setText("等待同步或导入")
            self.classified_card.set_value("—", "分类后可查看标签分布")
            self.review_card.set_value("—", "分类后可查看")
            self.sync_meta_label.setText("还没有同步数据。点击右侧按钮拉取，或导入已有 CSV。")
            self.sync_updates_label.setText("同步后这里会显示歌曲数量变化。")
            self.sync_banner.setObjectName("softCard")
        self.sync_banner.setStyleSheet("")
        self.sync_btn.setEnabled(not self.job_active)
        self.import_btn.setEnabled(not self.job_active)

    def _start_sync(self) -> None:
        if self.job_active:
            return
        self._start_state_job("sync", {"use_llm": False}, self.sync_log, self._on_sync_done, self.footer_hint)
        self._update_footer()

    def _on_sync_done(self, job: dict) -> None:
        if self.job_timer.isActive():
            pass
        self._reload_data(update_editor=True)
        self._update_sync_ui()
        if job.get("status") == "error":
            QMessageBox.warning(self, "同步失败", job.get("error") or job.get("message") or "未知错误")
            self.sync_log.appendPlainText("同步失败：" + (job.get("error") or ""))
        elif job.get("status") == "cancelled":
            self.sync_log.appendPlainText("任务已停止。")
        else:
            self.sync_log.appendPlainText("完成。")
        self._update_hit_preview()
        self._update_footer()

    def _import_csv(self) -> None:
        if self.job_active:
            return
        path, _ = QFileDialog.getOpenFileName(self, "选择 CSV 文件", "", "CSV 文件 (*.csv);;所有文件 (*)")
        if not path:
            return
        try:
            text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
            res = self.state.import_csv(self.platform, text)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "导入失败", str(e))
            return
        self.sync_log.setPlainText(f"已导入 {res.get('imported', 0)} 首歌曲，正在按规则分类…")
        self._reload_data(update_editor=True)
        self._update_sync_ui()
        if not self._start_state_job("classify", {}, self.sync_log, self._on_classify_done, self.footer_hint):
            return
        self._update_footer()

    def _on_classify_done(self, job: dict) -> None:
        self._reload_data(update_editor=True)
        self._update_sync_ui()
        self._update_hit_preview()
        if job.get("status") == "error":
            QMessageBox.warning(self, "分类失败", job.get("error") or job.get("message") or "未知错误")
        self._update_footer()

    # =====================================================================
    # 第 3 步：分类与筛选
    # =====================================================================
    def _build_filter_step(self) -> QWidget:
        page = QWidget()
        outer = QHBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(14)

        # 左栏：筛选条件（唯一滚动容器）
        scroll = QScrollArea()
        install_auto_hide_scrollbar(scroll)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(440)
        holder = QWidget()
        holder.setObjectName("pageRoot")
        layout = vbox(holder, (0, 0, 8, 10), 12)
        banner = _make_banner_frame("banner")
        bl = vbox(banner, (14, 10, 14, 10), 0)
        bl.addWidget(make_label("三个维度都是可选项：在左侧选流派 / 歌手 / 上线时间，右侧实时显示命中歌曲。", "muted", wrap=True))
        layout.addWidget(banner)
        self.filter_editor = FilterEditorWidget(self.taxonomy, self.rows, self.current_filter)
        self.filter_editor.changed.connect(self._on_filter_changed)
        self.filter_editor.validity_changed.connect(lambda _ok: self._update_footer())
        layout.addWidget(self.filter_editor)
        layout.addStretch(1)
        scroll.setWidget(holder)
        self.filter_scroll = scroll
        outer.addWidget(scroll, 52)

        # 右栏：常驻实时结果
        result_card = make_card()
        self.result_card = result_card
        rl = vbox(result_card, (16, 14, 16, 14), 8)
        head = QHBoxLayout()
        head.setSpacing(8)
        hleft = QVBoxLayout()
        hleft.setSpacing(1)
        hleft.addWidget(make_label("实时预览", "muted"))
        self.hit_label = make_label("命中 0 首", "metricNumber")
        self.hit_caption = make_label("勾选至少一个条件后即可继续。", "tinyMuted", wrap=True)
        hleft.addWidget(self.hit_label)
        hleft.addWidget(self.hit_caption)
        head.addLayout(hleft, 1)
        rl.addLayout(head)

        self.result_scroll = QScrollArea()
        self.result_scroll.setObjectName("resultScroll")
        self.result_scroll.setWidgetResizable(True)
        self.result_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.result_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.result_list_host = QWidget()
        self.result_list_host.setObjectName("resultListHost")
        self.result_list_layout = QVBoxLayout(self.result_list_host)
        self.result_list_layout.setContentsMargins(0, 2, 4, 2)
        self.result_list_layout.setSpacing(6)
        self.result_scroll.setWidget(self.result_list_host)
        install_auto_hide_scrollbar(self.result_scroll)
        rl.addWidget(self.result_scroll, 1)

        rfoot = hbox()
        self.result_foot_hint = ElidedLabel("")
        self.result_foot_hint.setObjectName("tinyMuted")
        rfoot.addWidget(self.result_foot_hint, 1)
        self.view_hit_btn = secondary_button("查看全部")
        self.view_hit_btn.clicked.connect(self._view_hit_songs)
        self.view_hit_btn.setEnabled(False)
        rfoot.addWidget(self.view_hit_btn)
        rl.addLayout(rfoot)
        outer.addWidget(result_card, 48)
        self._refresh_result_preview([])
        return page

    def _on_filter_changed(self) -> None:
        if getattr(self, "_loading_filter", False):
            return
        self.current_filter = self.filter_editor.get_filter()
        self._update_footer()
        if hasattr(self, "_filter_debounce"):
            self._filter_debounce.start()
        else:
            self._apply_filter_preview()

    def _apply_filter_preview(self) -> None:
        if hasattr(self, "filter_editor") and self.filter_editor is not None:
            self.current_filter = self.filter_editor.get_filter()
        self._update_hit_preview()
        self._update_footer()

    def _update_hit_preview(self) -> None:
        if not hasattr(self, "hit_label"):
            return
        enabled = filter_enabled(self.current_filter)
        matched = filter_rows(self.rows, self.current_filter, self.taxonomy) if enabled else []
        self.hit_label.setText(f"命中 {len(matched)} 首")
        total = len(self.rows)
        if not enabled:
            self.hit_caption.setText(f"当前共有 {total} 首；请勾选至少一个条件。")
            self.view_hit_btn.setEnabled(False)
        elif matched:
            excluded_note = ""
            excluded_names = ((self.current_filter or {}).get("exclude_artists") or {}).get("names") or []
            if excluded_names:
                base = copy.deepcopy(self.current_filter)
                base["exclude_artists"] = {"enabled": False, "names": []}
                before = len(filter_rows(self.rows, base, self.taxonomy)) if filter_enabled(base) else total
                removed = max(0, before - len(matched))
                if removed:
                    excluded_note = f" · 已剔除 {removed} 首"
            self.hit_caption.setText(f"当前共有 {total} 首 · {schemes_mod.summarize_filter(self.current_filter)}{excluded_note}")
            self.view_hit_btn.setEnabled(True)
        else:
            self.hit_caption.setText(f"当前共有 {total} 首；没有歌曲符合当前条件，请放宽条件。")
            self.view_hit_btn.setEnabled(False)
        self._refresh_result_preview(matched if enabled else [])

    def _refresh_result_preview(self, matched: list[dict] | None = None) -> None:
        if not hasattr(self, "result_list_layout"):
            return
        if matched is None:
            enabled = filter_enabled(self.current_filter)
            matched = filter_rows(self.rows, self.current_filter, self.taxonomy) if enabled else []
        while self.result_list_layout.count():
            item = self.result_list_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        if not matched:
            hint = (make_label("勾选条件后，这里会实时列出前 8 首命中歌曲，点击可试听、可直接改分类。", "muted", wrap=True)
                    if not filter_enabled(self.current_filter)
                    else make_label("没有命中歌曲，试试放宽条件或清空部分标签。", "muted", wrap=True))
            hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
            hint.setMinimumHeight(160)
            self.result_list_layout.addWidget(hint)
            self.result_foot_hint.setText("")
            return
        shown = matched[:8]
        for shown_idx, row in enumerate(shown):
            try:
                idx = next(i for i, r0 in enumerate(self.rows) if r0 is row)
            except StopIteration:
                try:
                    idx = self.rows.index(row)
                except ValueError:
                    idx = -1
            self.result_list_layout.addWidget(self._make_result_row(row, idx, matched, shown_idx))
        self.result_list_layout.addStretch(1)
        if len(matched) > 8:
            self.result_foot_hint.setText(f"点击歌曲可试听；仅显示前 8 首，共 {len(matched)} 首；点「查看全部」看完整列表。")
        else:
            self.result_foot_hint.setText(f"点击歌曲可试听；共 {len(matched)} 首，已全部显示。")

    def _make_result_row(self, row: dict, index: int, matched: list[dict] | None = None,
                         matched_index: int = -1) -> QFrame:
        box = PreviewSongRow()
        box.setObjectName("resultRow")
        box.setFixedHeight(54)
        hl = hbox(box, (10, 6, 10, 6), 8)
        play_icon = QLabel()
        play_icon.setPixmap(theme.tabler_icon("player-play", theme.TEXT_TERTIARY, 14).pixmap(14, 14))
        play_icon.setFixedSize(16, 16)
        play_icon.setStyleSheet("background: transparent;")
        hl.addWidget(play_icon, 0, Qt.AlignmentFlag.AlignVCenter)
        info = QVBoxLayout()
        info.setSpacing(0)
        title = ElidedLabel(row.get("歌名", "") or "（未知歌名）")
        title.setStyleSheet(f"color: {theme.TEXT}; font-size: {theme.fs(10)}; font-weight: 700; background: transparent;")
        meta = ElidedLabel(" · ".join([x for x in [row.get("歌手", ""), row.get("专辑", "")] if x]) or "未知歌手")
        meta.setStyleSheet(f"color: {theme.TEXT_TERTIARY}; font-size: {theme.fs(8.5)}; background: transparent;")
        info.addWidget(title)
        info.addWidget(meta)
        hl.addLayout(info, 1)

        labels = row_labels(row, self.taxonomy)
        if labels:
            first = labels[0]
            chip = TagChip(first[1], kind="accent", primary=True)
            hl.addWidget(chip, 0, Qt.AlignmentFlag.AlignVCenter)
            if len(labels) > 1:
                hl.addWidget(TagChip(f"+{len(labels) - 1}", "neutral"), 0, Qt.AlignmentFlag.AlignVCenter)
        else:
            hl.addWidget(TagChip("未分类", "warning"), 0, Qt.AlignmentFlag.AlignVCenter)
        if is_pending_review(row):
            hl.addWidget(TagChip("待复核", "warning"), 0, Qt.AlignmentFlag.AlignVCenter)
        edit_btn = ghost_button("改分类")
        edit_btn.setFixedHeight(28)
        edit_btn.setEnabled(index >= 0)
        edit_btn.clicked.connect(lambda _=False, i=index: self._edit_song_labels(i))
        hl.addWidget(edit_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        if matched and 0 <= matched_index < len(matched):
            queue_rows = list(matched)
            queue_idx = int(matched_index)
            box.clicked.connect(lambda q=queue_rows, i=queue_idx: self._play_preview_rows(q, i))
        else:
            box.setCursor(Qt.CursorShape.ArrowCursor)
        return box

    def _play_preview_rows(self, rows, index: int) -> None:
        rows = list(rows or [])
        if index < 0 or index >= len(rows):
            return
        self.play_requested.emit(self.platform, rows, int(index), True)

    def _edit_song_labels(self, index: int) -> None:
        if index < 0 or index >= len(self.rows):
            return
        row = self.rows[index]
        try:
            dlg = LabelEditorDialog(self.taxonomy, row_labels(row, self.taxonomy),
                                    row.get("歌名", ""), self)
            if not dlg.exec():
                return
            labels = dlg.result_labels()
            if not labels:
                return
            self.state.set_song_labels(self.platform, [index], labels, primary=labels[0])
            self._reload_data(update_editor=True)
            self._apply_filter_preview()
            Toast.show_message(self, "已更新分类标签", "success")
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "修改分类失败", str(e))

    def _view_hit_songs(self) -> None:
        rows = filter_rows(self.rows, self.current_filter, self.taxonomy)
        dlg = QuickLookDialog("命中歌曲", f"共 {len(rows)} 首 · 双击任意歌曲即可试听；{schemes_mod.summarize_filter(self.current_filter)}",
                              rows, self.taxonomy, self)
        dlg.play_requested.connect(lambda q, i: self.play_requested.emit(self.platform, q, i, True))
        dlg.exec()

    # =====================================================================
    # 第 4 步：歌单方案与命名
    # =====================================================================
    def _build_schemes_step(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(10)
        top_card = make_card()
        tl = vbox(top_card, (18, 14, 18, 14), 10)
        row1 = hbox()
        desc = QVBoxLayout()
        desc.setSpacing(2)
        desc.addWidget(make_label("把筛选结果变成歌单", "cardTitle"))
        desc.addWidget(make_label("每个歌单自己命名；可新建、追加到已有歌单（保留旧名）或跳过。方案会自动保存，刷新后仍在。", "muted", wrap=True))
        row1.addLayout(desc, 1)
        self.add_scheme_btn = primary_button("添加歌单方案")
        theme.apply_button_icon(self.add_scheme_btn, "plus", theme.ON_ACCENT)
        self.add_scheme_btn.clicked.connect(self._add_scheme_from_current)
        row1.addWidget(self.add_scheme_btn, 0, Qt.AlignmentFlag.AlignTop)
        tl.addLayout(row1)

        gen_row = hbox()
        gen_row.setSpacing(10)
        gen_row.addWidget(make_label("生成方式", "muted"))
        self.gen_mode_tabs = SlidingPill([("template", "快捷模板"), ("current", "按当前筛选")])
        self.gen_mode_tabs.setFixedWidth(260)
        self.gen_mode_tabs.setFixedHeight(36)
        self.gen_mode_tabs.changed.connect(self._on_gen_mode_changed)
        gen_row.addWidget(self.gen_mode_tabs)
        self.gen_mode_caption = make_label("选择一个模板批量生成多个歌单方案，再逐个改名。", "tinyMuted")
        gen_row.addWidget(self.gen_mode_caption, 1)
        self.refresh_pl_btn = ghost_button("刷新账号歌单")
        theme.apply_button_icon(self.refresh_pl_btn, "refresh", theme.ACCENT, 16)
        self.refresh_pl_btn.clicked.connect(self._load_playlists_async)
        gen_row.addWidget(self.refresh_pl_btn)
        tl.addLayout(gen_row)

        self.gen_stack = QStackedWidget()
        # 页 0：快捷模板建议卡片
        tpl_page = QWidget()
        tpl_layout = hbox(tpl_page, (0, 0, 0, 0), 10)
        self.card_small = SuggestionCard(
            "按小类拆分", "把当前勾选的流派小类拆成独立歌单；勾选大类会自动展开其下全部小类。",
            "可生成 0 个", "按小类拆分", self._template_by_small)
        self.card_artist = SuggestionCard(
            "按歌手拆分", "把当前选中的主歌手每人拆成一张歌单，适合同一位歌手的精选整理。",
            "可生成 0 个", "按歌手拆分", self._template_by_artist)
        self.card_time = SuggestionCard(
            "按时间段拆分", "按年代/自定义起止年份拆分，适合做「2010s 华语」「经典老歌」类歌单。",
            "可生成 0 个", "按时间段拆分", self._template_by_time)
        self.tpl_small_btn = self.card_small.btn
        self.tpl_artist_btn = self.card_artist.btn
        self.tpl_time_btn = self.card_time.btn
        for card in (self.card_small, self.card_artist, self.card_time):
            tpl_layout.addWidget(card, 1)
        self.gen_stack.addWidget(tpl_page)

        # 页 1：按当前筛选
        cur_page = QFrame()
        cur_page.setObjectName("softCard")
        cl = hbox(cur_page, (16, 14, 16, 14), 12)
        cleft = QVBoxLayout()
        cleft.setSpacing(3)
        cleft.addWidget(make_label("按当前筛选条件", "cardTitle"))
        self.current_filter_label = make_label("还没有筛选条件", "muted", wrap=True)
        cleft.addWidget(self.current_filter_label)
        cl.addLayout(cleft, 1)
        self.add_current_btn = primary_button("添加为歌单方案")
        theme.apply_button_icon(self.add_current_btn, "plus", theme.ON_ACCENT)
        self.add_current_btn.clicked.connect(self._add_scheme_from_current)
        cl.addWidget(self.add_current_btn)
        self.gen_stack.addWidget(cur_page)
        tl.addWidget(self.gen_stack)

        multi_row = hbox()
        multi_row.setSpacing(8)
        self.multi_playlist_check = CleanCheckBox("允许同一首歌进入多个歌单（各歌单内去重）")
        self.multi_playlist_check.setChecked(True)
        self.multi_playlist_check.setToolTip(
            "开启：多标签歌曲可以进入多个不同歌单，但同一歌单内不会重复；\n"
            "关闭：每首歌只按主分类归入第一个命中的歌单。")
        self.multi_playlist_check.toggled.connect(self._on_multi_playlist_toggled)
        self.multi_playlist_hint = make_label("", "tinyMuted", wrap=True)
        multi_row.addWidget(self.multi_playlist_check)
        multi_row.addWidget(self.multi_playlist_hint, 1)
        tl.addLayout(multi_row)

        self.scheme_status_label = make_label("", "tinyMuted", wrap=True)
        tl.addWidget(self.scheme_status_label)

        # 第 4 步整体放进单一纵向滚动容器：窗口较矮时不再挤压顶部模板卡片，
        # 方案列表与模板区一起滚动，避免嵌套滚动和高度不足时的文字重叠。
        scroll = QScrollArea()
        install_auto_hide_scrollbar(scroll)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page_holder = QWidget()
        page_holder.setObjectName("pageRoot")
        page_layout = vbox(page_holder, (0, 0, 6, 10), 12)
        page_layout.addWidget(top_card)
        self.scheme_holder = QWidget()
        self.scheme_holder.setObjectName("pageRoot")
        self.scheme_layout = vbox(self.scheme_holder, (0, 0, 0, 2), 12)
        page_layout.addWidget(self.scheme_holder)
        page_layout.addStretch(1)
        scroll.setWidget(page_holder)
        self.scheme_scroll = scroll
        outer.addWidget(scroll, 1)
        self._on_multi_playlist_toggled(True)
        self._refresh_suggestion_cards()
        return page

    def _on_gen_mode_changed(self, key: str) -> None:
        idx = 1 if key == "current" else 0
        if hasattr(self, "gen_stack"):
            self.gen_stack.setCurrentIndex(idx)
        if hasattr(self, "gen_mode_caption"):
            self.gen_mode_caption.setText(
                "按当前筛选条件直接生成 1 个歌单方案。" if idx else "选择一个模板批量生成多个歌单方案，再逐个改名。")
            if idx:
                self._refresh_suggestion_cards()

    def _dedupe_mode(self) -> str:
        return "same_playlist" if self.multi_playlist_check.isChecked() else "primary_only"

    def _on_multi_playlist_toggled(self, checked: bool) -> None:
        self._scheme_dedupe_mode = "primary_only" if not checked else "same_playlist"
        if hasattr(self, "multi_playlist_hint"):
            self.multi_playlist_hint.setText(
                "已开启：一首多标签歌曲可进入多个不同歌单，各歌单内自动去重。"
                if checked else "已关闭：每首歌只按主分类归入第一个命中的歌单。")
        for card in getattr(self, "_scheme_cards", []):
            card.scheme["dedupe_mode"] = self._scheme_dedupe_mode
            try:
                card.refresh_info()
            except Exception:
                pass
        for s in getattr(self, "schemes", []):
            if isinstance(s, dict):
                s["dedupe_mode"] = self._scheme_dedupe_mode
        if getattr(self, "current_step", -1) == 3 and not getattr(self, "_loading_schemes", False):
            self._update_footer()

    def _suggestion_counts(self) -> tuple[int, int, int]:
        f = self.current_filter or empty_filter()
        smalls: list[str] = []
        if f.get("genres", {}).get("enabled"):
            for s in f["genres"].get("small") or []:
                if s not in smalls:
                    smalls.append(s)
            big_names = set(f["genres"].get("big") or [])
            for big in self.taxonomy:
                if big["name"] in big_names:
                    for child in big.get("children") or []:
                        if child not in smalls:
                            smalls.append(child)
        artists = list(f.get("artists", {}).get("names") or []) if f.get("artists", {}).get("enabled") else []
        tf = f.get("time") or {}
        time_n = 0
        if tf.get("enabled"):
            time_n = len(tf.get("periods") or [])
            if tf.get("custom_start") is not None or tf.get("custom_end") is not None:
                time_n += 1
        return len(smalls), len(artists), time_n

    def _refresh_suggestion_cards(self) -> None:
        if not hasattr(self, "card_small"):
            return
        ns, na, nt = self._suggestion_counts()
        for card, n, empty_desc in (
            (self.card_small, ns, "当前未勾选流派；先到第 3 步选一个大类或小类。"),
            (self.card_artist, na, "当前未勾选歌手；先到第 3 步选择歌手。"),
            (self.card_time, nt, "当前未勾选上线时间；先到第 3 步选择时间段或自定义年份。"),
        ):
            card.set_badge(f"可生成 {n} 个" if n else "未选择条件", "accent" if n else "neutral")
            card.btn.setEnabled(True)
        if hasattr(self, "current_filter_label"):
            enabled = filter_enabled(self.current_filter)
            self.current_filter_label.setText(
                (f"命中 {len(filter_rows(self.rows, self.current_filter, self.taxonomy))} 首 · "
                 f"{schemes_mod.summarize_filter(self.current_filter)}")
                if enabled else "还没有筛选条件：可先点「添加歌单方案」空白新建，或切回「快捷模板」。")

    def _scheme_save_path(self):
        return self.state.paths(self.platform)["schemes"]

    def _save_schemes_now(self) -> None:
        try:
            self.schemes = self._collect_schemes()
            self.state.save_schemes_for(self.platform, self.schemes)
        except Exception:
            pass

    def _collect_schemes(self) -> list[dict]:
        if self._scheme_cards:
            out = [card.get_scheme() for card in self._scheme_cards]
        else:
            out = [normalize_scheme(s) for s in self.schemes]
        mode = getattr(self, "_scheme_dedupe_mode", "same_playlist")
        for s in out:
            s["dedupe_mode"] = mode
        return out

    def _render_schemes(self) -> None:
        _clear_layout(self.scheme_layout)
        self._scheme_cards = []
        if not self.schemes:
            empty = make_card(soft=True)
            el = vbox(empty, (24, 28, 24, 28), 8)
            el.addWidget(make_label("还没有歌单方案", "sectionTitle"))
            el.addWidget(make_label("回到第 3 步勾选一个筛选条件，再点击上方「添加歌单方案」，或直接使用快捷模板。", "muted", wrap=True))
            self.scheme_layout.addWidget(empty)
        for i, s in enumerate(self.schemes):
            card = SchemeCard(i + 1, s, self.rows, self.taxonomy, self.playlists)
            card.changed.connect(self._on_scheme_changed)
            card.removed.connect(self._remove_scheme)
            self._scheme_cards.append(card)
            self.scheme_layout.addWidget(card)
        self.scheme_layout.addStretch(1)
        self.schemes = self._collect_schemes()
        self._refresh_suggestion_cards()
        self._update_footer()

    def _refresh_cards(self) -> None:
        for card in self._scheme_cards:
            card.refresh_rows(self.rows, self.taxonomy)

    def _on_scheme_changed(self) -> None:
        self.schemes = self._collect_schemes()
        self._save_schemes_now()
        self._update_footer()

    def _remove_scheme(self, card: SchemeCard) -> None:
        if card in self._scheme_cards:
            self._scheme_cards.remove(card)
        self.schemes = [c.get_scheme() for c in self._scheme_cards]
        self._render_schemes()
        self._save_schemes_now()

    def _scheme_problem(self) -> str:
        schemes = self._collect_schemes()
        if not schemes:
            return "请先添加至少一个歌单方案。"
        usable = [s for s in schemes if s.get("target") != "skip"]
        if not usable:
            return "所有方案都设为跳过，没有可执行的歌单。"
        for i, s in enumerate(schemes):
            if s.get("target") == "skip":
                continue
            err = validate_scheme(s)
            if err:
                return f"第 {i + 1} 个方案：{err}。"
            preview = preview_scheme(self.rows, s, self.taxonomy, self.playlists)
            if preview.get("error"):
                return f"第 {i + 1} 个方案：{preview['error']}。"
            if preview["matched_count"] == 0:
                return f"第 {i + 1} 个方案「{s.get('name', '')}」命中 0 首，请调整条件或设为跳过。"
        return ""

    def _add_scheme_from_current(self) -> None:
        if not filter_enabled(self.current_filter):
            QMessageBox.information(self, "还没有筛选条件", "请先回到第 3 步勾选至少一个条件，或使用下方快捷模板。")
            return
        new_scheme = normalize_scheme(schemes_mod.new_scheme("", "new", "", copy.deepcopy(self.current_filter)))
        new_scheme["dedupe_mode"] = self._dedupe_mode()
        self.schemes = self._collect_schemes() + [new_scheme]
        self._render_schemes()
        self._save_schemes_now()
        QTimer.singleShot(50, lambda: self.scheme_scroll.verticalScrollBar().setValue(self.scheme_scroll.verticalScrollBar().maximum()))

    def _append_schemes(self, new_schemes: list[dict]) -> None:
        if not new_schemes:
            return
        # 若是从第 3 步自动带过来的唯一空白方案，用模板生成时自动移除，避免重复
        existing = self._collect_schemes()
        if (len(existing) == 1 and not str(existing[0].get("name") or "").strip()
                and existing[0].get("target") != "skip"):
            existing = []
        mode = self._dedupe_mode()
        added = []
        for raw in new_schemes:
            ns = normalize_scheme(raw)
            ns["dedupe_mode"] = mode
            added.append(ns)
        self.schemes = existing + added
        self._render_schemes()
        self._save_schemes_now()
        self.scheme_status_label.setText(f"已生成 {len(new_schemes)} 个方案；歌单名称和筛选条件都可以继续修改。")
        QTimer.singleShot(50, lambda: self.scheme_scroll.verticalScrollBar().setValue(self.scheme_scroll.verticalScrollBar().maximum()))

    def _template_by_small(self) -> None:
        f = self.current_filter
        selected: list[str] = []
        if f["genres"]["enabled"]:
            smalls = list(f["genres"].get("small") or [])
            selected.extend([s for s in smalls if s not in selected])
            big_names = set(f["genres"].get("big") or [])
            if big_names:
                for big in self.taxonomy:
                    if big["name"] in big_names:
                        for child in big.get("children") or []:
                            if child not in selected:
                                selected.append(child)
        if not selected:
            QMessageBox.information(self, "没有可拆分的流派", "请先在第 3 步勾选流派大类或小类，再使用「按小类拆分」。")
            return
        out = []
        for small in selected:
            nf = empty_filter()
            nf["genres"] = {"enabled": True, "big": [], "small": [small]}
            out.append(schemes_mod.new_scheme(small, "new", "", nf))
        self._append_schemes(out)

    def _template_by_artist(self) -> None:
        f = self.current_filter
        names = list(f["artists"].get("names") or []) if f["artists"]["enabled"] else []
        if not names:
            QMessageBox.information(self, "没有可拆分的歌手", "请先在第 3 步勾选歌手，再使用「按歌手拆分」。")
            return
        out = []
        for name in names:
            nf = empty_filter()
            nf["artists"] = {"enabled": True, "names": [name]}
            out.append(schemes_mod.new_scheme(name, "new", "", nf))
        self._append_schemes(out)

    def _template_by_time(self) -> None:
        f = self.current_filter
        tf = f["time"]
        if not tf["enabled"]:
            QMessageBox.information(self, "没有可拆分的时间段", "请先在第 3 步勾选上线时间，再使用「按时间段拆分」。")
            return
        out = []
        for key in tf.get("periods") or []:
            nf = empty_filter()
            nf["time"] = {"enabled": True, "periods": [key], "custom_start": None, "custom_end": None}
            out.append(schemes_mod.new_scheme(PERIOD_LABELS.get(key, key), "new", "", nf))
        lo, hi = tf.get("custom_start"), tf.get("custom_end")
        if lo is not None or hi is not None:
            nf = empty_filter()
            nf["time"] = {"enabled": True, "periods": [], "custom_start": lo, "custom_end": hi}
            label = f"{lo if lo is not None else '不限'}–{hi if hi is not None else '不限'}"
            out.append(schemes_mod.new_scheme(label, "new", "", nf))
        if not out:
            QMessageBox.information(self, "没有可拆分的时间段", "请先勾选一个时间段或填写自定义年份。")
            return
        self._append_schemes(out)

    def _load_playlists_async(self) -> None:
        if self.current_step != 3:
            return
        self.scheme_status_label.setText("正在读取账号歌单…")
        self.refresh_pl_btn.setEnabled(False)
        platform = self.platform

        def work(_log):
            return self.state.platform(platform).list_playlists()

        def done(playlists):
            if platform != self.platform:
                return
            self.refresh_pl_btn.setEnabled(True)
            self.playlists = list(playlists or [])
            for card in self._scheme_cards:
                card.refresh_targets(self.playlists)
            editable = [p for p in self.playlists if p.get("kind") == "created"]
            self.scheme_status_label.setText(
                f"已读取 {len(editable)} 个可添加的自建歌单；「喜欢」和收藏歌单为只读，不会出现在目标里。")
            self._update_footer()

        def failed(msg):
            if platform != self.platform:
                return
            self.refresh_pl_btn.setEnabled(True)
            self.scheme_status_label.setText(f"读取账号歌单失败：{msg}（仍可选择「新建歌单」或「跳过」）")
            self._update_footer()

        run_task(self, work, done, failed)

    # =====================================================================
    # 第 5 步：预览与同步
    # =====================================================================
    def _build_preview_step(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.setSpacing(10)
        scroll = _AutoSizeScrollArea()
        install_auto_hide_scrollbar(scroll)
        scroll.setWidgetResizable(False)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll, 1)
        holder = QWidget()
        holder.setObjectName("pageRoot")
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(0, 0, 8, 4)
        hl.setSpacing(10)

        top_card = make_card()
        top_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        tl = vbox(top_card, (20, 8, 20, 8), 6)
        row = hbox()
        left = QVBoxLayout()
        left.setSpacing(2)
        self.preview_summary_label = make_label("正在准备预览…", "sectionTitle")
        left.addWidget(self.preview_summary_label)
        row.addLayout(left, 1)
        self.preview_again_btn = secondary_button("重新预览")
        theme.apply_button_icon(self.preview_again_btn, "refresh", theme.TEXT, 16)
        self.preview_again_btn.clicked.connect(lambda: self._generate_preview())
        self.advanced_btn = ghost_button("高级设置")
        theme.apply_button_icon(self.advanced_btn, "settings", theme.ACCENT, 16)
        self.advanced_btn.clicked.connect(self._toggle_advanced)
        row.addWidget(self.preview_again_btn)
        row.addWidget(self.advanced_btn)
        tl.addLayout(row)
        stats_row = hbox()
        stats_row.setSpacing(10)
        self.preview_schemes_card = StatCard("歌单方案", "0", "已勾选可执行方案", accent=True)
        self.preview_songs_card = StatCard("将新增歌曲", "0", "自动跳过歌单内已存在曲目")
        self.preview_dup_card = StatCard("跨歌单重复", "0", "同一首歌进入多个歌单")
        stats_row.addWidget(self.preview_schemes_card, 1)
        stats_row.addWidget(self.preview_songs_card, 1)
        stats_row.addWidget(self.preview_dup_card, 1)
        tl.addLayout(stats_row)
        self.preview_caption = make_label("", "muted", wrap=True)
        self.preview_caption.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tl.addWidget(self.preview_caption)
        self.advanced_frame = QFrame()
        self.advanced_frame.setObjectName("softCard")
        self.advanced_frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        al = hbox(self.advanced_frame, (12, 3, 12, 3), 8)
        al.addWidget(make_label("每批", "muted"))
        self.batch_spin = QSpinBox()
        self.batch_spin.setRange(1, 500)
        self.batch_spin.setValue(50)
        self.batch_spin.setFixedWidth(88)
        self.batch_spin.setFixedHeight(30)
        self.batch_spin.setToolTip("每次提交给平台的歌曲数量，过大或过小都不推荐")
        al.addWidget(self.batch_spin)
        al.addWidget(make_label("首", "muted"))
        al.addSpacing(8)
        al.addWidget(make_label("批间隔", "muted"))
        self.sleep_spin = QDoubleSpinBox()
        self.sleep_spin.setRange(0.0, 10.0)
        self.sleep_spin.setSingleStep(0.1)
        self.sleep_spin.setDecimals(1)
        self.sleep_spin.setValue(0.6)
        self.sleep_spin.setFixedWidth(88)
        self.sleep_spin.setFixedHeight(30)
        self.sleep_spin.setToolTip("每一批提交完成后等待的秒数，过小容易触发平台风控")
        al.addWidget(self.sleep_spin)
        al.addWidget(make_label("秒", "muted"))
        al.addSpacing(10)
        al.addWidget(make_label("间隔过小易触发风控，建议保持默认。", "tinyMuted"))
        al.addStretch(1)

        self.advanced_placeholder = QWidget()
        pl = hbox(self.advanced_placeholder, (12, 0, 12, 0), 8)
        self.advanced_summary_label = make_label("", "tinyMuted")
        pl.addWidget(self.advanced_summary_label)
        pl.addStretch(1)

        # 固定高度占位：展开/收起只切页，不增删布局高度，避免统计卡被压扁或整页重排。
        self.advanced_stack = QStackedWidget()
        self.advanced_stack.setObjectName("advancedStack")
        self.advanced_stack.setFixedHeight(36)
        self.advanced_stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.advanced_stack.addWidget(self.advanced_placeholder)
        self.advanced_stack.addWidget(self.advanced_frame)
        self.advanced_stack.setCurrentIndex(0)
        tl.addWidget(self.advanced_stack)
        hl.addWidget(top_card)

        self.batch_spin.valueChanged.connect(self._update_advanced_summary)
        self.sleep_spin.valueChanged.connect(self._update_advanced_summary)
        self._update_advanced_summary()

        table_card = make_card()
        tcl = vbox(table_card, (12, 8, 12, 8), 4)
        self.preview_table = QTableWidget()
        configure_table(self.preview_table, [
            "执行", "歌单名称", "目标", "筛选条件", "命中", "已在歌单", "待新增", "当前数量", "预计总数", "状态",
        ], stretch_col=3, checkable=True)
        for col, w in ((0, 36), (1, 108), (2, 104), (3, 180), (4, 48), (5, 64), (6, 58), (7, 64), (8, 64), (9, 102)):
            self.preview_table.setColumnWidth(col, w)
        self.preview_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.preview_table.verticalHeader().setDefaultSectionSize(42)
        self.preview_table.setMinimumHeight(84)
        self.preview_table.itemChanged.connect(self._on_preview_item_changed)
        self.preview_table.cellDoubleClicked.connect(self._on_preview_double_click)
        tcl.addWidget(self.preview_table)
        hl.addWidget(table_card, 1)

        bottom_card = make_card()
        bcl = vbox(bottom_card, (16, 6, 16, 6), 2)
        log_head = hbox()
        log_head.setSpacing(8)
        log_head.addWidget(make_label("同步日志", "cardTitle"))
        self.preview_status_label = make_label("", "muted")
        log_head.addWidget(self.preview_status_label, 1)
        self.stop_btn = danger_button("停止任务")
        self.stop_btn.clicked.connect(self._cancel_job)
        self.stop_btn.setVisible(False)
        self.apply_btn = primary_button("开始同步")
        theme.apply_button_icon(self.apply_btn, "play", theme.ON_ACCENT, 16)
        self.apply_btn.clicked.connect(self._start_apply)
        self.apply_btn.setEnabled(False)
        log_head.addWidget(self.stop_btn)
        log_head.addWidget(self.apply_btn)
        bcl.addLayout(log_head)
        self.preview_log = QPlainTextEdit()
        self.preview_log.setReadOnly(True)
        self.preview_log.setFixedHeight(48)
        self.preview_log.setPlaceholderText("确认预览并点击「开始同步」后，执行日志会显示在这里。")
        install_auto_hide_scrollbar(self.preview_log)
        bcl.addWidget(self.preview_log)
        outer.addWidget(bottom_card)

        self.preview_scroll = scroll
        self.preview_holder = holder
        scroll.setWidget(holder)
        return page

    def _update_advanced_summary(self, *_args) -> None:
        if not hasattr(self, "advanced_summary_label") or not hasattr(self, "batch_spin"):
            return
        self.advanced_summary_label.setText(
            f"每批 {self.batch_spin.value()} 首 · 批间隔 {self.sleep_spin.value():.1f} 秒"
            " · 平台有频率限制，间隔过小容易触发风控"
        )

    def _toggle_advanced(self) -> None:
        if not hasattr(self, "advanced_stack"):
            return
        visible = self.advanced_stack.currentIndex() != 1
        self.advanced_stack.setCurrentIndex(1 if visible else 0)
        self.advanced_btn.setText("高级设置（收起）" if visible else "高级设置")
        self._update_advanced_summary()

    def _enter_preview_step(self) -> None:
        self._apply_done = False
        self._preview_loading = False
        self._clear_preview_table()
        if hasattr(self, "batch_spin"):
            if getattr(self, "_pacing_platform", None) != self.platform:
                self._pacing_platform = self.platform
                if self.platform == "netease":
                    self.batch_spin.setMaximum(100)
                    self.batch_spin.setValue(20)
                    self.sleep_spin.setValue(2.5)
                else:
                    self.batch_spin.setMaximum(500)
                    self.batch_spin.setValue(50)
                    self.sleep_spin.setValue(0.6)
        self.preview_summary_label.setText("正在准备预览…")
        self.preview_caption.setText("正在读取账号歌单并检查已有曲目，请稍候。")
        self.preview_log.clear()
        self.preview_status_label.setText("")
        self.apply_btn.setEnabled(False)
        self.stop_btn.setVisible(False)
        self._generate_preview()

    def _clear_preview_table(self) -> None:
        if not hasattr(self, "preview_table"):
            return
        self._filling_preview = True
        self.preview_table.setRowCount(0)
        self._filling_preview = False

    def _generate_preview(self, keep_apply_done: bool = False) -> None:
        if self.job_active or self._preview_loading:
            return
        self._save_schemes_now()
        schemes = [normalize_scheme(s) for s in self._collect_schemes()]
        self.schemes = schemes
        rows = self.rows
        taxonomy = self.taxonomy
        platform = self.platform
        state = self.state
        self._preview_loading = True
        if not keep_apply_done:
            self._apply_done = False
        self.apply_btn.setEnabled(False)
        self.preview_summary_label.setText("正在准备预览…")
        self.preview_caption.setText("正在读取账号歌单并检查已有曲目，请稍候。")
        self._update_footer()

        def work(log):
            p = state.platform(platform)
            log("读取账号歌单…")
            playlists = p.list_playlists()
            existing_map: dict[str, list[dict]] = {}
            editable = [x for x in playlists if x.get("kind") == "created"]
            for s in schemes:
                if not s.get("enabled", True) or s.get("target") == "skip":
                    continue
                pid = ""
                if s.get("target") == "existing":
                    pid = str(s.get("playlist_id") or "")
                elif s.get("target") == "new":
                    entry = next((x for x in editable if (x.get("name") or "") == s.get("name")), None)
                    pid = str(entry.get("id")) if entry else ""
                if pid and pid not in existing_map:
                    log(f"读取已有歌单「{s.get('name', '')}」曲目…")
                    try:
                        existing_map[pid] = p.list_tracks(pid)
                    except Exception:
                        existing_map[pid] = []
            previews = preview_schemes(rows, schemes, taxonomy, playlists, existing_map)
            return {"playlists": playlists, "existing_map": existing_map, "previews": previews}

        def done(result):
            if platform != self.platform:
                return
            self._preview_loading = False
            self.playlists = result["playlists"]
            self.existing_tracks_map = result["existing_map"]
            self.previews = result["previews"]
            for card in self._scheme_cards:
                card.refresh_targets(self.playlists)
            self._fill_preview_table()
            self._update_footer()

        def failed(msg):
            if platform != self.platform:
                return
            self._preview_loading = False
            self.preview_summary_label.setText("预览失败")
            self.preview_caption.setText(msg)
            self.apply_btn.setEnabled(False)
            QMessageBox.warning(self, "预览失败", msg)
            self._update_footer()

        run_task(self, work, done, failed)

    def _fill_preview_table(self) -> None:
        self._filling_preview = True
        self.preview_table.setRowCount(len(self.previews))
        for i, p in enumerate(self.previews):
            chk = QTableWidgetItem("")
            chk.setFlags(chk.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            executable = (not p.get("error")) and p.get("action") != "skip"
            chk.setCheckState(Qt.CheckState.Checked if executable else Qt.CheckState.Unchecked)
            if not executable:
                chk.setFlags(chk.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.preview_table.setItem(i, 0, chk)
            self.preview_table.setItem(i, 1, QTableWidgetItem(p.get("name") or "（未命名）"))
            target = p.get("action_label", "")
            if p.get("playlist_name"):
                target += f" · {p['playlist_name']}"
            self.preview_table.setItem(i, 2, QTableWidgetItem(target))
            self.preview_table.setItem(i, 3, QTableWidgetItem(p.get("summary", "")))
            for j, key in ((4, "matched_count"), (5, "already_count"), (6, "will_add_count"),
                           (7, "current_count"), (8, "expected_total")):
                item = QTableWidgetItem(str(p.get(key, 0)))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if j == 6:
                    item.setForeground(QColor(theme.ACCENT))
                self.preview_table.setItem(i, j, item)
            status, color = self._preview_status_text(p)
            sitem = QTableWidgetItem(status)
            sitem.setForeground(QColor(color))
            sitem.setToolTip(p.get("note") or p.get("error") or "")
            self.preview_table.setItem(i, 9, sitem)
            self.preview_table.setRowHeight(i, 42)
        self._filling_preview = False
        self._update_preview_summary()

    @staticmethod
    def _preview_status_text(p: dict) -> tuple[str, str]:
        if p.get("error"):
            return "配置错误：" + p["error"], theme.DANGER
        if p.get("action") == "skip":
            return "跳过", theme.TEXT_TERTIARY
        if p.get("will_add_count", 0) == 0:
            return "已在歌单，无需新增", theme.TEXT_SECONDARY
        return "可执行", theme.SUCCESS

    def _selected_preview_indices(self) -> list[int]:
        out = []
        for i, p in enumerate(self.previews):
            item = self.preview_table.item(i, 0)
            if item and item.checkState() == Qt.CheckState.Checked and not p.get("error") and p.get("action") != "skip":
                out.append(i)
        return out

    def _on_preview_item_changed(self, item) -> None:
        if self._filling_preview or item.column() != 0:
            return
        self._update_preview_summary()

    def _update_preview_summary(self) -> None:
        if not hasattr(self, "preview_summary_label"):
            return
        if not self.previews:
            self.preview_summary_label.setText("没有可预览的歌单方案")
            self.preview_caption.setText("请回到上一步添加歌单方案。")
            if hasattr(self, "preview_schemes_card"):
                self.preview_schemes_card.set_value("0", "已勾选可执行方案")
                self.preview_songs_card.set_value("0", "自动跳过歌单内已存在曲目")
                self.preview_dup_card.set_value("0", "同一首歌进入多个歌单")
            self.apply_btn.setEnabled(False)
            return
        idxs = self._selected_preview_indices()
        sel = [self.previews[i] for i in idxs]
        matched = sum(p.get("matched_count", 0) for p in sel)
        already = sum(p.get("already_count", 0) for p in sel)
        will = sum(p.get("will_add_count", 0) for p in sel)
        dup_stats = cross_playlist_stats(sel)
        dup_n = int(dup_stats.get("duplicate_songs", 0) or 0)
        mode_note = "已开启多歌单（同一首歌可进入多个歌单）" if self._dedupe_mode() == "same_playlist" else "仅按主分类归入"
        self.preview_summary_label.setText(f"已选 {len(sel)} / {len(self.previews)} 个方案 · 本次待新增 {will} 首")
        if hasattr(self, "preview_schemes_card"):
            self.preview_schemes_card.set_value(str(len(sel)), f"共 {len(self.previews)} 个方案")
            self.preview_songs_card.set_value(str(will), f"命中 {matched} 首 · 已在歌单 {already} 首")
            self.preview_dup_card.set_value(str(dup_n), f"多占 {int(dup_stats.get('duplicate_extra', 0) or 0)} 个名额 · {mode_note}")
        budget_note = ""
        if self.platform == "netease":
            from ..app import NETEASE_MAX_SONGS_PER_TASK, NETEASE_MAX_SCHEMES_PER_TASK
            budget_note = f" 保守预算：单次 ≤{NETEASE_MAX_SONGS_PER_TASK} 首 / ≤{NETEASE_MAX_SCHEMES_PER_TASK} 个歌单。"
        self.preview_caption.setText(
            f"命中 {matched} 首，已在歌单 {already} 首（自动跳过）；跨歌单重复 {dup_n} 首。"
            " 双击任意一行可查看命中歌曲。"
            + budget_note
            + (" 同步完成后才能继续核对。" if not self._apply_done else " 已同步，可点击右下角继续。")
        )
        cooling = False
        if self.platform == "netease":
            try:
                cooling = bool(self.state.platform("netease").in_cooldown())
            except Exception:
                cooling = bool((self.account_status or {}).get("risk_cooldown"))
        self.apply_btn.setEnabled(bool(sel) and not self.job_active and not self._preview_loading and not cooling)
        self._update_footer()

    def _on_preview_double_click(self, row: int, _col: int) -> None:
        if 0 <= row < len(self.previews):
            p = self.previews[row]
            dlg = QuickLookDialog(f"{p.get('name') or '未命名'} · 命中歌曲",
                                  f"共 {p.get('matched_count', 0)} 首 · 双击任意歌曲即可试听；{p.get('summary', '')}",
                                  p.get("matched_rows") or [], self.taxonomy, self)
            dlg.play_requested.connect(lambda q, i: self.play_requested.emit(self.platform, q, i, True))
            dlg.exec()

    def _start_apply(self) -> None:
        if self.job_active or self._preview_loading:
            return
        idxs = self._selected_preview_indices()
        if not idxs:
            return
        sel = [self.previews[i] for i in idxs]
        schemes_all = self._collect_schemes()
        if len(schemes_all) != len(self.previews):
            schemes_all = [s for s in self.schemes if s.get("enabled", True)]
        run_list = []
        for idx in idxs:
            if idx < len(schemes_all):
                s = normalize_scheme(copy.deepcopy(schemes_all[idx]))
                s["enabled"] = True
                run_list.append(s)
        if not run_list:
            return
        new_count = sum(1 for p in sel if p.get("action") == "create_then_add")
        exist_count = sum(1 for p in sel if p.get("action") == "add_to_existing")
        will = sum(p.get("will_add_count", 0) for p in sel)
        budget_confirmed = False
        if self.platform == "netease":
            p = self.state.platform("netease")
            try:
                if p.in_cooldown():
                    self._show_netease_cooldown()
                    return
            except Exception:
                pass
            from ..app import NETEASE_MAX_SONGS_PER_TASK, NETEASE_MAX_SCHEMES_PER_TASK
            if will > NETEASE_MAX_SONGS_PER_TASK or len(run_list) > NETEASE_MAX_SCHEMES_PER_TASK:
                warn_text = (
                    f"本次计划新增 {will} 首、涉及 {len(run_list)} 个歌单，超过网易云保守写入预算"
                    f"（单次 ≤{NETEASE_MAX_SONGS_PER_TASK} 首 / ≤{NETEASE_MAX_SCHEMES_PER_TASK} 个歌单）。\n\n"
                    "一次发送过多更容易触发平台风控。建议先取消，只勾选一部分方案分多次执行；\n"
                    "如果仍要本次继续，软件会按每批保守节奏发送，但账号仍可能被风控限制。"
                )
                if QMessageBox.question(
                    self, "超出网易云保守预算", warn_text,
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                ) != QMessageBox.StandardButton.Yes:
                    return
                budget_confirmed = True
        text = (
            f"将修改你的音乐账号：\n\n"
            f"• 新建歌单：{new_count} 个\n"
            f"• 添加到已有歌单：{exist_count} 个\n"
            f"• 计划新增歌曲：{will} 首\n\n"
            "已有歌单里已存在的歌曲会自动跳过；不会删除任何旧歌单或喜欢歌曲。\n确认继续？"
        )
        if QMessageBox.question(self, "确认同步歌单", text,
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        options = {
            "schemes": run_list,
            "batch": int(self.batch_spin.value()),
            "sleep": float(self.sleep_spin.value()),
            "planned_songs": will,
            "budget_confirmed": budget_confirmed,
        }
        if not self._start_state_job("apply_schemes", options, self.preview_log, self._on_apply_done, self.preview_status_label):
            return
        self._apply_done = False
        self._preview_loading = False
        self.preview_status_label.setText("正在同步…")
        self.apply_btn.setEnabled(False)
        self.preview_again_btn.setEnabled(False)
        self.stop_btn.setVisible(True)
        self._update_footer()

    def _on_apply_done(self, job: dict) -> None:
        self.stop_btn.setVisible(False)
        self.preview_again_btn.setEnabled(True)
        if job.get("status") == "error":
            self.preview_status_label.setText("同步失败")
            self.preview_log.appendPlainText("失败：" + (job.get("error") or job.get("message") or ""))
            QMessageBox.warning(self, "同步失败", job.get("error") or job.get("message") or "未知错误")
            self._update_preview_summary()
            return
        if job.get("status") == "cancelled":
            self._apply_done = False
            result = job.get("result") or {}
            self.preview_status_label.setText("任务已停止")
            self.preview_log.appendPlainText(
                f"任务已停止：成功 {result.get('total_ok', 0)} 首；可再次点击「开始同步」续传。"
            )
            # 停止后刷新一次歌单数量，避免界面仍停留在旧预览数字。
            self._preview_loading = False
            self._generate_preview()
            return
        result = job.get("result") or {}
        if job.get("risk_blocked") or result.get("risk_blocked"):
            self.preview_status_label.setText("已触发网易云风控，任务中止")
            self.preview_log.appendPlainText(
                "网易云风控拦截：任务已中止，剩余曲目未发送；已进入 24 小时冷却。"
                "本地分类和歌单方案导出仍可使用。"
            )
            self._apply_done = False
            self.apply_btn.setEnabled(False)
            self._update_footer()
            return
        self._apply_done = True
        self.preview_status_label.setText(f"同步完成：成功 {result.get('total_ok', 0)} 首")
        self.preview_log.appendPlainText(
            f"同步完成：成功 {result.get('total_ok', 0)} 首 / 提交 {result.get('total_submitted', 0)} 首。"
        )
        # 刷新一次现有歌单曲目数量（不重置“已同步”状态）
        self._preview_loading = False
        self._generate_preview(keep_apply_done=True)

    # =====================================================================
    # 第 6 步：核对与维护
    # =====================================================================
    def _build_verify_step(self) -> QWidget:
        page = QWidget()
        page_outer = QVBoxLayout(page)
        page_outer.setContentsMargins(0, 0, 0, 0)
        page_outer.setSpacing(0)
        scroll = QScrollArea()
        install_auto_hide_scrollbar(scroll)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        holder.setObjectName("pageRoot")
        outer = QVBoxLayout(holder)
        outer.setContentsMargins(0, 0, 6, 2)
        outer.setSpacing(10)
        top_card = make_card()
        tl = hbox(top_card, (22, 18, 22, 18), 16)
        left = QVBoxLayout()
        left.setSpacing(3)
        left.addWidget(make_label("核对歌单数量", "sectionTitle"))
        self.verify_summary_label = make_label("正在核对…", "statValue")
        self.verify_caption = make_label("", "muted", wrap=True)
        left.addWidget(self.verify_summary_label)
        left.addWidget(self.verify_caption)
        tl.addLayout(left, 1)
        right_col = QVBoxLayout()
        right_col.setSpacing(8)
        self.fix_btn = primary_button("补齐差异")
        theme.apply_button_icon(self.fix_btn, "check", theme.ON_ACCENT, 16)
        self.fix_btn.setToolTip("按原方案重新读取歌单，只补上缺少的曲目，不会删除已有歌曲")
        self.fix_btn.clicked.connect(self._repair_verify_diffs)
        self.fix_btn.setVisible(False)
        right_col.addWidget(self.fix_btn)
        self.verify_btn = secondary_button("重新核对")
        theme.apply_button_icon(self.verify_btn, "refresh", theme.TEXT, 16)
        self.verify_btn.clicked.connect(self._enter_verify_step)
        right_col.addWidget(self.verify_btn)
        self.finish_btn = primary_button("完成，去歌单管理")
        theme.apply_button_icon(self.finish_btn, "playlist", theme.ON_ACCENT)
        self.finish_btn.clicked.connect(self._finish_wizard)
        self.finish_btn.setEnabled(False)
        right_col.addWidget(self.finish_btn)
        self.restart_btn = secondary_button("再整理一批")
        theme.apply_button_icon(self.restart_btn, "plus", theme.TEXT, 16)
        self.restart_btn.clicked.connect(self._restart_wizard)
        right_col.addWidget(self.restart_btn)
        right_col.addStretch(1)
        tl.addLayout(right_col)
        outer.addWidget(top_card)

        table_card = make_card()
        tcl = vbox(table_card, (14, 10, 14, 10), 6)
        self.verify_table = QTableWidget()
        configure_table(self.verify_table, ["歌单名称", "命中", "已成功", "当前数量", "预计总数", "状态", "差异"], stretch_col=0)
        for col, w in ((0, 240), (1, 70), (2, 70), (3, 80), (4, 80), (5, 130), (6, 70)):
            self.verify_table.setColumnWidth(col, w)
        self.verify_table.verticalHeader().setDefaultSectionSize(40)
        tcl.addWidget(self.verify_table)
        outer.addWidget(table_card, 1)

        log_card = make_card()
        ll = vbox(log_card, (16, 12, 16, 12), 6)
        ll.addWidget(make_label("核对日志", "cardTitle"))
        self.verify_log = QPlainTextEdit()
        self.verify_log.setReadOnly(True)
        self.verify_log.setFixedHeight(100)
        self.verify_log.setPlaceholderText("核对结果会显示在这里。")
        ll.addWidget(self.verify_log)
        outer.addWidget(log_card)
        outer.addStretch(1)
        scroll.setWidget(holder)
        page_outer.addWidget(scroll, 1)
        return page

    def _clear_verify_table(self) -> None:
        if not hasattr(self, "verify_table"):
            return
        self._filling_verify = True
        self.verify_table.setRowCount(0)
        self._filling_verify = False

    def _enter_verify_step(self) -> None:
        if self.job_active:
            return
        self._verify_done = False
        self._verify_result = None
        if hasattr(self, "finish_btn"):
            self.finish_btn.setEnabled(False)
        if hasattr(self, "fix_btn"):
            self.fix_btn.setVisible(False)
            self.fix_btn.setEnabled(False)
        self.verify_summary_label.setText("正在核对…")
        self.verify_caption.setText("正在读取账号歌单的最新曲目数量。")
        self._clear_verify_table()
        paths = self.state.paths(self.platform)
        if not paths["schemes_report"].exists():
            self.verify_summary_label.setText("还没有同步记录")
            self.verify_caption.setText("请先在第 5 步完成一次同步，再回来核对。")
            self._update_footer()
            return
        self._start_state_job("verify_schemes", {}, self.verify_log, self._on_verify_done, self.footer_hint)
        self._update_footer()

    def _on_verify_done(self, job: dict) -> None:
        if job.get("status") == "error":
            self.verify_summary_label.setText("核对失败")
            self.verify_caption.setText(job.get("error") or job.get("message") or "")
            self.verify_log.appendPlainText("失败：" + (job.get("error") or job.get("message") or ""))
            self._verify_done = False
            self._update_footer()
            return
        result = job.get("result") or {}
        self._verify_result = result
        self._verify_done = True
        if hasattr(self, "finish_btn"):
            self.finish_btn.setEnabled(True)
        rows = result.get("rows") or []
        all_ok = bool(result.get("all_ok")) and bool(rows)
        fixable = [
            r for r in rows
            if r.get("status") == "missing_playlist"
            or (isinstance(r.get("diff"), int) and r.get("diff") < 0)
        ]
        self.verify_summary_label.setText("全部一致" if all_ok else ("没有可核对项" if not rows else "发现差异"))
        self.verify_summary_label.setStyleSheet(f"color: {theme.SUCCESS if all_ok else (theme.WARNING if rows else theme.TEXT_SECONDARY)};")
        if all_ok:
            caption = f"共 {len(rows)} 个歌单 · 已按本次同步记录与账号当前数量逐项核对，数量一致。"
        elif fixable:
            missing = 0
            for r in fixable:
                diff = r.get("diff")
                if isinstance(diff, int) and diff < 0:
                    missing += -diff
                else:
                    missing += max(0, int(r.get("target", 0) or 0) - int(r.get("actual", 0) or 0))
            caption = (
                f"共 {len(rows)} 个歌单 · 有 {len(fixable)} 个歌单缺少约 {missing} 首；"
                "点击「补齐差异」会按原方案只添加缺少的曲目，不会删除已有歌曲。"
            )
        elif rows:
            caption = f"共 {len(rows)} 个歌单 · 当前数量与同步记录有差异，请到「歌单管理」里核对（软件不会自动删除歌曲）。"
        else:
            caption = "没有可核对的歌单记录。"
        self.verify_caption.setText(caption)
        if hasattr(self, "fix_btn"):
            self.fix_btn.setVisible(bool(fixable))
            self.fix_btn.setEnabled(bool(fixable))
        self._filling_verify = True
        self.verify_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            values = [r.get("playlist_name") or r.get("name") or "", r.get("target", 0), r.get("ok", 0),
                      r.get("actual") if r.get("actual") is not None else "—",
                      r.get("expected") if r.get("expected") is not None else "—"]
            for j, v in enumerate(values):
                item = QTableWidgetItem(str(v))
                if j > 0:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.verify_table.setItem(i, j, item)
            status_map = {"ok": ("一致", theme.SUCCESS), "different": ("有差异", theme.WARNING),
                          "missing_playlist": ("歌单不存在", theme.DANGER)}
            label, color = status_map.get(r.get("status"), (r.get("status", ""), theme.TEXT_SECONDARY))
            sitem = QTableWidgetItem(label)
            sitem.setForeground(QColor(color))
            self.verify_table.setItem(i, 5, sitem)
            diff = r.get("diff")
            ditem = QTableWidgetItem("—" if diff is None else (f"+{diff}" if diff > 0 else str(diff)))
            ditem.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if diff not in (None, 0):
                ditem.setForeground(QColor(theme.WARNING))
            self.verify_table.setItem(i, 6, ditem)
            self.verify_table.setRowHeight(i, 40)
        self._filling_verify = False
        self._update_footer()

    def _repair_verify_diffs(self) -> None:
        if self.job_active or self._verify_done is False:
            return
        rows = (self._verify_result or {}).get("rows") or []
        fixable = [
            r for r in rows
            if r.get("status") == "missing_playlist"
            or (isinstance(r.get("diff"), int) and r.get("diff") < 0)
        ]
        if not fixable:
            return
        try:
            saved = {str(s.get("id")): s for s in self.state.get_schemes(self.platform)}
        except Exception:
            saved = {}
        repair_schemes = []
        missing_total = 0
        for r in fixable:
            src = saved.get(str(r.get("id")))
            if not src:
                continue
            cs = normalize_scheme(copy.deepcopy(src))
            cs["enabled"] = True
            pid = str(r.get("playlist_id") or "")
            if r.get("status") == "missing_playlist" or not pid:
                cs["target"] = "new"
                cs["playlist_id"] = ""
            else:
                cs["target"] = "existing"
                cs["playlist_id"] = pid
            repair_schemes.append(cs)
            diff = r.get("diff")
            if isinstance(diff, int) and diff < 0:
                missing_total += -diff
            else:
                missing_total += max(0, int(r.get("target", 0) or 0) - int(r.get("actual", 0) or 0))
        if not repair_schemes:
            QMessageBox.information(self, "无法补齐", "原歌单方案已不存在或已被修改，请到「歌单管理」里手动处理差异。")
            return
        if self.platform == "netease":
            try:
                if self.state.platform("netease").in_cooldown():
                    self._show_netease_cooldown()
                    return
            except Exception:
                pass
        text = (
            f"检测到 {len(repair_schemes)} 个歌单有差异，预计缺少 {missing_total} 首。\n\n"
            "将按原方案重新读取歌单，只补齐缺少的曲目；已有歌曲不会重复添加，也不会删除任何歌曲。\n确认开始补齐？"
        )
        if QMessageBox.question(
            self, "补齐差异", text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        ) != QMessageBox.StandardButton.Yes:
            return
        batch = int(self.batch_spin.value()) if hasattr(self, "batch_spin") else (50 if self.platform == "qq" else 20)
        sleep = float(self.sleep_spin.value()) if hasattr(self, "sleep_spin") else (0.6 if self.platform == "qq" else 2.5)
        options = {
            "schemes": repair_schemes,
            "batch": batch,
            "sleep": sleep,
            "planned_songs": missing_total,
            "budget_confirmed": self.platform == "netease" and missing_total > 100,
        }
        if not self._start_state_job("apply_schemes", options, self.verify_log, self._on_verify_fix_done, self.footer_hint):
            return
        self._verify_done = False
        for btn_name in ("verify_btn", "finish_btn", "restart_btn", "fix_btn"):
            btn = getattr(self, btn_name, None)
            if btn is not None:
                btn.setEnabled(False)
        self.verify_summary_label.setText("正在补齐差异…")
        self.verify_summary_label.setStyleSheet(f"color: {theme.TEXT};")
        self.verify_caption.setText("正在按原方案补齐缺少的曲目，请稍候；可随时点击底部「停止任务」。")
        self._update_footer()

    def _on_verify_fix_done(self, job: dict) -> None:
        if hasattr(self, "verify_btn"):
            self.verify_btn.setEnabled(True)
        if hasattr(self, "restart_btn"):
            self.restart_btn.setEnabled(True)
        if job.get("status") == "error":
            self.verify_summary_label.setText("补齐失败")
            self.verify_caption.setText(job.get("error") or job.get("message") or "")
            self.verify_log.appendPlainText("补齐失败：" + (job.get("error") or job.get("message") or ""))
            if hasattr(self, "finish_btn"):
                self.finish_btn.setEnabled(True)
            QMessageBox.warning(self, "补齐失败", job.get("error") or job.get("message") or "未知错误")
            self._update_footer()
            return
        result = job.get("result") or {}
        if job.get("status") == "cancelled":
            self.verify_log.appendPlainText("补齐任务已停止，正在重新核对当前歌单数量…")
            Toast.show_message(self, "补齐任务已停止", "warning")
        elif job.get("risk_blocked") or result.get("risk_blocked"):
            Toast.show_message(self, "平台风控已中止补齐，已进入冷却", "warning")
        else:
            self.verify_log.appendPlainText(
                f"补齐任务完成：成功 {result.get('total_ok', 0)} 首 / 提交 {result.get('total_submitted', 0)} 首，正在重新核对…"
            )
            Toast.show_message(self, "补齐任务完成，正在重新核对", "success")
        self._verify_done = False
        self._verify_result = None
        self._enter_verify_step()

    # =====================================================================
    # 第 6 步：完成入口
    # =====================================================================
    def _finish_wizard(self) -> None:
        self.navigate_page.emit("playlist")

    def _restart_wizard(self) -> None:
        if self.job_active:
            return
        try:
            self._save_schemes_now()
        except Exception:
            pass
        self.schemes = []
        self._scheme_cards = []
        self.current_filter = empty_filter()
        try:
            self.state.save_schemes_for(self.platform, [])
        except Exception:
            pass
        self._reload_data(update_editor=True)
        self._render_schemes()
        self._go_to(2)
        Toast.show_message(self, "已清空本批条件，开始新一批整理", "info")
