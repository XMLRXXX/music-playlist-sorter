"""Android 0.5.26 回归：单曲改分类后收起选择栏，页面重绘不再重播整页闪烁动画。"""
from __future__ import annotations

import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WWW = ROOT / "android" / "app" / "src" / "main" / "assets" / "www"
MANIFEST = ROOT / "android" / "app" / "src" / "main" / "AndroidManifest.xml"


class EditSheetSelectionAndFlickerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (WWW / "app.js").read_text(encoding="utf-8")
        cls.css = (WWW / "style.css").read_text(encoding="utf-8")
        cls.manifest = MANIFEST.read_text(encoding="utf-8")

    def test_version_bumped(self):
        code = int(re.search(r'android:versionCode="(\d+)"', self.manifest).group(1))
        name = re.search(r'android:versionName="([^"]+)"', self.manifest).group(1)
        app_ver = re.search(r"const APP_VERSION = '([^']+)';", self.js).group(1)
        def ver_tuple(v):
            return tuple(int(x) for x in v.split('.'))
        self.assertGreaterEqual(code, 51)
        self.assertGreaterEqual(ver_tuple(name), (0, 5, 26))
        self.assertEqual(name, app_ver)

    def test_single_save_clears_selection_and_closes_bar(self):
        start = self.js.index("function saveEdit() {")
        end = self.js.index("// ── 选择已有歌单弹层", start)
        body = self.js[start:end]
        self.assertRegex(
            body,
            r"if \(multi\) \{[\s\S]*?ui\.selected = new Set\(keys\);[\s\S]*?\} else \{[\s\S]*?ui\.selected\.clear\(\);[\s\S]*?\}",
        )
        self.assertIn("closeSheet();", body)
        self.assertIn("render();", body)
        self.assertNotIn("void singleKey", body)
        # 单曲保存必须清空选择而不是保留旧的 editKeys
        self.assertNotRegex(body, r"ui\.selected\s*=\s*new Set\(keys\);\s*\n\s*\}\s*\n\s*saveState\(\)")

    def test_render_animates_only_on_page_enter(self):
        self.assertIn("function render(opts)", self.js)
        self.assertIn("const enter = !!(opts && opts.enter);", self.js)
        self.assertIn("pageEl.classList.toggle('page-enter', enter);", self.js)
        self.assertIn("lastRenderedTab = ui.tab;", self.js)
        self.assertIn("window.scrollTo(0, prevScroll)", self.js)
        # 底部导航切换才传入入场标志
        set_tab_start = self.js.index("function setTab(tab) {")
        set_tab_end = self.js.index("window.__handleBack", set_tab_start)
        set_tab_body = self.js[set_tab_start:set_tab_end]
        self.assertIn("const prevTab = ui.tab;", set_tab_body)
        self.assertIn("render({ enter: tab !== prevTab });", set_tab_body)
        # 普通按钮重绘仍调用不带 enter 的 render()
        filter_case = self.js.index("case 'filter':")
        filter_body = self.js[filter_case:filter_case + 220]
        self.assertIn("refreshLikesResultsLocal();", filter_body)
        self.assertNotIn("enter: true", filter_body)

    def test_page_in_animation_requires_page_enter_class(self):
        # 所有 page-in 动画规则只在 .page-enter 选择器上声明
        rules = re.findall(r"([^{}]+)\{([^{}]*animation:\s*page-in[^{}]*)\}", self.css)
        self.assertGreaterEqual(len(rules), 2)
        for selector, decl in rules:
            self.assertIn("page-enter", selector, selector.strip() + " { " + decl.strip() + " }")
        for bad in [
            ".page { animation: page-in",
            ".main > .page { animation: page-in",
            ".main > .page, .page { animation: page-in",
            ".wizard-step-body { animation: page-in",
        ]:
            self.assertNotIn(bad, self.css)
        self.assertIn(".page.page-enter", self.css)
        self.assertIn(".main > .page.page-enter", self.css)
        self.assertIn("prefers-reduced-motion", self.css)

    def test_js_syntax(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        for name in ["app.js", "like-web.js"]:
            proc = subprocess.run([node, "--check", str(WWW / name)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
            self.assertEqual(proc.returncode, 0, name + ": " + proc.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()