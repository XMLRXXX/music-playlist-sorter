from __future__ import annotations

import copy
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
    QPushButton, QScrollArea, QSpinBox, QStackedWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import theme
from .dialogs import QuickLookDialog, SchemeFilterDialog
from .widgets import (
    FilterEditorWidget, StepRail, configure_table, danger_button, ghost_button,
    hbox, make_card, make_label, page_header, primary_button, secondary_button, vbox,
)
from .workers import run_task
from .. import schemes as schemes_mod
from ..rules import CATEGORY_ORDER
from ..schemes import empty_filter, filter_enabled, filter_rows, normalize_scheme, preview_scheme, preview_schemes, validate_scheme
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
            "padding: 3px 9px; font-weight: 600; font-size: 12px;"
        )
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("输入歌单名称，例如：周杰伦精选 / 夜晚通勤")
        self.name_edit.setText(self.scheme.get("name", ""))
        self.name_edit.setMinimumHeight(36)
        self.name_edit.setStyleSheet("font-size: 14px; font-weight: 500;")
        self.name_edit.textEdited.connect(self._on_name_changed)
        remove_btn = ghost_button("移除")
        remove_btn.clicked.connect(lambda: self.removed.emit(self))
        top.addWidget(self.badge)
        top.addWidget(self.name_edit, 1)
        top.addWidget(remove_btn)
        layout.addLayout(top)

        second = hbox()
        second.addWidget(make_label("目标", "muted"))
        self.target_combo = QComboBox()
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
        self.info_label.setStyleSheet("font-size: 12px;")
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
            color = theme.ACCENT if self.scheme["name"].strip() else theme.WARNING
            if not self.scheme["name"].strip():
                text = "请先填写歌单名称 · " + text
        self.info_label.setText(text)
        self.info_label.setStyleSheet(f"font-size: 12px; color: {color};")

    def get_scheme(self) -> dict:
        # 确保读取用户当前输入的名称
        self.scheme["name"] = self.name_edit.text()
        return normalize_scheme(self.scheme)


