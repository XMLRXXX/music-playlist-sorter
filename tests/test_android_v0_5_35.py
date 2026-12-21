"""Android 0.5.35：在线歌手主页平台隔离、分页、曲目来源与歌词双色渐变漂移。"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WWW = ROOT / "android/app/src/main/assets/www"
JAVA = ROOT / "android/app/src/main/java/com/xmlrxxx/musicsorter"


class AndroidV0535Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (WWW / "app.js").read_text(encoding="utf-8")
        cls.css = (WWW / "style.css").read_text(encoding="utf-8")
        cls.manifest = (ROOT / "android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
        cls.qq = (JAVA / "QqClient.java").read_text(encoding="utf-8")
        cls.netease = (JAVA / "NeteaseClient.java").read_text(encoding="utf-8")
        cls.main = (JAVA / "MainActivity.java").read_text(encoding="utf-8")

    def test_version_changelog_and_balancing(self):
        code = int(re.search(r'android:versionCode="(\d+)"', self.manifest).group(1))
        version = re.search(r'android:versionName="([^"]+)"', self.manifest).group(1)
        self.assertGreaterEqual(code, 60)
        self.assertGreaterEqual(tuple(int(x) for x in version.split(".")), (0, 5, 35))
        self.assertIn(f"const APP_VERSION = '{version}';", self.js)
        self.assertRegex(self.js, r"const DESKTOP_VERSION = '\d+\.\d+\.\d+';")
        self.assertIn(f"MusicSorter-Android-v{version}.apk", (ROOT / "README.md").read_text(encoding="utf-8"))
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("## Android 手机版 0.5.35", changelog)
        self.assertLess(changelog.index("## Android 手机版 0.5.35"), changelog.index("## Android 手机版 0.5.34"))
        self.assertEqual(self.css.count("{"), self.css.count("}"), "style.css 花括号不平衡")

    def test_online_artist_page_is_platform_account_isolated(self):
        for marker in [
            "window.__onArtistData = function", "function artistCall(",
            "function artistLoadOnline(", "function artistLoadDetail(",
            "function artistLoadSongs(", "function artistLoadAlbums(",
            "function artistOpenAlbum(", "function artistLoadMore(",
            "function artistContextValid(", "function artistCacheKey(",
            "function artistApplyData(", "bridge.getArtistData(JSON.stringify(payload))",
            "artistView.platform !== platform", "artistView.account !== account",
            "it.sourcePlatform === platform", "cache: Object.create(null)",
            "artistView.cache = Object.create(null);", "artistView.nameMap = Object.create(null);",
            "(artistView.notice ? '<div class=\"artist-notice\">",
        ]:
            self.assertIn(marker, self.js)
        # 切平台/换账号都清空歌手缓存；旧页面请求作废
        self.assertGreaterEqual(self.js.count("artistView.nameMap = Object.create(null);"), 2)
        self.assertIn("if (artistView.open) closeArtistPage(true);", self.js)
        # 在线接口失败不回退到“借用另一平台”，只提供本地曲库入口
        self.assertIn("不会用其他平台资料代替", self.js)
        self.assertIn('data-action="artist-open-local"', self.js)
        # 热门/全部/专辑/曲目、搜索、加载更多、展开简介
        for action in ["artist-tab", "artist-play-all", "artist-shuffle", "artist-album-open",
                       "artist-album-back", "artist-load-more", "artist-desc-toggle", "artist-retry"]:
            self.assertIn(f'data-action="{action}"', self.js)
        self.assertIn("artistView.query = e.target.value || '';", self.js)
        # 原生桥为两端分别实现同一组歌手接口
        self.assertIn("public void getArtistData(final String payloadJson)", self.main)
        for method in ["searchArtists", "getArtistDetail", "getArtistSongs", "getArtistAlbums", "getAlbumSongs"]:
            self.assertIn(f"public JSONArray {method}(" if method == "searchArtists" else f"public JSONObject {method}(", self.qq)
            self.assertIn(f"public JSONArray {method}(" if method == "searchArtists" else f"public JSONObject {method}(", self.netease)
        self.assertIn('out.put("sourcePlatform", platform);', self.main)
        self.assertIn('out.put("hasMore"', self.qq)
        self.assertIn('out.put("hasMore"', self.netease)
        # 网易云需要登录态；QQ 接口也走登录态/浏览器会话，不借账号
        self.assertIn("requireCredential();", self.qq)
        self.assertIn("private void requireArtistLogin()", self.netease)
        self.assertIn("if (!hasSession()) throw new NeteaseException", self.netease)

    def test_lyrics_gradient_drifts_randomly_and_pauses_in_background(self):
        for marker in [
            "function fullPlayerPaletteStyle(track)", "function stepPaletteDrift()",
            "function schedulePaletteDrift(delay)", "function ensurePaletteDrift()",
            "function stopPaletteDrift()", "prefersReducedMotion()",
            "livePalette.h1", "livePalette.h2", "performance.now()",
            "8000 + Math.random() * 4000", "1500 + Math.random() * 1000",
            "curEl.style.setProperty('--fp-h1'", "curEl.style.setProperty('--fp-h2'",
            "document.addEventListener('visibilitychange'", "stopPaletteDrift();",
            "if (player.fullOpen) schedulePaletteDrift();", "fullPlayerPaletteStyle(cur)",
        ]:
            self.assertIn(marker, self.js)
        # 隐藏/关闭停止，回前台恢复；CSS 保留减少动态效果规则
        self.assertIn(".fp-full {\n  --fp-bg1:", self.css)
        self.assertIn("prefers-reduced-motion: reduce", self.css)
        self.assertIn("@keyframes fp-orb-a", self.css)
        self.assertIn("@keyframes fp-orb-b", self.css)

    def test_track_source_platform_and_errors(self):
        for marker in [
            "function trackPlatform(track)", "function platformLabelOf(platform)",
            "sourcePlatform: (platform === 'qq' || platform === 'netease') ? platform : trackPlatform(src)",
            "platform: trackPlatform(track)",
            "不会自动跨平台播放",
            "const curPlatform = trackPlatform(cur);",
            "if (curPlatform !== state.activePlatform) {",
            "const actionPlatform = (payload && (payload.platform === 'qq' || payload.platform === 'netease'))",
            "if (res.sourcePlatform && String(res.sourcePlatform) !== trackPlatform(player.current)) return;",
        ]:
            self.assertIn(marker, self.js)
        # 播放地址响应必须带 platform，元数据响应带 platform/sourcePlatform
        self.assertIn('out.put("platform", platform);', self.main)
        self.assertIn('out.put("sourcePlatform", platform);', self.main)
        self.assertIn("player.queue = queue;", self.js)


if __name__ == "__main__":
    unittest.main()
