"""v2.2.1 回归测试：高级设置布局、文字清晰度、网易云登录与风控保护。"""
from __future__ import annotations

import inspect
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from music_sorter import schemes as sm
from music_sorter import taxonomy as tm
from music_sorter.providers.base import (
    ProviderError, RiskControlError, RiskCooldownError,
)
from music_sorter.providers.netease import NeteaseProvider, normalize_cookie_header, parse_cookie_pairs


def make_row(name, artist="歌手", small="华语流行", big="流行 Pop", sid="1"):
    return {"歌名": name, "歌手": artist, "专辑": "", "song_id": str(sid), "mid": str(sid), "song_type": "",
            "发行时间": "2022", "分类": small, "大类": big, "小类": small}


class _FakeResp:
    def __init__(self, status_code=200, data=None, text="", cookies=None):
        self.status_code = status_code
        self._data = data if data is not None else {}
        self.text = text or json.dumps(self._data, ensure_ascii=False)
        self.cookies = cookies or []

    def json(self):
        return self._data


class NeteaseRiskTest(unittest.TestCase):
    def _provider(self, tmp):
        return NeteaseProvider(Path(tmp))

    def test_risk_payload_detects_screenshot_message_and_codes(self):
        hit, code, text = NeteaseProvider._risk_payload(
            {"code": 200, "msg": "检测到当前设备环境异常，本次操作已拦截", "message": "检测到当前设备环境异常，本次操作已拦截"}
        )
        self.assertTrue(hit)
        self.assertIn("环境异常", text)
        hit2, code2, _ = NeteaseProvider._risk_payload({"code": -460, "message": "操作频繁"})
        self.assertTrue(hit2)
        self.assertEqual(code2, "-460")
        hit3, _, _ = NeteaseProvider._risk_payload({"code": 200, "message": "ok"})
        self.assertFalse(hit3)
        hit4, _, _ = NeteaseProvider._risk_payload({"code": 403})
        self.assertTrue(hit4)

    def test_request_http_429_records_24h_cooldown_and_blocks_next_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self._provider(tmp)
            with patch("music_sorter.providers.netease.requests.request",
                       return_value=_FakeResp(429, text="操作频繁")) as m:
                with self.assertRaises(RiskControlError):
                    p._request("POST", "https://music.163.com/weapi/test")
                self.assertEqual(m.call_count, 1)
            self.assertTrue(p.in_cooldown())
            info = p.risk_info()
            self.assertGreater(info["remaining_seconds"], 23.9 * 3600)
            self.assertTrue(p.risk_state()["reason"])
            with patch("music_sorter.providers.netease.requests.request") as m2:
                with self.assertRaises(RiskCooldownError):
                    p._request("POST", "https://music.163.com/weapi/test")
                m2.assert_not_called()
            with self.assertRaises(RiskCooldownError):
                p.start_login()

    def test_status_during_cooldown_does_not_touch_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self._provider(tmp)
            p.import_cookie_header("MUSIC_U=u1; __csrf=c1", verify=False)
            p._last_good_account = {"logged_in": True, "user_id": "7", "nickname": "测试号"}
            p._record_risk("检测到当前设备环境异常")
            with patch.object(p, "_weapi", side_effect=AssertionError("冷却期间不得联网")):
                st = p.status()
            self.assertTrue(st["logged_in"])
            self.assertEqual(st["account"], "测试号")
            self.assertTrue(st["risk_cooldown"])
            self.assertFalse(st["can_write"])

    def test_cookie_normalize_import_and_priority(self):
        raw = 'name=abc; MUSIC_U=token123; __csrf=csrf9; NMTID=nm1; Path=/'
        norm = normalize_cookie_header(raw)
        self.assertTrue(norm.startswith("MUSIC_U=token123"))
        self.assertIn("__csrf=csrf9", norm)
        pairs = parse_cookie_pairs(norm)
        self.assertEqual(pairs["MUSIC_U"], "token123")
        with tempfile.TemporaryDirectory() as tmp:
            p = self._provider(tmp)
            with self.assertRaises(ProviderError):
                p.import_cookie_header("__csrf=only")
            self.assertFalse(p.cookie_path.exists())
            info = p.import_cookie_header("MUSIC_U=abc; __csrf=xyz", verify=False)
            self.assertTrue(info["logged_in"])
            self.assertTrue(info["pending_profile"])
            self.assertTrue(p.cookie_path.exists())
            self.assertEqual(p.cookies.get("MUSIC_U"), "abc")

    def test_import_cookie_keeps_session_when_profile_check_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self._provider(tmp)
            with patch.object(p, "_account", side_effect=ProviderError("network down")):
                info = p.import_cookie_header("MUSIC_U=abc; __csrf=xyz", verify=True)
            self.assertTrue(info["logged_in"])
            self.assertTrue(info["pending_profile"])
            self.assertTrue(p.has_session())
            # 后续 status 资料接口返回 logged_in False 时也不清 Cookie
            with patch.object(p, "_account", return_value={"logged_in": False, "user_id": "", "nickname": ""}):
                st = p.status()
            self.assertTrue(st["logged_in"])
            self.assertTrue(st["pending_profile"])
            self.assertEqual(st["account"], "网易云用户")
            self.assertTrue(p.has_session())

    def test_clear_login_removes_cookie_cache_and_web_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self._provider(tmp)
            p.import_cookie_header("MUSIC_U=abc; __csrf=xyz", verify=False)
            p.web_profile_dir.mkdir(parents=True, exist_ok=True)
            (p.web_profile_dir / "Cookies").write_text("x")
            p.clear_login()
            self.assertFalse(p.has_session())
            self.assertFalse(p.cookie_path.exists())
            self.assertFalse(p.web_profile_dir.exists())
            self.assertIsNone(p._last_good_account)

    def test_login_new_qr_uses_weapi_type1(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self._provider(tmp)
            calls = []

            def fake_weapi(uri, data):
                calls.append((uri, data))
                return {"code": 200, "unikey": "key123"}

            with patch.object(p, "_weapi", side_effect=fake_weapi), \
                 patch.object(p, "_eapi", side_effect=AssertionError("不得使用 eapi")):
                key = p._new_qr()
            self.assertEqual(key, "key123")
            self.assertEqual(calls[0][0], "/api/login/qrcode/unikey")
            self.assertEqual(calls[0][1].get("type"), 1)
            self.assertTrue(p.qr_path.exists())

    def test_login_803_without_cookie_retries_once_then_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self._provider(tmp)
            poll_calls = []

            def fake_weapi(uri, data):
                if uri.endswith("/unikey"):
                    return {"code": 200, "unikey": "k1"}
                poll_calls.append(uri)
                return {"code": 803, "message": "授权成功"}

            with patch.object(p, "_weapi", side_effect=fake_weapi), \
                 patch("music_sorter.providers.netease.time.sleep", return_value=None):
                p._login_loop()
            self.assertEqual(len(poll_calls), 2)  # 主轮询 + 803 无 Cookie 补查一次
            st = p.login_state()
            self.assertEqual(st["status"], "error")
            self.assertIn("未拿到 MUSIC_U", st["message"])
            self.assertFalse(p.has_session())

    def test_login_803_retry_gets_cookie_and_finishes(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self._provider(tmp)
            poll_calls = []

            def fake_weapi(uri, data):
                if uri.endswith("/unikey"):
                    return {"code": 200, "unikey": "k2"}
                poll_calls.append(uri)
                if len(poll_calls) >= 2:
                    p.cookies["MUSIC_U"] = "captured"
                    p._save_cookies()
                return {"code": 803}

            with patch.object(p, "_weapi", side_effect=fake_weapi), \
                 patch.object(p, "_account", return_value={"logged_in": True, "user_id": "9", "nickname": "网易号"}), \
                 patch("music_sorter.providers.netease.time.sleep", return_value=None):
                p._login_loop()
            self.assertEqual(len(poll_calls), 2)
            st = p.login_state()
            self.assertEqual(st["status"], "success")
            self.assertEqual(st["account"], "网易号")
            self.assertTrue(p.has_session())
            self.assertTrue(p.cookie_path.exists())

    def test_write_defaults_are_throttled(self):
        add = inspect.signature(NeteaseProvider.add_tracks).parameters
        rem = inspect.signature(NeteaseProvider.remove_tracks).parameters
        like = inspect.signature(NeteaseProvider.like_tracks).parameters
        unlike = inspect.signature(NeteaseProvider.unlike_tracks).parameters
        self.assertEqual(add["batch"].default, 20)
        self.assertEqual(add["sleep"].default, 2.5)
        self.assertEqual(rem["batch"].default, 20)
        self.assertEqual(rem["sleep"].default, 2.0)
        self.assertEqual(like["sleep"].default, 2.0)
        self.assertEqual(unlike["sleep"].default, 2.0)

    def test_add_tracks_fuses_on_risk_and_does_not_use_eapi(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self._provider(tmp)
            rows = [make_row(f"歌{i}", sid=str(i + 1)) for i in range(45)]
            calls = {"add": 0}

            def fake_weapi(uri, data):
                if uri.endswith("/playlist/track/add"):
                    calls["add"] += 1
                    if calls["add"] == 2:
                        raise p._record_risk("检测到当前设备环境异常，本次操作已拦截", source="test")
                    return {"status": 200, "code": 200}
                return {"code": 200}

            with patch.object(p, "_weapi", side_effect=fake_weapi), \
                 patch.object(p, "_eapi", side_effect=AssertionError("不得走 eapi")), \
                 patch("music_sorter.providers.netease.time.sleep", return_value=None):
                res = p.add_tracks("123", rows, sleep=0)
            self.assertTrue(res["risk_blocked"])
            self.assertEqual(res["ok"], 20)
            self.assertEqual(res["submitted"], 40)
            self.assertEqual(len(res["failed"]), 25)  # 第二批 20 首 + 未执行的第三批 5 首
            self.assertTrue(any("风控" in (f.get("原因") or "") for f in res["failed"]))
            self.assertEqual(calls["add"], 2)  # 熔断后第三次不再请求
            self.assertTrue(p.in_cooldown())

    def test_remove_tracks_and_like_abort_on_risk(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self._provider(tmp)
            rows = [{"song_id": str(i + 1), "歌名": f"歌{i}"} for i in range(5)]

            def fake_weapi(uri, data):
                if uri.endswith("/playlist/track/delete"):
                    raise p._record_risk("操作频繁，请稍后再试")
                if uri.endswith("/radio/like"):
                    raise p._record_risk("操作频繁，请稍后再试")
                return {"code": 200}

            with patch.object(p, "_weapi", side_effect=fake_weapi), \
                 patch("music_sorter.providers.netease.time.sleep", return_value=None):
                res = p.remove_tracks("pl1", rows, sleep=0)
                self.assertTrue(res["risk_blocked"])
                self.assertEqual(res["ok"], 0)
                self.assertEqual(len(res["failed"]), 5)
                p.clear_risk_state()
                res2 = p._like_operation(rows, True, sleep=0)
                self.assertTrue(res2["risk_blocked"])
                self.assertEqual(res2["ok"], 0)

    def test_rename_does_not_fallback_when_risk(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self._provider(tmp)
            calls = []

            def fake_weapi(uri, data):
                calls.append(uri)
                raise p._record_risk("检测到当前设备环境异常")

            target = [{"id": "1", "name": "旧", "kind": "created", "special_type": 0, "track_count": 1}]
            with patch.object(p, "list_playlists", return_value=target):
                with patch.object(p, "_weapi", side_effect=fake_weapi):
                    with self.assertRaises(RiskControlError):
                        p.rename_playlist("1", "新")
            self.assertEqual(calls, ["/api/batch"])

    def test_clear_risk_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self._provider(tmp)
            p._record_risk("检测到当前设备环境异常")
            self.assertTrue(p.in_cooldown())
            p.clear_risk_state()
            self.assertFalse(p.in_cooldown())


class SchemeFuseTest(unittest.TestCase):
    def test_run_schemes_stops_after_risk_and_marks_remaining_not_run(self):
        class RiskProvider:
            platform = "netease"

            def __init__(self):
                self.calls = []

            def list_playlists(self):
                return []

            def create_playlist(self, name):
                self.calls.append(("create", name))
                return {"id": "new1"}

            def list_tracks(self, pid, progress=None, cancel_check=None, on_partial=None):
                return []

            def add_tracks(self, pid, rows, batch=20, sleep=2.5, progress=None, cancel_check=None):
                self.calls.append(("add", pid, len(rows)))
                return {"ok": 0, "submitted": 0, "failed": [{"歌名": r.get("歌名", ""), "error": "网易云风控中止，未执行"}
                                                         for r in rows],
                        "risk_blocked": True, "risk_error": "检测到当前设备环境异常"}

        tax = tm.default_taxonomy()
        rows = [make_row("晴天"), make_row("七里香")]
        f = sm.empty_filter(); f["genres"].update({"enabled": True, "small": ["华语流行"]})
        schemes = [sm.new_scheme("A", "new", "", f), sm.new_scheme("B", "new", "", f)]
        p = RiskProvider()
        with tempfile.TemporaryDirectory() as tmp:
            res = sm.run_schemes(p, rows, schemes, tax, Path(tmp) / "report.json", batch=20, sleep=0)
            rep = json.loads((Path(tmp) / "report.json").read_text(encoding="utf-8"))
        self.assertTrue(res["risk_blocked"])
        self.assertEqual(res["report"]["schemes"][schemes[0]["id"]]["status"], "risk_blocked")
        self.assertEqual(res["report"]["schemes"][schemes[1]["id"]]["status"], "not_run")
        self.assertEqual(len([c for c in p.calls if c[0] == "create"]), 1)


class BudgetAndJobTest(unittest.TestCase):
    def test_enforce_netease_budget(self):
        from music_sorter.app import enforce_netease_budget
        enforce_netease_budget("qq", 500, 10, False)  # QQ 不受限
        enforce_netease_budget("netease", 100, 3, False)  # 边界允许
        with self.assertRaises(ProviderError):
            enforce_netease_budget("netease", 101, 1, False)
        with self.assertRaises(ProviderError):
            enforce_netease_budget("netease", 10, 4, False)
        enforce_netease_budget("netease", 200, 5, True)  # 二次确认后放行

    def test_job_manager_marks_risk_blocked(self):
        from music_sorter.app import JobManager

        def fn(progress=None, cancel_check=None):
            return {"ok": 0, "risk_blocked": True, "risk_error": "检测到当前设备环境异常"}

        jm = JobManager()
        jm.start("test", "netease", fn)
        deadline = time.time() + 3
        snap = {}
        while time.time() < deadline:
            snap = jm.snapshot()
            if snap.get("status") in ("done", "error", "cancelled"):
                break
            time.sleep(0.02)
        self.assertEqual(snap.get("status"), "done")
        self.assertTrue(snap.get("risk_blocked"))
        self.assertIn("风控", snap.get("message", ""))


class UiV221Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_statcard_min_heights_and_policy(self):
        from PySide6.QtWidgets import QSizePolicy
        from music_sorter.ui.widgets import StatCard
        c1 = StatCard("标题", "12", "说明", compact=True)
        c2 = StatCard("标题", "12", "说明", compact=False)
        self.assertGreaterEqual(c1.minimumHeight(), 76)
        self.assertGreaterEqual(c2.minimumHeight(), 92)
        self.assertEqual(c1.sizePolicy().verticalPolicy(), QSizePolicy.Policy.Fixed)
        self.assertEqual(c2.sizePolicy().verticalPolicy(), QSizePolicy.Policy.Fixed)

    def test_step5_advanced_toggle_keeps_card_heights(self):
        from music_sorter.app import AppState
        from music_sorter.ui.main_window import MainWindow
        with tempfile.TemporaryDirectory() as tmp:
            state = AppState(Path(tmp))
            win = MainWindow(state)
            win.resize(1180, 760)
            win.show()
            self.app.processEvents()
            w = win.wizard
            # 截断会弹窗等待的联网预览，只验证高级设置展开/收起的布局尺寸。
            with patch.object(type(w), "_generate_preview", lambda self: None):
                w._go_to(4)
            self.app.processEvents()
            cards = [w.preview_schemes_card, w.preview_songs_card, w.preview_dup_card]
            top_before = w.preview_summary_label.parentWidget().height()
            h_before = [c.height() for c in cards]
            t_before = w.preview_table.height()
            s_before = w.advanced_stack.height()
            self.assertEqual(w.advanced_stack.currentIndex(), 0)
            w._toggle_advanced()
            self.app.processEvents()
            self.assertEqual(w.advanced_stack.currentIndex(), 1)
            self.assertEqual([c.height() for c in cards], h_before)
            self.assertTrue(all(c.height() >= 92 for c in cards), h_before)
            self.assertEqual(w.preview_summary_label.parentWidget().height(), top_before)
            self.assertEqual(w.preview_table.height(), t_before)
            self.assertEqual(w.advanced_stack.height(), s_before)
            w._toggle_advanced()
            self.app.processEvents()
            self.assertEqual(w.advanced_stack.currentIndex(), 0)
            self.assertEqual([c.height() for c in cards], h_before)
            win.close()
            self.app.processEvents()

    def test_theme_fonts_weights_vector_icon_and_qss(self):
        from music_sorter.ui import theme
        f400 = theme.font(10, 400)
        f500 = theme.font(10, 500)
        f700 = theme.font(10, 700)
        self.assertEqual(f400.weight().value, 400)
        self.assertEqual(f500.weight().value, 400)  # 不允许 500 触发合成粗体
        self.assertEqual(f700.weight().value, 700)
        if os.name == "nt":
            self.assertEqual(theme.FONT_STACK[0], "Microsoft YaHei UI")
        icon = theme.tabler_icon("sparkles", theme.ACCENT, 18)
        self.assertFalse(icon.isNull())
        self.assertFalse(icon.pixmap(36, 36).isNull())
        qss = theme.build_stylesheet()
        self.assertNotIn("font-family:", qss)
        self.assertNotIn("font-weight: 500", qss)
        self.assertNotIn("font-weight: 600", qss)
        self.assertIn("QLabel#navSection", qss)

    def test_risk_banner_and_settings_scale(self):
        from music_sorter.app import AppState
        from music_sorter.ui.main_window import MainWindow
        from music_sorter.ui.widgets import RiskBanner
        b = RiskBanner()
        b.set_risk({"active": True, "remaining_hours": 5.2, "reason": "检测到当前设备环境异常"}, "netease")
        self.assertFalse(b.isHidden())
        self.assertIn("5.2", b.label.text())
        self.assertIn("环境异常", b.label.text())
        b.set_risk({"active": False}, "netease")
        self.assertTrue(b.isHidden())
        with tempfile.TemporaryDirectory() as tmp:
            state = AppState(Path(tmp))
            win = MainWindow(state)
            win.show_page("settings")
            self.app.processEvents()
            sp = win.pages["settings"]
            idx = sp.ui_scale_combo.findData("1.25")
            self.assertGreaterEqual(idx, 0)
            sp.ui_scale_combo.setCurrentIndex(idx)
            self.app.processEvents()
            cfg = json.loads((Path(tmp) / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(cfg["ui"]["scale"], "1.25")
            self.assertIn("下次重启", sp.ui_scale_status.text())
            win.close()
            self.app.processEvents()

    def test_netease_login_page_wording_and_web_login_helpers(self):
        from PySide6.QtCore import QUrl
        from music_sorter.app import AppState
        from music_sorter.ui.main_window import MainWindow
        from music_sorter.ui.netease_web_login import cookie_domain_allowed, is_allowed_netease_url
        self.assertTrue(cookie_domain_allowed("music.163.com"))
        self.assertTrue(cookie_domain_allowed(".163.com"))
        self.assertFalse(cookie_domain_allowed("evil163.com"))
        self.assertTrue(is_allowed_netease_url(QUrl("https://music.163.com/#/login")))
        self.assertFalse(is_allowed_netease_url(QUrl("https://example.com/")))
        with tempfile.TemporaryDirectory() as tmp:
            state = AppState(Path(tmp))
            # 模拟旧的接口二维码文件遗留：未点击备用二维码登录时不应展示。
            npath = state.paths("netease")["dir"]; npath.mkdir(parents=True, exist_ok=True)
            from PySide6.QtGui import QPixmap
            pm = QPixmap(20, 20); pm.fill(); pm.save(str(npath / "login_qr.png"))
            win = MainWindow(state)
            win._on_platform_changed("netease")
            self.app.processEvents()
            w = win.wizard
            self.assertIn("官方网页登录", w.login_btn.text())
            self.assertFalse(w.qr_login_btn.isHidden())
            self.assertFalse(w.cookie_import_btn.isHidden())
            self.assertFalse(w.login_btn.isHidden())
            self.assertTrue(w.qr_label.pixmap() is None or w.qr_label.pixmap().isNull())
            self.assertIn("官方网页", w.qr_label.text())
            win.close()
            self.app.processEvents()

    def test_ui_scale_config_sets_env_and_ui_diag_format(self):
        from music_sorter.ui import entry
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "config.json").write_text(json.dumps({"ui": {"scale": "1.5"}}), encoding="utf-8")
            old = os.environ.pop("QT_SCALE_FACTOR", None)
            try:
                entry._apply_scale_from_config(Path(tmp))
                self.assertEqual(os.environ.get("QT_SCALE_FACTOR"), "1.5")
                (Path(tmp) / "config.json").write_text(json.dumps({"ui": {"scale": "auto"}}), encoding="utf-8")
                os.environ.pop("QT_SCALE_FACTOR", None)
                entry._apply_scale_from_config(Path(tmp))
                self.assertNotIn("QT_SCALE_FACTOR", os.environ)
            finally:
                if old is not None:
                    os.environ["QT_SCALE_FACTOR"] = old
                else:
                    os.environ.pop("QT_SCALE_FACTOR", None)
        text = entry._ui_diag_text(self.app)
        self.assertIn("dpr=", text)
        self.assertIn("theme.font(10)->family=", text)


if __name__ == "__main__":
    unittest.main()