class WizardPage(QWidget):
    account_changed = Signal(dict)
    navigate_page = Signal(str)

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

        root = vbox(self, (28, 10, 28, 14), 10)
        root.addLayout(page_header("开始整理", "把「我喜欢的音乐」整理成你自己的歌单，一步一步来。"))
        self.rail = StepRail()
        root.addWidget(self.rail)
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
        self.back_btn.clicked.connect(self._go_back)
        self.cancel_btn = danger_button("停止任务")
        self.cancel_btn.clicked.connect(self._cancel_job)
        self.cancel_btn.setVisible(False)
        self.next_btn = primary_button("下一步")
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

        self._reset_platform_state()
        self._refresh_status_async()

    # =====================================================================
    # 生命周期
    # =====================================================================
    def set_platform(self, platform: str) -> None:
        if platform == self.platform:
            return
        self.platform = platform
        self._reset_platform_state()
        self._refresh_status_async()
        self._go_to(0)

    def _reset_platform_state(self) -> None:
        self.taxonomy = self.state.get_taxonomy()
        self.schemes = self.state.get_schemes(self.platform)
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
        self._reload_data(update_editor=True)
        # 批量默认参数
        self.batch_spin.setValue(50 if self.platform == "qq" else 100)
        self.sleep_spin.setValue(0.6 if self.platform == "qq" else 1.0)
        if hasattr(self, "qr_label"):
            self.qr_label.setPixmap(QPixmap())
            self.qr_label.setText("二维码将在这里显示")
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
            self._update_hit_preview()
        elif index == 3:
            self._reload_data(update_editor=True)
            if not self.schemes and filter_enabled(self.current_filter):
                self.schemes = [normalize_scheme(schemes_mod.new_scheme("", "new", "", copy.deepcopy(self.current_filter)))]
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
            hint = "核对完成，点击「完成」前往歌单管理。" if can_next else ("正在核对歌单数量…" if self.job_active else "点击「核对歌单数量」检查结果。")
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

    # =====================================================================
    # 第 1 步：登录
    # =====================================================================
    def _build_login_step(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 8, 0, 8)
        outer.setSpacing(0)
        card = make_card()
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
        self.qr_label.setStyleSheet(f"color: {theme.TEXT_SECONDARY}; font-size: 13px;")
        qh.addWidget(self.qr_label)
        inner.addWidget(qr_holder, 0, Qt.AlignmentFlag.AlignTop)

        right = QVBoxLayout()
        right.setSpacing(8)
        self.login_platform_title = make_label("登录 QQ 音乐", "sectionTitle")
        self.login_status_title = make_label("未登录", "cardTitle")
        self.login_status_msg = make_label(
            "点击「扫码登录」，用手机 QQ 或 QQ 音乐 App 扫描二维码并确认。", "muted", wrap=True)
        self.login_status_msg.setMinimumHeight(40)
        hint = make_label("• 登录凭证只保存在本机数据目录\n• 不会读取密码，也不会向第三方上传\n• 登录成功后即可在桌面窗口内继续操作", "tinyMuted", wrap=True)
        btns = hbox()
        self.login_btn = primary_button("扫码登录")
        self.login_btn.clicked.connect(self._start_login)
        self.cancel_login_btn = secondary_button("取消登录")
        self.cancel_login_btn.clicked.connect(self._cancel_login)
        self.cancel_login_btn.setVisible(False)
        btns.addWidget(self.login_btn)
        btns.addWidget(self.cancel_login_btn)
        btns.addStretch(1)
        right.addWidget(self.login_platform_title)
        right.addSpacing(2)
        right.addWidget(self.login_status_title)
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

    def _refresh_status_async(self) -> None:
        platform = self.platform

        def work(_log):
            return self.state.platform(platform).status()

        def done(st):
            if platform != self.platform:
                return
            self.account_status = st or {}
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
        qr_version = st.get("qr_version")
        logged = bool(self.account_status.get("logged_in"))
        status = st.get("status")
        if qr_version != self._last_qr_version and (not logged or status in ("starting", "waiting", "scanned", "confirmed")):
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
        self.login_platform_title.setText(f"登录 {name}")
        logged = bool(self.account_status.get("logged_in"))
        st = self.login_state_cache or {}
        status = st.get("status", "")
        active = status in ("starting", "waiting", "scanned", "confirmed")
        if logged and not active:
            self.qr_label.setPixmap(QPixmap())
            self.qr_label.setText("✓\n已登录")
            self.qr_label.setStyleSheet(f"color: {theme.ACCENT}; font-size: 26px; font-weight: 700;")
            self.login_status_title.setText(self.account_status.get("account") or f"{name} 已登录")
            self.login_status_msg.setText("登录状态有效。可以点击右下角「下一步」继续同步「我喜欢的音乐」。")
            self.login_btn.setText("重新扫码登录")
            self.cancel_login_btn.setVisible(False)
            return
        self.qr_label.setStyleSheet(f"color: {theme.TEXT_SECONDARY}; font-size: 13px;")
        messages = {
            "idle": ("未登录", "点击「扫码登录」，用手机 App 扫描二维码并确认。"),
            "starting": ("正在生成二维码…", "请稍候，二维码生成后会自动显示。"),
            "waiting": ("等待扫码", st.get("message") or "请用手机 App 扫码，并在手机上确认。"),
            "scanned": ("已扫码", st.get("message") or "请在手机上点击确认登录。"),
            "confirmed": ("正在登录…", "已确认，正在保存登录凭证。"),
            "expired": ("二维码已过期", st.get("message") or "请重新点击「扫码登录」。"),
            "refused": ("登录被拒绝", st.get("message") or "手机端拒绝了登录，请重新扫码。"),
            "cancelled": ("已取消登录", "可以重新点击「扫码登录」。"),
            "error": ("登录出错", st.get("message") or "请稍后重试。"),
            "success": ("登录成功", "正在读取账号信息…"),
        }
        title, msg = messages.get(status, ("未登录", "点击「扫码登录」，用手机 App 扫描二维码并确认。"))
        self.login_status_title.setText(title)
        self.login_status_msg.setText(msg)
        self.login_btn.setText("扫码登录" if not status or status in ("idle", "cancelled", "error", "refused", "expired") else "重新生成二维码")
        self.cancel_login_btn.setVisible(status in ("starting", "waiting", "scanned", "confirmed"))
        if status in ("idle", "cancelled", "error", "refused", "expired"):
            if not self.qr_label.pixmap() or self.qr_label.pixmap().isNull():
                self.qr_label.setText("二维码将在这里显示")

    # =====================================================================
    # 第 2 步：同步我喜欢
    # =====================================================================
    def _build_sync_step(self) -> QWidget:
        page = QWidget()
        layout = vbox(page, (0, 0, 0, 0), 14)
        card = make_card()
        c = hbox(card, (24, 20, 24, 20), 18)
        left = QVBoxLayout()
        left.setSpacing(2)
        left.addWidget(make_label("我喜欢的音乐", "muted"))
        self.liked_count_label = make_label("—", "bigNumber")
        self.sync_meta_label = make_label("还没有同步数据", "muted", wrap=True)
        left.addWidget(self.liked_count_label)
        left.addWidget(self.sync_meta_label)
        c.addLayout(left, 1)
        btn_col = QVBoxLayout()
        btn_col.setSpacing(8)
        self.sync_btn = primary_button("拉取最新我喜欢")
        self.sync_btn.clicked.connect(self._start_sync)
        self.import_btn = secondary_button("导入 CSV")
        self.import_btn.clicked.connect(self._import_csv)
        btn_col.addWidget(self.sync_btn)
        btn_col.addWidget(self.import_btn)
        btn_col.addStretch(1)
        c.addLayout(btn_col)
        layout.addWidget(card)

        self.sync_banner = _make_banner_frame("banner")
        bl = vbox(self.sync_banner, (16, 12, 16, 12), 4)
        self.sync_updates_label = make_label("", "muted", wrap=True)
        bl.addWidget(self.sync_updates_label)
        layout.addWidget(self.sync_banner)

        info = make_card(soft=True)
        il = vbox(info, (16, 12, 16, 12), 6)
        il.addWidget(make_label("说明", "cardTitle"))
        il.addWidget(make_label(
            "拉取只会读取当前账号的「我喜欢的音乐」并保存本地快照，不会修改歌单或喜欢状态。"
            "首次拉取或歌曲有增减时，会自动按分类规则（旧 11 类 + 新大类/小类）分类。", "muted", wrap=True))
        layout.addWidget(info)

        log_card = make_card()
        ll = vbox(log_card, (18, 14, 18, 14), 8)
        ll.addWidget(make_label("同步日志", "cardTitle"))
        self.sync_log = QPlainTextEdit()
        self.sync_log.setReadOnly(True)
        self.sync_log.setMinimumHeight(130)
        self.sync_log.setPlaceholderText("点击「拉取最新我喜欢」开始；日志会显示在这里。")
        ll.addWidget(self.sync_log)
        layout.addWidget(log_card, 1)
        return page

    def _update_sync_ui(self) -> None:
        data = self.data or {}
        meta = data.get("meta") or {}
        updates = data.get("updates") or {}
        has_liked = bool(data.get("has_liked"))
        total = int(data.get("total", 0) or 0) if has_liked else 0
        self.liked_count_label.setText(str(total) if has_liked else "—")
        if has_liked:
            src = "导入 CSV" if meta.get("source") == "import" else "账号同步"
            when = meta.get("exported_at") or "未知时间"
            classified = "已分类" if data.get("has_classified") else "尚未分类"
            self.sync_meta_label.setText(f"上次同步：{when} · {src} · {classified}")
            added = int(updates.get("added", 0) or 0)
            removed = int(updates.get("removed", 0) or 0)
            self.sync_updates_label.setText(f"与上次快照相比：新增 {added} 首，减少 {removed} 首。同步后会在第 3 步按新分类整理。")
            self.sync_banner.setObjectName("banner")
        else:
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
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(10)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        holder = QWidget()
        holder.setObjectName("pageRoot")
        layout = vbox(holder, (0, 0, 6, 10), 14)
        banner = _make_banner_frame("banner")
        bl = vbox(banner, (16, 11, 16, 11), 0)
        bl.addWidget(make_label("三个条件都是可选项：勾上的才参与筛选；可以只按流派、只按歌手，也可以组合同一类——同一类多选为“或”，不同类之间为“且”。", "muted", wrap=True))
        layout.addWidget(banner)
        self.filter_editor = FilterEditorWidget(self.taxonomy, self.rows, self.current_filter)
        self.filter_editor.changed.connect(self._on_filter_changed)
        layout.addWidget(self.filter_editor)
        layout.addStretch(1)
        scroll.setWidget(holder)
        outer.addWidget(scroll, 1)

        hit_card = make_card()
        hl = hbox(hit_card, (20, 14, 20, 14), 14)
        left = QVBoxLayout()
        left.setSpacing(1)
        left.addWidget(make_label("实时预览", "muted"))
        self.hit_label = make_label("命中 0 首", "metricNumber")
        self.hit_caption = make_label("勾选至少一个条件后即可继续。", "tinyMuted", wrap=True)
        left.addWidget(self.hit_label)
        left.addWidget(self.hit_caption)
        hl.addLayout(left, 1)
        self.view_hit_btn = secondary_button("查看命中歌曲")
        self.view_hit_btn.clicked.connect(self._view_hit_songs)
        self.view_hit_btn.setEnabled(False)
        hl.addWidget(self.view_hit_btn)
        outer.addWidget(hit_card)
        return page

    def _on_filter_changed(self) -> None:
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
            self.hit_caption.setText(f"当前共有 {total} 首 · {schemes_mod.summarize_filter(self.current_filter)}")
            self.view_hit_btn.setEnabled(True)
        else:
            self.hit_caption.setText(f"当前共有 {total} 首；没有歌曲符合当前条件，请放宽条件。")
            self.view_hit_btn.setEnabled(False)

    def _view_hit_songs(self) -> None:
        rows = filter_rows(self.rows, self.current_filter, self.taxonomy)
        dlg = QuickLookDialog("命中歌曲", f"共 {len(rows)} 首 · {schemes_mod.summarize_filter(self.current_filter)}",
                              rows, self.taxonomy, self)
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
        tl = vbox(top_card, (18, 14, 18, 12), 10)
        row1 = hbox()
        desc = QVBoxLayout()
        desc.setSpacing(2)
        desc.addWidget(make_label("把筛选结果变成歌单", "cardTitle"))
        desc.addWidget(make_label("每个歌单自己命名；可选「新建歌单」「使用已有歌单（保留旧名）」或「跳过」。方案会保存，刷新后仍在。", "muted", wrap=True))
        row1.addLayout(desc, 1)
        self.add_scheme_btn = primary_button("＋ 添加歌单方案")
        self.add_scheme_btn.clicked.connect(self._add_scheme_from_current)
        row1.addWidget(self.add_scheme_btn, 0, Qt.AlignmentFlag.AlignTop)
        tl.addLayout(row1)
        row2 = hbox()
        row2.addWidget(make_label("快捷模板：", "muted"))
        self.tpl_small_btn = secondary_button("按小类拆分")
        self.tpl_small_btn.clicked.connect(self._template_by_small)
        self.tpl_artist_btn = secondary_button("按歌手拆分")
        self.tpl_artist_btn.clicked.connect(self._template_by_artist)
        self.tpl_time_btn = secondary_button("按时间段拆分")
        self.tpl_time_btn.clicked.connect(self._template_by_time)
        self.tpl_legacy_btn = secondary_button("沿用旧 11 类")
        self.tpl_legacy_btn.clicked.connect(self._template_legacy)
        self.refresh_pl_btn = ghost_button("刷新账号歌单")
        self.refresh_pl_btn.clicked.connect(self._load_playlists_async)
        for b in (self.tpl_small_btn, self.tpl_artist_btn, self.tpl_time_btn,
                  self.tpl_legacy_btn, self.refresh_pl_btn):
            row2.addWidget(b)
        row2.addStretch(1)
        tl.addLayout(row2)
        self.scheme_status_label = make_label("", "tinyMuted", wrap=True)
        tl.addWidget(self.scheme_status_label)
        outer.addWidget(top_card)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scheme_holder = QWidget()
        self.scheme_holder.setObjectName("pageRoot")
        self.scheme_layout = vbox(self.scheme_holder, (0, 0, 6, 12), 12)
        scroll.setWidget(self.scheme_holder)
        self.scheme_scroll = scroll
        outer.addWidget(scroll, 1)
        return page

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
            return [card.get_scheme() for card in self._scheme_cards]
        return [normalize_scheme(s) for s in self.schemes]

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
        self.schemes = self._collect_schemes() + [
            normalize_scheme(schemes_mod.new_scheme("", "new", "", copy.deepcopy(self.current_filter)))
        ]
        self._render_schemes()
        self._save_schemes_now()
        QTimer.singleShot(50, lambda: self.scheme_scroll.verticalScrollBar().setValue(self.scheme_scroll.verticalScrollBar().maximum()))

    def _append_schemes(self, new_schemes: list[dict]) -> None:
        if not new_schemes:
            return
        self.schemes = self._collect_schemes() + [normalize_scheme(s) for s in new_schemes]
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

    def _template_legacy(self) -> None:
        counts: dict[str, int] = {}
        for r in self.rows:
            cat = (r.get("分类") or "").strip()
            if cat:
                counts[cat] = counts.get(cat, 0) + 1
        cats = [c for c in CATEGORY_ORDER if counts.get(c, 0) > 0]
        if not cats:
            QMessageBox.information(self, "没有旧分类结果", "当前歌曲数据里没有旧 11 类分类结果。")
            return
        editable = [p for p in self.playlists if p.get("kind") == "created"]
        by_name = {p.get("name"): p for p in editable}
        out = []
        for cat in cats:
            nf = empty_filter()
            nf["legacy"] = {"enabled": True, "names": [cat]}
            target, pid = "new", ""
            existing = by_name.get(cat)
            if existing:
                target, pid = "existing", str(existing.get("id"))
            elif cat == "phonk" and self.platform == "qq":
                target, pid = "skip", ""
            out.append(schemes_mod.new_scheme(cat, target, pid, nf))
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
        outer.setSpacing(10)
        top_card = make_card()
        tl = vbox(top_card, (20, 14, 20, 14), 8)
        row = hbox()
        left = QVBoxLayout()
        left.setSpacing(2)
        self.preview_summary_label = make_label("正在准备预览…", "sectionTitle")
        self.preview_caption = make_label("", "muted", wrap=True)
        left.addWidget(self.preview_summary_label)
        left.addWidget(self.preview_caption)
        row.addLayout(left, 1)
        self.preview_again_btn = secondary_button("重新预览")
        self.preview_again_btn.clicked.connect(lambda: self._generate_preview())
        self.advanced_btn = ghost_button("高级设置 ▾")
        self.advanced_btn.clicked.connect(self._toggle_advanced)
        row.addWidget(self.preview_again_btn)
        row.addWidget(self.advanced_btn)
        tl.addLayout(row)
        self.advanced_frame = QFrame()
        self.advanced_frame.setObjectName("softCard")
        al = hbox(self.advanced_frame, (14, 10, 14, 10), 10)
        al.addWidget(make_label("每批", "muted"))
        self.batch_spin = QSpinBox()
        self.batch_spin.setRange(1, 500)
        self.batch_spin.setValue(50)
        self.batch_spin.setFixedWidth(82)
        al.addWidget(self.batch_spin)
        al.addWidget(make_label("首", "muted"))
        al.addSpacing(12)
        al.addWidget(make_label("批间隔", "muted"))
        self.sleep_spin = QDoubleSpinBox()
        self.sleep_spin.setRange(0.0, 10.0)
        self.sleep_spin.setSingleStep(0.1)
        self.sleep_spin.setDecimals(1)
        self.sleep_spin.setValue(0.6)
        self.sleep_spin.setFixedWidth(82)
        al.addWidget(self.sleep_spin)
        al.addWidget(make_label("秒", "muted"))
        al.addSpacing(12)
        al.addWidget(make_label("平台有频率限制，间隔过小容易触发风控；建议保持默认。", "tinyMuted"))
        al.addStretch(1)
        self.advanced_frame.setVisible(False)
        tl.addWidget(self.advanced_frame)
        outer.addWidget(top_card)

        table_card = make_card()
        tcl = vbox(table_card, (14, 10, 14, 10), 6)
        self.preview_table = QTableWidget()
        configure_table(self.preview_table, [
            "执行", "歌单名称", "目标", "筛选条件", "命中", "已在歌单", "待新增", "当前数量", "预计总数", "状态",
        ], stretch_col=3, checkable=True)
        for col, w in ((0, 38), (1, 150), (2, 235), (3, 240), (4, 54), (5, 68), (6, 66), (7, 68), (8, 68), (9, 150)):
            self.preview_table.setColumnWidth(col, w)
        self.preview_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.preview_table.verticalHeader().setDefaultSectionSize(46)
        self.preview_table.itemChanged.connect(self._on_preview_item_changed)
        self.preview_table.cellDoubleClicked.connect(self._on_preview_double_click)
        tcl.addWidget(self.preview_table)
        outer.addWidget(table_card, 1)

        bottom_card = make_card()
        bcl = vbox(bottom_card, (16, 12, 16, 12), 8)
        log_head = hbox()
        log_head.addWidget(make_label("同步日志", "cardTitle"))
        self.preview_status_label = make_label("", "muted")
        log_head.addWidget(self.preview_status_label, 1)
        bcl.addLayout(log_head)
        self.preview_log = QPlainTextEdit()
        self.preview_log.setReadOnly(True)
        self.preview_log.setFixedHeight(96)
        self.preview_log.setPlaceholderText("确认预览并点击「开始同步」后，执行日志会显示在这里。")
        bcl.addWidget(self.preview_log)
        btn_row = hbox()
        btn_row.addStretch(1)
        self.stop_btn = danger_button("停止任务")
        self.stop_btn.clicked.connect(self._cancel_job)
        self.stop_btn.setVisible(False)
        self.apply_btn = primary_button("开始同步")
        self.apply_btn.clicked.connect(self._start_apply)
        self.apply_btn.setEnabled(False)
        btn_row.addWidget(self.stop_btn)
        btn_row.addWidget(self.apply_btn)
        bcl.addLayout(btn_row)
        outer.addWidget(bottom_card)
        return page

    def _toggle_advanced(self) -> None:
        visible = not self.advanced_frame.isVisible()
        self.advanced_frame.setVisible(visible)
        self.advanced_btn.setText("高级设置 ▴" if visible else "高级设置 ▾")

    def _enter_preview_step(self) -> None:
        self._apply_done = False
        self._preview_loading = False
        self._clear_preview_table()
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
            self.preview_table.setRowHeight(i, 46)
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
            self.apply_btn.setEnabled(False)
            return
        idxs = self._selected_preview_indices()
        sel = [self.previews[i] for i in idxs]
        matched = sum(p.get("matched_count", 0) for p in sel)
        already = sum(p.get("already_count", 0) for p in sel)
        will = sum(p.get("will_add_count", 0) for p in sel)
        self.preview_summary_label.setText(f"已选 {len(sel)} / {len(self.previews)} 个方案 · 本次待新增 {will} 首")
        self.preview_caption.setText(
            f"命中 {matched} 首，已在歌单 {already} 首（自动跳过）；双击任意一行可查看命中歌曲。"
            + (" 同步完成后才能继续核对。" if not self._apply_done else " 已同步，可点击右下角继续。")
        )
        self.apply_btn.setEnabled(bool(sel) and not self.job_active and not self._preview_loading)
        self._update_footer()

    def _on_preview_double_click(self, row: int, _col: int) -> None:
        if 0 <= row < len(self.previews):
            p = self.previews[row]
            dlg = QuickLookDialog(f"{p.get('name') or '未命名'} · 命中歌曲",
                                  f"共 {p.get('matched_count', 0)} 首 · {p.get('summary', '')}",
                                  p.get("matched_rows") or [], self.taxonomy, self)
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
        options = {"schemes": run_list, "batch": int(self.batch_spin.value()), "sleep": float(self.sleep_spin.value())}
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
            self.preview_status_label.setText("任务已停止")
            self.preview_log.appendPlainText("任务已停止；可再次点击「开始同步」续传。")
            self._update_preview_summary()
            return
        result = job.get("result") or {}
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
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(12)
        top_card = make_card()
        tl = hbox(top_card, (22, 18, 22, 18), 16)
        left = QVBoxLayout()
        left.setSpacing(3)
        left.addWidget(make_label("核对歌单数量", "sectionTitle"))
        self.verify_summary_label = make_label("正在核对…", "bigNumber")
        self.verify_caption = make_label("", "muted", wrap=True)
        left.addWidget(self.verify_summary_label)
        left.addWidget(self.verify_caption)
        tl.addLayout(left, 1)
        self.verify_btn = secondary_button("重新核对")
        self.verify_btn.clicked.connect(self._enter_verify_step)
        tl.addWidget(self.verify_btn, 0, Qt.AlignmentFlag.AlignTop)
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
        rows = result.get("rows") or []
        all_ok = bool(result.get("all_ok")) and bool(rows)
        self.verify_summary_label.setText("全部一致" if all_ok else ("没有可核对项" if not rows else "发现差异"))
        self.verify_summary_label.setStyleSheet(f"color: {theme.SUCCESS if all_ok else (theme.WARNING if rows else theme.TEXT_SECONDARY)};")
        self.verify_caption.setText(
            f"共 {len(rows)} 个歌单 · 已按本次同步记录与账号当前数量逐项核对；有差异可在「歌单管理」里继续调整。"
        )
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
