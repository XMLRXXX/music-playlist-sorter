"""Android 0.5.23 回归：滚动条位置与可拖动、跨平台歌单搬家、移除品牌调色板。"""
from __future__ import annotations

import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WWW = ROOT / "android" / "app" / "src" / "main" / "assets" / "www"
JAVA = ROOT / "android" / "app" / "src" / "main" / "java" / "com" / "xmlrxxx" / "musicsorter"


class ScrollbarFixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.css = (WWW / "style.css").read_text(encoding="utf-8")
        cls.js = (WWW / "app.js").read_text(encoding="utf-8")

    def test_page_scrollbar_is_aligned_to_likes_card_and_interactive(self):
        block = re.search(r"\.page-scrollbar\s*\{([^}]*)\}", self.css).group(1)
        self.assertIn("right: 16px", block)
        self.assertIn("touch-action: none", block)
        self.assertIn("top: 0", block)
        self.assertIn("height: 0", block)
        self.assertRegex(self.css, r"\.page-scrollbar\.show\s*\{[^}]*pointer-events:\s*auto")
        self.assertIn("likes-list-card", self.js)
        self.assertIn("pageScrollbarMetrics", self.js)
        self.assertIn("startPageScrollDrag", self.js)
        self.assertIn("dragPageScrollToClientY", self.js)

    def test_wizard_scrollbars_are_draggable(self):
        block = re.search(r"\.wz-step-scrollbar\s*\{([^}]*)\}", self.css).group(1)
        self.assertIn("width: 22px", block)
        self.assertIn("pointer-events: auto", block)
        self.assertIn("touch-action: none", block)
        self.assertIn("--wz-track-right", block)
        self.assertIn("startWizardScrollDrag", self.js)
        self.assertIn("wizardScrollDrag", self.js)
        self.assertIn("pointerdown", self.js)

    def test_scrollbar_drag_is_delegated_and_captures_pointer(self):
        self.assertIn("setPointerCapture", self.js)
        self.assertIn("pointermove", self.js)
        self.assertIn("pointercancel", self.js)


class TransferFeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.css = (WWW / "style.css").read_text(encoding="utf-8")
        cls.js = (WWW / "app.js").read_text(encoding="utf-8")
        cls.main = (JAVA / "MainActivity.java").read_text(encoding="utf-8")
        cls.qq = (JAVA / "QqClient.java").read_text(encoding="utf-8")
        cls.ne = (JAVA / "NeteaseClient.java").read_text(encoding="utf-8")
        cls.transfer = (JAVA / "PlaylistTransfer.java").read_text(encoding="utf-8")

    def test_settings_entry_in_data_section(self):
        self.assertIn('data-action="open-transfer"', self.js)
        self.assertIn("跨平台歌单搬家", self.js)
        self.assertIn("QQ 音乐 ↔ 网易云音乐", self.js)
        idx = self.js.find("跨平台歌单搬家")
        # 入口在「数据」section 与导入桌面端数据同一张卡片中
        self.assertLess(self.js.find(">数据<"), idx)
        self.assertLess(idx, self.js.find('data-action="import-data"'))

    def test_transfer_sheet_supports_both_directions(self):
        self.assertIn("QQ 音乐 → 网易云音乐", self.js)
        self.assertIn("网易云音乐 → QQ 音乐", self.js)
        self.assertIn("transferPlaylists", self.js)
        self.assertIn("__onTransferProgress", self.js)
        self.assertIn("__onTransferResult", self.js)
        self.assertIn("cancelTransfer", self.js)

    def test_java_native_transfer_pipeline(self):
        self.assertIn("transferPlaylists(", self.main)
        self.assertIn("cancelTransfer()", self.main)
        self.assertIn("new PlaylistTransfer(", self.main)
        self.assertIn("fetchPlaylistForTransfer", self.qq)
        self.assertIn("matchSongForTransfer", self.qq)
        self.assertIn("searchSongsForTransfer", self.ne)
        self.assertIn("cloudsearch/pc", self.ne)
        self.assertIn("createName", self.transfer)
        self.assertIn("writePlan", self.transfer)
        self.assertIn("unmatchedCount", self.transfer)

    def test_transfer_does_not_delete_source_or_existing_target(self):
        # 跨平台导入仅新建目标歌单并追加写入，不调用删除/重命名/移除歌曲接口
        self.assertNotIn("deletePlaylistApi", self.transfer)
        self.assertNotIn("renamePlaylistApi", self.transfer)
        self.assertNotIn("removePlaylist", self.transfer)
        self.assertNotIn('"remove"', self.transfer)
        self.assertIn("新建同名歌单", self.js)


class PaletteRemovalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.css = (WWW / "style.css").read_text(encoding="utf-8")
        cls.js = (WWW / "app.js").read_text(encoding="utf-8")

    def test_palette_removed_from_ui_and_css(self):
        self.assertNotIn("品牌调色板", self.js)
        self.assertNotIn("palette-row", self.js)
        self.assertNotIn(".palette-row", self.css)
        self.assertNotIn(".swatches", self.css)


class VersionAndSyntaxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js_path = WWW / "app.js"
        cls.js = cls.js_path.read_text(encoding="utf-8")
        cls.manifest = (ROOT / "android" / "app" / "src" / "main" / "AndroidManifest.xml").read_text(encoding="utf-8")

    def test_version_bumped(self):
        self.assertIn('android:versionCode="48"', self.manifest)
        self.assertIn('android:versionName="0.5.23"', self.manifest)
        self.assertIn("const APP_VERSION = '0.5.23';", self.js)

    def test_js_syntax(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        proc = subprocess.run([node, "--check", str(self.js_path)], capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])

    def test_transfer_java_source_present(self):
        self.assertTrue((JAVA / "PlaylistTransfer.java").exists())


if __name__ == "__main__":
    unittest.main()
