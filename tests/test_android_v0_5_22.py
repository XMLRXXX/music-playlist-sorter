"""Android 0.5.22 前端静态回归：所有主按钮高光随圆角裁切，无错位覆盖。"""
from __future__ import annotations

import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WWW = ROOT / "android" / "app" / "src" / "main" / "assets" / "www"


class PrimaryButtonGlossTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.css = (WWW / "style.css").read_text(encoding="utf-8")
        cls.js = (WWW / "app.js").read_text(encoding="utf-8")
        cls.manifest = (ROOT / "android" / "app" / "src" / "main" / "AndroidManifest.xml").read_text(encoding="utf-8")

    def test_primary_button_clips_gloss_layer(self):
        blocks = re.findall(r"(?<![\w-])\.btn-primary\s*\{([^}]*)\}", self.css)
        block = [b for b in blocks if "background: linear-gradient" in b][-1]
        self.assertIn("position: relative", block)
        self.assertIn("overflow: hidden", block)
        self.assertNotRegex(self.css, r"\.btn-primary\s*\{[^}]*overflow:\s*visible")
        self.assertNotRegex(self.css, r"\.wizard-footer\s+\.btn\s*\{[^}]*overflow:\s*visible")

    def test_gloss_matches_button_shape(self):
        after = re.search(r"\.btn-primary::after\s*\{([^}]*)\}", self.css).group(1)
        self.assertIn("inset: 0 0 auto 0", after)
        self.assertIn("height: 48%", after)
        self.assertIn("border-radius: inherit", after)
        # 不再有后置覆盖把高光缩窄成内嵌胶囊导致错位
        self.assertEqual(self.css.count(".btn-primary::after"), 1)
        self.assertNotIn("left: 4px; right: 4px; top: 1px", self.css)

    def test_wizard_footer_keeps_button_clipping_and_label_ellipsis(self):
        blocks = re.findall(r"\.wizard-footer\s+\.btn\s*\{([^}]*)\}", self.css)
        block = blocks[-1]
        self.assertIn("overflow: hidden", block)
        labels = re.findall(r"\.wizard-footer\s+\.wiz-btn-label\s*\{([^}]*)\}", self.css)
        label = labels[-1]
        self.assertIn("text-overflow: ellipsis", label)

    def test_every_primary_button_uses_shared_class(self):
        # 所有主按钮统一走 .btn-primary，无其他内联高光或独立伪元素层
        self.assertGreaterEqual(self.js.count("btn-primary"), 30)
        self.assertNotIn("btn-primary-gloss", self.js)
        self.assertNotIn("btn-primary-gloss", self.css)

    def test_version_bumped(self):
        # 0.5.22 起版本号继续递增；此处只确认不早于 0.5.22 的那次主按钮修复基线
        self.assertRegex(self.manifest, r'android:versionCode="(4[7-9]|[5-9]\d+)"')
        self.assertNotIn("const APP_VERSION = '0.5.21';", self.js)

    def test_js_syntax(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        proc = subprocess.run([node, "--check", str(WWW / "app.js")],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
