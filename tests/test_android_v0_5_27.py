"""Android 0.5.27 回归：存储兜底/完整备份、歌单详情虚拟滚动、列表优先同步与缓存、复用 WebView、版本与模块拆分。"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WWW = ROOT / "android" / "app" / "src" / "main" / "assets" / "www"
JAVA = ROOT / "android" / "app" / "src" / "main" / "java" / "com" / "xmlrxxx" / "musicsorter"
MANIFEST = ROOT / "android" / "app" / "src" / "main" / "AndroidManifest.xml"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class AndroidV0527Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = read(WWW / "app.js")
        cls.css = read(WWW / "style.css")
        cls.index = read(WWW / "index.html")
        cls.like_web = read(WWW / "like-web.js")
        cls.transfer_core = read(WWW / "transfer-core.js")
        cls.playlist_cache = read(WWW / "playlist-cache.js")
        cls.main = read(JAVA / "MainActivity.java")
        cls.manifest = read(MANIFEST)

    def test_version_and_docs_no_drift(self):
        # 版本断言只要求不早于 0.5.27；当前版本由最新版本测试负责。
        code = int(re.search(r'android:versionCode="(\d+)"', self.manifest).group(1))
        self.assertGreaterEqual(code, 52)
        ver = tuple(int(x) for x in re.search(r'android:versionName="([^"]+)"', self.manifest).group(1).split('.'))
        self.assertGreaterEqual(ver, (0, 5, 27))
        app_ver = re.search(r"const APP_VERSION = '([^']+)';", self.js).group(1)
        self.assertEqual(app_ver, re.search(r'android:versionName="([^"]+)"', self.manifest).group(1))
        desktop_match = re.search(r"const DESKTOP_VERSION = '([^']+)';", self.js)
        self.assertIsNotNone(desktop_match)
        desktop_ver = desktop_match.group(1)
        self.assertGreaterEqual(tuple(int(x) for x in desktop_ver.split(".")), (2, 6, 0))
        self.assertNotIn("桌面端 v2.4.3", self.js)
        self.assertIn("桌面端 v' + DESKTOP_VERSION", self.js)
        init_py = read(ROOT / "src" / "music_sorter" / "__init__.py")
        pyproject = read(ROOT / "pyproject.toml")
        self.assertIn(f'__version__ = "{desktop_ver}"', init_py)
        self.assertIn(f'version = "{desktop_ver}"', pyproject)
        changelog = read(ROOT / "CHANGELOG.md")
        dev = read(ROOT / "docs" / "DEV.md")
        self.assertIn("## Android 手机版 0.5.27", changelog)
        self.assertIn("## Windows 桌面版 2.6.0", changelog)
        for needle in ["transfer.py", "transfer_dialog.py", "transfer-core.js", "playlist-cache.js", "tests/test_android_ui_smoke.py"]:
            self.assertIn(needle, dev)

    def test_boot_state_declarations_before_load_state(self):
        # loadState() 启动时可能立刻调用 saveState() 与搬家模块规范化函数；相关常量必须先初始化。
        boot = self.js.index("let state = loadState();")
        for needle in ["let storageLastError = '';", "const TransferCore = window.MSTransferCore || {};", "const PlaylistCache = window.MSPlaylistCache || null;"]:
            self.assertIn(needle, self.js)
            self.assertLess(self.js.index(needle), boot, needle)

    def test_local_storage_fallback_and_full_backup(self):
        self.assertIn("const BACKUP_VERSION = 2;", self.js)
        self.assertIn("const SNAPSHOT_LIMIT = 3;", self.js)
        save_start = self.js.index("function saveState() {")
        save_end = self.js.index("function storageUsageText()", save_start)
        save_body = self.js[save_start:save_end]
        self.assertIn("localStorage.setItem(STORAGE_KEY", save_body)
        self.assertIn("slimProfiles", save_body)
        self.assertIn("snapshots: []", save_body)
        self.assertIn("本地存储空间不足，刚才的修改未保存", save_body)
        self.assertIn("已清理旧快照以保存当前修改", save_body)
        self.assertIn("function exportPayload()", self.js)
        self.assertIn("backup_version: BACKUP_VERSION", self.js)
        self.assertIn("function normalizeFullBackup", self.js)
        self.assertIn("function applyFullBackup", self.js)
        self.assertIn("function normalizeFullBackup", self.js)
        self.assertIn("导入备份或桌面端数据", self.js)
        self.assertIn("导出完整备份", self.js)
        # 完整备份不把登录凭证写进文件；恢复时保留本机登录 meta
        exp_start = self.js.index("function exportPayload()")
        exp_end = self.js.index("function normalizeFullBackup", exp_start)
        exp_body = self.js[exp_start:exp_end]
        self.assertNotIn("password", exp_body.lower())
        self.assertNotIn("cookie", exp_body.lower())

    def test_playlist_detail_virtual_scroll_and_local_updates(self):
        self.assertIn("const PL_DETAIL_VIRTUAL_MIN = 120;", self.js)
        self.assertIn("const PL_DETAIL_VIRTUAL_ROW_H = 60;", self.js)
        self.assertIn("function refreshPlaylistDetailVirtual()", self.js)
        self.assertIn("function schedulePlaylistDetailVirtual()", self.js)
        self.assertIn('id="pl-detail-vlist"', self.js)
        self.assertIn("if (ui.tab === 'playlists' && ui.playlistSel) refreshPlaylistDetailVirtual();", self.js)
        self.assertIn(".pl-detail-vlist-inner", self.css)
        self.assertIn(".pl-detail-vlist .pl-track-row { height: 60px;", self.css)
        # 全选 / 取消选择不再整页 render()
        pa_start = self.js.index("function playlistSelectAll() {")
        pa_end = self.js.index("// ── 应用内播放", pa_start)
        pa_body = self.js[pa_start:pa_end]
        self.assertIn("syncPlaylistTrackSelectionDom();", pa_body)
        self.assertNotIn("render();", pa_body)
        # 喜欢页筛选 / 清空搜索走局部刷新
        self.assertIn("function refreshLikesResultsLocal()", self.js)
        flt = self.js.index("case 'filter':")
        self.assertIn("refreshLikesResultsLocal();", self.js[flt:flt + 260])
        self.assertNotIn("render();", self.js[flt:flt + 260])

    def test_netease_sync_list_first(self):
        lib_start = self.like_web.index("window.msRunNeteaseLibraryRead = async function")
        lib_end = self.like_web.index("window.msRunNeteasePlaylistRead", lib_start)
        lib_body = self.like_web[lib_start:lib_end]
        self.assertEqual(lib_body.count("readPlaylistDetail("), 1)
        self.assertIn("readPlaylistDetail(likedId)", lib_body)
        self.assertNotIn("正在读取歌单 ' + (pi + 1)", lib_body)
        self.assertIn("detailLoaded: false", lib_body)
        self.assertIn("detailLoaded: true", lib_body)
        self.assertIn("列表优先", lib_body)
        # 前端缓存合并委托给 playlist-cache.js
        self.assertIn("PlaylistCache.mergeListFirst", self.js)
        self.assertIn("PlaylistCache.cachedDetail", self.js)
        self.assertIn("PlaylistCache.withFetchedDetail", self.js)
        self.assertIn("已显示上次缓存", self.js)

    def test_reused_hidden_read_webview(self):
        self.assertIn("private boolean neteaseReadWebReady = false;", self.main)
        self.assertIn("private void releaseNeteaseReadWebTask()", self.main)
        self.assertIn("runNeteaseReadJs", self.main)
        self.assertIn("window.__msReadToken", self.main)
        self.assertIn('new NeteaseReadBridge(), "MSReadBridge"', self.main)
        finish_start = self.main.index("private void finishNeteaseReadWeb(")
        finish_end = self.main.index("private void startLikeWebAction(", finish_start)
        finish_body = self.main[finish_start:finish_end]
        self.assertIn("releaseNeteaseReadWebTask();", finish_body)
        self.assertNotIn("cleanupNeteaseReadWebView();", finish_body)
        start_body = self.main[self.main.index("private void startNeteaseReadWebTask("):finish_start]
        self.assertIn("neteaseReadWebStarted && neteaseReadWebReady", start_body)
        self.assertIn("复用已加载的隐藏 WebView", start_body)
        self.assertIn("w.loadUrl(\"https://music.163.com/\");", start_body)
        self.assertIn("__msToken", self.main)
        self.assertIn("__msToken", self.like_web)
        self.assertIn("cleanupNeteaseReadWebView();", self.main[self.main.index("protected void onDestroy()"):self.main.index("protected void onDestroy()") + 900])

    def test_frontend_modules_split_and_loaded(self):
        for name in ["transfer-core.js", "playlist-cache.js"]:
            self.assertIn(f'<script src="{name}"></script>', self.index)
        self.assertLess(self.index.index("transfer-core.js"), self.index.index("app.js"))
        self.assertLess(self.index.index("playlist-cache.js"), self.index.index("app.js"))
        self.assertIn("global.MSTransferCore", self.transfer_core)
        self.assertIn("global.MSPlaylistCache", self.playlist_cache)
        self.assertIn("window.MSTransferCore || {}", self.js)
        self.assertIn("window.MSPlaylistCache || null", self.js)

    def test_js_syntax(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        for name in ["app.js", "like-web.js", "transfer-core.js", "playlist-cache.js"]:
            proc = subprocess.run([node, "--check", str(WWW / name)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
            self.assertEqual(proc.returncode, 0, name + ": " + proc.stderr[-2000:])

    def test_playlist_cache_module_behavior_with_node(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        script = self.playlist_cache + r"""
