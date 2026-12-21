"""Android 0.5.28 回归：Apple HIG 外壳与 Spotify 音乐体验融合。"""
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


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _lum(hex_color: str) -> float:
    value = hex_color.lstrip("#")
    rgb = [int(value[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    rgb = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def contrast_ratio(fg: str, bg: str) -> float:
    l1, l2 = _lum(fg), _lum(bg)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def blend(fg: str, bg: str, alpha: float) -> str:
    a = fg.lstrip("#")
    b = bg.lstrip("#")
    out = "#"
    for i in (0, 2, 4):
        value = round(int(a[i:i + 2], 16) * alpha + int(b[i:i + 2], 16) * (1 - alpha))
        out += f"{value:02X}"
    return out


class AndroidV0528Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = read(WWW / "app.js")
        cls.css = read(WWW / "style.css")
        cls.index = read(WWW / "index.html")
        cls.main = read(JAVA / "MainActivity.java")
        cls.manifest = read(MANIFEST)

    def test_version_and_docs_no_drift(self):
        code = int(re.search(r'android:versionCode="(\d+)"', self.manifest).group(1))
        self.assertGreaterEqual(code, 53)
        ver = tuple(int(x) for x in re.search(r'android:versionName="([^"]+)"', self.manifest).group(1).split("."))
        self.assertGreaterEqual(ver, (0, 5, 28))
        app_ver = re.search(r"const APP_VERSION = '([^']+)';", self.js).group(1)
        self.assertEqual(app_ver, re.search(r'android:versionName="([^"]+)"', self.manifest).group(1))
        # 桌面端版本独立演进，旧测试只要求不低于 2.6.0 且三处一致。
        desktop_match = re.search(r"const DESKTOP_VERSION = '([^']+)';", self.js)
        self.assertIsNotNone(desktop_match)
        desktop_ver = desktop_match.group(1)
        self.assertGreaterEqual(tuple(int(x) for x in desktop_ver.split(".")), (2, 6, 0))
        self.assertIn(f'__version__ = "{desktop_ver}"', read(ROOT / "src" / "music_sorter" / "__init__.py"))
        self.assertIn(f'version = "{desktop_ver}"', read(ROOT / "pyproject.toml"))
        changelog = read(ROOT / "CHANGELOG.md")
        self.assertIn("## Android 手机版 0.5.28", changelog)
        self.assertLess(changelog.index("## Android 手机版 0.5.28"), changelog.index("## Android 手机版 0.5.27"))
        dev = read(ROOT / "docs" / "DEV.md")
        self.assertIn("test_android_v0_5_28.py", dev)

    def test_zoom_and_system_font_scale(self):
        self.assertIn('name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"', self.index)
        self.assertNotIn("maximum-scale=1", self.index)
        self.assertNotIn("user-scalable=no", self.index)
        self.assertIn("setUseWideViewPort(true);", self.main)
        self.assertIn("setLoadWithOverviewMode(true);", self.main)
        self.assertIn("setSupportZoom(true);", self.main)
        self.assertIn("setBuiltInZoomControls(true);", self.main)
        self.assertIn("setDisplayZoomControls(false);", self.main)
        zoom_start = self.main.index("private void applySystemTextZoom(")
        zoom_body = self.main[zoom_start:zoom_start + 520]
        self.assertIn("Math.min(2.0f, scale)", zoom_body)
        self.assertIn("Math.max(0.85f,", zoom_body)

    def test_apple_hig_shell_material_and_focus_ring(self):
        self.assertIn(".home-dash, .settings-card, .list-card, .group-card, .last-plan-card,", self.css)
        shell_start = self.css.index("/* 内容纸张：不透明、无模糊；玻璃仅用于控制层 */")
        shell_body = self.css[shell_start:shell_start + 1400]
        self.assertIn("background: var(--content-bg) !important;", shell_body)
        self.assertIn("backdrop-filter: none !important;", shell_body)
        self.assertIn("--content-bg: #FFFFFF;", self.css)
        self.assertIn("--content-bg: #1C1C1E;", self.css)
        self.assertIn(":where(button, [role=\"button\"], a[href], input, select, textarea, [tabindex]):focus-visible", self.css)
        self.assertIn("outline: 3px solid var(--brand-ink) !important;", self.css)
        # 主按钮与危险按钮统一重置，避免旧渐变/浅色字残留。
        self.assertIn("background: linear-gradient(135deg, var(--brand-fill-1), var(--brand-fill-2)) !important;", self.css)
        self.assertIn("html[data-theme=\"dark\"] .btn-primary { color: var(--brand-on-fill) !important; }", self.css)

    def test_touch_targets_and_minimum_type_sizes(self):
        for snippet in [
            ".btn { min-height: 44px; }",
            ".switch {\n  position: relative; width: 52px; height: 44px; min-width: 52px;",
            ".icon-btn, .help-btn { width: 44px; height: 44px; min-height: 44px; }",
            ".row-act { width: 44px; height: 44px; min-height: 44px; }",
            ".player-btn { width: 44px; height: 44px; min-width: 44px; min-height: 44px; }",
            ".text-btn { min-width: 44px; }",
            ".player-info.player-open-btn { min-height: 44px;",
            ".search-clear {",
            "position: relative; width: 44px; height: 44px; margin-right: -8px;",
            ".platform-sub { font-size: 12px; }",
        ]:
            self.assertIn(snippet, self.css)
        # 360px 宽也不把播放按钮压缩回 42px。
        narrow_start = self.css.rfind("@media (max-width: 360px)")
        narrow = self.css[narrow_start:self.css.index("@media (max-height: 720px)", narrow_start)]
        self.assertIn(".player-btn { width: 44px; min-width: 44px; }", narrow)
        self.assertNotIn("min-width: 42px", narrow)
        self.assertIn(".player-title { font-size: 14px; }", self.css)
        self.assertIn(".player-sub { font-size: 12px;", self.css)
        # 关键元信息/标签统一抬到 12px、正文不低于 11px。
        self.assertIn(".tag, .tag.more, .offline-pill, .status-pill, .wizard-platform-badge, .account-badge, .home-dash-tag,", self.css)
        self.assertIn(".about-badge, .pl-ro-tag, .created-badge, .verify-check, .library-total { font-size: 12px; }", self.css)
        self.assertIn(".song-sub, .pl-track-sub, .setting-sub, .group-sub, .account-sub, .preview-target, .hd-cell span, .hd-cell em,", self.css)

    def test_contrast_tokens_and_semantic_overrides(self):
        self.assertIn("--brand-ink: #0052AD;", self.css)
        self.assertIn("--text-3: #4D5970;", self.css)
        self.assertIn("--brand-ink: #66B5FF;", self.css)
        self.assertIn("--text-3: #A3AEC4;", self.css)
        self.assertIn("html:not([data-theme=\"dark\"]) .tone-pop { --tone-ink: #0052AD; }", self.css)
        self.assertIn("html:not([data-theme=\"dark\"]) .wizard-platform-card[data-platform=\"netease\"] { --plat-ink: #9E1F19;", self.css)
        self.assertIn("html:not([data-theme=\"dark\"]) .wizard-platform-card[data-platform=\"qq\"] { --plat-ink: #0052AD;", self.css)
        self.assertIn("html:not([data-theme=\"dark\"]) .wizard-platform-card[data-platform].active .wizard-platform-badge {", self.css)
        self.assertIn(".wz-step.current .wz-dot {\n  background: linear-gradient(145deg, var(--brand-fill-1), var(--brand-fill-2)) !important;", self.css)
        self.assertIn(".fp-full { --fp-ink3: #4D5970; }", self.css)
        self.assertIn("html[data-theme=\"dark\"] .fp-full { --fp-ink3: #A9B4C8; }", self.css)
        self.assertIn(".more-item:disabled { opacity: 1 !important; }", self.css)
        self.assertIn(".wz-step:disabled { opacity: 1; }", self.css)
        # 数值对比度门槛：正文/元信息/状态标签在浅深色与柔和底色上均 ≥ 4.5。
        pairs = [
            ("#0F1A2E", "#FFFFFF"), ("#4D5970", "#EEF3FC"), ("#4D5970", "#FFFFFF"),
            ("#0052AD", blend("#0052AD", "#FFFFFF", 0.12)),
            ("#145A27", blend("#145A27", "#FFFFFF", 0.12)),
            ("#844800", blend("#844800", "#FFFFFF", 0.12)),
            ("#B3261E", blend("#B3261E", "#FFFFFF", 0.12)),
            ("#FFFFFF", "#0071E3"), ("#FFFFFF", "#0A6CFF"),
            ("#F3F6FF", "#1C1C1E"), ("#A3AEC4", "#1C1C1E"),
            ("#66B5FF", blend("#409CFF", "#1C1C1E", 0.17)),
            ("#66D8A4", blend("#66D8A4", "#1C1C1E", 0.15)),
            ("#FFC069", blend("#FFC069", "#1C1C1E", 0.15)),
            ("#FF8A84", blend("#FF8A84", "#1C1C1E", 0.15)),
            ("#06121F", "#5AAEFF"), ("#06121F", "#409CFF"),
        ]
        for fg, bg in pairs:
            self.assertGreaterEqual(round(contrast_ratio(fg, bg), 2), 4.5, f"{fg} on {bg}")

    def test_playlist_grid_list_toggle_and_persistence(self):
        self.assertIn("const PL_VIEW_KEY = 'musicsorter_android_plview_v1';", self.js)
        self.assertIn("function readPlViewPref()", self.js)
        self.assertIn("function savePlViewPref()", self.js)
        self.assertIn("plView: 'grid'", self.js)
        self.assertIn("ui.plView = readPlViewPref();", self.js)
        self.assertIn("const gridMode = ui.plView !== 'list' && !selMode;", self.js)
        self.assertIn('data-action="pl-view-toggle"', self.js)
        self.assertIn("case 'pl-view-toggle':", self.js)
        self.assertIn("savePlViewPref();", self.js)
        self.assertIn("pl-grid-card", self.js)
        self.assertIn("playlist-cover pl-grid-cover", self.js)
        self.assertIn("pl-list-row pl-grid-card", self.js)
        self.assertIn("data-action=\"open-playlist\"", self.js)
        # 大封面铺满卡片宽度，只读卡不再整体降透明度导致文字发灰。
        self.assertIn(".pl-grid-card .playlist-cover.pl-grid-cover {\n  width: 100%; height: auto; aspect-ratio: 1 / 1; flex: none;", self.css)
        self.assertIn(".pl-list-row.is-readonly { opacity: 1 !important; }", self.css)

    def test_song_covers_mini_player_and_large_artwork(self):
        self.assertIn("grid: '<rect x=\"3.5\" y=\"3.5\" width=\"7\" height=\"7\"", self.js)
        self.assertIn("function songCoverHtml(track, cls)", self.js)
        self.assertIn("--sc-h:' + h1 + ';--sc-h2:' + h2", self.js)
        self.assertIn('aria-hidden="true"', self.js)
        self.assertIn("songCoverHtml(row, 'song-cover-list'", self.js)
        self.assertIn("songCoverHtml(t, 'song-cover-track'", self.js)
        self.assertIn("' is-live' : ''", self.js)
        self.assertIn('id="player-mini-like"', self.js)
        self.assertIn('aria-pressed="', self.js)
        self.assertIn("player-next-btn", self.js)
        self.assertIn("data-action=\"player-like\"", self.js)
        self.assertIn("data-action=\"player-next\"", self.js)
        # 迷你栏仍保持精简，不放队列/进度条控件。
        render_start = self.js.index("function renderPlayer(")
        render_end = self.js.index("function updatePlayerProgressDom", render_start)
        render_body = self.js[render_start:render_end]
        self.assertIn("player-mini-like", render_body)
        self.assertIn("player-next-btn", render_body)
        self.assertNotIn("player-queue-btn", render_body)
        self.assertNotIn("player-seek", render_body)
        self.assertIn("fp-artwork", self.js)
        self.assertIn("fp-art-card", self.js)
        self.assertIn("fp-cover-art", self.js)
        self.assertNotIn('class="fp-deck"', self.js)
        self.assertIn("fp-deck-glow", self.js)
        self.assertIn(".fp-artwork {\n  position: relative; width: min(78vw, 312px, 36vh);", self.css)
        self.assertIn(".fp-art-card, .fp-cover-art { background: linear-gradient(135deg, hsl(var(--fp-h1), 72%, 36%), hsl(var(--fp-h2), 70%, 30%)); }", self.css)

    def test_modal_focus_trap_and_inert_background(self):
        self.assertIn("const modalA11y = { root: null, dialog: null, opener: null, busy: false };", self.js)
        for name in ["function activeModalRoot()", "function modalFocusables(", "function syncModalA11y()"]:
            self.assertIn(name, self.js)
        self.assertIn("#sheet-root .sheet", self.js)
        self.assertIn("#preview-root .preview-screen", self.js)
        self.assertIn("#full-player-root .fp-full:not(.closing)", self.js)
        self.assertIn("setAttribute('inert', '')", self.js)
        self.assertIn("data-modal-inert", self.js)
        self.assertIn("aria-hidden", self.js)
        self.assertIn("modalA11y.opener", self.js)
        self.assertIn("e.key !== 'Tab'", self.js)
        self.assertIn("MutationObserver", self.js)
        self.assertIn("['#sheet-root', '#preview-root'].forEach", self.js)
        # 弹层关闭按钮仍是进入弹层后的首个焦点。
        self.assertIn("sheet-close", self.js)
        self.assertIn("fp-close", self.js)

    def test_css_balance_and_js_syntax(self):
        self.assertEqual(self.css.count("{"), self.css.count("}"), "style.css 花括号不平衡")
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        proc = subprocess.run([node, "--check", str(WWW / "app.js")], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()