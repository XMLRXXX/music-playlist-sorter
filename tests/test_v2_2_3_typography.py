"""v2.2.3 文字清晰度：设备像素对齐字号、样式表像素化与侧栏偶数坐标回归。"""
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class TypographyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])
        cls._old_dpr = 1.0

    def setUp(self):
        from music_sorter.ui import theme
        self.theme = theme
        self._old_dpr = theme._FONT_DPR

    def tearDown(self):
        from music_sorter.ui import theme
        theme.configure_typography(self._old_dpr)
        self.app.setStyleSheet(theme.build_stylesheet())

    def test_150_percent_sizes_land_on_integer_device_pixels(self):
        theme = self.theme
        theme.configure_typography(1.5)
        expected = {8: 10, 9: 12, 10: 14, 11: 14, 12: 16, 14: 18, 16: 22, 20: 26, 30: 40}
        for pt, px in expected.items():
            got = theme.aligned_font_px(pt)
            self.assertEqual(got, px, f"{pt}pt -> {got}px")
            self.assertEqual((got * 1.5) % 1, 0.0)
            # 不超过原字号的约 10%（避免为了对齐把字改得过大/过小）
            ideal = pt * 96.0 / 72.0
            self.assertLessEqual(abs(got - ideal), max(1.0, ideal * 0.10) + 1e-6)

    def test_weird_scale_falls_back_to_size_preserving_rounding(self):
        theme = self.theme
        theme.configure_typography(1.875)
        px = theme.aligned_font_px(10)
        self.assertIn(px, (13, 14))

    def test_font_uses_aligned_pixel_size_and_full_hinting(self):
        from PySide6.QtGui import QFont
        theme = self.theme
        theme.configure_typography(1.5)
        f = theme.font(10, 700)
        self.assertEqual(f.pixelSize(), 14)
        self.assertEqual(f.hintingPreference(), QFont.HintingPreference.PreferFullHinting)
        self.assertEqual(f.weight(), QFont.Weight.Bold)
        self.assertTrue(f.styleStrategy() & QFont.StyleStrategy.PreferAntialias)

    def test_stylesheet_has_no_point_sizes(self):
        import re
        theme = self.theme
        theme.configure_typography(1.5)
        css = theme.build_stylesheet()
        self.assertEqual(re.findall(r"font-size:\s*[0-9.]+pt", css), [])
        self.assertIn("font-size: 14px;", css)
        self.assertIn("font-size: 26px;", css)

    def test_sidebar_nav_positions_even_at_150_percent(self):
        from PySide6.QtCore import QPoint
        from music_sorter.app import AppState
        from music_sorter.ui.main_window import MainWindow
        theme = self.theme
        theme.configure_typography(1.5)
        self.app.setFont(theme.font(10))
        self.app.setStyleSheet(theme.build_stylesheet())
        with tempfile.TemporaryDirectory() as tmp:
            win = MainWindow(AppState(Path(tmp)))
            try:
                win.show()
                self.app.processEvents()
                for collapsed in (False, True):
                    win._set_sidebar_collapsed(collapsed)
                    self.app.processEvents()
                    for key, button in win.nav_buttons.items():
                        y = button.mapTo(win, QPoint(0, 0)).y()
                        self.assertEqual(y % 2, 0, f"{key} collapsed={collapsed} y={y} 会导致 150% 下落到半设备像素")
                        self.assertEqual(button.height() % 2, 0)
            finally:
                win.close()


if __name__ == "__main__":
    unittest.main()
