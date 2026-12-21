"""Windows 2.8.0 / Android 0.5.31：C1 图标、正在播放页、桌面歌词、迷你播放与恢复会话。"""

import json
import os
import re
import tempfile
import time
import unittest
import wave
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

from music_sorter.app import AppState
from music_sorter.ui import theme
from music_sorter.ui.player import (
    PlayerController,
    SESSION_FILE,
    load_last_platform,
    read_player_session,
)

ROOT = Path(__file__).resolve().parent.parent


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _make_fake_provider(wav_uri: str):
    class FakeProvider:
        platform = "qq"

        def status(self):
            return {"logged_in": True, "account": "测试账号", "vip": True}

        def login_state(self):
            return "logged_in"

        def play_url(self, row, quality="standard"):
            return {
                "url": wav_uri,
                "quality_label": "标准",
                "quality_level": "standard",
                "vip": False,
                "cover_url": "",
                "duration_ms": 200000,
                "trial": False,
            }

        def lyrics(self, row):
            return "[00:01.00]第一句测试歌词\n[00:05.00]第二句测试歌词\n[00:09.00]第三句测试歌词"

        def comment_count(self, row):
            return {"count": 12, "display": "12"}

        def hot_comments(self, row, limit=20):
            return []

        def web_url(self, row):
            return "https://example.invalid/song"

        def like_tracks(self, rows, **kw):
            return {"ok": len(rows), "failed": []}

        def unlike_tracks(self, rows, **kw):
            return {"ok": len(rows), "failed": []}

        def close(self):
            pass

    return FakeProvider()


class IconAndVersionTests(unittest.TestCase):
    def test_versions_changelog_and_readme(self):
        manifest = _read("android/app/src/main/AndroidManifest.xml")
        js = _read("android/app/src/main/assets/www/app.js")
        code = int(re.search(r'android:versionCode="(\d+)"', manifest).group(1))
        android_ver = re.search(r'android:versionName="([^"]+)"', manifest).group(1)
        app_ver = re.search(r"const APP_VERSION = '([^']+)';", js).group(1)
        desktop_ver = re.search(r"const DESKTOP_VERSION = '([^']+)';", js).group(1)
        self.assertEqual((code, android_ver, app_ver), (56, "0.5.31", "0.5.31"))
        self.assertEqual(desktop_ver, "2.8.0")
        self.assertIn(f'__version__ = "{desktop_ver}"', _read("src/music_sorter/__init__.py"))
        self.assertIn(f'version = "{desktop_ver}"', _read("pyproject.toml"))
        changelog = _read("CHANGELOG.md")
        self.assertIn("## Windows 桌面版 2.8.0", changelog)
        self.assertIn("## Android 手机版 0.5.31", changelog)
        self.assertLess(changelog.index("## Android 手机版 0.5.31"), changelog.index("## Android 手机版 0.5.30"))
        self.assertIn(f"MusicSorter-Android-v{android_ver}.apk", _read("README.md"))
        self.assertIn("test_v2_8_player_and_icon.py", _read("docs/DEV.md"))

    def test_c1_icons_shipped_for_all_platforms(self):
        self.assertTrue((ROOT / "packaging/make_icons.py").exists())
        sizes = {
            "build/icon.png": (512, 512),
            "src/music_sorter/resources/ui/app_icon.png": (512, 512),
            "android/app/src/main/assets/www/icon.png": (256, 256),
            "android/app/src/main/res/drawable-nodpi/ic_brand.png": (256, 256),
            "android/app/src/main/res/drawable-xxxhdpi/ic_launcher_foreground.png": (432, 432),
            "android/app/src/main/res/mipmap-mdpi/ic_launcher.png": (48, 48),
            "android/app/src/main/res/mipmap-hdpi/ic_launcher.png": (72, 72),
            "android/app/src/main/res/mipmap-xhdpi/ic_launcher.png": (96, 96),
            "android/app/src/main/res/mipmap-xxhdpi/ic_launcher.png": (144, 144),
            "android/app/src/main/res/mipmap-xxxhdpi/ic_launcher.png": (192, 192),
        }
        for rel, expected in sizes.items():
            img = QImage(str(ROOT / rel))
            self.assertFalse(img.isNull(), rel)
            self.assertEqual((img.width(), img.height()), expected, rel)
        # C1「MS 音轨标」使用品牌蓝渐变底，旧版蓝紫底+白色双音符已替换
        master = QImage(str(ROOT / "build/icon.png"))
        self.assertFalse(master.isNull())
        blue_like = 0
        total = 0
        for y in range(0, 256, 8):
            for x in range(0, 512, 8):
                c = master.pixelColor(x, y)
                total += 1
                if c.blue() > 120 and c.blue() > c.red() + 25:
                    blue_like += 1
        self.assertGreater(blue_like / max(1, total), 0.35)
        raw = (ROOT / "packaging/MusicSorter.ico").read_bytes()
        self.assertEqual(raw[:4], b"\x00\x00\x01\x00")
        count = int.from_bytes(raw[4:6], "little")
        self.assertGreaterEqual(count, 7)

    def test_theme_app_icon_loads_packaged_png(self):
        app = QApplication.instance() or QApplication([])
        icon = theme.app_icon()
        self.assertFalse(icon.isNull())
        pix = icon.pixmap(512, 512)
        self.assertFalse(pix.isNull())
        self.assertGreaterEqual(max(pix.width(), pix.height()), 256)
        self.assertIsNotNone(app)


class PlayerSessionAndQueueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.wav = self.tmp / "tone.wav"
        with wave.open(str(self.wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(8000)
            w.writeframes(b"\x00\x00" * 8000)
        self.state = AppState(self.tmp)
        self.provider = _make_fake_provider(self.wav.as_uri())
        self.state.providers["qq"] = self.provider
        self.rows = [
            {"歌名": "夜曲测试", "歌手": "测试歌手", "专辑": "测试专辑", "song_id": "1"},
            {"歌名": "晴天测试", "歌手": "测试歌手", "专辑": "测试专辑", "song_id": "2"},
            {"歌名": "稻香测试", "歌手": "测试歌手", "专辑": "测试专辑", "song_id": "3"},
        ]

    def tearDown(self):
        self._tmp.cleanup()

    def _controller(self):
        return PlayerController(self.state)

    def test_play_next_and_remove_non_current(self):
        p = self._controller()
        p.platform = "qq"
        p.queue = [dict(r) for r in self.rows]
        p.index = 0
        p._current_row = dict(p.queue[0])
        events = []
        p.queue_changed.connect(lambda rows: events.append([r["歌名"] for r in rows]))
        self.assertTrue(p.play_next(2))
        self.assertEqual([r["歌名"] for r in p.queue], ["夜曲测试", "稻香测试", "晴天测试"])
        self.assertEqual(p.index, 0)
        self.assertFalse(p.play_next(0))
        self.assertTrue(p.remove_from_queue(1))
        self.assertEqual([r["歌名"] for r in p.queue], ["夜曲测试", "晴天测试"])
        self.assertEqual(p.index, 0)
        self.assertTrue(events)
        p.clear_queue()
        self.assertEqual(p.queue, [])
        self.assertEqual(p.index, -1)
        self.assertIsNone(p.current_row())
        session = read_player_session(self.state.data_dir)
        self.assertEqual(session["queue"], [])
        self.assertEqual(session["index"], -1)
        p.shutdown()

    def test_session_saved_and_restored_paused(self):
        wav_uri = self.wav.as_uri()
        p1 = self._controller()
        p1.platform = "qq"
        p1.queue = [dict(r) for r in self.rows]
        p1.index = 1
        p1._current_row = dict(p1.queue[1])
        p1._last_position_ms = 12000
        p1._duration_ms = 200000
        p1._save_session(force=True)
        path = self.state.data_dir / SESSION_FILE
        self.assertTrue(path.exists())
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["queue"][1]["歌名"], "晴天测试")
        self.assertEqual(data["index"], 1)
        self.assertEqual(data["position_ms"], 12000)
        self.assertNotIn("cookie", path.read_text(encoding="utf-8").lower())
        self.assertEqual(load_last_platform(self.state.data_dir), "qq")
        p1.shutdown()

        # 新实例模拟重启：恢复队列与进度，但保持暂停、不自动出声
        p2 = self._controller()
        self.assertEqual(p2.platform, "qq")
        positions = []
        loaded = []
        p2.position_changed.connect(lambda ms, total: positions.append((ms, total)))
        p2.track_changed.connect(lambda meta: loaded.append(meta))
        self.assertTrue(p2.restore_last_session())
        deadline = time.time() + 3.0
        while time.time() < deadline:
            self.app.processEvents()
            if any(isinstance(m, dict) and not m.get("loading") for m in loaded):
                break
            time.sleep(0.02)
        self.assertEqual([r["歌名"] for r in p2.queue], ["夜曲测试", "晴天测试", "稻香测试"])
        self.assertEqual(p2.index, 1)
        self.assertFalse(p2._pending_autoplay)
        self.assertTrue(any(m == 12000 for m, _ in positions), positions)
        self.assertFalse(p2.restore_last_session())
        p2.shutdown()


class MainWindowExtrasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        wav = self.tmp / "tone.wav"
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(8000)
            w.writeframes(b"\x00\x00" * 8000)
        self.state = AppState(self.tmp)
        self.state.providers["qq"] = _make_fake_provider(wav.as_uri())

    def tearDown(self):
        self._tmp.cleanup()

    def test_now_playing_ui_and_mini_overlay(self):
        from music_sorter.ui.main_window import MainWindow

        theme.apply_theme(self.app, "light")
        win = MainWindow(self.state)
        win.resize(1280, 820)
        win.show()
        self.app.processEvents()
        rows = [
            {"歌名": "夜曲测试", "歌手": "测试歌手", "专辑": "测试专辑", "song_id": "1", "封面": ""},
            {"歌名": "晴天测试", "歌手": "测试歌手", "专辑": "测试专辑", "song_id": "2", "封面": ""},
            {"歌名": "稻香测试", "歌手": "测试歌手", "专辑": "测试专辑", "song_id": "3", "封面": ""},
        ]
        win.player.platform = "qq"
        win.player.queue = rows
        win.player.index = 0
        win.player.queue_changed.emit(list(rows))
        win.player.track_changed.emit({
            "row": dict(rows[0]), "index": 0, "total": 3, "loading": False,
            "quality_mode": "standard", "platform": "qq", "vip": False, "trial": False,
            "quality_label": "标准", "duration_ms": 200000,
        })
        win.player.lyrics_loaded.emit([(1000, "第一句测试歌词"), (5000, "第二句测试歌词"), (9000, "第三句测试歌词")])
        win.player.position_changed.emit(6000, 200000)
        win._open_now_playing()
        self.app.processEvents()
        page = win.now_playing_page
        self.assertEqual(win._current_page_key(), "nowplaying")
        self.assertEqual(page.title_label.text(), "夜曲测试")
        self.assertEqual(page.artist_label.text(), "测试歌手")
        self.assertEqual(page.queue_count.text(), "3 首")
        self.assertEqual(page.queue_list.count(), 3)
        self.assertEqual(page._queue_current, 0)
        self.assertEqual(page.lyrics_view._active, 1)
        self.assertEqual(page.lyrics_view.item(page.lyrics_view._pad + 1).data(256), 5000)

        win._toggle_desktop_lyrics()
        self.app.processEvents()
        self.assertTrue(win._lyrics_overlay.isVisible())
        win._toggle_mini_mode()
        self.app.processEvents()
        self.assertTrue(win._mini_window.isVisible())
        self.assertFalse(win.isVisible())
        win._restore_from_mini()
        self.app.processEvents()
        self.assertTrue(win.isVisible())
        win.close()
        self.app.processEvents()

    def test_new_tab_icons_exist_in_resources(self):
        for name in ("maximize.svg", "minimize.svg", "pip.svg"):
            path = ROOT / "src/music_sorter/resources/icons/tabler" / name
            self.assertTrue(path.exists(), name)
            self.assertIn("<svg", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()