"""v2.2.5 回归测试：QQ 音乐固定设备指纹、服务端注销与登录设备超限提示。"""
from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from music_sorter.providers.qq import QQProvider


class _FakeLoginApi:
    def __init__(self, check_error=None, logout_error=None):
        self.check_error = check_error
        self.logout_error = logout_error
        self.check_calls = 0
        self.logout_calls = 0

    async def get_qrcode(self, _qr_type):
        return SimpleNamespace(data=b"\x89PNG-qr")

    async def check_qrcode(self, _qr):
        self.check_calls += 1
        if self.check_error is not None:
            raise self.check_error
        raise AssertionError("测试里不应走到成功分支")

    async def logout(self, _cred):
        self.logout_calls += 1
        if self.logout_error is not None:
            raise self.logout_error


class _FakeClient:
    def __init__(self, login_api):
        self.login = login_api


class QQDeviceIdentityTest(unittest.TestCase):
    def test_device_file_is_persistent_under_qq_data_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = QQProvider(Path(tmp))
            self.assertFalse(p.device_path.exists())
            path1 = p._ensure_device_file()
            self.assertEqual(Path(path1), p.device_path)
            self.assertTrue(p.device_path.exists())
            first = json.loads(p.device_path.read_text(encoding="utf-8"))
            self.assertTrue(first.get("open_udid"))
            path2 = p._ensure_device_file()
            second = json.loads(p.device_path.read_text(encoding="utf-8"))
            self.assertEqual(path1, path2)
            self.assertEqual(first["open_udid"], second["open_udid"])
            self.assertEqual(first["imei"], second["imei"])

    def test_make_client_passes_device_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = QQProvider(Path(tmp))
            seen = {}

            def fake_client(credential=None, device_path=None):
                seen["credential"] = credential
                seen["device_path"] = device_path
                return SimpleNamespace()

            with patch("qqmusic_api.Client", side_effect=fake_client):
                p._make_client(credential="cred")
            self.assertEqual(seen["credential"], "cred")
            self.assertEqual(seen["device_path"], str(p.device_path))
            self.assertTrue(p.device_path.exists())

    def test_clear_login_calls_server_logout_and_removes_credential(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = QQProvider(Path(tmp))
            p.cred_path.write_text("{}", encoding="utf-8")
            login_api = _FakeLoginApi()
            with patch.object(p, "_load_credential", return_value=SimpleNamespace(musicid="1")), \
                 patch.object(p, "_make_client", return_value=_FakeClient(login_api)):
                p.clear_login()
            self.assertEqual(login_api.logout_calls, 1)
            self.assertFalse(p.cred_path.exists())
            self.assertFalse(p.has_session())
            self.assertEqual(p.login_state()["status"], "idle")

    def test_clear_login_still_removes_credential_when_server_logout_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = QQProvider(Path(tmp))
            p.cred_path.write_text("{}", encoding="utf-8")
            login_api = _FakeLoginApi(logout_error=RuntimeError("network down"))
            with patch.object(p, "_load_credential", return_value=SimpleNamespace(musicid="1")), \
                 patch.object(p, "_make_client", return_value=_FakeClient(login_api)):
                p.clear_login()
            self.assertEqual(login_api.logout_calls, 1)
            self.assertFalse(p.cred_path.exists())

    def test_login_device_limit_stops_polling_with_actionable_message(self):
        from qqmusic_api.core import LoginDeviceLimitError

        with tempfile.TemporaryDirectory() as tmp:
            p = QQProvider(Path(tmp))
            login_api = _FakeLoginApi(check_error=LoginDeviceLimitError(code=20279))
            with patch.object(p, "_make_client", return_value=_FakeClient(login_api)):
                asyncio.run(p._login_loop())
            st = p.login_state()
            self.assertEqual(st["status"], "device_limit")
            self.assertIn("登录设备已达上限", st["message"])
            self.assertIn("设备管理", st["message"])
            self.assertEqual(login_api.check_calls, 1)

    def test_login_device_limit_error_is_terminal_login_error(self):
        from qqmusic_api.core import LoginDeviceLimitError, LoginError

        e = LoginDeviceLimitError(code=20279)
        self.assertIsInstance(e, LoginError)
        self.assertEqual(e.code, 20279)


if __name__ == "__main__":
    unittest.main()