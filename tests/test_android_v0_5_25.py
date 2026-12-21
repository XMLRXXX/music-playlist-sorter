"""Android 0.5.25 回归：去掉 24 小时本地风控锁，去核对/同步不再被旧冷却拦截。"""
from __future__ import annotations

import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WWW = ROOT / "android" / "app" / "src" / "main" / "assets" / "www"
JAVA = ROOT / "android" / "app" / "src" / "main" / "java" / "com" / "xmlrxxx" / "musicsorter"
MANIFEST = ROOT / "android" / "app" / "src" / "main" / "AndroidManifest.xml"


class RiskCooldownFixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (WWW / "app.js").read_text(encoding="utf-8")
        cls.webjs = (WWW / "like-web.js").read_text(encoding="utf-8")
        cls.netease = (JAVA / "NeteaseClient.java").read_text(encoding="utf-8")
        cls.main = (JAVA / "MainActivity.java").read_text(encoding="utf-8")
        cls.manifest = MANIFEST.read_text(encoding="utf-8")

    def test_version_bumped(self):
        # 0.5.26 起继续递增；此处只确认不早于 0.5.25 的版本基线
        self.assertRegex(self.manifest, r'android:versionCode="(50|[5-9]\d+)"')
        self.assertNotIn('android:versionName="0.5.24"', self.manifest)
        self.assertNotIn("const APP_VERSION = '0.5.25';", self.js)

    def test_no_persistent_24h_cooldown_anywhere(self):
        for src, name in [(self.netease, "NeteaseClient"), (self.main, "MainActivity"), (self.js, "app.js")]:
            self.assertNotIn("已暂停操作 24 小时", src, name)
            self.assertNotIn("24 小时内暂停写入", src, name)
            self.assertNotIn("暂停 24 小时", src, name)
        self.assertNotIn('putLong("risk_until"', self.netease)
        self.assertNotIn("checkRiskCooldown", self.netease)
        self.assertNotIn("recordRiskFromRemote", self.netease)
        self.assertNotIn("recordRiskFromRemote", self.main)

    def test_legacy_cooldown_cleared_on_start(self):
        # 构造器一启动就删掉旧版写入的 risk_until / risk_reason，避免 0.5.24 升级后仍被锁 1422 分钟
        ctor = self.netease[self.netease.index("public NeteaseClient(Context context)"):self.netease.index("// ---------------- Cookie ----------------")]
        self.assertIn('remove("risk_until")', ctor)
        self.assertIn('remove("risk_reason")', ctor)

    def test_risk_error_is_short_not_24h_lock(self):
        body = self.netease[self.netease.index("private NeteaseException riskError("):self.netease.index("private static boolean isDigits(")]
        self.assertIn("本次操作已中止，稍后可直接重试", body)
        self.assertNotIn("putLong", body)
        self.assertIn('remove("risk_until")', body)

    def test_sync_and_playlist_read_not_blocked_by_cooldown(self):
        # 只读的同步 / 歌单详情 / 转移核对兜底不再调用任何本地冷却拦截
        for marker in ["public JSONObject fetchLibrary(", "public JSONObject fetchPlaylistRows("]:
            start = self.netease.index(marker)
            sig_end = self.netease.index("{", start)
            method_tail = self.netease[sig_end:sig_end + 500]
            self.assertNotIn("checkRiskCooldown", method_tail, marker)
            self.assertNotIn("风控冷却", method_tail, marker)
        self.assertNotIn("风控冷却中", self.netease)

    def test_write_ui_copy_matches_new_behavior(self):
        self.assertIn("触发网易云风控会立即中止当前写入，稍后可直接重试。", self.js)
        self.assertIn("本次写入已停止，稍后可直接重试。", self.js)
        self.assertNotIn("24 小时", self.js)
        self.assertIn("本次操作已中止，稍后可直接重试", self.main)

    def test_webview_read_uses_logged_in_official_session(self):
        # 只读同步/歌单详情优先走隐藏 WebView 的官方网页会话，原生 HTTP 只做兜底
        self.assertIn("public String exportCookieHeader()", self.netease)
        self.assertIn("syncNeteaseCookiesToWebView()", self.main)
        self.assertIn("startNeteaseReadWebTask(\"library\", new JSONObject())", self.main)
        self.assertIn("startNeteaseReadWebTask(\"playlist\", job)", self.main)
        self.assertIn('w.addJavascriptInterface(new NeteaseReadBridge(), "MSReadBridge")', self.main)
        self.assertIn("window.msRunNeteaseLibraryRead({});void 0;", self.main)
        self.assertIn("window.msRunNeteasePlaylistRead(", self.main)
        self.assertIn("window.msRunNeteaseLibraryRead", self.webjs)
        self.assertIn("window.msRunNeteasePlaylistRead", self.webjs)
        self.assertIn("weapiFetch('user/playlist'", self.webjs)
        self.assertIn("weapiFetch('v6/playlist/detail'", self.webjs)
        self.assertIn("weapiFetch('v3/song/detail'", self.webjs)
        self.assertIn("weapiFetch('nuser/account/get'", self.webjs)
        # 网页环境加载失败/不可用时才退回原生，不用 24 小时锁
        self.assertIn("new Thread(() -> runNeteaseSync()", self.main)
        self.assertIn("new Thread(() -> runNeteaseAction(payload", self.main)

    def test_js_syntax(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        for name in ["app.js", "like-web.js", "transfer-core.js", "playlist-cache.js"]:
            proc = subprocess.run([node, "--check", str(WWW / name)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
            self.assertEqual(proc.returncode, 0, name + ": " + proc.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
