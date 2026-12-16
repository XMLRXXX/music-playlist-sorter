import os
import tempfile
import time
import types
import unittest
import wave
from pathlib import Path

from music_sorter.providers.netease import NeteaseProvider


class _Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class PlayerUtilityTest(unittest.TestCase):
    def test_parse_lrc(self):
        from music_sorter.ui.player import format_time, parse_lrc
        text = "[ti:测试]\n[00:12.50]第一句\n[00:05.000][00:20.00]重复句\n[01:02]整秒句\n[00:30.00]\n"
        entries = parse_lrc(text)
        self.assertEqual(entries[0], (5000, "重复句"))
        self.assertEqual(entries[1], (12500, "第一句"))
        self.assertEqual(entries[2], (20000, "重复句"))
        self.assertEqual(entries[3], (62000, "整秒句"))
        self.assertEqual(len(entries), 4)
        self.assertEqual(format_time(0), "00:00")
        self.assertEqual(format_time(198000), "03:18")
        self.assertEqual(format_time(-5), "00:00")

    def test_comment_count_format(self):
        from music_sorter.providers.base import format_comment_count
        self.assertEqual(format_comment_count(0), "")
        self.assertEqual(format_comment_count(999), "999")
        self.assertEqual(format_comment_count(12500), "1.2万")
        self.assertEqual(format_comment_count(20000), "2万")
        self.assertEqual(format_comment_count(1969792), "999+")


class NeteasePlaybackTest(unittest.TestCase):
    def test_play_url_quality_fallback_and_error(self):
        p = NeteaseProvider(Path(tempfile.mkdtemp()))

        def fake_weapi(uri, data):
            if uri == "/api/v3/song/detail":
                return {"code": 200, "songs": [{
                    "al": {"picUrl": "https://img/cover.jpg"}, "dt": 198000, "fee": 1,
                }]}
            if uri == "/api/song/enhance/player/url/v1":
                level = data.get("level")
                if level == "lossless":
                    return {"code": 200, "data": [{"url": None, "level": None, "type": None}]}
                if level == "exhigh":
                    return {"code": 200, "data": [{
                        "url": "http://m7.music.126.net/a.mp3", "level": "exhigh", "type": "mp3",
                        "time": 198000, "fee": 1, "freeTrialInfo": None,
                    }]}
                return {"code": 200, "data": [{"url": None}]}
            return {"code": 200}

        p._weapi = fake_weapi
        info = p.play_url({"song_id": "186016"}, quality="sq")
        self.assertEqual(info["quality_label"], "HQ")
        self.assertEqual(info["quality_level"], "hq")
        self.assertTrue(info["url"].startswith("https://"))
        self.assertTrue(info["vip"])
        self.assertFalse(info["trial"])
        self.assertEqual(info["cover_url"], "https://img/cover.jpg")
        self.assertEqual(info["duration_ms"], 198000)

        p2 = NeteaseProvider(Path(tempfile.mkdtemp()))
        p2._weapi = lambda uri, data: (
            {"code": 200, "songs": []} if "detail" in uri
            else {"code": 200, "data": [{"url": None}]}
        )
        with self.assertRaises(Exception) as ctx:
            p2.play_url({"song_id": "186016"}, quality="standard")
        self.assertIn("播放地址", str(ctx.exception))

    def test_play_url_rejects_bad_id_and_parses_misc(self):
        p = NeteaseProvider(Path(tempfile.mkdtemp()))
        with self.assertRaises(Exception):
            p.play_url({"song_id": ""}, quality="standard")
        self.assertEqual(p.lyrics({"song_id": "bad"}), "")
        self.assertEqual(p.comment_count({"song_id": "bad"}), {"count": 0, "display": ""})

        def fake_weapi(uri, data):
            if uri == "/api/song/lyric":
                return {"lrc": {"lyric": "[00:01.00]你好"}}
            if uri == "/api/song/enhance/player/url/v1":
                return {"code": 200, "data": [{
                    "url": "http://m8.music.126.net/t.mp3", "level": "standard", "type": "mp3",
                    "time": 10000, "freeTrialInfo": {"start": 0, "end": 30000},
                }]}
            return {"code": 200}

        p._weapi = fake_weapi
        p._request = lambda method, url, **kw: {"total": 44874}
        info = p.play_url({"song_id": "123"}, quality="standard")
        self.assertTrue(info["trial"])
        self.assertEqual(info["quality_label"], "标准")
        self.assertEqual(p.lyrics({"song_id": "123"}), "[00:01.00]你好")
        self.assertEqual(p.comment_count({"song_id": "123"})["display"], "4.5万")
        self.assertEqual(p.web_url({"song_id": "123"}), "https://music.163.com/#/song?id=123")


