import os
import tempfile
import threading
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class LifecycleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_provider_close_cancels_and_joins_login_thread(self):
        from music_sorter.providers.netease import NeteaseProvider
        from music_sorter.providers.qq import QQProvider

        for cls in (QQProvider, NeteaseProvider):
            with tempfile.TemporaryDirectory() as tmp:
                p = cls(Path(tmp))
                p._cancel.clear()
                th = threading.Thread(target=lambda: time.sleep(0.15), daemon=True)
                p._thread = th
                th.start()
                t0 = time.time()
                p.close()
                self.assertTrue(p._cancel.is_set())
                self.assertFalse(th.is_alive())
                self.assertLess(time.time() - t0, 1.0)

    def test_player_shutdown_releases_multimedia_objects(self):
        from music_sorter.app import AppState
        from music_sorter.ui.player import PlayerController

        with tempfile.TemporaryDirectory() as tmp:
            c = PlayerController(AppState(Path(tmp)))
            self.assertTrue(c._ensure_player())
            self.assertIsNotNone(c._player)
            self.assertIsNotNone(c._audio)
            c.shutdown()
            self.assertIsNone(c._player)
            self.assertIsNone(c._audio)
            # 幂等：重复关闭不应抛错
            c.shutdown()

    def test_mainwindow_close_stops_timers_and_cleans_up(self):
        from music_sorter.app import AppState
        from music_sorter.ui.main_window import MainWindow

        with tempfile.TemporaryDirectory() as tmp:
            win = MainWindow(AppState(Path(tmp)))
            win.show()
            self.app.processEvents()
            self.assertTrue(win.wizard.login_timer.isActive())
            self.assertTrue(win.wizard.job_timer.isActive())
            win.close()
            self.app.processEvents()
            self.assertTrue(win._shutdown_done)
            self.assertFalse(win.wizard.login_timer.isActive())
            self.assertFalse(win.wizard.job_timer.isActive())
            self.assertIsNone(win.player._player)
            # 重复关闭不应再次执行清理或抛错
            win.close()
            self.app.processEvents()

    def test_single_instance_lock_keys_are_stable(self):
        from music_sorter.ui.entry import _instance_keys
        for sid in (0, 1, 7):
            path1, name1 = _instance_keys(sid)
            path2, name2 = _instance_keys(sid)
            self.assertEqual(path1, path2)
            self.assertEqual(name1, name2)
            self.assertTrue(str(path1).endswith(".lock"))
            self.assertTrue(name1.startswith("MusicSorter-single-"))

    def test_single_instance_lock_keys_are_isolated_per_windows_session(self):
        from music_sorter.ui.entry import _instance_keys
        path1, name1 = _instance_keys(1)
        path2, name2 = _instance_keys(7)
        self.assertNotEqual(path1, path2)
        self.assertNotEqual(name1, name2)
        self.assertIn("s1", path1.name)
        self.assertIn("s7", path2.name)
