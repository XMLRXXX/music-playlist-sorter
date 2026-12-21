"""Windows 桌面端 2.7.1：GDI 字体引擎与版本链路。"""
from __future__ import annotations

import inspect
import os
import re
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from music_sorter.ui import entry

ROOT = Path(__file__).resolve().parent.parent


class WindowsFontEngineTests(unittest.TestCase):
    def test_windows_unset_platform_uses_gdi_font_engine(self):
        env = {}
        self.assertTrue(entry._configure_windows_font_engine("win32", env))
        self.assertEqual(env["QT_QPA_PLATFORM"], "windows:fontengine=gdi")

    def test_windows_platform_appends_gdi_without_overriding_explicit_fontengine(self):
        env = {"QT_QPA_PLATFORM": "windows"}
        self.assertTrue(entry._configure_windows_font_engine("win32", env))
        self.assertEqual(env["QT_QPA_PLATFORM"], "windows:fontengine=gdi")

        env = {"QT_QPA_PLATFORM": "windows:altgr"}
        self.assertTrue(entry._configure_windows_font_engine("win32", env))
        self.assertEqual(env["QT_QPA_PLATFORM"], "windows:altgr:fontengine=gdi")

        env = {"QT_QPA_PLATFORM": "windows:fontengine=directwrite"}
        self.assertFalse(entry._configure_windows_font_engine("win32", env))
        self.assertEqual(env["QT_QPA_PLATFORM"], "windows:fontengine=directwrite")

    def test_non_windows_or_custom_qpa_platform_is_left_untouched(self):
        env = {}
        self.assertFalse(entry._configure_windows_font_engine("linux", env))
        self.assertEqual(env, {})

        env = {"QT_QPA_PLATFORM": "offscreen"}
        self.assertFalse(entry._configure_windows_font_engine("win32", env))
        self.assertEqual(env["QT_QPA_PLATFORM"], "offscreen")

    def test_run_gui_configures_font_engine_before_prepare_app(self):
        src = inspect.getsource(entry.run_gui)
        self.assertIn("_configure_windows_font_engine()", src)
        self.assertLess(src.index("_configure_windows_font_engine()"), src.index("_prepare_app()"))

    def test_version_and_changelog(self):
        init_py = (ROOT / "src" / "music_sorter" / "__init__.py").read_text(encoding="utf-8")
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        app_js = (ROOT / "android" / "app" / "src" / "main" / "assets" / "www" / "app.js").read_text(encoding="utf-8")
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        ver = re.search(r'__version__ = "([^"]+)"', init_py).group(1)
        self.assertGreaterEqual(tuple(int(x) for x in ver.split(".")), (2, 7, 1))
        self.assertIn(f'version = "{ver}"', pyproject)
        self.assertIn(f"const DESKTOP_VERSION = '{ver}';", app_js)
        self.assertIn("## Windows 桌面版 2.7.1", changelog)
        self.assertIn("GDI", changelog[:changelog.index("## Windows 桌面版 2.7.0")])


if __name__ == "__main__":
    unittest.main()
