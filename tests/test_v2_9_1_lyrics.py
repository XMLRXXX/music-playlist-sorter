import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from music_sorter.providers.netease import NeteaseProvider
from music_sorter.providers.qq import QQProvider
from music_sorter.ui import theme
from music_sorter.ui.lyrics_view import (
    ROLE_PROGRESS, ROLE_STATE, build_lyrics_payload, lines_from_entries, lyrics_line_progress,
    parse_word_lyrics,
)


class WordLyricsParseTests(unittest.TestCase):
    def test_yrc_words_and_progress(self):
        raw = (
            "[1000,2000](1000,500,0)你(1500,500,0)好(2000,1000,0)世界\n"
            "[3000,2000](3000,1000,0)第(4000,1000,0)二句\n"
        )
        payload = build_lyrics_payload("", raw)
        self.assertEqual(len(payload), 2)
        self.assertEqual(payload[0], (1000, "你好世界"))
        lines = payload.lines
        self.assertEqual(len(lines[0]["words"]), 3)
        self.assertEqual(lines[0]["end"], 3000)
        self.assertEqual(lines[1]["end"], 5000)
        self.assertAlmostEqual(lyrics_line_progress(lines[0], 0), 0.0)
        self.assertAlmostEqual(lyrics_line_progress(lines[0], 1000), 0.0)
        self.assertAlmostEqual(lyrics_line_progress(lines[0], 1750), 0.375)
        self.assertAlmostEqual(lyrics_line_progress(lines[0], 2500), 0.75)
        self.assertAlmostEqual(lyrics_line_progress(lines[0], 4000), 1.0)

    def test_qrc_xml_entity_and_metadata_skip(self):
        xq = (
            '<?xml version="1.0"?><QrcInfos><LyricInfo>'
            'LyricContent="[0,0](0,0,0) 作词 : 测试&#13;'
            '[1000,1000](1000,500,0)H(1500,500,0)i&#13;'
            '[2000,1000](2000,1000,0)End"/>'
            '</LyricInfo></QrcInfos>'
        )
        lines = parse_word_lyrics(xq)
        self.assertEqual([(ln["t"], ln["text"]) for ln in lines], [(1000, "Hi"), (2000, "End")])
        self.assertEqual(lines[0]["words"][0], {"s": 1000, "e": 1500, "text": "H"})

    def test_relative_timestamps_and_lrc_fallback(self):
        rel = "[5000,1000](0,500,0)甲(500,500,0)乙\n"
        lines = parse_word_lyrics(rel)
        self.assertEqual(lines[0]["words"][0]["s"], 5000)
        self.assertEqual(lines[0]["words"][1]["s"], 5500)
        payload = build_lyrics_payload("[00:01.00]第一句\n[00:04.00]第二句\n", "")
        self.assertIsNone(payload.lines[0]["words"])
        self.assertEqual(payload.lines[0]["end"], 4000)
        self.assertEqual(payload.lines[1]["end"], 12000)
        self.assertAlmostEqual(lyrics_line_progress(payload.lines[0], 2500), 0.5)
        # 普通 tuple 列表仍可转换并兼容旧调用
        conv = lines_from_entries([(2000, "B"), (1000, "A")])
        self.assertEqual([ln["text"] for ln in conv], ["A", "B"])


class ProviderLyricsDocumentTests(unittest.TestCase):
    def test_netease_requests_yrc_and_returns_both(self):
        p = NeteaseProvider(Path(tempfile.mkdtemp()))
        calls = []

        def fake_weapi(path, payload):
            calls.append((path, dict(payload)))
            return {
                "lrc": {"lyric": "[00:01.00]你好"},
                "yrc": {"lyric": "[1000,800](1000,400,0)你(1400,400,0)好"},
            }

        p._weapi = fake_weapi
        doc = p.lyrics_document({"song_id": "123"})
        self.assertEqual(doc["lrc"], "[00:01.00]你好")
        self.assertIn("(1000,400,0)你", doc["word"])
        self.assertEqual(calls[0][0], "/api/song/lyric")
        self.assertEqual(calls[0][1]["yv"], 1)
        self.assertEqual(calls[0][1]["rv"], 1)
        self.assertEqual(p.lyrics_document({"song_id": "bad"}), {"lrc": "", "word": ""})

    def test_qq_requests_lrc_and_qrc_separately(self):
        p = QQProvider(Path(tempfile.mkdtemp()))
        calls = []

        class FakeLyric:
            async def get_lyric(self, value, song_type=1, qrc=False):
                calls.append((value, song_type, qrc))
                if qrc:
                    return SimpleNamespace(
                        lyric='<QrcInfos><LyricInfo>LyricContent="[1000,500](1000,500,0)晴天"/></LyricInfo></QrcInfos>'
                    )
                return SimpleNamespace(lyric="[00:01.00]晴天")

        client = SimpleNamespace(lyric=FakeLyric())

        async def fake_authed():
            return SimpleNamespace(), client

        p._authed = fake_authed
        doc = p.lyrics_document({"song_id": "1024", "mid": "songmid001"})
        self.assertEqual(doc["lrc"], "[00:01.00]晴天")
        self.assertIn("晴天", doc["word"])
        self.assertEqual([c[2] for c in calls], [False, True])
        payload = build_lyrics_payload(doc["lrc"], doc["word"])
        self.assertEqual(payload.lines[0]["words"][0]["text"], "晴天")


class DesktopLyricsWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        theme.apply_theme(self.app, "light")

    def test_fixed_row_height_progress_and_click_seek(self):
        from music_sorter.ui.player_extras import LyricsView

        yrc = (
            "[1000,2000](1000,500,0)你(1500,500,0)好(2000,1000,0)世界\n"
            "[3000,2000](3000,1000,0)第(4000,1000,0)二句\n"
        )
        view = LyricsView()
        view.resize(420, 520)
        view.show()
        self.app.processEvents()
        payload = build_lyrics_payload("", yrc)
        view.set_entries(payload)
        view.set_playing(True)
        view.set_position(1750)
        self.app.processEvents()
        self.assertEqual(view._active, 0)
        self.assertEqual(view._pad, 1)
        item = view.item(view._pad)
        self.assertEqual(item.data(int(Qt.ItemDataRole.UserRole)), 1000)
        self.assertEqual(item.data(ROLE_STATE), "active")
        self.assertAlmostEqual(float(item.data(ROLE_PROGRESS)), 0.375, places=3)
        h0 = item.sizeHint().height()
        w0 = item.sizeHint().width()
        view.set_position(3500)
        self.app.processEvents()
        self.assertEqual(view._active, 1)
        # 当前行固定字号，切行不改变行高与行宽
        self.assertEqual(view.item(view._pad).sizeHint().height(), h0)
        self.assertEqual(view.item(view._pad).sizeHint().width(), w0)
        self.assertEqual(view.item(view._pad + 1).data(ROLE_STATE), "active")
        # 真实渲染一次，确保自定义 delegate 着色路径不报错
        pixmap = view.grab()
        self.assertFalse(pixmap.isNull())

        got = []
        view.seek_requested.connect(got.append)
        view._on_item_clicked(view.item(view._pad))
        self.assertEqual(got, [1000])
        self.assertEqual(view._active, 0)
        view.close()

    def test_manual_scroll_shows_return_and_resumes(self):
        from music_sorter.ui.player_extras import LyricsView

        view = LyricsView()
        view.resize(420, 520)
        view.show()
        self.app.processEvents()
        view.set_entries(build_lyrics_payload(
            "\n".join(f"[00:{i:02d}.00]第{i}句歌词" for i in range(1, 30)), ""
        ))
        view.set_playing(True)
        view.set_position(3000)
        self.app.processEvents()
        self.assertFalse(view._manual)
        self.assertFalse(view.return_btn.isVisible())
        view._mark_user_scroll()
        self.assertTrue(view._manual)
        self.assertTrue(view.return_btn.isVisible())
        self.assertTrue(view._follow_timer.isActive())
        # 暂停时保持阅读位置，不启动自动跟随计时
        view.set_playing(False)
        self.assertFalse(view._follow_timer.isActive())
        view._resume_follow(animate=False)
        self.assertFalse(view._manual)
        self.assertFalse(view.return_btn.isVisible())
        view.close()

    def test_placeholder_and_empty_payload(self):
        from music_sorter.ui.lyrics_view import LyricListWidget

        widget = LyricListWidget(placeholder_text="正在加载歌词…")
        widget.resize(300, 200)
        widget.show()
        self.app.processEvents()
        self.assertEqual(widget.count(), 1)
        self.assertEqual(widget.item(0).text(), "正在加载歌词…")
        widget.set_entries(build_lyrics_payload("", ""), "纯音乐或暂无歌词")
        self.assertEqual(widget.item(0).text(), "纯音乐或暂无歌词")
        widget.close()


if __name__ == "__main__":
    unittest.main()
