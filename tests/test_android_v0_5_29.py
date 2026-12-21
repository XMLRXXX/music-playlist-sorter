"""Android 0.5.29 回归：修复分隔线底色误染整行（分类与筛选歌手行、歌单曲目行）。"""
from __future__ import annotations

import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WWW = ROOT / "android" / "app" / "src" / "main" / "assets" / "www"
MANIFEST = ROOT / "android" / "app" / "src" / "main" / "AndroidManifest.xml"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class AndroidV0529Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = read(WWW / "app.js")
        cls.css = read(WWW / "style.css")
        cls.manifest = read(MANIFEST)

    def test_version_and_docs_no_drift(self):
        code = int(re.search(r'android:versionCode="(\d+)"', self.manifest).group(1))
        self.assertGreaterEqual(code, 54)
        ver_text = re.search(r'android:versionName="([^"]+)"', self.manifest).group(1)
        ver = tuple(int(x) for x in ver_text.split("."))
        self.assertGreaterEqual(ver, (0, 5, 29))
        app_ver = re.search(r"const APP_VERSION = '([^']+)';", self.js).group(1)
        self.assertEqual(app_ver, ver_text)
        # 桌面端版本独立演进，旧测试只要求不低于 2.6.0 且三处一致。
        desktop_match = re.search(r"const DESKTOP_VERSION = '([^']+)';", self.js)
        self.assertIsNotNone(desktop_match)
        desktop_ver = desktop_match.group(1)
        self.assertGreaterEqual(tuple(int(x) for x in desktop_ver.split(".")), (2, 6, 0))
        self.assertIn(f'__version__ = "{desktop_ver}"', read(ROOT / "src" / "music_sorter" / "__init__.py"))
        self.assertIn(f'version = "{desktop_ver}"', read(ROOT / "pyproject.toml"))
        changelog = read(ROOT / "CHANGELOG.md")
        self.assertIn("## Android 手机版 0.5.29", changelog)
        self.assertLess(changelog.index("## Android 手机版 0.5.29"), changelog.index("## Android 手机版 0.5.28"))
        self.assertIn("歌手", changelog[changelog.index("## Android 手机版 0.5.29"):changelog.index("## Android 手机版 0.5.28")])
        dev = read(ROOT / "docs" / "DEV.md")
        self.assertIn("test_android_v0_5_29.py", dev)

    def test_divider_background_only_applies_to_pseudo_elements(self):
        # 回归点：分隔线规则曾把 .wizard-filter-card .setting-row + .setting-row
        # 和 .list-card .pl-track-row + .pl-track-row 当伪元素写进 background 组，
        # 导致「歌手」行和歌单曲目行整行被 --content-divider 染灰。
        self.assertIn(
            ".list-card .song-row + .song-row::before,\n"
            ".settings-card .setting-row + .setting-row::before,\n"
            ".wizard-filter-card .setting-row + .setting-row::before {\n"
            "  background: var(--content-divider) !important;\n"
            "}",
            self.css,
        )
        self.assertIn(
            ".list-card .pl-track-row + .pl-track-row,\n"
            ".wizard-filter-card .setting-row + .setting-row {\n"
            "  border-top-color: var(--content-divider) !important;\n"
            "}",
            self.css,
        )
        # 同类审计：所有以 --content-divider 作为整块 background 的规则只能命中 ::before。
        for sel_group, body in re.findall(r"([^{}]+)\{([^{}]*)\}", self.css):
            if "background: var(--content-divider)" not in body:
                continue
            selectors = [s.strip() for s in sel_group.split(",") if s.strip()]
            self.assertTrue(selectors, sel_group)
            for sel in selectors:
                self.assertTrue(
                    sel.endswith("::before"),
                    f"分隔线底色不应直接铺到整行元素: {sel}",
                )

    def test_css_balance_and_js_syntax(self):
        self.assertEqual(self.css.count("{"), self.css.count("}"), "style.css 花括号不平衡")
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        proc = subprocess.run([node, "--check", str(WWW / "app.js")], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()