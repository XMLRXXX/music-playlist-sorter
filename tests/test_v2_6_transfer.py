"""桌面端 2.6.0：跨平台歌单搬家（官方链接导入 + 只读核对缺失歌曲）。"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from music_sorter import __version__ as desktop_version, transfer  # noqa: E402


class TransferCoreTests(unittest.TestCase):
    def test_diff_tracks_alias_live_and_missing(self):
        source = [
            {"title": "晴天", "artist": "周杰伦"},
            {"title": "起风了", "artist": "买辣椒也用券"},
            {"title": "Faded", "artist": "Alan Walker"},
            {"title": "不存在的歌", "artist": "某人"},
        ]
        target = [
            {"title": "晴天", "artist": "周杰伦"},
            {"title": "起风了 - 现场版", "artist": "冯沁苑(买辣椒也用券)"},
            {"title": "Faded (Live)", "artist": "Alan Walker"},
            {"title": "额外一首", "artist": "其他歌手"},
        ]
        out = transfer.diff_tracks(source, target)
        self.assertEqual(out["sourceTotal"], 4)
        self.assertEqual(out["targetTotal"], 4)
        self.assertEqual(out["matched"], 3)
        self.assertEqual([x["title"] for x in out["missing"]], ["不存在的歌"])
        self.assertEqual(out["extraCount"], 1)

    def test_same_title_different_artist_not_matched(self):
        out = transfer.diff_tracks(
            [{"title": "晴天", "artist": "周杰伦"}],
            [{"title": "晴天", "artist": "翻唱歌手"}],
        )
        self.assertEqual(out["matched"], 0)
        self.assertEqual(len(out["missing"]), 1)

    def test_official_link_formats(self):
        qq = transfer.official_link("qq", {"id": "12345", "name": "我的歌单"})
        self.assertEqual(qq, "https://y.qq.com/n/ryqq/playlist/12345")
        ne = transfer.official_link("netease", {"id": "67890", "name": "我的歌单"}, netease_uid="42")
        self.assertEqual(ne, "https://music.163.com/playlist?id=67890&userid=42")
        self.assertEqual(transfer.official_link("qq", {"id": "pl_local"}), "")
        self.assertEqual(transfer.official_link("netease", {"id": "pl_local"}), "")

    def test_editable_playlist_filter(self):
        self.assertTrue(transfer.is_editable_playlist({"id": "9", "name": "自建"}))
        self.assertFalse(transfer.is_editable_playlist({"id": "201", "name": "我喜欢的音乐"}))
        self.assertFalse(transfer.is_editable_playlist({"id": "9", "name": "收藏", "subscribed": True}))
        self.assertFalse(transfer.is_editable_playlist({"id": "9", "name": "喜欢", "special_type": 5}))
        self.assertFalse(transfer.is_editable_playlist({"id": "9", "name": ""}))

    def test_make_task_and_audit_and_persistence(self):
        with tempfile.TemporaryDirectory() as td:
            data_dir = Path(td)
            pl = {"id": "100", "songlist_id": "", "name": "通勤", "count": 3}
            task = transfer.make_task(
                "netease", pl,
                [{"title": "晴天", "artist": "周杰伦"}, {"title": "起风了", "artist": "买辣椒也用券"}],
                baseline_playlists=[{"id": "1", "name": "旧歌单"}], netease_uid="88",
            )
            self.assertIsNotNone(task)
            assert task is not None
            self.assertEqual(task["from"], "netease")
            self.assertEqual(task["to"], "qq")
            self.assertEqual(task["link"], "https://music.163.com/playlist?id=100&userid=88")
            self.assertEqual(task["baselineIds"], ["1"])
            transfer.save_pending_task(data_dir, task)
            loaded = transfer.load_pending_task(data_dir)
            self.assertEqual(loaded["id"], task["id"])
            self.assertEqual(len(loaded["tracks"]), 2)

            audit = transfer.audit_transfer(loaded, {"id": "200", "name": "通勤"}, [{"title": "晴天", "artist": "周杰伦"}])
            self.assertEqual(audit["matched"], 1)
            self.assertEqual([x["title"] for x in audit["missing"]], ["起风了"])
            self.assertEqual(audit["targetName"], "通勤")
            transfer.save_last_audit(data_dir, audit)
            loaded_audit = transfer.load_last_audit(data_dir)
            self.assertEqual(loaded_audit["matched"], 1)
            self.assertEqual(len(loaded_audit["missing"]), 1)
            transfer.clear_pending_task(data_dir)
            self.assertIsNone(transfer.load_pending_task(data_dir))

    def test_invalid_task_and_audit_are_ignored(self):
        self.assertIsNone(transfer.normalize_task({"from": "qq", "to": "qq", "tracks": ["a|b"]}))
        self.assertIsNone(transfer.normalize_task({"from": "qq", "to": "netease", "tracks": []}))
        self.assertIsNone(transfer.normalize_audit({"from": "bad"}))


class TransferDialogOffscreenTests(unittest.TestCase):
    def test_dialog_loads_pending_task_offscreen(self):
        try:
            from PySide6.QtWidgets import QApplication
        except Exception as exc:  # pragma: no cover - optional GUI dependency
            self.skipTest(f"PySide6 unavailable: {exc}")

        class FakeProvider:
            def status(self):
                return {"logged_in": False}

        class FakeState:
            def __init__(self, data_dir):
                self.data_dir = data_dir

            def platform(self, _key):
                return FakeProvider()

        from music_sorter.ui.transfer_dialog import PlaylistTransferDialog

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as td:
            data_dir = Path(td)
            task = transfer.make_task(
                "qq", {"id": "123", "songlist_id": "123", "name": "跑步", "count": 1},
                [{"title": "晴天", "artist": "周杰伦"}],
            )
            transfer.save_pending_task(data_dir, task)
            dlg = PlaylistTransferDialog(FakeState(data_dir), platform="qq")
            try:
                self.assertIsNotNone(dlg.task)
                self.assertEqual(dlg.stack.currentIndex(), 1)
                self.assertEqual(dlg.link_edit.text(), "https://y.qq.com/n/ryqq/playlist/123")
                self.assertIn("跑步", dlg.task_meta_label.text())
                self.assertEqual(dlg.footer_hint.text().split(" · ")[0], f"v{desktop_version}")
            finally:
                dlg.close()
                app.processEvents()


if __name__ == "__main__":
    unittest.main()
