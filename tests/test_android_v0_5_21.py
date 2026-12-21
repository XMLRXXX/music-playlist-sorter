"""Android 0.5.21 前端改动静态回归：音质胶囊、四模式与淡变、三 tab 与按钮精简。"""
from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WWW = ROOT / "android" / "app" / "src" / "main" / "assets" / "www"


class AndroidStaticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app_js = (WWW / "app.js").read_text(encoding="utf-8")
        cls.css = (WWW / "style.css").read_text(encoding="utf-8")
        cls.html = (WWW / "index.html").read_text(encoding="utf-8")

    def test_js_syntax(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        proc = subprocess.run([node, "--check", str(WWW / "app.js")],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])

    def test_quality_chip_matches_other_chips(self):
        import re
        m = re.search(r"\.fp-chip-quality\s*\{([^}]*)\}", self.css)
        self.assertIsNotNone(m)
        block = m.group(1)
        self.assertIn("height: auto", block)
        self.assertIn("padding: 4px 9px", block)
        self.assertIn("font-size: 11px", block)
        self.assertIn("inset: -7px -4px", self.css)
        # 小高度媒体查询不再把音质胶囊单独压回 30px
        for seg in re.findall(r"@media\s*\(max-height:600px\)\s*\{([\s\S]*?)\n\}", self.css):
            self.assertNotIn(".fp-chip-quality", seg)

    def test_four_play_modes_and_persistence(self):
        for token in ("PLAY_MODE_RANDOM", "PLAY_MODE_ORDER", "PLAY_MODE_SINGLE", "PLAY_MODE_LOOP",
                      "PLAY_MODE_LABELS", "PLAY_MODE_ICONS", "PLAY_MODE_DESCS",
                      "function normalizePlayMode", "function playModeLabel",
                      "function setPlayerPlayMode", "function finishQueueAtEnd",
                      "function replayCurrentWithFade", "function playModeSheetHtml",
                      "function openPlayModeSheet", "function selectPlayerPlayMode",
                      "open-play-mode-sheet", "select-play-mode"):
            self.assertIn(token, self.app_js)
        self.assertIn("playMode: normalizePlayMode(state.playMode)", self.app_js)
        self.assertIn("shuffle: normalizePlayMode(state.playMode) === PLAY_MODE_RANDOM", self.app_js)
        self.assertIn("data-action=\"open-play-mode-sheet\"", self.app_js)
        self.assertIn("fp-mode-btn", self.app_js)
        self.assertNotIn("id=\"fp-shuffle-btn\"", self.app_js)

    def test_fade_in_out_helpers_and_integration(self):
        for token in ("FADE_IN_MS = 220", "FADE_OUT_MS = 140", "FADE_TICK_MS = 16",
                      "function smoothstep", "function applyAudioFadeVolume",
                      "function cancelAudioFade", "function startAudioFade",
                      "function prepareAudioFadeIn", "function beginAudioFadeIn",
                      "function playAudioWithFadeIn", "function fadeOutAudioThen",
                      "function resetAudioFadeSilently", "function handlePlayRejection"):
            self.assertIn(token, self.app_js)
        # ended 统一走 playerNext(false)，顺序/循环/单曲/随机由模式决定
        idx = self.app_js.find("function setupAudioEvents")
        self.assertGreater(idx, 0)
        seg = self.app_js[idx:idx + 3500]
        self.assertIn("playerNext(false)", seg)
        self.assertNotIn("player.shuffle", seg)

    def test_three_tab_nav_and_topbar_cleanup(self):
        self.assertIn("function navGroupForTab", self.app_js)
        self.assertIn("[['wizard', 'sparkles', '整理'], ['library', 'playlist', '曲库'], ['profile', 'settings', '我的']]", self.app_js)
        for old in ("data-tab=\"taxonomy\"", "data-tab=\"settings\"", "data-tab=\"likes\"", "data-tab=\"playlists\""):
            self.assertNotIn(old, self.html)
        # 顶栏仅品牌 + 主题按钮，不再挂版本 tag 与“使用说明”按钮
        top = self.html[self.html.find('<header class="topbar">'):self.html.find('</header>')]
        self.assertIn("MusicSorter", top)
        self.assertIn("theme-quick-btn", top)
        self.assertNotIn("0.5.20", top)
        self.assertNotIn("使用说明", top)
        self.assertEqual(top.count("<button"), 1)
        # 使用说明移动到我的页
        self.assertIn("data-action=\"open-taxonomy\"", self.app_js)
        self.assertIn("曲库与分类", self.app_js)

    def test_library_likes_playlists_entries_are_consolidated(self):
        for token in ("function libraryHeaderHtml", "data-action=\"library-view\"",
                      "ui.libraryView", "function openLikesToolsSheet",
                      "open-likes-tools", "likes-tool-invalid", "likes-tool-reset",
                      "likes-tool-unliked", "function openPlaylistManageSheet",
                      "pl-manage-add", "pl-manage-rename", "pl-manage-refresh",
                      "pl-manage-delete", "data-action=\"page-back\""):
            self.assertIn(token, self.app_js)
        # 喜欢页不再铺三枚工具 chip
        self.assertNotIn("class=\"likes-tools\"", self.app_js)
        # 歌单详情操作区只保留“播放全部 + 歌单管理”
        idx = self.app_js.find("function renderPlaylistDetailHtml")
        self.assertGreater(idx, 0)
        seg = self.app_js[idx:idx + 5000]
        self.assertIn("播放全部", seg)
        self.assertIn("歌单管理", seg)
        self.assertNotIn("pl-action-refresh", seg)

    def test_mini_player_slimmed(self):
        self.assertIn("player-mini-progress", self.app_js)
        self.assertIn("id=\"player-mini-fill\"", self.app_js)
        self.assertIn(".player-mini-progress", self.css)
        idx = self.app_js.find("function renderPlayer(")
        self.assertGreater(idx, 0)
        end = self.app_js.find("function updatePlayerProgressDom", idx)
        seg = self.app_js[idx:end if end > idx else idx + 2500]
        # v0.5.28 起迷你栏恢复喜欢与下一首快捷按钮；仍不内嵌完整队列按钮和拖动进度条
        self.assertIn("player-mini-like", seg)
        self.assertIn("player-next", seg)
        self.assertNotIn("player-queue-btn", seg)
        self.assertNotIn("player-seek", seg)

    def test_dark_theme_styles_present_for_new_components(self):
        self.assertIn("html[data-theme=\"dark\"] .fp-chip-quality", self.css)
        self.assertIn("html[data-theme=\"dark\"] .nav-item[data-tab=\"library\"]", self.css)
        self.assertIn("html[data-theme=\"dark\"] .nav-item[data-tab=\"profile\"]", self.css)
        self.assertIn(".play-mode-glyph", self.css)
        self.assertIn(".library-seg", self.css)


if __name__ == "__main__":
    unittest.main()
