"""v2.5 Liquid Glass 桌面视觉：明暗主题切换、配置持久化与设置页外观项。"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtWidgets import QApplication

from music_sorter.app import AppState
from music_sorter.config import load_config, save_config
from music_sorter.ui import theme
from music_sorter.ui.entry import _apply_app_config
from music_sorter.ui.pages import SettingsPage


class LiquidGlassThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._orig_pref = theme.preferred_mode()
        theme.apply_theme(self.app, "light")

    def tearDown(self):
        theme.apply_theme(self.app, self._orig_pref or "system")

    def test_light_and_dark_palettes_switch_tokens(self):
        theme.set_mode("dark")
        self.assertEqual(theme.current_mode(), "dark")
        self.assertEqual(theme.BG, "#05070F")
        self.assertEqual(theme.TEXT, "#F3F6FF")
        theme.set_mode("light")
        self.assertEqual(theme.current_mode(), "light")
        self.assertEqual(theme.BG, "#EBF1FB")
        self.assertEqual(theme.TEXT, "#0F1A2E")

    def test_stylesheet_has_glass_shell_and_capsule_controls(self):
        theme.set_mode("light")
        css = theme.build_stylesheet()
        self.assertIn("QFrame#sidebar", css)
        self.assertIn("QFrame#topBar", css)
        self.assertIn("QPushButton#themeBtn", css)
        self.assertIn("QPushButton#primary {", css)
        self.assertRegex(css, r"QPushButton#primary \{\s*background: qlineargradient")
        self.assertRegex(css, r"QPushButton#primary \{[^}]*border-radius: 19px;[^}]*min-height: 22px;")
        self.assertRegex(css, r"QPushButton#secondary \{[^}]*border-radius: 19px;")
        self.assertIn("padding: 1px 4px;", css)
        # 旧约定：QSS 中不允许出现 font-weight: 500/600
        self.assertNotIn("font-weight: 500", css)
        self.assertNotIn("font-weight: 600", css)

    def test_entry_applies_saved_theme_preference_on_startup(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_config(Path(tmp))
            ui = cfg.get("ui") if isinstance(cfg.get("ui"), dict) else {}
            ui["theme"] = "dark"
            cfg["ui"] = ui
            save_config(cfg, Path(tmp))
            _apply_app_config(SimpleNamespace(data_dir=Path(tmp)))
            self.assertEqual(theme.preferred_mode(), "dark")
            self.assertEqual(theme.current_mode(), "dark")
            self.assertEqual(theme.BG, "#05070F")

    def test_settings_appearance_combo_lists_modes_and_persists_choice(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = AppState(Path(tmp))
            page = SettingsPage(state, "qq")
            page.on_show()
            values = [page.theme_combo.itemData(i) for i in range(page.theme_combo.count())]
            self.assertEqual(values, ["system", "light", "dark"])
            self.assertEqual(page.theme_combo.currentData(), "system")
            page.theme_combo.setCurrentIndex(page.theme_combo.findData("dark"))
            self.app.processEvents()
            cfg = json.loads((Path(tmp) / "config.json").read_text(encoding="utf-8"))
            self.assertEqual((cfg.get("ui") or {}).get("theme"), "dark")
            self.assertIn("深色", page.theme_status.text())
            page.theme_combo.setCurrentIndex(page.theme_combo.findData("system"))
            self.app.processEvents()
            cfg = json.loads((Path(tmp) / "config.json").read_text(encoding="utf-8"))
            self.assertEqual((cfg.get("ui") or {}).get("theme"), "system")


if __name__ == "__main__":
    unittest.main()
