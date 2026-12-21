"""Windows 2.9.0 / Android 0.5.35：在线歌手主页平台隔离、分页与歌词双色渐变。"""
import os
import tempfile
import time
import unittest
import wave
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from music_sorter.app import AppState
from music_sorter.artist_service import ArtistService
from music_sorter.providers.base import BaseProvider, ProviderError
from music_sorter.ui import theme
from music_sorter.ui.artist_page import ArtistPage

ROOT = Path(__file__).resolve().parent.parent


def _rows(prefix: str = "歌", n: int = 3, platform: str = "qq"):
    out = []
    for i in range(n):
        out.append({
            "song_id": str(1000 + i),
            "mid": f"mid{i}",
            "song_type": 0,
            "歌名": f"{prefix}{i + 1}",
            "歌手": "周杰伦",
            "专辑": "测试专辑",
            "专辑mid": "amid",
            "专辑id": "9001",
            "发行时间": "2024-01-01",
            "vip": i == 1,
            "sourcePlatform": platform,
        })
    return out


class FakeProvider(BaseProvider):
    display_name = "测试平台"

    def __init__(self, platform: str, logged_in: bool = True, account: str = "u1"):
        self.platform = platform
        self.logged_in = logged_in
        self.account = account
        self.calls = []
        self.caps = {"detail": True, "hot_songs": True, "all_songs": True, "albums": True, "album_songs": True}

    def status(self):
        return {"logged_in": self.logged_in, "account": self.account, "user_id": self.account}

    def login_state(self):
        return "logged_in" if self.logged_in else "logged_out"

    def start_login(self, *a, **kw):
        return None

    def cancel_login(self, *a, **kw):
        return None

    def fetch_liked_songs(self, *a, **kw):
        return []

    def list_playlists(self, *a, **kw):
        return []

    def create_playlist(self, *a, **kw):
        return {"id": "pl-new", "name": "新歌单"}

    def add_tracks(self, *a, **kw):
        return {"ok": 0, "failed": []}

    def artist_capabilities(self):
        return dict(self.caps)

    def search_artists(self, name, limit=5):
        self.calls.append(("search", name, limit))
        return [
            {"platformArtistId": f"{self.platform}-aid-1", "name": "周杰伦中文", "sourcePlatform": self.platform},
            {"platformArtistId": f"{self.platform}-aid-2", "name": name, "sourcePlatform": self.platform},
        ]

    def artist_detail(self, artist_id):
        self.calls.append(("detail", artist_id))
        if not self.caps.get("detail"):
            raise ProviderError("不支持在线歌手资料")
        return {
            "platformArtistId": artist_id,
            "name": "周杰伦",
            "platformName": "QQ 音乐" if self.platform == "qq" else "网易云音乐",
            "area": "台湾",
            "fans": 1000000,
            "songCount": 4,
            "albumCount": 2,
            "description": "这是一段很长的歌手简介" * 10,
            "hotSongs": _rows("热", 2, self.platform),
            "sourcePlatform": self.platform,
        }

    def artist_songs(self, artist_id, page=1, page_size=30, order="hot"):
        self.calls.append(("songs", artist_id, page, page_size))
        if not self.caps.get("all_songs"):
            raise ProviderError("不支持全部歌曲")
        items = _rows(f"全部{page}-", 2, self.platform)
        for i, row in enumerate(items):
            row["song_id"] = f"{page}{1000 + i}"
            row["mid"] = f"mid{page}-{i}"
        return {
            "items": items,
            "total": 4, "page": page, "has_more": page < 2, "sourcePlatform": self.platform,
        }

    def artist_albums(self, artist_id, page=1, page_size=30):
        self.calls.append(("albums", artist_id, page, page_size))
        return {
            "items": [{"platformAlbumId": "amid", "name": "测试专辑", "year": "2024", "trackCount": 3, "sourcePlatform": self.platform}],
            "total": 2, "page": page, "has_more": page < 2, "sourcePlatform": self.platform,
        }

    def album_songs(self, album_id, page=1, page_size=50):
        self.calls.append(("album_songs", album_id, page))
        return {"items": _rows("专辑-", 3, self.platform), "total": 3, "page": 1,
                "has_more": False, "sourcePlatform": self.platform}


