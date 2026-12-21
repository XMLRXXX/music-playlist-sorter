"""Android 0.5.24 回归：官方歌单链接导入 + 导入后缺失歌曲核对。"""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WWW = ROOT / "android" / "app" / "src" / "main" / "assets" / "www"
JAVA = ROOT / "android" / "app" / "src" / "main" / "java" / "com" / "xmlrxxx" / "musicsorter"
MANIFEST = ROOT / "android" / "app" / "src" / "main" / "AndroidManifest.xml"


class TransferLinkFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (WWW / "app.js").read_text(encoding="utf-8")
        # 0.5.27 起搬家纯算法拆到 transfer-core.js，源码断言合并检查
        cls.js += "\n" + (WWW / "transfer-core.js").read_text(encoding="utf-8")
        cls.css = (WWW / "style.css").read_text(encoding="utf-8")
        cls.main = (JAVA / "MainActivity.java").read_text(encoding="utf-8")
        cls.manifest = MANIFEST.read_text(encoding="utf-8")

    def test_version_bumped(self):
        # 0.5.25 起继续递增；此处只确认不早于 0.5.24 的版本基线
        self.assertRegex(self.manifest, r'android:versionCode="(49|[5-9]\d+)"')
        self.assertNotIn('android:versionName="0.5.23"', self.manifest)
        self.assertNotIn("const APP_VERSION = '0.5.24';", self.js)

    def test_official_link_formats(self):
        self.assertIn("https://y.qq.com/n/ryqq/playlist/", self.js)
        self.assertIn("https://music.163.com/playlist?id=", self.js)
        self.assertIn("function transferOfficialLink", self.js)
        self.assertIn("userid=", self.js)

    def test_link_ready_flow_actions(self):
        for key in [
            "createTransferLink", "copyTransferLink", "copyTransferSongText",
            "copyAndOpenTransferTarget", "beginTransferAudit", "afterTransferTargetSync",
            "compareTransferSelected", "diffTransferTracks", "finishTransferAudit",
            "transfer-copy-link", "transfer-copy-text", "transfer-open-target",
            "transfer-audit", "transfer-compare", "transfer-target-pick",
            "transfer-back-ready", "transfer-abandon",
        ]:
            self.assertIn(key, self.js, key)
        self.assertIn("官方歌单链接", self.js)
        self.assertIn("复制歌单文本", self.js)
        self.assertIn("导入外部歌单", self.js)
        self.assertIn("我已完成导入，去核对", self.js)

    def test_missing_songs_shown_separately_and_persisted(self):
        for key in [
            "目标平台缺失的歌曲", "可能无版权或未被官方匹配到",
            "transfer-missing-card", "transfer-missing-row",
            "transfer-copy-missing", "transfer-export-missing",
            "lastTransferAudit", "pendingTransferLink",
            "transfer-view-last", "上次核对",
        ]:
            self.assertIn(key, self.js, key)
        # 保存与加载都会保留待核对任务和上次核对结果
        self.assertIn("pendingTransferLink: state.pendingTransferLink || null", self.js)
        self.assertIn("lastTransferAudit: state.lastTransferAudit || null", self.js)
        self.assertIn("pendingTransferLink: normalizePendingTransferLink(data.pendingTransferLink)", self.js)
        self.assertIn("lastTransferAudit: normalizeTransferAudit(data.lastTransferAudit)", self.js)

    def test_newly_imported_playlist_detection(self):
        self.assertIn("baselineIds", self.js)
        self.assertIn("isNew", self.js)
        self.assertIn("新出现", self.js)
        self.assertIn("同名", self.js)
        self.assertIn("transferFindRawPlaylist", self.js)

    def test_css_new_cards_present(self):
        for cls in [
            ".transfer-link-box", ".transfer-missing-card", ".transfer-missing-row",
            ".transfer-last-audit", ".transfer-link-actions", ".transfer-success",
        ]:
            self.assertIn(cls, self.css, cls)

    def test_native_copy_and_open_app_bridge(self):
        self.assertIn("import android.content.ClipData;", self.main)
        self.assertIn("import android.content.ClipboardManager;", self.main)
        self.assertIn("public void copyText(final String text)", self.main)
        self.assertIn("ClipData.newPlainText", self.main)
        self.assertIn("public void openApp(final String platform)", self.main)
        self.assertIn("com.tencent.qqmusic", self.main)
        self.assertIn("com.netease.cloudmusic", self.main)
        self.assertIn('<package android:name="com.tencent.qqmusic" />', self.manifest)
        self.assertIn('<package android:name="com.netease.cloudmusic" />', self.manifest)
        self.assertIn("window.__onAppOpen", self.js)

    def test_js_syntax(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        proc = subprocess.run([node, "--check", str(WWW / "app.js")], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])


class TransferDiffLogicTests(unittest.TestCase):
    """直接执行 app.js 里的纯匹配函数，验证缺失歌曲判定。"""

    @classmethod
    def setUpClass(cls):
        cls.pure_js = (WWW / "transfer-core.js").read_text(encoding="utf-8")

    def _run(self, source, target):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        script = self.pure_js + "\nconst api = (typeof MSTransferCore !== 'undefined') ? MSTransferCore : globalThis.MSTransferCore;\nconst out = api.diffTracks(" + json.dumps(source) + ", " + json.dumps(target) + ");\nconsole.log(JSON.stringify(out));\n"
        proc = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_alias_live_version_and_missing(self):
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
        ]
        out = self._run(source, target)
        self.assertEqual(out["sourceTotal"], 4)
        self.assertEqual(out["targetTotal"], 3)
        self.assertEqual(out["matched"], 3)
        self.assertEqual([x["title"] for x in out["missing"]], ["不存在的歌"])
        self.assertEqual(out["extraCount"], 0)

    def test_same_title_different_artist_is_not_matched(self):
        source = [{"title": "晴天", "artist": "周杰伦"}]
        target = [{"title": "晴天", "artist": "某翻唱"}]
        out = self._run(source, target)
        self.assertEqual(out["matched"], 0)
        self.assertEqual(len(out["missing"]), 1)

    def test_extra_target_song_reported(self):
        source = [{"title": "稻香", "artist": "周杰伦"}]
        target = [
            {"title": "稻香", "artist": "周杰伦"},
            {"title": "夜曲", "artist": "周杰伦"},
        ]
        out = self._run(source, target)
        self.assertEqual(out["matched"], 1)
        self.assertEqual(out["missing"], [])
        self.assertEqual(out["extraCount"], 1)


if __name__ == "__main__":
    unittest.main()
