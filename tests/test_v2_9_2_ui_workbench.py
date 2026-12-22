"""Windows 2.9.2：主题切换保活、沉浸退出入口、桌面歌词外观/自动隐藏与分类管理工作台。"""
import copy
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

from music_sorter import taxonomy as taxonomy_mod
from music_sorter.app import AppState
from music_sorter.ui import player_extras, theme
from music_sorter.ui.main_window import MainWindow
from music_sorter.ui.pages import TaxonomyPage


class _FakeController(QObject):
    track_changed = Signal(object)
    lyrics_loaded = Signal(object)
    position_changed = Signal(int, int)
    playback_changed = Signal(bool)

    def __init__(self):
        super().__init__()
        self.toggled = 0

    def toggle_play(self):
        self.toggled += 1


class _FakeTaxState:
    def __init__(self, tmp: Path):
        self.data_dir = tmp
        self.taxonomy = taxonomy_mod.default_taxonomy()
        self.saved = 0
        self.rows = [
            {"歌名": "夜曲测试", "歌手": "测试歌手", "专辑": "测试专辑",
             "大类": "流行 Pop", "小类": "华语流行"},
            {"歌名": "晴天测试", "歌手": "测试歌手", "专辑": "测试专辑",
             "大类": "摇滚 Rock", "小类": "华语摇滚与独立"},
        ]

    def get_taxonomy(self):
        return copy.deepcopy(self.taxonomy)

    def save_taxonomy(self, tax):
        self.taxonomy = taxonomy_mod.normalize_taxonomy(copy.deepcopy(tax))
        self.saved += 1
        return copy.deepcopy(self.taxonomy)

    def get_songs(self, _platform):
        return {"rows": list(self.rows), "taxonomy_needs_sync": False}

    def sync_taxonomy_v3(self):
        self.taxonomy = taxonomy_mod.sync_taxonomy_v3(self.taxonomy)
        return {"migrated": 0}


class _UiBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()


class ThemeKeepAliveTests(_UiBase):
    def setUp(self):
        super().setUp()
        theme.apply_theme(self.app, "light")
        self.state = AppState(self.tmp)
        self.win = MainWindow(self.state)
        self.win.resize(1280, 820)
        self.win.show()
        self.app.processEvents()
        rows = [{"歌名": "夜曲测试", "歌手": "测试歌手", "专辑": "测试专辑", "song_id": "1", "封面": ""}]
        self.win.player.platform = "qq"
        self.win.player.queue = rows
        self.win.player.index = 0
        self.win.player._current_row = dict(rows[0])
        self.win.player._current_platform = "qq"
        self.win.player._info = {"quality_label": "标准", "vip": False, "trial": False}
        self.win.player._duration_ms = 200000
        self.win.player._last_position_ms = 1500
        self.win.player.queue_changed.emit(list(rows))
        self.win.player.track_changed.emit({
            "row": dict(rows[0]), "index": 0, "total": 1, "loading": False,
            "quality_mode": "standard", "platform": "qq", "vip": False, "trial": False,
            "quality_label": "标准", "duration_ms": 200000,
        })
        self.win.player.lyrics_loaded.emit([(1000, "第一句测试歌词"), (5000, "第二句测试歌词")])
        self.win.player.position_changed.emit(1500, 200000)
        self.win.show_page("nowplaying")
        self.app.processEvents()

    def tearDown(self):
        try:
            self.win.close()
            self.app.processEvents()
        finally:
            super().tearDown()

    def test_theme_switch_reuses_player_and_restores_ui_state(self):
        self.win._toggle_desktop_lyrics()
        self.win._toggle_lyrics_panel()
        self.win._set_immersive(True)
        self.app.processEvents()
        old_player = self.win.player
        old_overlay = self.win._lyrics_overlay
        self.assertTrue(old_overlay.isVisible())
        self.assertTrue(self.win.now_playing_page.immersive_exit_btn.isVisible())

        with mock.patch.object(old_player, "shutdown", side_effect=AssertionError("theme switch must not shutdown player")):
            self.win.apply_theme_preference("dark")
            self.app.processEvents()

        self.assertIs(self.win.player, old_player)
        self.assertEqual(self.win._current_page_key(), "nowplaying")
        self.assertTrue(self.win._immersive)
        page = self.win.now_playing_page
        self.assertEqual(page.title_label.text(), "夜曲测试")
        self.assertTrue(page.immersive_exit_btn.isVisible())
        self.assertFalse(page.immersive_btn.isVisible())
        self.assertFalse(self.win.player_bar.isVisible())
        overlay = self.win._lyrics_overlay
        self.assertIsNot(overlay, old_overlay)
        self.assertTrue(overlay.isVisible())
        self.assertTrue(overlay.preference_enabled())
        # 沉浸模式会主动收起侧栏；主题切换应沿用切换前的收起状态，而不是强行打开
        self.assertFalse(self.win.lyrics_panel.isVisible())

        # 退出沉浸并打开歌词侧栏后，再切回浅色：播放器与侧栏都应保持
        self.win._set_immersive(False)
        self.win._toggle_lyrics_panel()
        self.app.processEvents()
        self.assertTrue(self.win.lyrics_panel.isVisible())
        with mock.patch.object(old_player, "shutdown", side_effect=AssertionError("theme switch must not shutdown player")):
            self.win.apply_theme_preference("light")
            self.app.processEvents()
            self.app.processEvents()
        self.assertIs(self.win.player, old_player)
        self.assertEqual(self.win._current_page_key(), "nowplaying")
        self.assertEqual(self.win.now_playing_page.title_label.text(), "夜曲测试")
        self.assertTrue(self.win.lyrics_panel.isVisible())

    def test_immersive_floating_exit_button_is_always_reachable(self):
        page = self.win.now_playing_page
        self.assertTrue(page.immersive_exit_btn.isHidden())
        self.win._set_immersive(True)
        self.app.processEvents()
        self.assertTrue(page.immersive_exit_btn.isVisible())
        self.assertFalse(page.immersive_btn.isVisible())
        self.assertTrue(page.immersive_hint.isVisible())
        self.assertEqual(page.immersive_exit_btn.parent(), page)
        self.assertTrue(page.rect().contains(page.immersive_exit_btn.geometry()))
        self.assertGreaterEqual(page.immersive_exit_btn.geometry().top(), 8)
        self.assertEqual(page.immersive_exit_btn.text(), "退出沉浸")
        self.assertGreaterEqual(page.immersive_exit_btn.accessibleName(), "退出沉浸")
        # 鼠标停止操作后按钮变淡，悬停/移动仍可恢复
        page.immersive_exit_btn.click()
        self.app.processEvents()
        self.assertFalse(self.win._immersive)
        self.assertTrue(page.immersive_exit_btn.isHidden())
        self.assertTrue(page.immersive_btn.isVisible())
        self.assertFalse(self.win.player_bar.isVisible())


