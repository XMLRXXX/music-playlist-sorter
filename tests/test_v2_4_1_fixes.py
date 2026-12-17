import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def mkrow(title, sid, big="流行 Pop", small="华语流行"):
    return {
        "歌名": title, "歌手": "测试歌手", "专辑": "", "song_id": str(sid),
        "mid": "", "song_type": "0", "发行时间": "2020",
        "分类": f"{big}/{small}", "大类": big, "小类": small,
        "小类标签": f"{big}/{small}", "标签来源": "manual",
        "标签置信度": "", "待复核": "",
    }


def genre_filter(small="华语流行"):
    from music_sorter import schemes as sm
    f = sm.empty_filter()
    f["genres"].update({"enabled": True, "small": [small]})
    return f


class CancelRollbackProvider:
    """模拟创建歌单过程中或添加第一批后收到停止信号。"""

    platform = "qq"

    def __init__(self, cancel_event, cancel_in="create", ok_on_cancel=0):
        self.cancel_event = cancel_event
        self.cancel_in = cancel_in
        self.ok_on_cancel = ok_on_cancel
        self.playlists = []
        self.created = []
        self.deleted = []
        self.add_calls = 0

    def list_playlists(self):
        return [dict(p) for p in self.playlists]

    def create_playlist(self, name):
        p = {"id": "new-1", "name": name, "kind": "created", "track_count": 0}
        self.playlists.append(p)
        self.created.append(name)
        if self.cancel_in == "create":
            self.cancel_event.set()
        return dict(p)

    def delete_playlist(self, playlist_id, force=False):
        self.deleted.append(str(playlist_id))
        self.playlists = [p for p in self.playlists if str(p["id"]) != str(playlist_id)]
        return {"ok": True}

    def list_tracks(self, playlist_id, progress=None, cancel_check=None, on_partial=None):
        return []

    def add_tracks(self, playlist_id, rows, batch=50, sleep=0.6, progress=None, cancel_check=None):
        self.add_calls += 1
        rows = list(rows)
        if self.cancel_in == "add" and cancel_check and cancel_check():
            return {"submitted": 0, "ok": 0, "failed": [{"歌名": r["歌名"], "原因": "已停止"} for r in rows],
                    "cancelled": True}
        if self.ok_on_cancel:
            self.cancel_event.set()
            return {"submitted": len(rows), "ok": self.ok_on_cancel,
                    "failed": [{"歌名": r["歌名"], "原因": "已停止"} for r in rows[self.ok_on_cancel:]],
                    "cancelled": True}
        self.cancel_event.set()
        return {"submitted": 0, "ok": 0, "failed": [{"歌名": r["歌名"], "原因": "已停止"} for r in rows],
                "cancelled": True}