class FakeState:
    def __init__(self):
        self.providers = {"qq": FakeProvider("qq"), "netease": FakeProvider("netease")}

    def platform(self, name):
        return self.providers.get(name)


class ArtistServiceTests(unittest.TestCase):
    def test_requires_platform_login_and_never_borrows_other_platform(self):
        state = FakeState()
        svc = ArtistService(state)
        # 未登录 QQ 时不会回退到网易云资料
        state.providers["qq"].logged_in = False
        with self.assertRaises(ProviderError):
            svc.find_artist("qq", "周杰伦")
        self.assertEqual([c for c in state.providers["netease"].calls if c[0] == "search"], [])
        with self.assertRaises(ProviderError):
            svc.detail("qq", "aid")
        # 未知平台拒绝
        with self.assertRaises(ProviderError):
            svc.detail("other", "aid")
        # 未登录但网易云可使用
        state.providers["qq"].logged_in = True
        q = svc.detail("qq", "qq-aid-2")
        n = svc.detail("netease", "netease-aid-2")
        self.assertEqual(q["sourcePlatform"], "qq")
        self.assertEqual(n["sourcePlatform"], "netease")
        self.assertEqual(n["platformName"], "网易云音乐")

    def test_find_artist_prefers_exact_then_contains_then_first(self):
        state = FakeState()
        svc = ArtistService(state)
        hit = svc.find_artist("qq", "周杰伦")
        self.assertEqual(hit["platformArtistId"], "qq-aid-2")
        self.assertEqual(hit["sourcePlatform"], "qq")
        # 精确名没有时，优先包含匹配而不是列表第一项
        state.providers["qq"].search_artists = lambda name, limit=5: [
            {"platformArtistId": "1", "name": "别人", "sourcePlatform": "qq"},
            {"platformArtistId": "2", "name": "周杰伦中文网", "sourcePlatform": "qq"},
        ]
        self.assertEqual(svc.find_artist("qq", "周杰伦")["platformArtistId"], "2")

    def test_cache_is_isolated_by_platform_account_and_capability(self):
        state = FakeState()
        svc = ArtistService(state)
        p_qq = state.providers["qq"]
        svc.detail("qq", "a1")
        svc.detail("qq", "a1")
        self.assertEqual(len([c for c in p_qq.calls if c[0] == "detail"]), 1)
        # 同歌手 ID 在另一平台必须独立请求、独立标注
        p_netease = state.providers["netease"]
        svc.detail("netease", "a1")
        self.assertEqual(len([c for c in p_netease.calls if c[0] == "detail"]), 1)
        self.assertEqual(svc.detail("netease", "a1")["sourcePlatform"], "netease")
        # 切换账号后旧账号缓存全部失效
        p_qq.account = "u2"
        d = svc.detail("qq", "a1")
        self.assertEqual(d["accountKey"], "u2")
        self.assertEqual(len([c for c in p_qq.calls if c[0] == "detail"]), 2)
        # 能力降级：不支持时直接报错，不调用底层接口
        p_qq.caps["all_songs"] = False
        with self.assertRaises(ProviderError):
            svc.songs("qq", "a1")
        self.assertEqual([c for c in p_qq.calls if c[0] == "songs"], [])
        # 返回歌曲被强制标注当前平台，分页字段保留
        page = svc.songs("netease", "a1", page=2, page_size=50)
        self.assertTrue(all(row["sourcePlatform"] == "netease" for row in page["items"]))

    def test_clear_cache_platform_and_all(self):
        state = FakeState()
        svc = ArtistService(state)
        svc.detail("qq", "a1")
        svc.detail("netease", "a1")
        svc.clear_cache("qq")
        svc.detail("qq", "a1")
        svc.detail("netease", "a1")
        self.assertEqual(len([c for c in state.providers["qq"].calls if c[0] == "detail"]), 2)
        self.assertEqual(len([c for c in state.providers["netease"].calls if c[0] == "detail"]), 1)
        svc.clear_cache()
        svc.detail("netease", "a1")
        self.assertEqual(len([c for c in state.providers["netease"].calls if c[0] == "detail"]), 2)


class ArtistPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = FakeState()
        self.svc = ArtistService(self.state)
        self.played = []
        outer = self

        class FakeController:
            def play_queue(self, platform, rows, index, liked_all=False):
                outer.played.append((platform, rows, index, liked_all))

            def set_play_mode(self, mode):
                outer.played.append(("mode", mode))

        self.page = ArtistPage(FakeController(), self.svc)
        self.page.resize(1000, 720)

    def tearDown(self):
        self.page.shutdown()
        self.tmp.cleanup()

    def _detail(self):
        return self.svc.detail("qq", "qq-a1", refresh=True)

    def _apply_page(self):
        detail = self._detail()
        self.page.open_artist("qq", "周杰伦", "qq-a1", account="u1")
        self.page._token += 1
        self.page._apply_result({
            "detail": detail,
            "songs": detail["hotSongs"],
            "all_songs": {"items": _rows("全部", 2, "qq"), "total": 4, "has_more": True},
            "albums_page": {"items": [{"platformAlbumId": "amid", "name": "测试专辑", "year": "2024", "trackCount": 3, "sourcePlatform": "qq"}], "total": 2, "has_more": True},
        }, False)

    def test_page_renders_online_tabs_play_and_album_songs(self):
        self._apply_page()
        self.assertEqual(self.page.name_label.text(), "周杰伦")
        self.assertEqual(self.page.platform_badge.text(), "QQ 音乐")
        self.assertEqual(self.page.track_list.count(), 2)
        self.assertTrue(self.page.play_all_btn.isEnabled())
        self.assertTrue(self.page.tabs.isTabEnabled(1))
        self.assertTrue(self.page.tabs.isTabEnabled(2))
        # 切到全部歌曲：显示全部歌曲并带加载更多
        self.page.tabs.setCurrentIndex(1)
        self.app.processEvents()
        self.assertEqual(self.page.track_list.count(), 2)
        self.assertTrue(self.page.load_more_btn.isVisibleTo(self.page))
        # 播放全部应把曲目来源平台带到队列行
        self.page._play_from(0, False)
        platform, rows, idx, _ = self.played[0]
        self.assertEqual(platform, "qq")
        self.assertTrue(all(r["_platform"] == "qq" and r["sourcePlatform"] == "qq" for r in rows))
        # 专辑列表与专辑曲目
        self.page.tabs.setCurrentIndex(2)
        self.app.processEvents()
        self.assertEqual(self.page.album_list.count(), 1)
        self.page._on_album_activated(self.page.album_list.item(0))
        deadline = time.time() + 3
        while time.time() < deadline and self.page.track_list.count() < 3:
            self.app.processEvents()
            time.sleep(0.02)
        self.assertEqual(self.page.track_list.count(), 3)
        self.assertEqual(self.page.album_title.text(), "测试专辑")
        self.assertTrue(all(r["sourcePlatform"] == "qq" for r in self.page._current_track_rows()))
        # 返回时回到专辑标签仍显示专辑列表
        self.page._go_back()
        self.assertEqual(self.page._tab, "albums")
        self.assertEqual(self.page.album_list.count(), 1)

    def test_load_more_appends_deduped_songs_and_platform_mismatch_rejected(self):
        self._apply_page()
        self.page.tabs.setCurrentIndex(1)
        self.app.processEvents()
        self.page._load_more()
        deadline = time.time() + 3
        while time.time() < deadline and self.page._loading_more:
            self.app.processEvents()
            time.sleep(0.02)
        self.assertEqual(len(self.page._all_songs), 4)
        self.assertEqual(self.page._all_songs_page, 2)
        # 平台来源不匹配的整体结果不得落入页面
        self.page.open_artist("qq", "周杰伦", "qq-a1", account="u1")
        self.page._apply_result({
            "detail": {"sourcePlatform": "netease", "platformArtistId": "x", "name": "周杰伦"},
            "songs": _rows("错误", 1, "netease"), "all_songs": {}, "albums_page": {},
        }, False)
        self.assertIn("平台上下文已变化", self.page.status_label.text())