const api = globalThis.MSPlaylistCache;
const prev = {
  id: '88', name: '通勤', count: 3,
  tracks: ['晴天|周杰伦', '夜曲|周杰伦'],
  trackIds: ['1', '2'],
  detailTracks: [
    {songId: '1', title: '晴天', artist: '周杰伦', album: '叶惠美', year: '2003'},
    {songId: '2', title: '夜曲', artist: '周杰伦', album: '十一月的萧邦', year: '2005'}
  ],
  detailFetchedAt: 1000,
  detailLoaded: true
};
const incoming = {id: '88', name: '通勤', count: 2, tracks: [], trackIds: [], detailLoaded: false};
const merged = api.mergeListFirst(incoming, prev, 2);
const fresh = api.isFresh(merged, 1000 + 60 * 1000);
const stale = api.isFresh(merged, 1000 + api.TTL_MS + 1);
const cd = api.cachedDetail(merged);
const target = {id: '88', name: '通勤', count: 2};
const fetched = api.withFetchedDetail(target, {name: '通勤', count: 2, tracks: [{songId: '1', title: '晴天', artist: '周杰伦', album: '叶惠美', year: '2003'}], trackIds: ['1']}, 5000);
const mismatch = api.mergeListFirst({id: '88', name: '通勤', count: 9}, prev, 9);
console.log(JSON.stringify({
  mergedTracks: merged.tracks, mergedIds: merged.trackIds, detailLen: merged.detailTracks.length,
  detailLoaded: merged.detailLoaded, fresh, stale, cdTracks: cd.tracks.length, cdIds: cd.trackIds,
  fetchedTracks: fetched.tracks.length, fetchedTs: target.detailFetchedAt,
  mismatchTs: mismatch.detailFetchedAt, mismatchKeepsDetail: mismatch.detailTracks.length
}));
"""
        proc = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(out["mergedTracks"], ["晴天|周杰伦", "夜曲|周杰伦"])
        self.assertEqual(out["mergedIds"], ["1", "2"])
        self.assertEqual(out["detailLen"], 2)
        self.assertTrue(out["detailLoaded"])
        self.assertTrue(out["fresh"])
        self.assertFalse(out["stale"])
        self.assertEqual(out["cdTracks"], 2)
        self.assertEqual(out["cdIds"], ["1", "2"])
        self.assertEqual(out["fetchedTracks"], 1)
        self.assertEqual(out["fetchedTs"], 5000)
        self.assertEqual(out["mismatchTs"], 0)
        self.assertEqual(out["mismatchKeepsDetail"], 2)

    def test_transfer_core_module_behavior_with_node(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        script = self.transfer_core + r"""
const api = globalThis.MSTransferCore;
const diff = api.diffTracks(
  [{title: '晴天', artist: '周杰伦'}, {title: '起风了', artist: '买辣椒也用券'}, {title: '缺失', artist: '某人'}],
  [{title: '晴天 (Live)', artist: '周杰伦'}, {title: '起风了 - 现场版', artist: '冯沁苑(买辣椒也用券)'}]
);
console.log(JSON.stringify({
  diff,
  qq: api.officialLink('qq', {id: '987'}),
  ne: api.officialLink('netease', {id: '123'}, '55'),
  dir: api.dirLabel('netease')
}));
"""
        proc = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(out["diff"]["matched"], 2)
        self.assertEqual([x["title"] for x in out["diff"]["missing"]], ["缺失"])
        self.assertEqual(out["qq"], "https://y.qq.com/n/ryqq/playlist/987")
        self.assertEqual(out["ne"], "https://music.163.com/playlist?id=123&userid=55")
        self.assertEqual(out["dir"], "网易云音乐 → QQ 音乐")


if __name__ == "__main__":
    unittest.main()
