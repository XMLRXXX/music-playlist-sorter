"""桌面端批次一：复选框统一、无边框标题栏控制区、毛玻璃模式弹层与音量淡变回归。"""
from __future__ import annotations

import inspect
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QHeaderView, QTableWidget, QTableWidgetItem

from music_sorter.app import AppState
from music_sorter.ui import theme, pages as pages_mod, wizard as wizard_mod
from music_sorter.ui.dialogs import _setup_table
from music_sorter.ui.main_window import MainWindow, WindowControlButton
from music_sorter.ui.pages import TaxonomyPage
from music_sorter.ui.player import (
    FADE_IN_MS, FADE_OUT_MS, FADE_TICK_MS, GlassPopupCard, PLAY_MODE_ORDER,
    PlayModePopup, PlayerController, QualityPopup, _blur_backdrop_pixmap, smoothstep,
)
from music_sorter.ui.widgets import (
    CleanCheckBox, CleanCheckDelegate, GenreCheckDelegate, SelectAllHeaderView, configure_table,
    install_clean_check_delegate, paint_clean_check_indicator,
)


class CleanCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        theme.apply_theme(self.app, "light")

    def _render_check(self, state, dpr=1.0):
        px = int(48 * dpr)
        img = QImage(px, px, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        if dpr != 1.0:
            img.setDevicePixelRatio(dpr)
        p = QPainter(img)
        paint_clean_check_indicator(p, QRectF(8, 8, 32, 32), state)
        p.end()
        return img

    def test_clean_check_indicator_vector_states(self):
        unchecked = self._render_check(Qt.CheckState.Unchecked)
        self.assertEqual(unchecked.pixelColor(24, 16).name(), QColor(theme.BORDER_STRONG).name())
        checked = self._render_check(Qt.CheckState.Checked)
        border = checked.pixelColor(24, 16)
        self.assertEqual(border.name().lower(), theme.ACCENT.lower())
        # 对勾中心区域存在白色像素
        white = 0
        for y in range(16, 32):
            for x in range(16, 32):
                c = checked.pixelColor(x, y)
                if c.red() > 240 and c.green() > 240 and c.blue() > 240 and c.alpha() > 200:
                    white += 1
        self.assertGreater(white, 8)
        part = self._render_check(Qt.CheckState.PartiallyChecked)
        mid_white = 0
        for y in range(21, 27):
            for x in range(18, 31):
                c = part.pixelColor(x, y)
                if c.red() > 180 and c.green() > 200 and c.blue() > 240:
                    mid_white += 1
        self.assertGreater(mid_white, 5)
        # 高 DPI 下不报错且仍有绘制像素
        hidpi = self._render_check(Qt.CheckState.Checked, dpr=1.5)
        alpha_count = sum(1 for y in range(0, hidpi.height(), 3) for x in range(0, hidpi.width(), 3)
                          if hidpi.pixelColor(x, y).alpha() > 0)
        self.assertGreater(alpha_count, 20)

    def test_all_tables_install_unified_clean_delegate(self):
        self.assertIs(GenreCheckDelegate, CleanCheckDelegate)
        table = QTableWidget()
        configure_table(table, ["", "标题", "歌手"], stretch_col=1, checkable=True)
        self.assertIsInstance(table.itemDelegate(), CleanCheckDelegate)
        self.assertLess(table.columnWidth(0), 60)
        self.assertIn("setColumnWidth(0, 38)", inspect.getsource(configure_table))
        item = QTableWidgetItem("")
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Unchecked)
        table.setItem(0, 0, item)
        # 单选/弹窗表格同样安装
        picker = QTableWidget()
        _setup_table(picker, ["", "歌名", "歌手"])
        self.assertIsInstance(picker.itemDelegate(), CleanCheckDelegate)
        # 表头首列与单元格共用同一绘制器
        src = inspect.getsource(SelectAllHeaderView.paintSection)
        self.assertIn("paint_clean_check_indicator", src)
        header = SelectAllHeaderView()
        self.assertIsInstance(header, QHeaderView)
        self.assertIn("CleanCheckDelegate", inspect.getsource(install_clean_check_delegate))


class WindowControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        theme.apply_theme(self.app, "light")

    def test_window_control_buttons(self):
        mini = WindowControlButton("min")
        mx = WindowControlButton("max")
        close = WindowControlButton("close")
        self.assertEqual((mini.width(), mini.height()), (36, 30))
        self.assertEqual(mini.toolTip(), "最小化")
        self.assertEqual(mx.toolTip(), "最大化")
        self.assertEqual(close.toolTip(), "关闭")
        self.assertEqual(close.objectName(), "winCtrlClose")
        mx.set_maximized(True)
        self.assertEqual(mx.toolTip(), "还原")
        mx.set_maximized(False)
        self.assertEqual(mx.toolTip(), "最大化")
        # 离屏渲染不抛错且确实画出图标
        img = QImage(36, 30, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        for btn in (mini, mx, close):
            btn.render(p, btn.rect().topLeft())
        p.end()
        painted = sum(1 for y in range(30) for x in range(36) if img.pixelColor(x, y).alpha() > 0)
        self.assertGreater(painted, 15)

    def test_main_window_has_self_drawn_titlebar_controls(self):
        with tempfile.TemporaryDirectory() as tmp:
            win = MainWindow(AppState(Path(tmp)))
            self.assertEqual(win.min_btn.parent(), win._window_controls)
            self.assertEqual(len(win._window_controls.findChildren(WindowControlButton)), 3)
            for w in (win.min_btn, win.max_btn, win.close_btn, win.theme_btn, win.platform_seg):
                self.assertIn(w, win._titlebar_no_drag_widgets)
            if not os.name == "nt":
                self.assertTrue(bool(win.windowFlags() & Qt.WindowType.FramelessWindowHint))
            win.close()

    def test_windows_native_titlebar_handlers_present(self):
        src = inspect.getsource(MainWindow)
        self.assertIn("WM_NCCALCSIZE", src)
        self.assertIn("WM_GETMINMAXINFO", src)
        self.assertIn("WM_NCHITTEST", src)
        self.assertIn("_apply_native_window_style", src)
        self.assertIn("_apply_max_min_info", src)
        self.assertIn("_win_hit_test", src)
        self.assertIn("HTCAPTION", src)
        # 非 Windows 下调用原生样式函数应安全空操作
        with tempfile.TemporaryDirectory() as tmp:
            win = MainWindow(AppState(Path(tmp)))
            win._apply_native_window_style()
            win._update_window_controls()
            win.close()


class GlassPopupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        theme.apply_theme(self.app, "light")

    def test_blur_backdrop_and_card_fallback(self):
        src = QPixmap(180, 200)
        src.fill(QColor("#3A7BD5"))
        blurred = _blur_backdrop_pixmap(src, QSize(180, 200))
        self.assertIsNotNone(blurred)
        self.assertEqual((blurred.width(), blurred.height()), (180, 200))
        self.assertIsNone(_blur_backdrop_pixmap(QPixmap(), QSize(180, 200)))

        card = GlassPopupCard()
        card.resize(180, 180)
        # 无底图时走半透明渐变兜底，渲染中心不是全透明也不是完全实色
        img = QImage(180, 180, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        card.render(p, card.rect().topLeft())
        p.end()
        center = img.pixelColor(90, 90)
        self.assertGreater(center.alpha(), 200)
        self.assertLess(center.alpha(), 255)
        # 设置底图后中心像素被染色且与原始蓝色不同
        raw = QPixmap(180, 180)
        raw.fill(QColor("#3A7BD5"))
        card.set_backdrop(raw)
        self.assertIs(card._backdrop, raw)
        img2 = QImage(180, 180, QImage.Format.Format_ARGB32_Premultiplied)
        img2.fill(Qt.GlobalColor.transparent)
        p2 = QPainter(img2)
        card.render(p2, card.rect().topLeft())
        p2.end()
        tinted = img2.pixelColor(90, 90)
        self.assertEqual(tinted.alpha(), 255)
        self.assertNotEqual(tinted.name().lower(), QColor("#3A7BD5").name().lower())

    def test_play_mode_popup_uses_glass_card(self):
        popup = PlayModePopup(PLAY_MODE_ORDER)
        self.assertEqual(popup.width(), 180)
        self.assertIsInstance(popup.card, GlassPopupCard)
        self.assertTrue(popup.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground))
        self.assertTrue(popup.card.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground))
        self.assertEqual(len(popup.item_widgets), 4)
        for item in popup.item_widgets.values():
            self.assertEqual(item.height(), 40)
        self.assertIn("_capture_backdrop", inspect.getsource(PlayModePopup))


