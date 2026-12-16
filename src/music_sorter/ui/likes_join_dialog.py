from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPlainTextEdit,
    QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import theme
from .widgets import (
    StableComboBox, configure_table, ghost_button, make_label, primary_button,
    secondary_button, vbox,
)
from .workers import run_task
from ..likes_join import (
    build_join_preview, editable_playlists, load_playlist_mapping, prepare_likes_groups,
    remember_valid_choices, resolve_initial_choices, run_likes_join, summarize_join_preview,
)


class JoinExistingPlaylistDialog(QDialog):
    """把选中的喜欢歌曲按小类映射并追加到账号已有歌单。"""

    def __init__(self, state, platform: str, rows: list[dict], taxonomy: list[dict], parent=None):
        super().__init__(parent)
        self.state = state
        self.platform = platform
        self.rows = list(rows or [])
        self.taxonomy = taxonomy
        prepared = prepare_likes_groups(self.rows, taxonomy)
        self.groups: list[dict] = prepared["groups"]
        self.skipped: list[dict] = prepared["skipped"]
        self.playlists: list[dict] = []
        self.editable: list[dict] = []
        self.choices: dict[str, str] = {}
        self.invalid_saved: dict[str, bool] = {}
        self.saved_names: dict[str, str] = {}
        self.combos: dict[str, StableComboBox] = {}
        self.previews: list[dict] = []
        self._preview_ready = False
        self._busy = False
        self._cancel_event: threading.Event | None = None
        self.result_summary: dict = {}
        self._tasks = set()

        self.setWindowTitle("加入已有歌单")
        self.resize(940, 700)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(12)
        title = QLabel("把已分类歌曲加入已有歌单")
        title.setStyleSheet(f"font-size: {theme.fs(14)}; font-weight: 700;")
        root.addWidget(title)
        self.subtitle = make_label(
            "按主分类（小类）分别对应到账号里的自建歌单；只按主分类归入，不按附加标签重复添加，"
            "不会新建或删除歌单，也不会取消喜欢。", "muted", wrap=True)
        root.addWidget(self.subtitle)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self.stack.addWidget(self._build_loading_page())
        self.stack.addWidget(self._build_mapping_page())
        self.stack.addWidget(self._build_preview_page())

        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.footer_hint = make_label("", "tinyMuted", wrap=True)
        footer.addWidget(self.footer_hint, 1)
        self.footer_back_btn = secondary_button("返回修改映射")
        self.footer_back_btn.clicked.connect(self._back_to_mapping)
        footer.addWidget(self.footer_back_btn)
        self.footer_stop_btn = ghost_button("停止")
        self.footer_stop_btn.clicked.connect(self._request_stop)
        footer.addWidget(self.footer_stop_btn)
        self.footer_close_btn = secondary_button("取消")
        self.footer_close_btn.clicked.connect(self.reject)
        footer.addWidget(self.footer_close_btn)
        self.footer_main_btn = primary_button("生成预览")
        self.footer_main_btn.clicked.connect(self._footer_main_clicked)
        footer.addWidget(self.footer_main_btn)
        self.footer_done_btn = primary_button("完成")
        self.footer_done_btn.clicked.connect(self.accept)
        self.footer_done_btn.setVisible(False)
        footer.addWidget(self.footer_done_btn)
        root.addLayout(footer)

        self._set_footer("loading")
        self._load_playlists()

    # ---------- pages ----------
    def _build_loading_page(self) -> QWidget:
        page = QWidget()
        lay = vbox(page, (0, 40, 0, 40), 12)
        lay.addStretch(1)
        self.loading_label = QLabel("正在读取账号歌单…")
        self.loading_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.loading_label.setObjectName("muted")
        lay.addWidget(self.loading_label)
        self.loading_retry_btn = secondary_button("重试")
        self.loading_retry_btn.clicked.connect(self._load_playlists)
        self.loading_retry_btn.setVisible(False)
        wrap = QHBoxLayout()
        wrap.addStretch(1)
        wrap.addWidget(self.loading_retry_btn)
        wrap.addStretch(1)
        lay.addLayout(wrap)
        lay.addStretch(1)
        return page

    def _build_mapping_page(self) -> QWidget:
        page = QWidget()
        lay = vbox(page, (0, 0, 0, 0), 10)
        self.mapping_summary_label = make_label("", "cardTitle", wrap=True)
        lay.addWidget(self.mapping_summary_label)
        self.mapping_warning = make_label("", "warningText", wrap=True)
        self.mapping_warning.setVisible(False)
        lay.addWidget(self.mapping_warning)
        self.mapping_hint = make_label(
            "每个小类选一个账号里的已有歌单；没有记忆时会自动匹配同名歌单。未选择或已失效的分类会自动跳过。",
            "tinyMuted", wrap=True)
        lay.addWidget(self.mapping_hint)
        self.mapping_table = QTableWidget()
        configure_table(self.mapping_table, ["分类（小类）", "待加入", "目标已有歌单"], stretch_col=2)
        self.mapping_table.setColumnWidth(0, 250)
        self.mapping_table.setColumnWidth(1, 78)
        self.mapping_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.mapping_table.verticalHeader().setDefaultSectionSize(46)
        lay.addWidget(self.mapping_table, 1)
        return page

    def _build_preview_page(self) -> QWidget:
        page = QWidget()
        lay = vbox(page, (0, 0, 0, 0), 10)
        self.preview_summary_label = make_label("正在生成预览…", "cardTitle", wrap=True)
        lay.addWidget(self.preview_summary_label)
        self.preview_caption = make_label("", "muted", wrap=True)
        lay.addWidget(self.preview_caption)
        self.preview_table = QTableWidget()
        configure_table(
            self.preview_table,
            ["分类（小类）", "目标已有歌单", "歌曲数", "将新增", "已在歌单", "跳过", "状态"],
            stretch_col=6,
        )
        for col, width in ((0, 180), (1, 190), (2, 66), (3, 66), (4, 78), (5, 56)):
            self.preview_table.setColumnWidth(col, width)
        self.preview_table.verticalHeader().setDefaultSectionSize(42)
        lay.addWidget(self.preview_table, 1)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFixedHeight(106)
        self.log.setPlaceholderText("读取歌单、追加歌曲的过程会显示在这里。")
        lay.addWidget(self.log)
        self.result_label = make_label("", "muted", wrap=True)
        self.result_label.setVisible(False)
        lay.addWidget(self.result_label)
        return page

    # ---------- playlist loading ----------
    def _load_playlists(self) -> None:
        self._set_page(0)
        self.loading_label.setText("正在读取账号歌单…")
        self.loading_retry_btn.setVisible(False)
        self._set_footer("loading")
        provider = self.state.platform(self.platform)
        if not provider.status().get("logged_in"):
            self._show_load_error("还没有登录，请先到「开始整理」登录账号。")
            return

        def work(_log):
            return provider.list_playlists()

        def done(playlists):
            self.playlists = list(playlists or [])
            self.editable = editable_playlists(self.playlists)
            self._init_mapping()

        def failed(msg):
            self._show_load_error(f"读取账号歌单失败：{msg}")

        run_task(self, work, done, failed)

    def _show_load_error(self, msg: str) -> None:
        self.loading_label.setText(msg)
        self.loading_retry_btn.setVisible(True)
        self._set_footer("loading_error")

    def _init_mapping(self) -> None:
        self.editable = editable_playlists(self.playlists)
        if not self.groups:
            self._show_load_error("选中的歌曲都还没有分类，请先在喜欢管理里用「批量改分类」补分类，再来加入歌单。")
            return
        if not self.editable:
            self._show_load_error("账号里还没有可添加的自建歌单，请先在「歌单管理」里新建歌单，再来加入歌曲。")
            return
        saved = load_playlist_mapping(self.state.data_dir, self.platform)
        initial = resolve_initial_choices(self.groups, self.playlists, saved)
        self.choices = {g["key"]: initial.get(g["key"], {}).get("playlist_id", "") for g in self.groups}
        self.invalid_saved = {g["key"]: bool(initial.get(g["key"], {}).get("invalid_saved")) for g in self.groups}
        self.saved_names = {g["key"]: initial.get(g["key"], {}).get("saved_name", "") for g in self.groups}
        self._fill_mapping_table()
        self._set_page(1)
        self._set_footer("mapping")

    def _fill_mapping_table(self) -> None:
        self.mapping_table.setRowCount(len(self.groups))
        self.combos = {}
        invalid_n = 0
        for i, group in enumerate(self.groups):
            key = group["key"]
            cat = QTableWidgetItem(group["small"])
            cat.setToolTip(key)
            cat.setFlags(cat.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.mapping_table.setItem(i, 0, cat)
            count_item = QTableWidgetItem(str(group["count"]))
            count_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            count_item.setFlags(count_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.mapping_table.setItem(i, 1, count_item)
            combo = StableComboBox()
            combo.setMinimumWidth(280)
            invalid = bool(self.invalid_saved.get(key))
            if invalid:
                invalid_n += 1
                saved_name = self.saved_names.get(key) or "原歌单"
                combo.addItem(f"原映射「{saved_name}」已失效，请重新选择", "")
            combo.addItem("（跳过此分类，不加入）", "")
            for playlist in self.editable:
                name = str(playlist.get("name") or "")
                count = int(playlist.get("track_count", 0) or 0)
                combo.addItem(f"{name}（{count} 首）", str(playlist.get("id")))
            pid = self.choices.get(key, "")
            idx = combo.findData(str(pid)) if pid else 0
            if idx < 0:
                idx = 0
            combo.setCurrentIndex(idx)
            combo.currentIndexChanged.connect(lambda _i, k=key, c=combo: self._on_combo_changed(k, c))
            self.combos[key] = combo
            self.mapping_table.setCellWidget(i, 2, combo)
            self.mapping_table.setRowHeight(i, 46)
        skipped_n = len(self.skipped)
        summary = f"已选 {len(self.rows)} 首 · {len(self.groups)} 个小类待匹配"
        if skipped_n:
            summary += f" · 未分类 {skipped_n} 首将跳过"
        self.mapping_summary_label.setText(summary)
        if skipped_n or invalid_n:
            bits = []
            if skipped_n:
                bits.append(f"{skipped_n} 首未分类歌曲会跳过（可先返回用「批量改分类」补好）")
            if invalid_n:
                bits.append(f"{invalid_n} 个原映射的目标歌单已失效，请重新选择")
            self.mapping_warning.setText("；".join(bits) + "。")
            self.mapping_warning.setVisible(True)
        else:
            self.mapping_warning.setVisible(False)
        self._update_mapping_hint()

    def _on_combo_changed(self, key: str, combo: StableComboBox) -> None:
        pid = str(combo.currentData() or "")
        self.choices[key] = pid
        if pid and self.invalid_saved.get(key):
            self.invalid_saved[key] = False
        self._preview_ready = False
        self._update_mapping_hint()

    def _update_mapping_hint(self) -> None:
        mapped = sum(1 for g in self.groups if self.choices.get(g["key"]))
        total = len(self.groups)
        auto_n = 0
        if not self.invalid_saved and mapped:
            # 仅用于文案提示，不重复探测状态；没有失效项时提示已选数即可
            pass
        text = f"已为 {mapped} / {total} 个小类选择目标歌单。"
        if mapped == 0:
            text += "请至少为一个分类选择已有歌单。"
        if any(self.invalid_saved.values()):
            text += " 失效映射不会自动改成其他歌单，请手动重选。"
        self.footer_hint.setText(text)

    # ---------- preview ----------
    def _start_preview(self) -> None:
        if self._busy:
            return
        choices = {g["key"]: str(self.choices.get(g["key"]) or "") for g in self.groups}
        if not any(choices.values()):
            QMessageBox.information(self, "还没有选择歌单", "请至少为一个小类选择要加入的已有歌单。")
            return
        self._preview_choices = dict(choices)
        self._preview_ready = False
        self.previews = []
        self._set_page(2)
        self._set_footer("preview_loading")
        self.preview_summary_label.setText("正在读取已有歌单并去重…")
        self.preview_caption.setText("读取完成后会列出每个分类的将新增 / 已在歌单 / 跳过数量。")
        self.preview_table.setRowCount(0)
        self.log.clear()
        self.result_label.setVisible(False)
        platform = self.platform
        provider = self.state.platform(platform)

        def work(log):
            return build_join_preview(provider, self.groups, choices, playlists=self.playlists, progress=log)

        def done(previews):
            self.previews = previews or []
            self._preview_ready = True
            self._fill_preview_table()
            self._set_footer("preview")

        def failed(msg):
            QMessageBox.warning(self, "生成预览失败", msg)
            self._set_page(1)
            self._set_footer("mapping")

        run_task(self, work, done, failed, on_log=self.log.appendPlainText)

    def _fill_preview_table(self) -> None:
        self.preview_table.setRowCount(len(self.previews))
        colors = {
            "ready": theme.SUCCESS,
            "already": theme.TEXT_SECONDARY,
            "unmapped": theme.WARNING,
            "expired": theme.DANGER,
            "error": theme.DANGER,
        }
        labels = {
            "ready": "可加入",
            "already": "已在歌单，无需新增",
            "unmapped": "未选择歌单，将跳过",
            "expired": "目标歌单已失效，请重选",
            "error": "读取失败",
        }
        for i, p in enumerate(self.previews):
            cat = QTableWidgetItem(p.get("small") or p.get("key") or "")
            cat.setToolTip(p.get("key") or "")
            self.preview_table.setItem(i, 0, cat)
            self.preview_table.setItem(i, 1, QTableWidgetItem(
                p.get("playlist_name") or ("—" if p.get("status") == "unmapped" else "已失效/不可用")
            ))
            for j, key in ((2, "count"), (3, "will_add_count"), (4, "already_count"), (5, "skipped_count")):
                item = QTableWidgetItem(str(int(p.get(key, 0) or 0)))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if j == 3 and int(p.get(key, 0) or 0) > 0:
                    item.setForeground(QColor(theme.ACCENT))
                self.preview_table.setItem(i, j, item)
            status = str(p.get("status") or "")
            sitem = QTableWidgetItem(labels.get(status, status))
            sitem.setToolTip(p.get("note") or p.get("error") or "")
            if status in colors:
                sitem.setForeground(QColor(colors[status]))
            self.preview_table.setItem(i, 6, sitem)
            self.preview_table.setRowHeight(i, 42)
        summary = summarize_join_preview(self.previews, skipped_unclassified=len(self.skipped))
        self.preview_summary_label.setText(
            f"将新增 {summary['will_add']} 首 · 已在歌单 {summary['already']} 首 · 跳过 {summary['skipped']} 首"
        )
        bits = []
        if summary["will_add"] == 0:
            bits.append("没有可新增的歌曲；可返回修改映射或关闭。")
        if summary["skipped_unclassified"]:
            bits.append(f"其中未分类 {summary['skipped_unclassified']} 首已跳过。")
        if summary["skipped_unmapped"]:
            bits.append(f"其中未映射/失效 {summary['skipped_unmapped']} 首已跳过。")
        if self.platform == "netease":
            from ..app import NETEASE_MAX_SCHEMES_PER_TASK, NETEASE_MAX_SONGS_PER_TASK
            bits.append(f"网易云保守预算：单次 ≤{NETEASE_MAX_SONGS_PER_TASK} 首 / ≤{NETEASE_MAX_SCHEMES_PER_TASK} 个歌单。")
        self.preview_caption.setText(" ".join(bits) or "确认后只会追加歌曲到所选已有歌单，并在操作前自动备份原曲目清单。")
        self.footer_main_btn.setText(f"开始加入（{summary['will_add']} 首）")
        self.footer_main_btn.setEnabled(summary["will_add"] > 0 and not self._busy)

    def _back_to_mapping(self) -> None:
        if self._busy:
            return
        self._set_page(1)
        self._set_footer("mapping")

    # ---------- apply ----------
    def _start_join(self) -> None:
        if self._busy or not self._preview_ready:
            return
        summary = summarize_join_preview(self.previews, skipped_unclassified=len(self.skipped))
        will = int(summary["will_add"])
        if will <= 0:
            return
        budget_confirmed = False
        if self.platform == "netease":
            provider = self.state.platform("netease")
            try:
                if provider.in_cooldown():
                    QMessageBox.warning(self, "网易云冷却中", "网易云当前处于风控冷却期，暂时不能写入歌单；请稍后再试。")
                    return
            except Exception:
                pass
            from ..app import NETEASE_MAX_SCHEMES_PER_TASK, NETEASE_MAX_SONGS_PER_TASK
            if will > NETEASE_MAX_SONGS_PER_TASK or summary["target_playlists"] > NETEASE_MAX_SCHEMES_PER_TASK:
                warn_text = (
                    f"本次计划新增 {will} 首、涉及 {summary['target_playlists']} 个歌单，"
                    f"超过网易云保守写入预算（单次 ≤{NETEASE_MAX_SONGS_PER_TASK} 首 / ≤{NETEASE_MAX_SCHEMES_PER_TASK} 个歌单）。\n\n"
                    "一次发送过多更容易触发平台风控，建议返回取消一些分类分批执行；如果仍要继续，软件会按保守节奏分批发歌。"
                )
                if QMessageBox.question(
                    self, "超出网易云保守预算", warn_text,
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                ) != QMessageBox.StandardButton.Yes:
                    return
                budget_confirmed = True
        text = (
            "将把歌曲追加到你的已有歌单：\n\n"
            f"• 目标歌单：{summary['target_playlists']} 个\n"
            f"• 将新增：{will} 首\n"
            f"• 已在歌单自动跳过：{summary['already']} 首\n"
            f"• 未分类/未映射跳过：{summary['skipped']} 首\n\n"
            "只追加不删除，不会新建或删除歌单，也不会取消喜欢；操作前会自动备份目标歌单原曲目清单。\n确认继续？"
        )
        if QMessageBox.question(
            self, "确认加入已有歌单", text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            remember_valid_choices(self.state.data_dir, self.platform, self.groups, self.choices, self.playlists)
        except Exception as e:  # noqa: BLE001
            self.log.appendPlainText(f"保存小类映射记忆失败（不影响本次执行）：{e}")
        self._busy = True
        self._cancel_event = threading.Event()
        cancel_event = self._cancel_event
        previews_snapshot = [dict(p, rows=list(p.get("rows") or []), will_add_rows=list(p.get("will_add_rows") or []))
                             for p in self.previews]
        self._set_footer("running")
        self.log.clear()
        self.result_label.setVisible(False)
        self.preview_summary_label.setText("正在加入已有歌单…")
        platform = self.platform
        provider = self.state.platform(platform)
        batch = 50 if platform == "qq" else 20
        sleep = 0.6 if platform == "qq" else 2.5

        def work(log):
            return run_likes_join(
                provider, previews_snapshot, self.state.data_dir, platform,
                batch=batch, sleep=sleep, progress=log, cancel_check=cancel_event.is_set,
            )

        def done(res):
            self._busy = False
            self.result_summary = res or {}
            ok = int(self.result_summary.get("total_ok", 0) or 0)
            submitted = int(self.result_summary.get("total_submitted", 0) or 0)
            cancelled = bool(self.result_summary.get("cancelled"))
            risk_blocked = bool(self.result_summary.get("risk_blocked"))
            if risk_blocked:
                state_text = f"已触发网易云风控，任务中止；成功 {ok} 首。"
                self.preview_summary_label.setText("已触发网易云风控，任务中止")
                QMessageBox.warning(self, "网易云风控拦截",
                                    "歌单追加被网易云风控拦截，剩余歌曲未发送；本地数据和已有歌单不会被删除。")
            elif cancelled:
                state_text = f"任务已停止：成功 {ok} 首 / 提交 {submitted} 首；可再次打开继续补齐剩余歌曲。"
                self.preview_summary_label.setText(f"已停止：成功 {ok} 首")
            else:
                state_text = f"已完成：成功 {ok} 首 / 提交 {submitted} 首。"
                self.preview_summary_label.setText(f"完成：成功加入 {ok} 首")
            self.result_label.setText(state_text)
            self.result_label.setVisible(True)
            self.log.appendPlainText(state_text)
            # 失败明细摘要
            failed_all: list[dict] = []
            for group in (self.result_summary.get("report") or {}).get("groups", {}).values():
                for f in group.get("failed") or []:
                    if isinstance(f, dict):
                        failed_all.append({
                            "group": group.get("name", ""),
                            "歌名": f.get("歌名", ""),
                            "歌手": f.get("歌手", ""),
                            "原因": f.get("原因", ""),
                        })
            if failed_all:
                self.log.appendPlainText("失败明细（前 20 条）：")
                for f in failed_all[:20]:
                    self.log.appendPlainText(
                        f"  {f['group']} · {f['歌名']} — {f['歌手']}：{f['原因']}"
                    )
            self._set_footer("done")

        def failed_cb(msg):
            self._busy = False
            self.preview_summary_label.setText("加入失败")
            self.result_label.setText(f"加入失败：{msg}")
            self.result_label.setVisible(True)
            self.log.appendPlainText(f"失败：{msg}")
            QMessageBox.warning(self, "加入已有歌单失败", msg)
            self._set_footer("preview")

        run_task(self, work, done, failed_cb, on_log=self.log.appendPlainText)

    def _request_stop(self) -> None:
        if self._cancel_event is not None:
            self._cancel_event.set()
        self.footer_stop_btn.setEnabled(False)
        self.footer_stop_btn.setText("正在停止…")
        self.log.appendPlainText("已请求停止：将在当前批次结束后停下，已提交的歌曲保留。")

    # ---------- footer / page state ----------
    def _set_page(self, idx: int) -> None:
        self.stack.setCurrentIndex(idx)

    def _set_footer(self, state: str) -> None:
        self.footer_back_btn.setVisible(state in ("preview", "preview_loading"))
        self.footer_back_btn.setEnabled(state == "preview" and not self._busy)
        self.footer_stop_btn.setVisible(state == "running")
        self.footer_stop_btn.setEnabled(state == "running")
        if state == "running":
            self.footer_stop_btn.setText("停止")
        self.footer_close_btn.setVisible(state in ("loading", "loading_error", "mapping", "preview", "preview_loading"))
        self.footer_close_btn.setEnabled(not self._busy)
        if state in ("loading", "loading_error"):
            self.footer_close_btn.setText("关闭")
        elif state in ("mapping", "preview"):
            self.footer_close_btn.setText("取消")
        self.footer_main_btn.setVisible(state in ("mapping", "preview"))
        self.footer_done_btn.setVisible(state == "done")
        if state == "loading":
            self.footer_main_btn.setEnabled(False)
            self.footer_main_btn.setText("请稍候…")
            self.footer_hint.setText("正在读取账号歌单…")
        elif state == "loading_error":
            self.footer_main_btn.setVisible(False)
            self.footer_hint.setText("")
        elif state == "mapping":
            self.footer_main_btn.setEnabled(True)
            self.footer_main_btn.setText("生成预览")
            self.footer_hint.setText("")
            self._update_mapping_hint()
        elif state == "preview_loading":
            self.footer_main_btn.setVisible(False)
            self.footer_close_btn.setEnabled(False)
            self.footer_hint.setText("正在读取已有歌单并检查重复曲目…")
        elif state == "preview":
            self.footer_main_btn.setEnabled(bool((self.previews and sum(
                int(p.get("will_add_count", 0) or 0) for p in self.previews) > 0)))
            self.footer_hint.setText("确认后会先备份目标歌单原曲目清单，再按批追加。")
        elif state == "running":
            self.footer_main_btn.setVisible(False)
            self.footer_hint.setText("正在追加歌曲；可点击「停止」在当前批次结束后停止。")
        elif state == "done":
            self.footer_main_btn.setVisible(False)
            self.footer_back_btn.setVisible(False)
            self.footer_close_btn.setVisible(False)
            self.footer_hint.setText("已结束；关闭窗口后喜欢列表会刷新。")

    def _footer_main_clicked(self) -> None:
        if self.stack.currentIndex() == 1:
            self._start_preview()
        elif self.stack.currentIndex() == 2:
            self._start_join()

    def reject(self) -> None:  # noqa: D401
        if self._busy:
            self._request_stop()
            self.footer_hint.setText("任务运行中，已请求停止；请等待当前批次结束后再关闭窗口。")
            return
        super().reject()

    def closeEvent(self, event):  # noqa: N802
        if self._busy:
            self._request_stop()
            event.ignore()
            return
        super().closeEvent(event)