"""Android 0.5.34：歌手信息页、列表字母封面比例与配色、播放页爱心修边。"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WWW = ROOT / "android/app/src/main/assets/www"


class AndroidV0534Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (WWW / "app.js").read_text(encoding="utf-8")
        cls.css = (WWW / "style.css").read_text(encoding="utf-8")
        cls.index = (WWW / "index.html").read_text(encoding="utf-8")
        cls.manifest = (ROOT / "android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")

    def test_version_and_docs_link(self):
        code = int(re.search(r'android:versionCode="(\d+)"', self.manifest).group(1))
        version = re.search(r'android:versionName="([^"]+)"', self.manifest).group(1)
        self.assertGreaterEqual(code, 59)
        self.assertGreaterEqual(tuple(int(x) for x in version.split(".")), (0, 5, 34))
        self.assertIn(f"const APP_VERSION = '{version}';", self.js)
        self.assertRegex(self.js, r"const DESKTOP_VERSION = '\d+\.\d+\.\d+';")
        self.assertIn(f"MusicSorter-Android-v{version}.apk", (ROOT / "README.md").read_text(encoding="utf-8"))
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("## Android 手机版 0.5.34", changelog)
        self.assertLess(changelog.index("## Android 手机版 0.5.34"), changelog.index("## Android 手机版 0.5.33"))
        self.assertIn("test_android_v0_5_34.py", (ROOT / "docs/DEV.md").read_text(encoding="utf-8"))

    def test_list_letter_covers_are_smaller_lighter_and_non_repeating(self):
        # 44px → 30px（68.2%），歌单轨迹 40px → 28px（70%）
        m = re.search(r"\.song-cover-list \{ width: (\d+)px; height: (\d+)px; border-radius: (\d+)px; \}", self.css)
        self.assertIsNotNone(m)
        self.assertEqual(int(m.group(1)), int(m.group(2)))
        self.assertGreaterEqual(int(m.group(1)) / 44, 0.66)
        self.assertLessEqual(int(m.group(1)) / 44, 0.70)
        self.assertIn(".song-cover-track { width: 28px; height: 28px; border-radius: 8px; }", self.css)
        self.assertIn(".song-row + .song-row::before { left: 52px; }", self.css)
        # 固定 12 组浅色系，按列表位置轮换，相邻行不撞色
        self.assertIn("const SONG_COVER_PALETTE = [", self.js)
        block = self.js[self.js.index("const SONG_COVER_PALETTE = ["):self.js.index("function songCoverPalette")]
        self.assertEqual(len(re.findall(r"\[\d+, \d+\]", block)), 12)
        self.assertIn("i = Math.abs(Math.floor(index)) % SONG_COVER_PALETTE.length;", self.js)
        self.assertIn("songRowHtml(rows[i], i)", self.js)
        self.assertIn("songRowHtml(row, index)", self.js)
        self.assertIn("playlistTrackRowHtml(rows[i], editable, i)", self.js)
        self.assertIn("playlistTrackRowHtml(t, editable, i)", self.js)
        # 浅色渐变 + 深色字；覆盖尾部旧版深色规则
        self.assertIn("hsl(var(--sc-h, 214), 64%, 76%), hsl(var(--sc-h2, 268), 60%, 66%)", self.css)
        self.assertIn("color: hsl(var(--sc-h, 214), 52%, 26%);", self.css)
        self.assertNotIn("hsl(var(--sc-h, 214), 68%, 34%)", self.css)

    def test_heart_icon_and_liked_ring_are_clean(self):
        # 旧路径底部会形成小凸起；新路径左右对称、圆滑收尖
        self.assertNotIn("s-7.2-4.3-9-8.1", self.js)
        self.assertIn('M12 20.2C10.7 19 4 14 4 8.8', self.js)
        self.assertIn(".fp-heart.liked { color: #FF3B5C; background: rgba(255, 59, 92, 0.16); border: 1.5px solid rgba(255, 104, 128, 0.62);", self.css)
        self.assertIn(".fp-heart.liked svg { fill: currentColor; stroke: currentColor; stroke-width: 1.35; stroke-linejoin: round; }", self.css)
        self.assertIn(".fp-heart:active { transform: scale(0.88); }", self.css)

    def test_artist_entry_and_page(self):
        self.assertIn('<div id="artist-root"></div>', self.index)
        # 播放页与歌词页两处歌手名都是可点击入口
        self.assertEqual(self.js.count('data-action="player-artist-open"'), 2)
        self.assertIn('<button class="fp-artist" type="button" data-action="player-artist-open"', self.js)
        self.assertIn('<button class="fp-lyrics-artist" type="button" data-action="player-artist-open"', self.js)
        for marker in [
            "function artistNameParts(", "function trackMatchesArtist(", "function artistLocalTracksFor(",
            "function artistLocalAlbumsFor(", "function artistPageHtml(", "function openArtistPage(",
            "function closeArtistPage(", "function playArtistAll(", "function playArtistTrack(",
            "function refreshArtistHeroCover(", "function refreshArtistTrackResults(",
            'data-action="artist-play-all"', 'data-action="artist-shuffle"',
            'data-action="artist-tab"', 'data-action="artist-track-play"',
            'data-action="artist-album-open"', 'id="artist-search-input"',
        ]:
            self.assertIn(marker, self.js)
        # 返回键先关歌手页，再关播放页；全屏播放器关闭时会带走歌手页
        back = self.js[self.js.index("window.__handleBack"):]
        self.assertLess(back.index("if (artistView.open) { closeArtistPage(); return true; }"), back.index("if (player.fullOpen) { closeFullPlayer(); return true; }"))
        self.assertIn("if (artistView.open) closeArtistPage(true);", self.js)
        # 歌手页是独立模态：焦点与 inert 管理要识别 #artist-root，避免点击被遮挡
        self.assertIn("const artistPage = qs('#artist-root .artist-page');", self.js)
        self.assertIn("if (artistPage) return qs('#artist-root');", self.js)
        self.assertIn("const artistRootEl = qs('#artist-root');", self.js)
        self.assertIn("root.innerHTML = artistPageHtml();", self.js)
        self.assertIn("    syncModalA11y();", self.js)
        # 样式：全屏覆盖层、44px 返回与标签触控、安全区滚动
        for snippet in [
            ".artist-page {\n  position: fixed; inset: 0; z-index: 95;",
            ".artist-icon-btn {\n  width: 44px; height: 44px; border-radius: 50%;",
            ".artist-play-btn, .artist-shuffle-btn {\n  min-height: 48px;",
            ".artist-tab {\n  position: relative; height: 44px;",
            ".artist-track {\n  width: 100%; min-height: 60px;",
            "padding: 12px 0 calc(var(--safe-bottom) + 26px);",
        ]:
            self.assertIn(snippet, self.css)
        self.assertEqual(self.css.count("{"), self.css.count("}"), "style.css 花括号不平衡")


if __name__ == "__main__":
    unittest.main()