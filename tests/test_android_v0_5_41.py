"""Android 0.5.41：歌词页移除动态背景并修复时间条跳转时闪烁。"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WWW = ROOT / "android/app/src/main/assets/www"


class AndroidV0541StaticLyricsBgTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (WWW / "app.js").read_text(encoding="utf-8")
        cls.css = (WWW / "style.css").read_text(encoding="utf-8")
        cls.manifest = (ROOT / "android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
        cls.changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        cls.readme = (ROOT / "README.md").read_text(encoding="utf-8")

    def test_version_chain(self):
        code = int(re.search(r'android:versionCode="(\d+)"', self.manifest).group(1))
        version = re.search(r'android:versionName="([^"]+)"', self.manifest).group(1)
        self.assertEqual(code, 66)
        self.assertEqual(version, "0.5.41")
        self.assertIn("const APP_VERSION = '0.5.41';", self.js)
        self.assertIn("## Android 手机版 0.5.41", self.changelog)
        self.assertIn("MusicSorter-Android-v0.5.41.apk", self.readme)
        self.assertEqual(self.css.count("{"), self.css.count("}"), "style.css 花括号不平衡")

    def test_dynamic_lyrics_background_removed(self):
        for marker in (
            ".fp-lyrics-ambient", ".fp-lyrics-blob", ".fp-lyrics-blob-a", ".fp-lyrics-blob-b", ".fp-lyrics-blob-c",
            "@keyframes fp-lyrics-blob", ".fp-lyrics-pulse", "@keyframes fp-lyrics-pulse", ".fp-lyric-scrolling",
        ):
            self.assertNotIn(marker, self.css)
        for marker in ("fp-lyrics-ambient", "fp-lyrics-blob", "fp-lyrics-pulse", "pulseLyricGlow", "fp-lyric-scrolling"):
            self.assertNotIn(marker, self.js)
        # 静态歌词页与静态全屏背景仍保留
        self.assertIn(".fp-lyrics-page { padding-top: 0; }", self.css)
        self.assertIn("radial-gradient(120% 62% at 50% -12%", self.css)
        self.assertIn('class="fp-page fp-lyrics-page" data-page="1"', self.js)

    def test_seek_scroll_stays_instant_without_masked_layer(self):
        block = self.js[self.js.index("  function scrollFullPlayerLyrics(idx, instant) {"):]
        block = block[:block.index("\n  }") + 4]
        self.assertIn("!!instant || !!player.seeking || prefersReducedMotion()", block)
        self.assertIn("behavior: instantScroll ? 'auto' : 'smooth'", block)
        lyric_block = self.js[self.js.index("  function updateFullPlayerLyric(force) {"):]
        lyric_block = lyric_block[:lyric_block.index("\n  }") + 4]
        self.assertIn("scrollFullPlayerLyrics(idx, !!force || !!player.seeking)", lyric_block)
        self.assertNotIn("pulseLyricGlow", lyric_block)
        scroll_css = self.css[self.css.index(".fp-lyrics-scroll {"):]
        scroll_css = scroll_css[:scroll_css.index("}")]
        self.assertIn("-webkit-mask-image: none", scroll_css)
        self.assertIn("mask-image: none", scroll_css)
        # 正常播放切行仍保留逐字进度与切行文字动画
        self.assertIn("lyricLastProgressAt", self.js)
        self.assertIn("animation: fp-lyric-in 360ms", self.css)


    def test_tab_switch_page_enter_does_not_fade_from_transparent(self):
        block = self.css[self.css.index("@keyframes page-in"):]
        block = block[:block.index("}") + 1]
        self.assertNotIn("opacity", block)
        self.assertIn("transform: translateY(4px)", block)
        self.assertIn("pageEl.classList.toggle('page-enter', enter);", self.js)

if __name__ == "__main__":
    unittest.main()
