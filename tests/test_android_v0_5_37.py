"""Android 0.5.37 / Windows 2.9.1：歌词页逐字进度、点击跳转、滚动跟随与加载状态。"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WWW = ROOT / "android/app/src/main/assets/www"
JAVA = ROOT / "android/app/src/main/java/com/xmlrxxx/musicsorter"


class AndroidV0537Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (WWW / "app.js").read_text(encoding="utf-8")
        cls.css = (WWW / "style.css").read_text(encoding="utf-8")
        cls.manifest = (ROOT / "android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
        cls.netease = (JAVA / "NeteaseClient.java").read_text(encoding="utf-8")
        cls.qq = (JAVA / "QqClient.java").read_text(encoding="utf-8")
        cls.qrc = (JAVA / "QrcDecoder.java").read_text(encoding="utf-8")

    def _markers(self, text: str, markers) -> None:
        for marker in markers:
            if marker not in text:
                self.fail(f"missing marker: {marker!r}")

    def test_version_chain_and_changelog(self):
        code = int(re.search(r'android:versionCode="(\d+)"', self.manifest).group(1))
        version = re.search(r'android:versionName="([^"]+)"', self.manifest).group(1)
        self.assertGreaterEqual(code, 62)
        self.assertGreaterEqual(tuple(int(x) for x in version.split(".")), (0, 5, 37))
        self.assertIn(f"const APP_VERSION = '{version}';", self.js)
        desktop_ver = re.search(r"const DESKTOP_VERSION = '([^']+)';", self.js).group(1)
        self.assertGreaterEqual(tuple(int(x) for x in desktop_ver.split(".")), (2, 9, 3))
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        pkg_init = (ROOT / "src/music_sorter/__init__.py").read_text(encoding="utf-8")
        py_ver = re.search(r'version = "([^"]+)"', pyproject).group(1)
        init_ver = re.search(r'__version__ = "([^"]+)"', pkg_init).group(1)
        self.assertEqual(py_ver, desktop_ver)
        self.assertEqual(init_ver, desktop_ver)
        self.assertIn(f"MusicSorter-Android-v{version}.apk", (ROOT / "README.md").read_text(encoding="utf-8"))
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        for header in ("## Android 手机版 0.5.38", "## Android 手机版 0.5.37", "## Android 手机版 0.5.36",
                       "## Windows 桌面版 2.9.3", "## Windows 桌面版 2.9.2",
                       "## Windows 桌面版 2.9.1", "## Windows 桌面版 2.9.0"):
            self.assertIn(header, changelog)
        self.assertLess(changelog.index("## Android 手机版 0.5.38"), changelog.index("## Android 手机版 0.5.37"))
        self.assertLess(changelog.index("## Windows 桌面版 2.9.3"), changelog.index("## Windows 桌面版 2.9.2"))
        self.assertLess(changelog.index("## Windows 桌面版 2.9.2"), changelog.index("## Windows 桌面版 2.9.1"))
        self.assertEqual(self.css.count("{"), self.css.count("}"), "style.css 花括号不平衡")

    def test_android_native_word_lyrics(self):
        # 网易云歌词接口索要逐字 YRC
        self._markers(self.netease, ['"wordLyric"', '"yv"', '"rv"', '"yrc"', "wordLyric"])
        # QQ 音乐请求并解密 QRC
        self._markers(self.qq, ['"wordLyric"', '"qrc"', "QrcDecoder.decrypt"])
        # QrcDecoder 移植定制 3DES + zlib 解压，无第三方依赖
        self._markers(self.qrc, ["class QrcDecoder", "static String decrypt", "Inflater"])
        self.assertNotIn("import org.bouncycastle", self.qrc)

    def test_frontend_word_lyrics_and_fallback(self):
        self._markers(self.js, [
            "function parseWordLyrics(raw)", "function parseLyrics(raw, wordRaw)",
            "const wordLines = parseWordLyrics(wordRaw);", "if (wordLines.length) return wordLines;",
            "return parseLrc(raw);", "LyricContent", "let src = String(raw || '').trim();",
            "if (lineStart <= 0 && lineDur <= 0) return;",
            "const wordLyric = res.wordLyric ? String(res.wordLyric) : '';",
            "wordLyricRaw: cached.wordLyric || ''", "metaError",
            "player.lyrics = parseLyrics(lyric, wordLyric);",
            # 逐字进度按字符占比计算，无逐字时按行起止时间线性回落
            "function lyricLineProgress(line, t)", "line.words && line.words.length", "filled / total",
        ])

    def test_lyric_click_seek_gestures_and_states(self):
        self._markers(self.js, [
            'data-action="lyric-seek"', "case 'lyric-seek':", "seekPlayerTo(Math.max(0, sec));",
            "player.lyricManual = false;", "syncLyricReturnBtn();",
            "function markLyricUserScroll()", "function resumeLyricFollow(smooth)",
            "player.lyricProgScrollUntil", "player.lyricUserScrollUntil",
            'data-action="lyric-return"', 'id="fp-lyric-return"',
            "function lyricStateHtml(kind, message)", "fp-lyrics-skeleton",
            'data-action="lyric-retry"', "case 'lyric-retry':",
            "function lyricIsGap(line, t, next)",
            "function pulseLyricGlow()", "fp-lyrics-pulse",
            "function ensureLyricProgressLoop()", "requestAnimationFrame(lyricProgressFrame)",
            "fpSuppressClickUntil", "fpDrag.axis",
        ])
        # 点击别的行时即使正在手动阅读也回到自动跟随并清掉返回按钮
        block = self.js.split("case 'lyric-seek': {", 1)[1].split("\n        break;", 1)[0]
        self.assertIn("player.lyricManual = false;", block)
        self.assertIn("stopLyricFollowTimer();", block)
        self.assertIn("seekPlayerTo(", block)
        self.assertIn("scrollFullPlayerLyrics(", block)

    def test_lyric_css_fixed_active_size_and_reduced_motion(self):
        self._markers(self.css, [
            ".fp-lyric-row {", "width: 100%; min-height: 44px;",
            "text-align: left;", "font-size: 16px;",
            ".fp-lyric-row.active {", "animation: fp-lyric-in 360ms",
            ".fp-lyric-row.active .fp-lyric-text {",
            "background-image: linear-gradient(90deg, var(--fp-lyric-active) 0%, var(--fp-lyric-active) var(--line-p, 0%), var(--fp-ink3) var(--line-p, 0%), var(--fp-ink3) 100%);",
            "-webkit-background-clip: text;", "background-clip: text;",
            ".fp-lyric-row.active.is-gap::after", "fp-lyric-breathe",
            ".fp-lyrics-pulse", "@keyframes fp-lyrics-pulse",
            ".fp-lyric-return {", "min-height: 44px;",
            ".fp-lyrics-skeleton", "@keyframes fp-lyric-shimmer",
            ".fp-lyric-retry", "prefers-reduced-motion: reduce",
        ])
        # 当前句不再因 active 切换字号造成行高抖动
        active_block = self.css.split(".fp-lyric-row.active {", 1)[1].split("}", 1)[0]
        self.assertNotIn("font-size", active_block)
        self.assertIn("transform: scale(1.035)", active_block)


if __name__ == "__main__":
    unittest.main()
