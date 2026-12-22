"""Android 0.5.38 / Windows 2.9.2：分类管理工作台、底部操作区与触控/撤销约束。"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WWW = ROOT / "android/app/src/main/assets/www"


class AndroidV0538TaxonomyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (WWW / "app.js").read_text(encoding="utf-8")
        cls.css = (WWW / "style.css").read_text(encoding="utf-8")
        cls.manifest = (ROOT / "android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")

    def test_version_chain_and_changelog(self):
        code = int(re.search(r'android:versionCode="(\d+)"', self.manifest).group(1))
        version = re.search(r'android:versionName="([^"]+)"', self.manifest).group(1)
        self.assertGreaterEqual(code, 63)
        self.assertGreaterEqual(tuple(int(x) for x in version.split('.')), (0, 5, 38))
        self.assertRegex(self.js, r"const APP_VERSION = '0\.5\.\d+';")
        self.assertIn("const DESKTOP_VERSION = '2.9.3';", self.js)
        self.assertRegex((ROOT / "README.md").read_text(encoding="utf-8"), r"MusicSorter-Android-v0\.5\.\d+\.apk")
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("## Android 手机版 0.5.38", changelog)
        self.assertIn("## Windows 桌面版 2.9.2", changelog)
        self.assertEqual(self.css.count("{"), self.css.count("}"), "style.css 花括号不平衡")

    def test_taxonomy_workbench_markers(self):
        for marker in (
            "function taxCardsHtml()",
            "function taxFilteredDraft()",
            "function taxRefreshCards()",
            "function taxToggleBig(",
            "function taxPushUndo(",
            "function taxUndoLast(",
            "function taxPreviewImpact()",
            "function taxApplySave()",
            "function taxOpenBigMenu(",
            "function taxOpenSmallMenu(",
            "function taxMoveBig(",
            "function taxMoveSmall(",
            'id="tax-search-input"',
            'id="tax-cards"',
            'class="tax-footer"',
            'class="tax-footer-actions"',
            'data-action="tax-small-menu"',
            'data-action="tax-big-menu"',
            'data-action="tax-undo"',
            'data-action="tax-toggle-big"',
            'data-action="tax-clear-search"',
            "e.target.id === 'tax-search-input'",
            "case 'tax-menu-move-small'",
            "case 'tax-toggle-big'",
            "case 'tax-save': taxSaveDraft(); break;",
        ):
            self.assertIn(marker, self.js, marker)
        # 恢复默认移到页面底部危险弱入口，不再占据顶部主操作区
        top = self.js[self.js.index("function renderTaxonomyHtml()"):self.js.index("function taxPushUndo(")]
        self.assertNotIn("tax-reset-default", top.split("class=\"tax-footer\"")[0])
        self.assertIn("tax-reset-default", top.split("class=\"tax-footer\"")[-1])
        # 保存必须走影响预览确认
        save_fn = self.js[self.js.index("function taxSaveDraft()"):self.js.index("function taxApplySave()")]
        self.assertIn("taxPreviewImpact()", save_fn)
        self.assertIn("保存前确认", save_fn)
        self.assertIn("保存并应用", save_fn)

    def test_mobile_touch_and_sticky_footer_css(self):
        css = self.css
        for snippet in (
            ".tax-more-btn {",
            "width: 44px; height: 44px;",
            ".tax-child {",
            "min-height: 48px;",
            ".tax-head-toggle {",
            "min-height: 44px;",
            ".tax-add-small {",
            "min-height: 44px;",
            ".tax-footer {",
            "position: sticky;",
            "bottom: calc(var(--safe-bottom, env(safe-area-inset-bottom, 0px)) + 80px);",
            ".tax-search-box {",
            ".tax-collapse-ic.collapsed",
            ".tax-footer-actions",
        ):
            self.assertIn(snippet, css, snippet)


if __name__ == "__main__":
    unittest.main()