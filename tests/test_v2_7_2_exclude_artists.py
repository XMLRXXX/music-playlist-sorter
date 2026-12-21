"""Windows 2.7.2 / Android 0.5.30：筛选与歌单方案新增「剔除歌手」。"""
from __future__ import annotations

import os
import re
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from music_sorter import schemes as sm
from music_sorter import taxonomy as tm

ROOT = Path(__file__).resolve().parent.parent


def make_row(name, artist, big="流行 Pop", small="华语流行", year="2021-05-01"):
    return {"歌名": name, "歌手": artist, "专辑": "", "song_id": name, "mid": "",
            "song_type": "", "发行时间": year, "分类": small,
            "大类": big, "小类": small}


class ExcludeArtistFilterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tax = tm.default_taxonomy()
        self.rows = [
            make_row("晴天", "周杰伦"),
            make_row("江南", "林俊杰"),
            make_row("合作曲", "林俊杰 / 周杰伦"),
            make_row("古风", "音阙诗听", big="国风与民族", small="古风", year="2022"),
        ]

    def test_old_filter_compat_and_default_shape(self):
        self.assertEqual(sm.empty_filter()["exclude_artists"], {"enabled": False, "names": []})
        old = {"genres": {"enabled": True, "small": ["华语流行"]}, "artists": {"enabled": True, "names": ["周杰伦"]}}
        f = sm.normalize_filter(old)
        self.assertEqual(f["exclude_artists"], {"enabled": False, "names": []})
        self.assertFalse(sm.filter_enabled(sm.empty_filter()))
        self.assertNotIn("剔除歌手", sm.summarize_filter(sm.empty_filter()))

    def test_normalize_exclude_names_and_enable(self):
        f = sm.normalize_filter({"exclude_artists": {"names": [" 周杰伦 ", "周杰伦", "", "林俊杰"]}})
        self.assertEqual(f["exclude_artists"], {"enabled": True, "names": ["周杰伦", "林俊杰"]})
        self.assertTrue(sm.filter_enabled(f))

    def test_only_exclude_artist_and_primary_artist_semantics(self):
        f = sm.empty_filter()
        f["exclude_artists"] = {"enabled": True, "names": ["周杰伦"]}
        got = [r["歌名"] for r in sm.filter_rows(self.rows, f, self.tax)]
        # 周杰伦主唱被剔除；林俊杰 / 周杰伦 的第一主歌手是林俊杰，保留
        self.assertEqual(got, ["江南", "合作曲", "古风"])

    def test_exclude_intersects_with_genre_and_wins_over_include_artist(self):
        f = sm.empty_filter()
        f["genres"].update({"enabled": True, "small": ["华语流行"]})
        f["exclude_artists"] = {"enabled": True, "names": ["周杰伦"]}
        self.assertEqual([r["歌名"] for r in sm.filter_rows(self.rows, f, self.tax)], ["江南", "合作曲"])

        f = sm.empty_filter()
        f["artists"].update({"enabled": True, "names": ["周杰伦", "林俊杰"]})
        f["exclude_artists"] = {"enabled": True, "names": ["周杰伦", "林俊杰"]}
        self.assertEqual(sm.filter_rows(self.rows, f, self.tax), [])
        f["exclude_artists"]["names"] = ["周杰伦"]
        self.assertEqual([r["歌名"] for r in sm.filter_rows(self.rows, f, self.tax)], ["江南", "合作曲"])

    def test_summary_scheme_validation_and_preview(self):
        f = sm.empty_filter()
        f["exclude_artists"] = {"enabled": True, "names": ["周杰伦", "林俊杰"]}
        summary = sm.summarize_filter(f)
        self.assertIn("剔除歌手：周杰伦、林俊杰", summary)

        scheme = sm.new_scheme("只要没有周杰伦", "new", "", f)
        self.assertEqual(sm.validate_scheme(scheme), "")
        preview = sm.preview_scheme(self.rows, scheme, self.tax)
        self.assertEqual(preview["error"], "")
        self.assertEqual(preview["matched_count"], 1)
        self.assertIn("剔除歌手：周杰伦、林俊杰", preview["summary"])

        # 旧 scheme JSON 没有 exclude_artists，normalize 后自动补默认值
        legacy = sm.new_scheme("旧方案", "new", "", sm.empty_filter())
        legacy["filters"].pop("exclude_artists", None)
        norm = sm.normalize_scheme(legacy)
        self.assertEqual(norm["filters"]["exclude_artists"], {"enabled": False, "names": []})

    def test_filter_editor_widget_roundtrip_and_summary(self):
        from music_sorter.ui.widgets import FilterEditorWidget
        f = sm.empty_filter()
        f["exclude_artists"] = {"enabled": True, "names": ["周杰伦"]}
        ed = FilterEditorWidget(self.tax, self.rows, f)
        self.assertEqual(ed.get_filter()["exclude_artists"], {"enabled": True, "names": ["周杰伦"]})
        self.assertIn("已剔除 1 位：周杰伦", ed.exclude_artist_summary.text())
        self.assertTrue(sm.filter_enabled(ed.get_filter()))
        self.assertFalse(ed.exclude_artist_clear_btn.isHidden())

        ed._apply_exclude_artist_selection(["林俊杰", " 林俊杰 ", "周杰伦"])
        self.assertEqual(ed.get_filter()["exclude_artists"], {"enabled": True, "names": ["林俊杰", "周杰伦"]})
        self.assertIn("已剔除 2 位", ed.exclude_artist_summary.text())

        ed._clear_exclude_artists()
        self.assertEqual(ed.get_filter()["exclude_artists"], {"enabled": False, "names": []})
        self.assertEqual(ed.exclude_artist_summary.text(), "未剔除歌手")
        self.assertTrue(ed.exclude_artist_clear_btn.isHidden())
        self.assertFalse(sm.filter_enabled(ed.get_filter()))

    def test_artist_picker_title_and_missing_selected_name(self):
        from music_sorter.ui.dialogs import ArtistPickerDialog
        dlg = ArtistPickerDialog(self.rows, ["已不在列表的歌手"], title="选择要剔除的歌手",
                                 hint="按第一主歌手归类。")
        self.assertEqual(dlg.windowTitle(), "选择要剔除的歌手")
        names = [n for n, _c in dlg._counts]
        self.assertIn("已不在列表的歌手", names)
        self.assertEqual(dlg.selected_names(), ["已不在列表的歌手"])
        dlg.deleteLater()

    def test_wizard_caption_and_next_with_only_exclude_filter(self):
        from music_sorter.app import AppState
        from music_sorter.ui.wizard import WizardPage
        with tempfile.TemporaryDirectory() as tmp:
            w = WizardPage(AppState(Path(tmp)), "qq")
            try:
                w.rows = list(self.rows)
                w.taxonomy = self.tax
                f = sm.empty_filter()
                f["exclude_artists"] = {"enabled": True, "names": ["周杰伦"]}
                w.current_filter = f
                w.current_step = 2
                w._update_hit_preview()
                w._update_footer()
                self.assertEqual(w.hit_label.text(), "命中 3 首")
                self.assertIn("剔除歌手：周杰伦", w.hit_caption.text())
                self.assertIn("已剔除 1 首", w.hit_caption.text())
                self.assertTrue(w.next_btn.isEnabled())
            finally:
                w.close()
                self.app.processEvents()