class DesktopLyricsAppearanceTests(_UiBase):
    def test_style_presets_follow_theme_and_compact_size(self):
        theme.apply_theme(self.app, "light")
        follow = player_extras.resolve_lyrics_style({"preset": "follow"})
        self.assertEqual(follow["bg"], player_extras.lyrics_style_presets()["light"]["bg"])
        self.assertEqual(follow["text"], player_extras.lyrics_style_presets()["light"]["text"])
        theme.apply_theme(self.app, "dark")
        follow_dark = player_extras.resolve_lyrics_style({"preset": "follow"})
        self.assertEqual(follow_dark["bg"], player_extras.lyrics_style_presets()["dark"]["bg"])
        high = player_extras.resolve_lyrics_style({"preset": "high_contrast"})
        self.assertEqual(high["border_width"], 2)
        self.assertEqual(high["bg_opacity"], 98)
        self.assertEqual(player_extras.normalize_lyrics_style({"width": 9999, "border_width": 99})["width"], 1200)
        self.assertEqual(player_extras.normalize_lyrics_style({"width": 10})["width"], 480)
        self.assertEqual(player_extras.normalize_lyrics_style({"bg": "not-a-color"})["bg"], "#1C202C")

        ctrl = _FakeController()
        overlay = player_extras.DesktopLyricsWindow(ctrl, self.tmp / "cfg")
        self.assertEqual(overlay.width(), 680)
        self.assertGreaterEqual(overlay.height(), 64)
        self.assertLess(overlay.height(), 112)
        self.assertTrue(overlay._style["auto_hide"])
        self.assertTrue(overlay.effective_style()["width"] == 680)

    def test_controls_and_border_auto_hide_and_style_persist(self):
        theme.apply_theme(self.app, "dark")
        ctrl = _FakeController()
        overlay = player_extras.DesktopLyricsWindow(ctrl, self.tmp / "cfg")
        overlay.move(700, 500)
        overlay.show()
        self.app.processEvents()
        self.assertTrue(overlay._chrome_visible)
        self.assertTrue(overlay.ctrl_container.isVisible())
        overlay._hide_controls()
        self.assertFalse(overlay._chrome_visible)
        self.assertFalse(overlay.ctrl_container.isVisible())
        overlay._wake_controls()
        self.assertTrue(overlay._chrome_visible)
        self.assertTrue(overlay.ctrl_container.isVisible())

        custom = {
            "preset": "custom", "bg": "#112233", "bg_opacity": 70,
            "text": "#F0E0D0", "subtext": "#AABBCC", "border": "#FFAA00",
            "border_opacity": 45, "border_width": 2, "radius": 20,
            "width": 720, "auto_hide": True, "auto_hide_ms": 1200,
        }
        overlay.apply_style(custom, persist=True)
        self.assertEqual(overlay.width(), 720)
        self.assertEqual(overlay.effective_style()["bg"], "#112233")
        self.assertEqual(overlay.effective_style()["border_width"], 2)
        overlay._wake_controls()
        self.assertTrue(overlay._auto_hide_timer.isActive())
        self.assertGreater(overlay._auto_hide_timer.remainingTime(), 500)
        self.assertLessEqual(overlay._auto_hide_timer.remainingTime(), 1300)
        # 关闭自动隐藏后计时器停止
        custom_off = dict(custom, auto_hide=False, width=640)
        overlay.apply_style(custom_off, persist=True)
        overlay._wake_controls()
        self.assertFalse(overlay._auto_hide_timer.isActive())
        self.assertTrue(overlay._chrome_visible)
        self.assertTrue(overlay.ctrl_container.isVisible())
        # 重新加载配置，样式和自动隐藏开关都保留
        overlay2 = player_extras.DesktopLyricsWindow(ctrl, self.tmp / "cfg")
        self.assertEqual(overlay2.width(), 640)
        self.assertEqual(overlay2.effective_style()["bg"], "#112233")
        self.assertEqual(overlay2.effective_style()["border"], "#FFAA00")
        self.assertFalse(overlay2._style["auto_hide"])
        overlay.close()
        overlay2.close()

    def test_settings_dialog_previews_cancels_and_saves(self):
        theme.apply_theme(self.app, "light")
        ctrl = _FakeController()
        overlay = player_extras.DesktopLyricsWindow(ctrl, self.tmp / "cfg")
        dialog = player_extras.DesktopLyricsSettingsDialog(overlay, None)
        self.assertEqual(dialog.preset_combo.count(), 6)
        self.assertIn("对比度", dialog.contrast_label.text())
        self.assertTrue(overlay.isVisible())  # 预览自动打开浮窗
        dialog.width_spin.setValue(600)
        dialog.radius_spin.setValue(22)
        self.assertEqual(overlay.width(), 600)
        self.assertEqual(overlay.effective_style()["radius"], 22)
        dialog.reject()
        self.app.processEvents()
        self.assertEqual(overlay.width(), 680)
        self.assertTrue(overlay.isHidden())

        dialog2 = player_extras.DesktopLyricsSettingsDialog(overlay, None)
        dialog2.width_spin.setValue(610)
        dialog2.font_spin.setValue(20)
        dialog2.auto_hide_check.setChecked(False)
        dialog2.accept()
        self.app.processEvents()
        self.assertEqual(overlay.width(), 610)
        self.assertEqual(overlay.font_size(), 20)
        self.assertFalse(overlay._style["auto_hide"])
        overlay3 = player_extras.DesktopLyricsWindow(ctrl, self.tmp / "cfg")
        self.assertEqual(overlay3.width(), 610)
        self.assertEqual(overlay3.font_size(), 20)
        self.assertFalse(overlay3._style["auto_hide"])
        overlay.close()
        overlay3.close()


