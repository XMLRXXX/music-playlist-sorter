from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QDialog, QFileDialog,
    QHBoxLayout, QHeaderView, QLineEdit, QStackedWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import theme
from .widgets import (
    configure_table, ghost_button, hbox, make_card, make_label, primary_button,
    secondary_button, vbox,
)
from .workers import run_task
from .. import __version__
from ..storage import safe_filename
from ..transfer import (
    audit_transfer, clear_pending_task, is_editable_playlist, load_last_audit,
    load_pending_task, make_task, normalize_playlist, other_platform, platform_name,
    save_last_audit, save_pending_task, track_text,
)


class PlaylistTransferDialog(QDialog):
    """跨平台歌单搬家：官方链接导入后只读核对缺失歌曲。"""

    def __init__(self, state, platform: str = "qq", parent=None):
        super().__init__(parent)
        self.state = state
        self.from_platform = platform if platform in ("qq", "netease") else "qq"
        self.to_platform = other_platform(self.from_platform)
        self.source_playlists: list[dict] = []
        self.target_playlists: list[dict] = []
        self.task: dict | None = None
        self.audit: dict | None = None
        self._tasks = set()
        self._alive = True

        self.setWindowTitle("跨平台歌单搬家")
        self.resize(860, 700)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(12)
        title = make_label("跨平台歌单搬家", "cardTitle")
        root.addWidget(title)
        self.subtitle = make_label(
            "生成源歌单的官方分享链接，到目标 App 的「导入外部歌单 / 一键导入外部音乐」里粘贴导入；"
            "由目标平台自己匹配歌曲，本软件只读取目标歌单并单独列出缺失歌曲，不逐首搜索或写入。",
            "muted", wrap=True)
        root.addWidget(self.subtitle)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self.stack.addWidget(self._build_source_page())
        self.stack.addWidget(self._build_link_page())
        self.stack.addWidget(self._build_result_page())

        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.footer_hint = make_label(f"v{__version__} · 只读核对，不修改任何歌单", "tinyMuted", wrap=True)
        footer.addWidget(self.footer_hint, 1)
        self.back_btn = secondary_button("返回上一步")
        self.back_btn.clicked.connect(self._go_back)
        footer.addWidget(self.back_btn)
        self.close_btn = secondary_button("关闭")
        self.close_btn.clicked.connect(self.reject)
        footer.addWidget(self.close_btn)
        root.addLayout(footer)

        self.pending = load_pending_task(self.state.data_dir)
        self.last_audit = load_last_audit(self.state.data_dir)
        if self.pending:
            self.task = self.pending
            self._apply_task(self.pending)
            self._set_page(1)
            self._refresh_targets()
        else:
            self._set_page(0)
            self._load_source_playlists()
        self._update_last_audit_button()

    # ---------------- pages ----------------
    def _build_source_page(self) -> QWidget:
        page = QWidget()
        lay = vbox(page, (0, 0, 0, 0), 10)
        card = make_card()
        cl = vbox(card, (18, 16, 18, 16), 10)
        cl.addWidget(make_label("第 1 步 · 选择要搬家的歌单", "cardTitle"))
        direction = hbox()
        direction.setSpacing(8)
        direction.addWidget(make_label("源平台", "muted"))
        self.from_combo = QComboBox()
        self.from_combo.addItem("QQ 音乐", "qq")
        self.from_combo.addItem("网易云音乐", "netease")
        self.from_combo.setCurrentIndex(0 if self.from_platform == "qq" else 1)
        self.from_combo.currentIndexChanged.connect(self._on_from_changed)
        direction.addWidget(self.from_combo)
        direction.addStretch(1)
        cl.addLayout(direction)
        pl_row = hbox()
        pl_row.setSpacing(8)
        pl_row.addWidget(make_label("源歌单", "muted"))
        self.source_combo = QComboBox()
        self.source_combo.setMinimumWidth(320)
        pl_row.addWidget(self.source_combo, 1)
        self.refresh_source_btn = secondary_button("刷新歌单")
        self.refresh_source_btn.clicked.connect(self._load_source_playlists)
        pl_row.addWidget(self.refresh_source_btn)
        cl.addLayout(pl_row)
        self.source_status = make_label("", "tinyMuted", wrap=True)
        cl.addWidget(self.source_status)
        self.last_audit_btn = secondary_button("")
        self.last_audit_btn.clicked.connect(self._show_last_audit)
        self.last_audit_btn.setVisible(False)
        cl.addWidget(self.last_audit_btn, 0, Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(card)

        note = make_card(soft=True)
        nl = vbox(note, (18, 14, 18, 14), 6)
        nl.addWidget(make_label("搬家规则", "cardTitle"))
        nl.addWidget(make_label(
            "1. 只列出当前源账号的自建歌单（喜欢与收藏歌单只读，不参与搬家）。\n"
            "2. 生成链接时会读取一次源歌单曲目作为核对基准；随后请到目标 App 的官方导入入口粘贴链接。\n"
            "3. 如果目标 App 提示无法识别链接，可改用「复制歌单文本」粘贴「歌名 - 歌手」列表。\n"
            "4. 导入完成后回来核对：只读取目标账号的歌单，不会按歌曲逐首搜索或写入，避免触发风控。",
            "muted", wrap=True))
        lay.addWidget(note)
        lay.addStretch(1)
        row = hbox()
        row.addStretch(1)
        self.generate_btn = primary_button("生成导入链接")
        self.generate_btn.clicked.connect(self._generate_link)
        row.addWidget(self.generate_btn)
        lay.addLayout(row)
        return page

    def _build_link_page(self) -> QWidget:
        page = QWidget()
        lay = vbox(page, (0, 0, 0, 0), 10)
        card = make_card()
        cl = vbox(card, (18, 16, 18, 16), 10)
        self.link_direction_label = make_label("", "cardTitle")
        cl.addWidget(self.link_direction_label)
        self.task_meta_label = make_label("", "muted", wrap=True)
        cl.addWidget(self.task_meta_label)
        cl.addWidget(make_label("官方歌单链接", "tinyMuted"))
        link_row = hbox()
        link_row.setSpacing(8)
        self.link_edit = QLineEdit()
        self.link_edit.setReadOnly(True)
        self.link_edit.setPlaceholderText("该歌单没有可用官方链接，请使用下方歌单文本导入")
        link_row.addWidget(self.link_edit, 1)
        self.copy_link_btn = secondary_button("复制链接")
        self.copy_link_btn.clicked.connect(self._copy_link)
        link_row.addWidget(self.copy_link_btn)
        self.copy_text_btn = secondary_button("复制歌单文本")
        self.copy_text_btn.clicked.connect(self._copy_text)
        link_row.addWidget(self.copy_text_btn)
        self.open_target_btn = ghost_button("打开目标平台")
        self.open_target_btn.clicked.connect(self._open_target)
        link_row.addWidget(self.open_target_btn)
        cl.addLayout(link_row)
        self.link_status = make_label("", "tinyMuted", wrap=True)
        cl.addWidget(self.link_status)
        lay.addWidget(card)

        steps = make_card(soft=True)
        sl = vbox(steps, (18, 14, 18, 14), 6)
        sl.addWidget(make_label("第 2 步 · 到目标 App 官方导入", "cardTitle"))
        sl.addWidget(make_label(
            "打开目标 App，进入「导入外部歌单 / 一键导入外部音乐」入口，粘贴上面的官方链接并完成导入。"
            "链接入口找不到或提示无法识别时，改用「复制歌单文本」，在导入页粘贴「歌名 - 歌手」列表。",
            "muted", wrap=True))
        lay.addWidget(steps)

        verify = make_card()
        vl = vbox(verify, (18, 16, 18, 16), 10)
        vl.addWidget(make_label("第 3 步 · 回来核对缺失歌曲", "cardTitle"))
        vl.addWidget(make_label(
            "选择官方导入生成的目标歌单，点击开始比对。核对只读取目标账号刚落盘的歌单，"
            "不会修改源歌单或目标歌单；缺失歌曲会单独列出，可复制或导出 TXT。",
            "muted", wrap=True))
        target_row = hbox()
        target_row.setSpacing(8)
        target_row.addWidget(make_label("目标歌单", "muted"))
        self.target_combo = QComboBox()
        self.target_combo.setMinimumWidth(320)
        target_row.addWidget(self.target_combo, 1)
        self.refresh_target_btn = secondary_button("刷新目标歌单")
        self.refresh_target_btn.clicked.connect(lambda: self._refresh_targets())
        target_row.addWidget(self.refresh_target_btn)
        self.audit_btn = primary_button("我已完成导入，去核对")
        self.audit_btn.clicked.connect(self._audit)
        target_row.addWidget(self.audit_btn)
        vl.addLayout(target_row)
        self.target_status = make_label("", "tinyMuted", wrap=True)
        vl.addWidget(self.target_status)
        lay.addWidget(verify)
        lay.addStretch(1)
        return page

    def _build_result_page(self) -> QWidget:
        page = QWidget()
        lay = vbox(page, (0, 0, 0, 0), 10)
        card = make_card()
        cl = vbox(card, (18, 16, 18, 16), 10)
        self.result_title = make_label("核对完成", "cardTitle", wrap=True)
        cl.addWidget(self.result_title)
        self.result_summary = make_label("", "muted", wrap=True)
        cl.addWidget(self.result_summary)
        self.missing_title = make_label("", "muted", wrap=True)
        cl.addWidget(self.missing_title)
        self.missing_table = QTableWidget()
        configure_table(self.missing_table, ["#", "歌名", "歌手"], stretch_col=1)
        self.missing_table.setColumnWidth(0, 48)
        self.missing_table.setColumnWidth(2, 200)
        self.missing_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.missing_table.verticalHeader().setDefaultSectionSize(38)
        self.missing_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.missing_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        cl.addWidget(self.missing_table, 1)
        action_row = hbox()
        action_row.setSpacing(8)
        self.copy_missing_btn = secondary_button("复制缺失歌曲")
        self.copy_missing_btn.clicked.connect(self._copy_missing)
        action_row.addWidget(self.copy_missing_btn)
        self.export_missing_btn = secondary_button("导出缺失 TXT")
        self.export_missing_btn.clicked.connect(self._export_missing)
        action_row.addWidget(self.export_missing_btn)
        action_row.addStretch(1)
        self.reaudit_btn = secondary_button("换个目标歌单再核对")
        self.reaudit_btn.clicked.connect(self._back_to_link)
        action_row.addWidget(self.reaudit_btn)
        cl.addLayout(action_row)
        self.result_status = make_label("", "tinyMuted", wrap=True)
        cl.addWidget(self.result_status)
        lay.addWidget(card, 1)
        return page

    # ---------------- navigation ----------------
    def _set_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.back_btn.setVisible(index == 1)
        if index == 1:
            self.back_btn.setText("重新选择源歌单")

    def _go_back(self) -> None:
        if self.stack.currentIndex() == 1:
            self._back_to_source()

    def _back_to_source(self) -> None:
        self._set_page(0)
        self.source_status.setText("")
        self._load_source_playlists()

    def _back_to_link(self) -> None:
        if self.task:
            self._apply_task(self.task)
            self._set_page(1)
            self._refresh_targets()
        else:
            self._set_page(0)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._alive = False
        super().closeEvent(event)

    # ---------------- source ----------------
    def _on_from_changed(self, _index: int) -> None:
        value = self.from_combo.currentData()
        self.from_platform = value if value in ("qq", "netease") else "qq"
        self.to_platform = other_platform(self.from_platform)
        self.source_playlists = []
        self.source_combo.clear()
        self._load_source_playlists()

    def _load_source_playlists(self) -> None:
        self.refresh_source_btn.setEnabled(False)
        self.generate_btn.setEnabled(False)
        self.source_status.setText("正在读取源账号歌单…")
        provider = self.state.platform(self.from_platform)
        if not provider.status().get("logged_in"):
            self.source_status.setText(f"尚未登录{platform_name(self.from_platform)}，请先到「开始整理」登录账号。")
            self.refresh_source_btn.setEnabled(True)
            return

        def work(_log):
            return provider.list_playlists()

        def done(playlists):
            if not self._alive:
                return
            self.refresh_source_btn.setEnabled(True)
            all_rows = [normalize_playlist(p) for p in (playlists or [])]
            self.source_playlists = [p for p in all_rows if is_editable_playlist(p)]
            self.source_combo.clear()
            for p in self.source_playlists:
                self.source_combo.addItem(f"{p['name']} · {p['count']} 首", p)
            if not self.source_playlists:
                self.source_status.setText("这个账号还没有可搬家的自建歌单，请先同步曲库或新建歌单。")
                self.generate_btn.setEnabled(False)
            else:
                self.source_status.setText(f"共 {len(self.source_playlists)} 个可搬家的自建歌单。")
                self.generate_btn.setEnabled(True)

        def failed(msg):
            if not self._alive:
                return
            self.refresh_source_btn.setEnabled(True)
            self.source_status.setText(f"读取源歌单失败：{msg}")

        run_task(self, work, done, failed)

    def _generate_link(self) -> None:
        pl = self.source_combo.currentData()
        if not pl:
            self.source_status.setText("请先选择一个源歌单。")
            return
        src_platform = self.from_platform
        to_platform = self.to_platform
        self.generate_btn.setEnabled(False)
        self.source_status.setText("正在读取源歌单曲目并生成导入链接…")
        state = self.state

        def work(_log):
            src_provider = state.platform(src_platform)
            tracks = src_provider.list_tracks(pl["id"])
            baseline = []
            baseline_note = ""
            try:
                tgt_provider = state.platform(to_platform)
                if tgt_provider.status().get("logged_in"):
                    baseline = [normalize_playlist(p)["id"] for p in tgt_provider.list_playlists()]
                else:
                    baseline_note = f"目标平台（{platform_name(to_platform)}）尚未登录，核对前请先登录。"
            except Exception as e:  # noqa: BLE001
                baseline_note = f"读取目标平台现有歌单列表失败（不影响先生成链接）：{e}"
            uid = ""
            if src_platform == "netease":
                uid = str(state.platform("netease").status().get("user_id") or "")
            task = make_task(src_platform, pl, tracks, to_platform, baseline, uid)
            if not task:
                raise RuntimeError("源歌单没有可用曲目，无法生成核对基准")
            save_pending_task(state.data_dir, task)
            return {"task": task, "note": baseline_note}

        def done(result):
            if not self._alive:
                return
            self.generate_btn.setEnabled(True)
            task = result["task"]
            self.task = task
            self._apply_task(task)
            self.link_status.setText(result.get("note") or "链接与歌单文本已准备好，复制后到目标 App 官方导入。")
            self._set_page(1)
            self._refresh_targets()

        def failed(msg):
            if not self._alive:
                return
            self.generate_btn.setEnabled(True)
            self.source_status.setText(f"生成导入链接失败：{msg}")

        run_task(self, work, done, failed)

    def _apply_task(self, task: dict) -> None:
        self.link_direction_label.setText(f"{platform_name(task['from'])} → {platform_name(task['to'])}")
        self.task_meta_label.setText(
            f"源歌单：{task['sourceName']} · {len(task.get('tracks') or [])} 首 · "
            f"目标平台：{platform_name(task['to'])}"
        )
        link = task.get("link") or ""
        self.link_edit.setText(link)
        self.copy_link_btn.setEnabled(bool(link))
        self.copy_text_btn.setEnabled(bool(task.get("tracks")))
        self.target_status.setText("正在读取目标账号歌单…")
        self.audit_btn.setEnabled(False)

    # ---------------- target & audit ----------------
    def _refresh_targets(self, prefer_name: str = "") -> None:
        task = self.task
        if not task:
            return
        provider = self.state.platform(task["to"])
        if not provider.status().get("logged_in"):
            self.target_combo.clear()
            self.audit_btn.setEnabled(False)
            self.target_status.setText(f"尚未登录{platform_name(task['to'])}，请先登录后再回来核对。")
            return
        self.target_status.setText("正在读取目标账号歌单…")
        self.audit_btn.setEnabled(False)

        def work(_log):
            return provider.list_playlists()

        def done(playlists):
            if not self._alive or self.task is not task:
                return
            all_rows = [normalize_playlist(p) for p in (playlists or [])]
            self.target_playlists = [p for p in all_rows if is_editable_playlist(p)]
            baseline = {str(x) for x in (task.get("baselineIds") or [])}
            self.target_combo.clear()
            default_index = -1
            exact_new = -1
            exact_any = -1
            new_indices = []
            for p in self.target_playlists:
                is_new = p["id"] not in baseline
                tag = " · 新导入" if is_new else ""
                if p["name"] == task.get("sourceName"):
                    tag += " · 同名"
                self.target_combo.addItem(f"{p['name']} · {p['count']} 首{tag}", p)
                idx = self.target_combo.count() - 1
                if is_new:
                    new_indices.append(idx)
                if is_new and p["name"] == task.get("sourceName") and exact_new < 0:
                    exact_new = idx
                if p["name"] == task.get("sourceName") and exact_any < 0:
                    exact_any = idx
            if prefer_name:
                for i in range(self.target_combo.count()):
                    p = self.target_combo.itemData(i)
                    if p and p.get("name") == prefer_name:
                        default_index = i
                        break
            if default_index < 0:
                default_index = exact_new if exact_new >= 0 else (new_indices[0] if len(new_indices) == 1 else (exact_any if exact_any >= 0 else (new_indices[0] if new_indices else (0 if self.target_playlists else -1))))
            if default_index >= 0:
                self.target_combo.setCurrentIndex(default_index)
            if self.target_playlists:
                self.audit_btn.setEnabled(True)
                self.target_status.setText(f"共 {len(self.target_playlists)} 个可选目标歌单；已优先选中新导入或同名歌单。")
            else:
                self.target_status.setText("目标账号没有可读取的自建歌单；请先在目标 App 完成官方导入。")

        def failed(msg):
            if not self._alive or self.task is not task:
                return
            self.audit_btn.setEnabled(False)
            self.target_status.setText(f"读取目标歌单失败：{msg}")

        run_task(self, work, done, failed)

    def _audit(self) -> None:
        task = self.task
        target = self.target_combo.currentData()
        if not task:
            self.target_status.setText("待核对任务不存在，请先重新生成导入链接。")
            return
        if not target:
            self.target_status.setText("请先选择目标歌单。")
            return
        provider = self.state.platform(task["to"])
        if not provider.status().get("logged_in"):
            self.target_status.setText(f"尚未登录{platform_name(task['to'])}，请先登录后再核对。")
            return
        self.audit_btn.setEnabled(False)
        self.target_status.setText(f"正在读取目标歌单「{target['name']}」并比对缺失歌曲…")
        state = self.state

        def work(_log):
            tracks = provider.list_tracks(target["id"])
            audit = audit_transfer(task, target, tracks)
            save_last_audit(state.data_dir, audit)
            clear_pending_task(state.data_dir)
            return audit

        def done(audit):
            if not self._alive:
                return
            self.audit_btn.setEnabled(True)
            self.audit = audit
            self._show_audit(audit)

        def failed(msg):
            if not self._alive:
                return
            self.audit_btn.setEnabled(True)
            self.target_status.setText(f"核对失败：{msg}")

        run_task(self, work, done, failed)

    # ---------------- result & export ----------------
    def _show_audit(self, audit: dict) -> None:
        missing = audit.get("missing") or []
        direction = f"{platform_name(audit['from'])} → {platform_name(audit['to'])}"
        if missing:
            self.result_title.setText(f"目标平台缺失 {len(missing)} 首")
        else:
            self.result_title.setText("核对完成 · 没有缺失")
        summary = (
            f"{direction}　{audit['sourceName']} → {audit['targetName']}\n"
            f"源歌单 {audit['sourceTotal']} 首 · 已出现在目标歌单 {audit['matched']} 首 · "
            f"缺失 {len(missing)} 首"
        )
        if int(audit.get("extraCount") or 0) > 0:
            summary += f"\n目标歌单另有 {audit['extraCount']} 首未匹配到源歌单（可能是版本或标题差异）"
        self.result_summary.setText(summary)
        if missing:
            self.missing_title.setText("目标平台缺失的歌曲（可能无版权或未被官方匹配到）")
        else:
            self.missing_title.setText("全部源歌单歌曲都出现在目标歌单中，没有缺失。")
        self.missing_table.setRowCount(len(missing))
        for i, t in enumerate(missing):
            self.missing_table.setItem(i, 0, QTableWidgetItem(str(i + 1).zfill(2)))
            self.missing_table.setItem(i, 1, QTableWidgetItem(str(t.get("title") or "未知歌曲")))
            self.missing_table.setItem(i, 2, QTableWidgetItem(str(t.get("artist") or "未知歌手")))
        self.copy_missing_btn.setEnabled(bool(missing))
        self.export_missing_btn.setEnabled(bool(missing))
        self.result_status.setText("已保存到本地「上次核对」，下次打开仍可查看。")
        self._set_page(2)
        self.back_btn.setVisible(False)
        self.last_audit = audit
        self._update_last_audit_button()

    def _update_last_audit_button(self) -> None:
        audit = self.last_audit
        if not audit:
            self.last_audit_btn.setVisible(False)
            return
        missing_n = len(audit.get("missing") or [])
        self.last_audit_btn.setText(
            f"查看上次核对：{audit.get('sourceName')} → {audit.get('targetName')}（缺失 {missing_n} 首）"
        )
        self.last_audit_btn.setVisible(True)

    def _show_last_audit(self) -> None:
        if self.last_audit:
            self.audit = self.last_audit
            self._show_audit(self.last_audit)

    def _copy_link(self) -> None:
        link = self.link_edit.text().strip()
        if not link:
            self.link_status.setText("这个歌单没有可用官方链接，请改用「复制歌单文本」。")
            return
        QApplication.clipboard().setText(link)
        self.link_status.setText("官方歌单链接已复制，可到目标 App 导入。")

    def _copy_text(self) -> None:
        task = self.task
        if not task or not task.get("tracks"):
            self.link_status.setText("没有可复制的歌单文本。")
            return
        QApplication.clipboard().setText(track_text(task["tracks"]))
        self.link_status.setText(f"已复制 {len(task['tracks'])} 首「歌名 - 歌手」文本。")

    def _open_target(self) -> None:
        task = self.task
        platform = task["to"] if task else self.to_platform
        url = "https://y.qq.com" if platform == "qq" else "https://music.163.com"
        QDesktopServices.openUrl(QUrl(url))

    def _copy_missing(self) -> None:
        audit = self.audit
        missing = (audit or {}).get("missing") or []
        if not missing:
            self.result_status.setText("没有缺失歌曲可复制。")
            return
        QApplication.clipboard().setText(track_text(missing))
        self.result_status.setText(f"已复制 {len(missing)} 首缺失歌曲。")

    def _export_missing(self) -> None:
        audit = self.audit
        missing = (audit or {}).get("missing") or []
        if not missing:
            self.result_status.setText("没有缺失歌曲可导出。")
            return
        default_name = f"MusicSorter-缺失-{safe_filename(str(audit.get('sourceName') or '歌单'))}.txt"
        path, _ = QFileDialog.getSaveFileName(self, "导出缺失歌曲", default_name, "文本文件 (*.txt)")
        if not path:
            return
        try:
            Path(path).write_text(track_text(missing) + "\n", encoding="utf-8")
            self.result_status.setText(f"已导出：{path}")
        except OSError as e:
            self.result_status.setText(f"导出失败：{e}")