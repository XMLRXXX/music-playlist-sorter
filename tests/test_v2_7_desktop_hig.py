"""Windows 桌面端 2.7.0：Apple HIG + Spotify Desktop 纸面视觉与折叠侧栏。"""
from __future__ import annotations

import inspect
import json
import os
import re
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFrame

from music_sorter.app import AppState
from music_sorter.ui import theme
from music_sorter.ui.main_window import MainWindow
from music_sorter.ui.pages import SettingsPage

ROOT = Path(__file__).resolve().parent.parent


class DesktopHigTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._orig_pref = theme.preferred_mode()
        theme.apply_theme(self.app, "light")

    def tearDown(self):
        theme.apply_theme(self.app, self._orig_pref or "system")

    def test_light_and_dark_tokens_follow_paper_palette(self):
        self.assertEqual(theme.WINDOW_BG, "#F5F5F7")
        self.assertEqual(theme.PANEL_BG, "#FFFFFF")
        self.assertEqual(theme.ACCENT_FILL, "#0066CC")
        self.assertEqual(theme.ON_ACCENT, "#FFFFFF")
        theme.set_mode("dark")
        self.assertEqual(theme.WINDOW_BG, "#0D0D10")
        self.assertEqual(theme.PANEL_BG, "#18181C")
        self.assertEqual(theme.ACCENT_FILL, "#409CFF")
        self.assertEqual(theme.ON_ACCENT, "#06121F")
        theme.set_mode("light")
        self.assertEqual(theme.ACCENT_FILL, "#0066CC")
        self.assertEqual(theme.TEXT, "#1D1D1F")

    def test_no_full_window_ambient_glow_and_flat_primary_button(self):
        self.assertIn("painter.fillRect", inspect.getsource(theme.paint_ambient_background))
        self.assertNotIn("QRadialGradient", inspect.getsource(theme.paint_ambient_background))
        css = theme.build_stylesheet()
        self.assertRegex(css, r"QPushButton#primary \{\s*background: #0066CC;")
        self.assertIn("QFrame#sidebar {\n    background: #FFFFFF;", css)
        self.assertIn("QFrame#settingsSection", css)
        self.assertIn("QPushButton#navPill[collapsed=\"true\"]", css)

    def test_sidebar_collapse_persists_and_updates_nav(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = AppState(Path(tmp))
            win = MainWindow(state)
            try:
                win.show()
                self.app.processEvents()
                self.assertEqual(win._sidebar.width(), 256)
                self.assertTrue(win.nav_buttons["settings"].text())
                win._toggle_sidebar()
                self.app.processEvents()
                self.assertEqual(win._sidebar.width(), 76)
                self.assertEqual(win.nav_buttons["settings"].text(), "")
                self.assertTrue(win.nav_buttons["settings"].toolTip())
                cfg = json.loads((Path(tmp) / "config.json").read_text(encoding="utf-8"))
                self.assertTrue((cfg.get("ui") or {}).get("sidebar_collapsed"))
                win._toggle_sidebar()
                self.app.processEvents()
                self.assertEqual(win._sidebar.width(), 256)
                cfg = json.loads((Path(tmp) / "config.json").read_text(encoding="utf-8"))
                self.assertFalse((cfg.get("ui") or {}).get("sidebar_collapsed"))
                self.assertEqual(win._topbar_title.text(), "开始整理")
            finally:
                win.close()
                self.app.processEvents()

    def test_settings_uses_section_and_row_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = SettingsPage(AppState(Path(tmp)), "qq")
            sections = page.findChildren(QFrame, "settingsSection")
            rows = page.findChildren(QFrame, "settingsRow")
            self.assertGreaterEqual(len(sections), 5)
            self.assertGreaterEqual(len(rows), 5)

    def test_version_chain_matches_2_7_0(self):
        init_py = (ROOT / "src" / "music_sorter" / "__init__.py").read_text(encoding="utf-8")
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        app_js = (ROOT / "android" / "app" / "src" / "main" / "assets" / "www" / "app.js").read_text(encoding="utf-8")
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        ver = tuple(int(x) for x in re.search(r'__version__ = "([^"]+)"', init_py).group(1).split("."))
        self.assertGreaterEqual(ver, (2, 7, 0))
        self.assertIn(f'version = "{'.'.join(map(str, ver))}"', pyproject)
        self.assertIn(f"const DESKTOP_VERSION = '{'.'.join(map(str, ver))}';", app_js)
        self.assertIn("## Windows 桌面版 2.7.0", changelog)


if __name__ == "__main__":
    unittest.main()