class TaxonomyWorkbenchTests(_UiBase):
    def setUp(self):
        super().setUp()
        theme.apply_theme(self.app, "light")
        self.fake = _FakeTaxState(self.tmp)
        self.page = TaxonomyPage(self.fake, "qq")
        self.page.resize(1100, 760)
        self.page.show()
        self.app.processEvents()

    def tearDown(self):
        try:
            self.page.close()
            self.app.processEvents()
        finally:
            super().tearDown()

    def test_search_preview_moves_undo_and_fallback_rules(self):
        page, fake = self.page, self.fake
        self.assertEqual(page.tree.topLevelItemCount(), 9)
        page.search_edit.setText("华语流行")
        self.app.processEvents()
        self.assertEqual(page.tree.topLevelItemCount(), 1)
        self.assertEqual(page.tree.topLevelItem(0).text(0).split("    ")[0], "流行 Pop")
        page.search_edit.setText("不存在的分类zz")
        self.app.processEvents()
        self.assertEqual(page.tree.topLevelItemCount(), 0)
        self.assertFalse(page.search_hint.isHidden())
        page.search_edit.setText("")
        self.app.processEvents()
        self.assertEqual(page.tree.topLevelItemCount(), 9)

        # 右侧小类预览
        page._show_songs_preview("流行 Pop", "华语流行")
        self.assertFalse(page.preview_panel.isHidden())
        self.assertEqual(page.preview_list.count(), 1)
        self.assertIn("夜曲测试", page.preview_list.item(0).text())
        self.assertIn("1 首", page.preview_label.text())
        page._close_preview()
        self.assertTrue(page.preview_panel.isHidden())

        # 上移/下移与撤销
        top = page.tree.topLevelItem(0)
        page.tree.setCurrentItem(top)
        first = fake.taxonomy[0]["name"]
        second = fake.taxonomy[1]["name"]
        page._move_selected(1)
        self.assertEqual(page.taxonomy[0]["name"], second)
        self.assertTrue(page._dirty)
        self.assertTrue(page.undo_btn.isEnabled())
        page._undo()
        self.assertEqual(page.taxonomy[0]["name"], first)
        self.assertFalse(page._dirty)

        # 兜底分组固定末尾，不可改名/删除/移动
        fallback_idx = next(i for i, b in enumerate(fake.taxonomy) if b["name"] == taxonomy_mod.UNCLASSIFIED_BIG)
        fallback_item = page.tree.topLevelItem(fallback_idx)
        page.tree.setCurrentItem(fallback_item)
        page._move_selected(1)
        page._delete()
        page._rename()
        self.assertEqual(page.taxonomy[-1]["name"], taxonomy_mod.UNCLASSIFIED_BIG)
        self.assertFalse(page._dirty)
        self.assertIsNone(page._inline_edit)

    def test_inline_rename_discard_and_save_without_confirm(self):
        page, fake = self.page, self.fake
        top = page.tree.topLevelItem(0)
        page.tree.setCurrentItem(top)
        page._start_inline_rename(top)
        self.app.processEvents()
        edit = page._inline_edit
        self.assertIsNotNone(edit)
        edit.setText("流行 Pop 改名")
        page._finish_inline_rename(edit, commit=True)
        self.app.processEvents()
        self.assertEqual(page.taxonomy[0]["name"], "流行 Pop 改名")
        self.assertTrue(page._dirty)
        self.assertTrue(page.save_btn.isEnabled())
        page._discard_changes()
        self.assertEqual(page.taxonomy[0]["name"], "流行 Pop")
        self.assertFalse(page._dirty)

        # 保存前影响统计：删除一个仍有歌曲在小类中的分类 → 预计落入待定
        page._push_undo()
        page.taxonomy = taxonomy_mod.delete_small(page.taxonomy, "流行 Pop", "华语流行")
        page._commit_change("删除小类：「流行 Pop / 华语流行」")
        changed, to_pending = page._impact_stats()
        self.assertGreaterEqual(changed, 1)
        self.assertEqual(to_pending, 1)
        self.assertTrue(page._save(confirm=False))
        self.assertEqual(fake.saved, 1)
        self.assertFalse(page._dirty)
        self.assertEqual(page._undo_stack, [])
        self.assertIn("已保存分类词库", page.status_label.text())

    def test_confirm_leave_save_discard_cancel_and_warning_counts(self):
        page = self.page
        self.assertTrue(page.confirm_leave())  # 无修改直接放行
        page._rename_target(("big", "民谣 Folk"), "民谣改名")
        self.assertTrue(page._dirty)
        self.assertTrue(page.more_btn.menu() is not None)
        self.assertTrue(any(a.text() == "恢复默认词库…" for a in page.more_btn.menu().actions()))

        # 放弃修改
        with mock.patch.object(QMessageBox, "exec", lambda box: setattr(box, "_picked", next(b for b in box.buttons() if b.text() == "放弃修改")) or 0), \
                mock.patch.object(QMessageBox, "clickedButton", lambda box: getattr(box, "_picked", None)):
            self.assertTrue(page.confirm_leave())
        self.assertFalse(page._dirty)
        self.assertEqual(page.taxonomy[2]["name"], "民谣 Folk")

        # 继续编辑 → 拦截离开
        page._rename_target(("big", "民谣 Folk"), "民谣改名2")
        with mock.patch.object(QMessageBox, "exec", lambda box: setattr(box, "_picked", next(b for b in box.buttons() if b.text() == "继续编辑")) or 0), \
                mock.patch.object(QMessageBox, "clickedButton", lambda box: getattr(box, "_picked", None)):
            self.assertFalse(page.confirm_leave())
        self.assertTrue(page._dirty)
        self.assertEqual(page.taxonomy[2]["name"], "民谣改名2")

        # 保存并应用
        with mock.patch.object(QMessageBox, "exec", lambda box: setattr(box, "_picked", next(b for b in box.buttons() if b.text() == "保存并应用")) or 0), \
                mock.patch.object(QMessageBox, "clickedButton", lambda box: getattr(box, "_picked", None)):
            self.assertTrue(page.confirm_leave())
        self.assertFalse(page._dirty)
        self.assertEqual(self.fake.saved, 1)
        self.assertEqual(self.fake.taxonomy[2]["name"], "民谣改名2")


if __name__ == "__main__":
    unittest.main()