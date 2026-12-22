"""Android 0.5.39：开始整理向导「去同步喜欢歌曲」前进按钮回归。"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WWW = ROOT / "android/app/src/main/assets/www"


class AndroidV0539WizardForwardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (WWW / "app.js").read_text(encoding="utf-8")
        cls.manifest = (ROOT / "android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
        cls.changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        cls.css = (WWW / "style.css").read_text(encoding="utf-8")

    def test_version_chain(self):
        code = int(re.search(r'android:versionCode="(\d+)"', self.manifest).group(1))
        version = re.search(r'android:versionName="([^"]+)"', self.manifest).group(1)
        self.assertGreaterEqual(code, 64)
        self.assertGreaterEqual(tuple(int(x) for x in version.split('.')), (0, 5, 39))
        self.assertRegex(self.js, r"const APP_VERSION = '0\.5\.\d+';")
        self.assertIn("## Android 手机版 0.5.39", self.changelog)

    def test_wizard_goto_forwards_only_to_next_step_via_wizard_next(self):
        fn = self.js[self.js.index("  function wizardGoto(step) {"):]
        fn = fn[:fn.index("\n  }") + 4]
        self.assertIn("if (target === w.step + 1) { wizardNext(); return; }", fn)
        # 前进入口必须复用 wizardNext（保留第 1 步登录与后续步骤校验）
        self.assertLess(
            fn.index("if (target === w.step + 1) { wizardNext(); return; }"),
            fn.index("if (target >= w.step) return;"),
        )
        # 不允许直接赋值跨越到更后面的步骤
        self.assertNotIn("w.step = target", fn[:fn.index("if (target >= w.step) return;")])
        self.assertIn('data-action="wz-goto" data-step="1"', self.js)
        self.assertIn("case 'wz-goto': wizardGoto(el.dataset.step); break;", self.js)

    def test_lyric_progress_raster_stability(self):
        # 逐字进度刷新限频，避免每帧重绘渐变文字
        self.assertIn("lyricLastProgressAt", self.js)
        self.assertIn("now - player.lyricLastProgressAt >= 32", self.js)
        # 渐变裁切文字不再叠加 drop-shadow 滤镜，避免 Android WebView 播放中闪烁
        block = self.css[self.css.index(".fp-lyric-row.active .fp-lyric-text {"):]
        block = block[:block.index("}")]
        self.assertIn("-webkit-background-clip: text", block)
        self.assertNotIn("drop-shadow", block)


if __name__ == "__main__":
    unittest.main()