class NowPlayingArtistAndAmbientTests(unittest.TestCase):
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
        self.state.providers["qq"] = FakeProvider("qq")
        self.state.providers["netease"] = FakeProvider("netease")

    def tearDown(self):
        self._tmp.cleanup()

    def test_artist_click_emits_current_platform_and_ambient_drifts(self):
        from music_sorter.ui.main_window import MainWindow

        theme.apply_theme(self.app, "light")
        win = MainWindow(self.state)
        win.show()
        self.app.processEvents()
        page = win.now_playing_page
        rows = _rows("夜曲", 2, "qq")
        win.player.platform = "qq"
        win.player.queue = rows
        win.player.index = 0
        win.player.queue_changed.emit(list(rows))
        win.player.track_changed.emit({
            "row": dict(rows[0]), "index": 0, "total": 2, "loading": False,
            "quality_mode": "standard", "platform": "qq", "vip": False, "trial": False,
            "quality_label": "标准", "duration_ms": 200000,
        })
        win._open_now_playing()
        self.app.processEvents()
        self.assertEqual(page.platform_badge.text(), "QQ 音乐")
        got = []
        page.artist_requested.connect(lambda p, a: got.append((p, a)))
        QTest.mouseClick(page.artist_label, Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertEqual(got, [("qq", "周杰伦")])
        # 进入歌手页隐藏底部播放条，返回后恢复
        win._open_artist_page("qq", "周杰伦")
        self.app.processEvents()
        self.assertFalse(win.player_bar.isVisible())
        win.artist_page._token += 1
        win.artist_page._show_error("模拟加载失败，避免测试访问网络")
        win._exit_artist_page()
        self.app.processEvents()
        self.assertEqual(win._current_page_key(), "nowplaying")
        self.assertFalse(win.player_bar.isVisible())
        # 渐变：初始颜色由曲目决定；到时间后色相随机偏移，过渡完成后落点更新
        h1, h2 = page._ambient_h1, page._ambient_h2
        page._ambient_next = 0
        page._ambient_start = 0
        page._tick_ambient()
        self.assertNotEqual(page._ambient_to, (h1, h2))
        self.assertGreaterEqual(abs(page._ambient_to[0] - h1), 6.0)
        self.assertGreaterEqual(abs(page._ambient_to[1] - h2), 5.0)
        self.assertGreaterEqual(page._ambient_next, time.monotonic() + 7.0)
        # 过渡结束后落点等于随机目标色相
        page._ambient_start = time.monotonic() - 10
        page._tick_ambient()
        self.assertAlmostEqual(page._ambient_h1, page._ambient_to[0], places=4)
        self.assertAlmostEqual(page._ambient_h2, page._ambient_to[1], places=4)
        # 切到另一首歌后重置为该曲目的新配色，不复用上一首漂移状态
        page._on_track_changed({
            "row": dict(rows[1]), "index": 1, "total": 2, "loading": False,
            "quality_mode": "standard", "platform": "netease", "vip": False, "trial": False,
            "quality_label": "标准", "duration_ms": 200000,
        })
        self.assertEqual((page._ambient_h1, page._ambient_h2), page._ambient_from)
        self.assertEqual(page._ambient_to, page._ambient_from)
        self.assertEqual(page.platform_badge.text(), "网易云音乐")
        win.close()
        self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
