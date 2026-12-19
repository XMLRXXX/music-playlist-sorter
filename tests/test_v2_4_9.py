"""v2.4.9：QQ 音乐风播放模式菜单、四模式播放语义与桌面端 VIP 显示回归测试。"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, QPoint, QPointF, Qt, Signal
from PySide6.QtGui import QEnterEvent
from PySide6.QtWidgets import QApplication, QWidget

from music_sorter.app import AppState
from music_sorter.config import load_config, save_config
from music_sorter.providers.netease import NeteaseProvider
from music_sorter.providers.qq import QQProvider
from music_sorter.ui import theme
from music_sorter.ui.main_window import MainWindow
from music_sorter.ui.player import (
    PLAY_MODE_LABELS, PLAY_MODE_LOOP, PLAY_MODE_ORDER, PLAY_MODE_RANDOM, PLAY_MODE_SINGLE,
    PLAY_MODES, PlayModePopup, PlayerBar, PlayerController, QueuePanel, normalize_play_mode,
    play_mode_from_config,
)
from music_sorter.vip import parse_netease_vip_info, parse_qq_vip_info, parse_time_ms


class PlayModeConfigTests(unittest.TestCase):
    def test_legacy_shuffle_and_new_play_mode_config(self):
        self.assertEqual(play_mode_from_config({}), PLAY_MODE_ORDER)
        self.assertEqual(play_mode_from_config({"shuffle": True}), PLAY_MODE_RANDOM)
        self.assertEqual(play_mode_from_config({"shuffle": False}), PLAY_MODE_ORDER)
        self.assertEqual(play_mode_from_config({"shuffle": True, "play_mode": "single"}), PLAY_MODE_SINGLE)
        self.assertEqual(play_mode_from_config({"play_mode": "loop"}), PLAY_MODE_LOOP)
        self.assertEqual(play_mode_from_config({"play_mode": "repeat_one"}), PLAY_MODE_SINGLE)
        self.assertEqual(play_mode_from_config({"play_mode": "bogus", "shuffle": True}), PLAY_MODE_RANDOM)
        self.assertEqual(normalize_play_mode("shuffle"), PLAY_MODE_RANDOM)

    def test_controller_persists_four_modes_and_migrates_legacy_shuffle(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            cfg = load_config(data_dir)
            cfg["player"] = {"shuffle": True, "volume": 60}
            save_config(cfg, data_dir)
            state = AppState(data_dir)
            c = PlayerController(state)
            self.assertEqual(c.play_mode, PLAY_MODE_RANDOM)
            self.assertTrue(c.shuffle)
            seen_modes = []
            seen_shuffle = []
            c.play_mode_changed.connect(seen_modes.append)
            c.shuffle_changed.connect(seen_shuffle.append)
            c.set_play_mode(PLAY_MODE_SINGLE)
            self.assertEqual(seen_modes[-1], PLAY_MODE_SINGLE)
            self.assertFalse(seen_shuffle[-1])
            c._write_settings()
            saved = json.loads((data_dir / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["player"]["play_mode"], "single")
            self.assertFalse(saved["player"]["shuffle"])
            # 旧接口 set_shuffle 仍兼容
            c.set_shuffle(True)
            self.assertEqual(c.play_mode, PLAY_MODE_RANDOM)
            c.shutdown()


class _StubController(QObject):
    track_changed = Signal(object)
    playback_changed = Signal(bool)
    loading_changed = Signal(bool)
    position_changed = Signal(int, int)
    volume_changed = Signal(int)
    quality_changed = Signal(str, str)
    liked_changed = Signal(bool)
    comments_ready = Signal(object)
    cover_changed = Signal(object)
    queue_changed = Signal(object)
    play_mode_changed = Signal(str)
    shuffle_changed = Signal(bool)
    message = Signal(str)
    error = Signal(str)

    def __init__(self):
        super().__init__()
        self.play_mode = PLAY_MODE_ORDER
        self.quality_mode = "standard"
        self.queue = []
        self._volume = 70

    @property
    def shuffle(self):
        return self.play_mode == PLAY_MODE_RANDOM

    def volume(self):
        return self._volume

    def set_volume(self, value):
        self._volume = int(value)

    def set_quality(self, mode):
        self.quality_mode = str(mode)

    def set_play_mode(self, mode):
        self.play_mode = normalize_play_mode(mode)
        self.play_mode_changed.emit(self.play_mode)
        self.shuffle_changed.emit(self.shuffle)

    def seek(self, value):
        pass

    def toggle_play(self):
        pass

    def previous(self):
        pass

    def next(self):
        pass

    def toggle_like(self):
        pass

    def toggle_mute(self):
        pass


def _meta(loading=False, trial=False, vip=False, total=3):
    return {
        "row": {"歌名": "测试歌曲", "歌手": "测试歌手"},
        "index": 0, "total": total, "loading": loading, "quality_mode": "standard",
        "platform": "qq", "vip": vip, "trial": trial,
        "quality_label": "标准", "duration_ms": 180000,
    }


class PlayModeUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        theme.apply_theme(self.app, "light")
        self.stub = _StubController()
        self.bar = PlayerBar(self.stub)
        self.bar.resize(1047, theme.PLAYER_HEIGHT)
        self.bar.show()
        self.stub.track_changed.emit(_meta())
        self.app.processEvents()

    def tearDown(self):
        self.bar.close()
        self.app.processEvents()

    def test_single_mode_button_hover_turns_accent_and_shows_current_mode_name(self):
        self.assertEqual(self.bar.mode_btn.mode(), PLAY_MODE_ORDER)
        self.assertEqual(self.bar.mode_btn.toolTip(), "顺序播放")
        self.assertEqual(self.bar.mode_btn._icon_color, theme.TEXT_SECONDARY)
        ev = QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5))
        self.bar.mode_btn.enterEvent(ev)
        self.assertEqual(self.bar.mode_btn._icon_color, theme.ACCENT)
        self.bar.mode_btn.leaveEvent(QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))
        self.assertEqual(self.bar.mode_btn._icon_color, theme.TEXT_SECONDARY)
        # 不再是可勾选圆圈
        self.assertFalse(self.bar.mode_btn.isCheckable())

    def test_clicking_mode_button_opens_four_item_qq_menu_and_selects_mode(self):
        self.bar.mode_btn.click()
        self.app.processEvents()
        popup = self.bar._mode_popup
        self.assertIsInstance(popup, PlayModePopup)
        self.assertEqual(list(popup.item_widgets.keys()), list(PLAY_MODES))
        for mode in PLAY_MODES:
            self.assertEqual(popup.item_widgets[mode].label.text(), PLAY_MODE_LABELS[mode])
        self.assertEqual(popup.item_widgets[PLAY_MODE_ORDER].property("selected"), "true")
        self.assertEqual(popup.item_widgets[PLAY_MODE_RANDOM].property("selected"), "false")
        # 选择单曲循环：同一颗主按钮换图标和提示，无额外开关按钮
        popup.item_widgets[PLAY_MODE_SINGLE].clicked.emit(PLAY_MODE_SINGLE)
        self.app.processEvents()
        self.assertEqual(self.stub.play_mode, PLAY_MODE_SINGLE)
        self.assertEqual(self.bar.mode_btn.mode(), PLAY_MODE_SINGLE)
        self.assertEqual(self.bar.mode_btn.toolTip(), "单曲循环")

    def test_mode_popup_stays_inside_minimum_window(self):
        host = QWidget()
        host.resize(1180, 760)
        bar = PlayerBar(self.stub, host)
        bar.setGeometry(0, 760 - theme.PLAYER_HEIGHT - 10, 1180, theme.PLAYER_HEIGHT)
        host.show()
        self.app.processEvents()
        popup = PlayModePopup(PLAY_MODE_LOOP, parent=bar)
        popup.adjustSize()
        bar._position_mode_popup(popup)
        origin = host.mapToGlobal(QPoint(0, 0))
        self.assertGreaterEqual(popup.x(), origin.x() + 6)
        self.assertLessEqual(popup.x() + popup.width(), origin.x() + host.width() - 6)
        self.assertGreaterEqual(popup.y(), origin.y() + 6)
        self.assertLessEqual(popup.y() + popup.height(), origin.y() + host.height() - 6)
        self.assertEqual(popup.item_widgets[PLAY_MODE_LOOP].property("selected"), "true")
        host.close()

    def test_queue_subtitle_follows_current_mode(self):
        q = QueuePanel(self.stub)
        rows = [{"歌名": f"歌{i}", "歌手": "测试"} for i in range(3)]
        self.stub.queue = rows
        self.stub.queue_changed.emit(rows)
        self.assertEqual(q.sub_label.text(), "3 首 · 顺序播放")
        self.stub.set_play_mode(PLAY_MODE_SINGLE)
        self.assertEqual(q.sub_label.text(), "3 首 · 单曲循环")
        self.stub.set_play_mode(PLAY_MODE_RANDOM)
        self.assertEqual(q.sub_label.text(), "3 首 · 随机播放")
        q.close()

    def test_trial_badge_uses_trial_clip_wording(self):
        self.stub.track_changed.emit(_meta(trial=True, vip=True))
        self.assertEqual(self.bar.vip_badge.text(), "试听片段")
        self.assertIn("仅播放试听片段", self.bar.vip_badge.toolTip())
        self.stub.track_changed.emit(_meta(trial=False, vip=True))
        self.assertEqual(self.bar.vip_badge.text(), "VIP")
        self.stub.track_changed.emit(_meta(trial=False, vip=False))
        self.assertTrue(self.bar.vip_badge.isHidden())


class PlaybackModeLogicTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _controller(self, tmp):
        c = PlayerController(AppState(Path(tmp)))
        c.queue = [{"歌名": "A", "歌手": "x", "song_id": "1"},
                   {"歌名": "B", "歌手": "x", "song_id": "2"},
                   {"歌名": "C", "歌手": "x", "song_id": "3"}]
        loads, replays, stops = [], [], []

        def fake_load(autoplay=True, resume_ms=0):
            loads.append(c.index)

        def fake_replay():
            replays.append(c.index)

        c._load_current = fake_load
        c._replay_current = fake_replay
        c.stop = lambda: stops.append(c.index)
        return c, loads, replays, stops

    def test_order_stops_after_last_and_manual_next_still_switches(self):
        with tempfile.TemporaryDirectory() as tmp:
            c, loads, _replays, stops = self._controller(tmp)
            c.play_mode = PLAY_MODE_ORDER
            c.index = 1
            c.next()
            self.assertEqual(loads, [2])
            c._on_track_finished()
            self.assertEqual(stops, [2])
            self.assertEqual(c.index, 2)
            c.next()
            self.assertEqual(loads[-1], 0)
            c.shutdown()

    def test_loop_wraps_after_last(self):
        with tempfile.TemporaryDirectory() as tmp:
            c, loads, _replays, stops = self._controller(tmp)
            c.play_mode = PLAY_MODE_LOOP
            c.index = 2
            c._on_track_finished()
            self.assertEqual(loads, [0])
            self.assertEqual(stops, [])
            c.shutdown()

    def test_single_repeats_on_finish_but_manual_next_switches(self):
        with tempfile.TemporaryDirectory() as tmp:
            c, loads, replays, stops = self._controller(tmp)
            c.play_mode = PLAY_MODE_SINGLE
            c.index = 1
            c._on_track_finished()
            self.assertEqual(replays, [1])
            self.assertEqual(loads, [])
            c.next()
            self.assertEqual(loads, [2])
            self.assertEqual(stops, [])
            c.shutdown()

    def test_random_next_and_previous_use_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            c, loads, _replays, _stops = self._controller(tmp)
            c.play_mode = PLAY_MODE_RANDOM
            c.index = 0
            with patch("music_sorter.ui.player.random.choice", return_value=2):
                c.next()
            self.assertEqual(loads, [2])
            self.assertEqual(c._shuffle_history, [0])
            c.previous()
            self.assertEqual(loads[-1], 0)
            self.assertEqual(c._shuffle_history, [])
            c.shutdown()


class VipParserTests(unittest.TestCase):
    def test_qq_real_identity_blocks_and_expiry(self):
        future = "2099-01-01"
        active = parse_qq_vip_info({"svip": 0, "identity": {"vip": 1, "HugeVip": 1, "HugeVipEnd": future, "level": 8}})
        self.assertTrue(active["vip"])
        self.assertEqual(active["tier"], "SVIP")
        self.assertGreater(active["expire_ms"], 0)
        svip = parse_qq_vip_info({"svip": 1, "ystar": 1})
        self.assertTrue(svip["vip"])
        self.assertEqual(svip["tier"], "SVIP")
        expired = parse_qq_vip_info({"identity": {"vip": 1, "overdate": "2001-01-01"}})
        self.assertFalse(expired["vip"])
        # 只有成长等级/音乐等级不能当会员
        unknown = parse_qq_vip_info({"identity": {"level": 10}, "userinfo": {"music_level": 12, "score": 999}})
        self.assertIsNone(unknown["vip"])
        self.assertIsNone(parse_qq_vip_info({})["vip"])

    def test_netease_products_expiry_and_unknown(self):
        now = 1790000000000  # 2026-09 附近；用毫秒时间戳
        future = now + 86400000
        past = now - 86400000
        active = parse_netease_vip_info({"code": 200, "data": {
            "now": now, "redplus": {"expireTime": future}, "associator": {"expireTime": past},
        }}, now_ms=now)
        self.assertTrue(active["vip"])
        self.assertEqual(active["tier"], "黑胶SVIP")
        vip = parse_netease_vip_info({"code": 200, "data": {
            "associator": {"expireTime": future}, "musicPackage": {"expireTime": past},
        }}, now_ms=now)
        self.assertTrue(vip["vip"])
        self.assertEqual(vip["tier"], "黑胶VIP")
        package = parse_netease_vip_info({"code": 200, "data": {"musicPackage": {"expireTime": future}}}, now_ms=now)
        self.assertTrue(package["vip"])
        expired = parse_netease_vip_info({"code": 200, "data": {
            "redplus": {"expireTime": past}, "associator": {"expireTime": past},
        }}, now_ms=now)
        self.assertFalse(expired["vip"])
        unknown = parse_netease_vip_info({"code": 200, "data": {"now": now}}, now_ms=now)
        self.assertIsNone(unknown["vip"])
        self.assertIsNone(parse_netease_vip_info({"code": -460, "data": {"redplus": {"expireTime": future}}}, now_ms=now)["vip"])

    def test_time_parser_handles_seconds_ms_and_beijing_dates(self):
        self.assertEqual(parse_time_ms(1790000000, True), 1790000000000)
        self.assertEqual(parse_time_ms(1790000000000, True), 1790000000000)
        self.assertIsNotNone(parse_time_ms("2099-12-31", True))
        self.assertIsNone(parse_time_ms("not-a-date", True))


class VipProviderTests(unittest.TestCase):
    def test_qq_status_reads_vip_info_and_preserves_known_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = QQProvider(Path(tmp))
            p.cred_path.write_text("{}", encoding="utf-8")
            calls = {"vip": 0, "fail": False}

            class FakeLogin:
                async def check_expired(self, cred):
                    return False

            class FakeUser:
                async def get_vip_info(self, credential=None):
                    calls["vip"] += 1
                    if calls["fail"]:
                        raise RuntimeError("network down")
                    return {"svip": 0, "identity": {"vip": 1, "HugeVip": 1, "HugeVipEnd": "2099-01-01"}}

            fake_client = SimpleNamespace(login=FakeLogin(), user=FakeUser())
            with patch.object(p, "_load_credential", return_value=SimpleNamespace(musicid=123456)), \
                    patch.object(p, "_make_client", return_value=fake_client):
                st = p.status()
                self.assertTrue(st["logged_in"])
                self.assertEqual(st["user_id"], "123456")
                self.assertTrue(st["vip"])
                self.assertEqual(st["vip_tier"], "SVIP")
                self.assertGreater(st["vip_expire"], 0)
                # 第二次接口失败：保留上次已知会员状态，不误判成非会员
                calls["fail"] = True
                p._status_cache = None
                p._vip_fetched_at = 0.0
                st2 = p.status()
                self.assertTrue(st2["logged_in"])
                self.assertTrue(st2["vip"])
                # 试听片段校正：强制非会员且不受旧接口结果覆盖
                p.mark_vip_status(False)
                st3 = p.status()
                self.assertFalse(st3["vip"])
                self.assertEqual(st3["vip_tier"], "")

    def test_netease_status_reads_vip_info_and_preserves_known_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            now = 1790000000000
            p = NeteaseProvider(Path(tmp))
            p.cookies = {"MUSIC_U": "test-session"}
            p._account = lambda: {"logged_in": True, "user_id": "42", "nickname": "云村测试"}
            p._weapi = lambda uri, data: {"code": 200, "data": {
                "now": now, "associator": {"expireTime": now + 86400000},
            }}
            st = p.status()
            self.assertTrue(st["logged_in"])
            self.assertTrue(st["vip"])
            self.assertEqual(st["vip_tier"], "黑胶VIP")
            # 网络失败时保留上次已知状态
            def boom(uri, data):
                raise RuntimeError("network down")
            p._weapi = boom
            p._status_cache = None
            p._vip_fetched_at = 0.0
            st2 = p.status()
            self.assertTrue(st2["vip"])
            # 试听片段校正
            p.mark_vip_status(False)
            p._status_cache = None
            st3 = p.status()
            self.assertFalse(st3["vip"])

    def test_provider_unknown_never_overwrites_known_vip(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = QQProvider(Path(tmp))
            self.assertIsNone(p._vip_fields({"vip": None})["vip"])
            self.assertTrue(p._vip_fields({"vip": True, "tier": "VIP", "expire_ms": 0})["vip"])
            self.assertTrue(p._vip_fields({"vip": None})["vip"])
            self.assertFalse(p._vip_fields({"vip": False})["vip"])
            p.mark_vip_status(False)
            self.assertFalse(p._vip_fields({"vip": True})["vip"])


class AccountVipUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        theme.apply_theme(self.app, "light")

    def test_topbar_pill_and_login_card_show_vip_and_trial_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            win = MainWindow(AppState(Path(tmp)))
            win.show()
            self.app.processEvents()
            win._set_account_pill({"logged_in": True, "account": "测试账号", "vip": True, "vip_tier": "SVIP"})
            self.assertEqual(win.account_vip_badge.text(), "VIP")
            self.assertFalse(win.account_vip_badge.isHidden())
            self.assertIn("当前账号：会员，可完整播放会员歌曲", win.account_wrap.toolTip())
            win._set_account_pill({"logged_in": True, "account": "测试账号", "vip": False})
            self.assertEqual(win.account_vip_badge.text(), "非会员")
            self.assertIn("非会员，仅可试听会员歌曲", win.account_pill.toolTip())
            win._set_account_pill({"logged_in": True, "account": "测试账号", "vip": None})
            self.assertTrue(win.account_vip_badge.isHidden())
            win._set_account_pill({"logged_in": False, "account": ""})
            self.assertTrue(win.account_vip_badge.isHidden())

            w = win.wizard
            w.account_status = {"logged_in": True, "account": "测试账号", "vip": True}
            w.login_state_cache = {"status": "idle"}
            w._update_login_ui()
            self.assertEqual(w.login_vip_badge.text(), "VIP")
            self.assertIn("当前账号：会员，可完整播放会员歌曲", w.login_status_msg.text())
            w.account_status = {"logged_in": True, "account": "测试账号", "vip": False}
            w._update_login_ui()
            self.assertEqual(w.login_vip_badge.text(), "非会员")
            self.assertIn("当前账号：非会员，仅可试听会员歌曲", w.login_status_msg.text())
            w.account_status = {"logged_in": True, "account": "测试账号", "vip": None}
            w._update_login_ui()
            self.assertTrue(w.login_vip_badge.isHidden())
            win.close()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()