class VersionAndDocsTests(unittest.TestCase):
    def test_version_and_changelog_docs(self):
        manifest = (ROOT / "android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
        js = (ROOT / "android/app/src/main/assets/www/app.js").read_text(encoding="utf-8")
        code = int(re.search(r'android:versionCode="(\d+)"', manifest).group(1))
        ver = re.search(r'android:versionName="([^"]+)"', manifest).group(1)
        self.assertGreaterEqual(code, 55)
        self.assertGreaterEqual(tuple(int(x) for x in ver.split(".")), (0, 5, 30))
        self.assertEqual(re.search(r"const APP_VERSION = '([^']+)';", js).group(1), ver)
        desktop = re.search(r"const DESKTOP_VERSION = '([^']+)';", js).group(1)
        self.assertGreaterEqual(tuple(int(x) for x in desktop.split(".")), (2, 7, 2))
        self.assertIn(f'__version__ = "{desktop}"', (ROOT / "src/music_sorter/__init__.py").read_text(encoding="utf-8"))
        self.assertIn(f'version = "{desktop}"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("## Windows 桌面版 2.7.2", changelog)
        self.assertIn("## Android 手机版 0.5.30", changelog)
        self.assertLess(changelog.index("## Android 手机版 0.5.30"), changelog.index("## Android 手机版 0.5.29"))
        for heading in ("## Windows 桌面版 2.7.2", "## Android 手机版 0.5.30"):
            seg = changelog[changelog.index(heading):]
            self.assertIn("剔除歌手", seg[:seg.find("\n## ", 5)] if "\n## " in seg[5:] else seg)
        self.assertIn("MusicSorter-Android-v0.5.30.apk", (ROOT / "README.md").read_text(encoding="utf-8"))
        self.assertIn("test_v2_7_2_exclude_artists.py", (ROOT / "docs/DEV.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()