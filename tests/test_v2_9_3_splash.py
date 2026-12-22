"""Windows 2.9.3：启动画面不置顶且可拖动，版本链保持一致。"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class WindowsV293SplashTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = (ROOT / "MusicSorter.spec").read_text(encoding="utf-8")
        cls.js = (ROOT / "android/app/src/main/assets/www/app.js").read_text(encoding="utf-8")
        cls.changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")

    def test_version_chain(self):
        py_ver = re.search(r'version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8")).group(1)
        init_ver = re.search(r'__version__ = "([^"]+)"', (ROOT / "src/music_sorter/__init__.py").read_text(encoding="utf-8")).group(1)
        js_ver = re.search(r"const DESKTOP_VERSION = '([^']+)';", self.js).group(1)
        self.assertEqual(py_ver, "2.9.3")
        self.assertEqual(init_ver, "2.9.3")
        self.assertEqual(js_ver, "2.9.3")
        self.assertIn("## Windows 桌面版 2.9.3", self.changelog)
        self.assertLess(self.changelog.index("## Windows 桌面版 2.9.3"), self.changelog.index("## Windows 桌面版 2.9.2"))

    def test_splash_not_topmost_and_draggable(self):
        self.assertIn("always_on_top=False", self.spec)
        self.assertNotIn("always_on_top=True", self.spec)
        for marker in (
            "bind .root.canvas <ButtonPress-1>",
            "bind .root.canvas <B1-Motion>",
            "bind .root <ButtonPress-1>",
            "bind .root <B1-Motion>",
            "wm geometry . +${nx}+${ny}",
            "_pyi_animate_progress",
        ):
            self.assertIn(marker, self.spec)
        # 拖动逻辑必须在窗口与画布创建之后追加到 Splash 脚本
        self.assertIn("splash.script = splash.script", self.spec)


if __name__ == "__main__":
    unittest.main()