class QQPlaybackTest(unittest.TestCase):
    def _make_fake(self):
        from qqmusic_api.modules.song import SongFileType

        calls = {"types": []}
        track = _Obj(
            id=1024, mid="songmid001", type=0, interval=180, name="晴天",
            singer=[], album=_Obj(mid="", pmid=""), pay=_Obj(pay_play=1, pay_month=0),
            file=_Obj(media_mid="mediamid001", size_flac=30000000, size_320mp3=8000000),
            cover_url=lambda: "https://y.gtimg.cn/cover.jpg",
        )

        class Fakesong:
            async def get_detail(self, value):
                return _Obj(track=track)

            async def get_cdn_dispatch(self):
                return _Obj(sip=["https://isure.stream.qqmusic.qq.com/"])

            async def get_song_urls(self, file_info, file_type=None, credential=None):
                calls["types"].append(file_type)
                if file_type in (SongFileType.FLAC, SongFileType.OGG_640, SongFileType.OGG_320):
                    return _Obj(data=[_Obj(result=104003, purl="", filename="")])
                if file_type == SongFileType.MP3_320:
                    return _Obj(data=[_Obj(result=0, purl="M800mediamid001.mp3?vkey=abc", filename="M800mediamid001.mp3")])
                return _Obj(data=[_Obj(result=0, purl="M500mediamid001.mp3?vkey=std", filename="M500mediamid001.mp3")])

        class Fakelyric:
            async def get_lyric(self, value, song_type=1, qrc=False):
                return _Obj(lyric="[00:00.00]晴天")

        class Fakecomment:
            async def get_comment_count(self, biz_id):
                return _Obj(count=1969792, count_view="999+")

            async def get_hot_comments(self, biz_id, page_num=1, page_size=15):
                return [_Obj(nick="听风", content="好听到爆", praise_num=12)]

        client = types.SimpleNamespace(song=Fakesong(), lyric=Fakelyric(), comment=Fakecomment())
        return client, calls

    def test_qq_play_url_lyric_and_comments(self):
        p = __import__("music_sorter.providers.qq", fromlist=["QQProvider"]).QQProvider(Path(tempfile.mkdtemp()))
        client, calls = self._make_fake()

        async def fake_authed():
            return _Obj(musicid="1"), client

        p._authed = fake_authed
        info = p.play_url({"song_id": "1024", "mid": "songmid001"}, quality="sq")
        self.assertEqual(info["quality_label"], "HQ")
        self.assertEqual(info["quality_level"], "hq")
        self.assertEqual(info["url"], "https://isure.stream.qqmusic.qq.com/M800mediamid001.mp3?vkey=abc")
        self.assertTrue(info["vip"])
        self.assertEqual(info["duration_ms"], 180000)
        self.assertEqual(info["cover_url"], "https://y.gtimg.cn/cover.jpg")
        self.assertEqual(len(calls["types"]), 3)

        info2 = p.play_url({"song_id": "1024", "mid": "songmid001"}, quality="standard")
        self.assertEqual(info2["quality_label"], "标准")
        self.assertIn("M500", info2["url"])

        self.assertEqual(p.lyrics({"song_id": "1024", "mid": "songmid001"}), "[00:00.00]晴天")
        self.assertEqual(p.comment_count({"song_id": "1024"}), {"count": 1969792, "display": "999+"})
        hot = p.hot_comments({"song_id": "1024"}, limit=10)
        self.assertEqual(hot[0]["user"], "听风")
        self.assertEqual(hot[0]["likes"], 12)
        self.assertIn("songDetail/songmid001", p.web_url({"song_id": "1024", "mid": "songmid001"}))


class PlayerControllerTest(unittest.TestCase):
    def test_controller_flow_with_local_wav(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from music_sorter.app import AppState
        from music_sorter.ui.player import PlayerController

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "tone.wav"
            with wave.open(str(wav_path), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
                w.writeframes(b"\x00\x00" * 4000)
            state = AppState(Path(tmp))

            class FakePlayerProvider:
                platform = "qq"

                def __init__(self):
                    self.liked = False
                    self.calls = []

                def play_url(self, row, quality="standard"):
                    return {
                        "url": wav_path.as_uri(), "quality_label": "标准", "quality_level": "standard",
                        "vip": False, "cover_url": "", "duration_ms": 500, "trial": False,
                    }

                def lyrics(self, row):
                    return "[00:00.00]测试歌词\n[00:00.20]第二句"

                def comment_count(self, row):
                    return {"count": 12345, "display": "1.2万"}

                def hot_comments(self, row, limit=20):
                    return []

                def web_url(self, row):
                    return "https://example.test/song"

                def like_tracks(self, rows, **kw):
                    self.liked = True
                    return {"ok": 1, "failed": []}

                def unlike_tracks(self, rows, **kw):
                    self.liked = False
                    return {"ok": 1, "failed": []}

            provider = FakePlayerProvider()
            state.providers["qq"] = provider
            c = PlayerController(state)
            seen = {"lyrics": None, "comments": None, "liked": None, "tracks": []}
            c.lyrics_loaded.connect(lambda e: seen.__setitem__("lyrics", e))
            c.comments_ready.connect(lambda d: seen.__setitem__("comments", d))
            c.liked_changed.connect(lambda v: seen.__setitem__("liked", v))
            c.track_changed.connect(lambda m: seen["tracks"].append(m))
            row = {"歌名": "测试歌曲", "歌手": "测试歌手", "song_id": "1"}
            c.play_queue("qq", [row], 0)
            deadline = time.time() + 3
            while time.time() < deadline and not (seen["lyrics"] and seen["comments"] and seen["comments"].get("count") == 12345):
                app.processEvents(); time.sleep(0.02)
            self.assertEqual(len(seen["lyrics"]), 2)
            self.assertEqual(seen["comments"]["display"], "1.2万")
            self.assertTrue(any(isinstance(m, dict) and not m.get("loading") and m.get("total") == 1 for m in seen["tracks"]))
            c.toggle_like()
            deadline = time.time() + 2
            while time.time() < deadline and not c.is_liked(row):
                app.processEvents(); time.sleep(0.02)
            app.processEvents()
            self.assertTrue(provider.liked)
            self.assertTrue(c.is_liked(row))
            c.shutdown()
