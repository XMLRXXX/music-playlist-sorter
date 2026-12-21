"""Android 0.5.33：自适应图标字形缩小留白回归。"""
import re
import unittest
from pathlib import Path

from PySide6.QtGui import QImage

ROOT = Path(__file__).resolve().parent.parent


class AndroidV0533IconSpacingTests(unittest.TestCase):
    def _white_bbox(self, image: QImage) -> tuple[int, int, int, int]:
        xs, ys = [], []
        for y in range(image.height()):
            for x in range(image.width()):
                c = image.pixelColor(x, y)
                if c.red() > 235 and c.green() > 235 and c.blue() > 235:
                    xs.append(x)
                    ys.append(y)
        self.assertTrue(xs and ys, "前景图里未找到白色字形")
        return min(xs), min(ys), max(xs) + 1, max(ys) + 1

    def _alpha_bbox(self, image: QImage) -> tuple[int, int, int, int]:
        xs, ys = [], []
        for y in range(image.height()):
            for x in range(image.width()):
                if image.pixelColor(x, y).alpha() > 20:
                    xs.append(x)
                    ys.append(y)
        self.assertTrue(xs and ys, "单色层里未找到字形")
        return min(xs), min(ys), max(xs) + 1, max(ys) + 1

    def test_version_and_docs_link(self):
        manifest = (ROOT / "android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
        js = (ROOT / "android/app/src/main/assets/www/app.js").read_text(encoding="utf-8")
        code = int(re.search(r'android:versionCode="(\d+)"', manifest).group(1))
        version = re.search(r'android:versionName="([^"]+)"', manifest).group(1)
        self.assertGreaterEqual(code, 58)
        self.assertGreaterEqual(tuple(int(x) for x in version.split(".")), (0, 5, 33))
        self.assertIn(f"const APP_VERSION = '{version}';", js)
        self.assertRegex(js, r"const DESKTOP_VERSION = '\d+\.\d+\.\d+';")
        self.assertIn(f"MusicSorter-Android-v{version}.apk", (ROOT / "README.md").read_text(encoding="utf-8"))
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("## Android 手机版 0.5.33", changelog)
        self.assertLess(changelog.index("## Android 手机版 0.5.33"), changelog.index("## Android 手机版 0.5.32"))
        self.assertIn("test_android_v0_5_33.py", (ROOT / "docs/DEV.md").read_text(encoding="utf-8"))

    def test_adaptive_glyph_has_breathing_room_on_launcher_mask(self):
        fg = QImage(str(ROOT / "android/app/src/main/res/drawable-xxxhdpi/ic_launcher_foreground.png"))
        self.assertEqual((fg.width(), fg.height()), (432, 432))
        box = self._white_bbox(fg)
        width, height = box[2] - box[0], box[3] - box[1]
        self.assertLessEqual(abs((box[0] + box[2]) / 2 - 216), 1.5, box)
        self.assertLessEqual(abs((box[1] + box[3]) / 2 - 216), 1.5, box)
        # 0.61 倍安全框后：432px 画布里白色字形约 184×114px，
        # 即系统 72dp 可视遮罩里约占 64% 宽，避免 vivo 等厂商遮罩下贴边显挤。
        self.assertGreaterEqual(width, 175, box)
        self.assertLessEqual(width, 195, box)
        self.assertGreaterEqual(height, 106, box)
        self.assertLessEqual(height, 122, box)

        mono = QImage(str(ROOT / "android/app/src/main/res/drawable-xxxhdpi/ic_launcher_monochrome.png"))
        mbox = self._alpha_bbox(mono)
        mwidth = mbox[2] - mbox[0]
        self.assertLessEqual(abs((mbox[0] + mbox[2]) / 2 - 216), 1.5, mbox)
        self.assertLessEqual(abs((mbox[1] + mbox[3]) / 2 - 216), 1.5, mbox)
        self.assertGreaterEqual(mwidth, 175, mbox)
        self.assertLessEqual(mwidth, 198, mbox)

        doc = (ROOT / "docs/LOGO.md").read_text(encoding="utf-8")
        self.assertIn("ADAPTIVE_GLYPH_SCALE = 0.61", doc)
        self.assertIn("64%", doc)


if __name__ == "__main__":
    unittest.main()