class _FakeAudio:
    def __init__(self):
        self.volumes = []

    def setVolume(self, value):
        self.volumes.append(float(value))


class _FakePlayer:
    def __init__(self, state=None):
        self._state = state

    def playbackState(self):
        return self._state


class FadeControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _controller(self, tmp):
        c = PlayerController(AppState(Path(tmp)))
        c._audio = _FakeAudio()
        c._player = _FakePlayer()
        c._volume = 70
        c._fade_timer.stop = lambda: None  # 避免真实计时器在离屏测试里残留
        return c

    def test_smoothstep_and_volume_gain(self):
        self.assertEqual(smoothstep(-1), 0.0)
        self.assertEqual(smoothstep(0), 0.0)
        self.assertAlmostEqual(smoothstep(0.5), 0.5)
        self.assertEqual(smoothstep(1), 1.0)
        self.assertEqual(smoothstep(2), 1.0)
        self.assertEqual((FADE_IN_MS, FADE_OUT_MS, FADE_TICK_MS), (220, 140, 16))
        with tempfile.TemporaryDirectory() as tmp:
            c = self._controller(tmp)
            c._fade_gain = 1.0
            c._apply_audio_volume()
            self.assertAlmostEqual(c._audio.volumes[-1], 0.70, places=3)
            c._fade_gain = 0.5
            c._apply_audio_volume()
            self.assertAlmostEqual(c._audio.volumes[-1], 0.35, places=3)
            c.shutdown()

    def test_fade_in_out_midpoint_and_completion(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = self._controller(tmp)
            c._fade_clock = SimpleNamespace(isValid=lambda: True, elapsed=lambda: 110, restart=lambda: None)
            done = []
            c._fade_gain = 0.0
            c._start_fade(1.0, FADE_IN_MS, lambda: done.append("in"))
            self.assertAlmostEqual(c._fade_gain, 0.5, places=3)
            self.assertAlmostEqual(c._audio.volumes[-1], 0.35, places=3)
            self.assertEqual(done, [])
            c._fade_clock.elapsed = lambda: FADE_IN_MS
            c._on_fade_tick()
            self.assertEqual(c._fade_gain, 1.0)
            self.assertAlmostEqual(c._audio.volumes[-1], 0.70, places=3)
            self.assertEqual(done, ["in"])
            # 淡出到 0 后执行回调
            c._fade_gain = 1.0
            c._fade_clock.elapsed = lambda: 70
            c._fade_clock.restart = lambda: None
            c._fade_out_then(lambda: done.append("out"))
            self.assertAlmostEqual(c._fade_gain, 0.5, places=3)
            c._fade_clock.elapsed = lambda: FADE_OUT_MS
            c._on_fade_tick()
            self.assertEqual(c._fade_gain, 0.0)
            self.assertAlmostEqual(c._audio.volumes[-1], 0.0, places=3)
            self.assertEqual(done[-1], "out")
            c.shutdown()

    def test_prepare_fade_in_and_reduce_motion(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = self._controller(tmp)
            c._prepare_fade_in()
            self.assertTrue(c._pending_fade_in)
            self.assertEqual(c._fade_gain, 0.0)
            self.assertAlmostEqual(c._audio.volumes[-1], 0.0, places=3)
            c._begin_fade_in()
            self.assertFalse(c._pending_fade_in)
            self.assertEqual(c._fade_to, 1.0)
            with patch.object(theme, "REDUCE_MOTION", True):
                c._fade_gain = 0.0
                c._fade_duration = 99
                c._fade_epoch += 1
                c._start_fade(1.0, FADE_IN_MS)
            self.assertEqual(c._fade_gain, 1.0)
            self.assertAlmostEqual(c._audio.volumes[-1], 0.70, places=3)
            c.shutdown()

    def test_controller_wires_fade_into_playback_methods(self):
        src = inspect.getsource(PlayerController)
        for anchor in ("_switch_with_fade_out", "_prepare_fade_in", "_begin_fade_in",
                       "FADE_IN_MS", "FADE_OUT_MS", "smoothstep"):
            self.assertIn(anchor, src)
        # toggle_play / stop / set_quality 都接入淡变或立即收口
        self.assertIn("_pending_pause", inspect.getsource(PlayerController.toggle_play))
        self.assertIn("_cancel_fade", inspect.getsource(PlayerController.stop))
        self.assertIn("_switch_with_fade_out", inspect.getsource(PlayerController.set_quality))


class StandaloneCheckBoxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        theme.apply_theme(self.app, "light")

    def test_clean_checkbox_draws_same_vector_indicator(self):
        cb = CleanCheckBox("减少动效（关闭按钮涟漪与滑动过渡）")
        self.assertGreaterEqual(cb.sizeHint().height(), 24)
        cb.resize(cb.sizeHint())
        cb.setChecked(True)
        img = QImage(cb.size(), QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        cb.render(p, cb.rect().topLeft())
        p.end()
        accent = QColor(theme.ACCENT)
        accent_px = sum(1 for y in range(cb.height()) for x in range(22)
                        if img.pixelColor(x, y).alpha() > 180 and
                        abs(img.pixelColor(x, y).red() - accent.red()) < 12 and
                        abs(img.pixelColor(x, y).green() - accent.green()) < 12 and
                        abs(img.pixelColor(x, y).blue() - accent.blue()) < 12)
        self.assertGreater(accent_px, 40)
        # 文本起点在 18px 指示器 + 8px 间距之后，不被方框覆盖
        text_area = QImage(cb.size(), QImage.Format.Format_ARGB32_Premultiplied)
        text_area.fill(Qt.GlobalColor.transparent)
        p2 = QPainter(text_area)
        cb.render(p2, cb.rect().topLeft())
        p2.end()
        bright_text = sum(1 for y in range(cb.height()) for x in range(27, cb.width())
                          if text_area.pixelColor(x, y).alpha() > 80)
        self.assertGreater(bright_text, 30)

    def test_no_raw_qcheckbox_left_and_settings_uses_clean(self):
        for mod in (pages_mod, wizard_mod):
            self.assertNotIn("QCheckBox(", inspect.getsource(mod))
        with tempfile.TemporaryDirectory() as tmp:
            win = MainWindow(AppState(Path(tmp)))
            self.assertIsInstance(win.pages["settings"].reduce_motion_check, CleanCheckBox)
            self.assertIsInstance(win.pages["wizard"].multi_playlist_check, CleanCheckBox)
            win.close()


class PopupChromeAndTaxonomyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        theme.apply_theme(self.app, "light")

    def test_popups_strip_windows_dwm_border(self):
        self.assertIn("apply_windows_popup_chrome", inspect.getsource(PlayModePopup.showEvent))
        self.assertIn("apply_windows_popup_chrome", inspect.getsource(QualityPopup.showEvent))
        helper = inspect.getsource(theme.apply_windows_popup_chrome)
        self.assertIn("0xFFFFFFFE", helper)  # DWMWA_COLOR_NONE
        self.assertIn("ctypes.c_uint(34)", helper)  # DWMWA_BORDER_COLOR
        # 非 Windows 下调用安全空操作
        theme.apply_windows_popup_chrome(SimpleNamespace())
        popup = PlayModePopup("list_loop")
        self.assertEqual(popup.width(), 180)
        popup.close()
        quality = QualityPopup([], current_mode="", loading=False)
        quality.close()

    def test_taxonomy_tree_items_are_not_checkable(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = TaxonomyPage(AppState(Path(tmp)))
            self.assertGreater(page.tree.topLevelItemCount(), 0)
            for i in range(page.tree.topLevelItemCount()):
                top = page.tree.topLevelItem(i)
                self.assertFalse(bool(top.flags() & Qt.ItemFlag.ItemIsUserCheckable))
                for j in range(top.childCount()):
                    child = top.child(j)
                    self.assertFalse(bool(child.flags() & Qt.ItemFlag.ItemIsUserCheckable))
            page.close()


if __name__ == "__main__":
    unittest.main()