class DesktopCancelAndRepairTest(unittest.TestCase):
    def test_stop_during_create_rolls_back_empty_playlist(self):
        from music_sorter import schemes as sm
        from music_sorter.taxonomy import default_taxonomy
        ev = threading.Event()
        p = CancelRollbackProvider(ev, cancel_in="create")
        scheme = sm.new_scheme("停止测试", "new", "", genre_filter())
        rows = [mkrow("A", 1)]
        res = sm.run_schemes(p, rows, [scheme], default_taxonomy(), batch=10, sleep=0, cancel_check=ev.is_set)
        self.assertTrue(res["cancelled"])
        self.assertEqual(p.created, ["停止测试"])
        self.assertEqual(p.deleted, ["new-1"])  # 刚建的空歌单被撤回
        self.assertEqual(p.add_calls, 0)
        self.assertEqual(res["report"]["schemes"][scheme["id"]]["status"], "cancelled")

    def test_stop_during_add_with_zero_ok_rolls_back(self):
        from music_sorter import schemes as sm
        from music_sorter.taxonomy import default_taxonomy
        ev = threading.Event()
        p = CancelRollbackProvider(ev, cancel_in="add")
        scheme = sm.new_scheme("停止测试2", "new", "", genre_filter())
        res = sm.run_schemes(p, [mkrow("B", 2)], [scheme], default_taxonomy(), batch=10, sleep=0, cancel_check=ev.is_set)
        self.assertTrue(res["cancelled"])
        self.assertEqual(p.deleted, ["new-1"])
        self.assertEqual(res["report"]["schemes"][scheme["id"]]["status"], "cancelled")

    def test_stop_with_partial_songs_keeps_playlist_for_resume(self):
        from music_sorter import schemes as sm
        from music_sorter.taxonomy import default_taxonomy
        ev = threading.Event()
        p = CancelRollbackProvider(ev, cancel_in="add", ok_on_cancel=1)
        scheme = sm.new_scheme("停止测试3", "new", "", genre_filter())
        res = sm.run_schemes(p, [mkrow("C", 3), mkrow("D", 4)], [scheme], default_taxonomy(),
                             batch=10, sleep=0, cancel_check=ev.is_set)
        self.assertTrue(res["cancelled"])
        self.assertEqual(p.deleted, [])  # 已有歌曲的歌单不会自动删除
        rep = res["report"]["schemes"][scheme["id"]]
        self.assertEqual(rep["status"], "cancelled")
        self.assertEqual(rep["ok"], 1)

    def test_job_manager_marks_result_cancelled(self):
        from music_sorter.app import JobManager
        jm = JobManager()
        jm.start("apply_schemes", "qq", lambda log, cancel: {"cancelled": True, "total_ok": 0, "total_submitted": 0})
        for _ in range(100):
            snap = jm.snapshot()
            if snap.get("status") != "running":
                break
            time.sleep(0.01)
        self.assertEqual(snap["status"], "cancelled")
        self.assertTrue(snap["result"]["cancelled"])

    def test_qq_add_tracks_stops_promptly_without_sleeping(self):
        from music_sorter.providers.qq import QQProvider
        with tempfile.TemporaryDirectory() as tmp:
            provider = QQProvider(Path(tmp))
            calls = []
            cancelled = threading.Event()

            class FakeSonglist:
                async def add_songs(self, dirid, song_info, credential):
                    calls.append(list(song_info))
                    cancelled.set()
                    return True

            fake_client = SimpleNamespace(songlist=FakeSonglist())

            async def fake_authed():
                return None, fake_client

            provider._authed = fake_authed
            rows = [{"歌名": f"S{i}", "歌手": "x", "song_id": str(i + 1), "song_type": "0"} for i in range(3)]
            from music_sorter.providers.base import ProviderError
            with patch("qqmusic_api.RatelimitedError", type("RatelimitedError", (Exception,), {})):
                t0 = time.monotonic()
                res = provider.add_tracks("123", rows, batch=1, sleep=5.0, cancel_check=cancelled.is_set)
                elapsed = time.monotonic() - t0
            self.assertTrue(res["cancelled"])
            self.assertEqual(res["submitted"], 1)
            self.assertEqual(res["ok"], 1)
            self.assertEqual(len(calls), 1)
            self.assertLess(elapsed, 2.0)
            self.assertEqual(sum(1 for f in res["failed"] if f["原因"] == "已停止"), 2)

    def test_verify_fix_button_and_repair_payload(self):
        from PySide6.QtWidgets import QApplication, QMessageBox
        from music_sorter import schemes as sm
        from music_sorter.app import AppState
        from music_sorter.ui.wizard import WizardPage
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            state = AppState(Path(tmp))
            scheme = sm.new_scheme("混合", "new", "", genre_filter())
            state.save_schemes_for("qq", [scheme])
            w = WizardPage(state, "qq")
            w.login_timer.stop()
            w.job_timer.stop()
            diff_rows = [{
                "id": scheme["id"], "name": "混合", "playlist_id": "p1", "playlist_name": "混合",
                "target": 338, "ok": 338, "expected": 338, "actual": 337,
                "status": "different", "diff": -1, "playlist_missing": False,
            }]
            w._on_verify_done({"status": "done", "result": {"rows": diff_rows, "all_ok": False}})
            self.assertFalse(w.fix_btn.isHidden())
            self.assertIn("补齐差异", w.fix_btn.text())
            captured = {}
            def fake_start(action, options, log_widget, callback, progress_label=None):
                captured.update(action=action, options=options, callback=callback)
                return True
            w._start_state_job = fake_start
            with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
                w._repair_verify_diffs()
            self.assertEqual(captured["action"], "apply_schemes")
            rep = captured["options"]["schemes"][0]
            self.assertEqual(rep["target"], "existing")
            self.assertEqual(rep["playlist_id"], "p1")
            self.assertEqual(captured["options"]["planned_songs"], 1)
            # 再次核对显示一致时，补齐按钮自动隐藏
            ok_rows = [dict(diff_rows[0], status="ok", actual=338, diff=0)]
            w._verify_done = True
            w._on_verify_done({"status": "done", "result": {"rows": ok_rows, "all_ok": True}})
            self.assertTrue(w.fix_btn.isHidden())
            w.deleteLater()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
