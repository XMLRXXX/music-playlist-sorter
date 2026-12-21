"""Android 0.5.32：C1 图标规范化同步与 Android 13+ 单色主题图标。"""
import re
import unittest
from pathlib import Path

from PySide6.QtGui import QImage

ROOT = Path(__file__).resolve().parent.parent


class AndroidV0532Tests(unittest.TestCase):
    def test_version_link_and_launcher_monochrome(self):
        manifest = (ROOT / "android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
        js = (ROOT / "android/app/src/main/assets/www/app.js").read_text(encoding="utf-8")
        code = int(re.search(r'android:versionCode="(\d+)"', manifest).group(1))
        version = re.search(r'android:versionName="([^"]+)"', manifest).group(1)
        self.assertGreaterEqual(code, 57)
        self.assertGreaterEqual(tuple(int(x) for x in version.split(".")), (0, 5, 32))
        self.assertIn(f"const APP_VERSION = '{version}';", js)
        self.assertRegex(js, r"const DESKTOP_VERSION = '\d+\.\d+\.\d+';")

        mono_path = ROOT / "android/app/src/main/res/drawable-xxxhdpi/ic_launcher_monochrome.png"
        self.assertTrue(mono_path.exists())
        mono = QImage(str(mono_path))
        self.assertEqual((mono.width(), mono.height()), (432, 432))
        self.assertEqual(mono.pixelColor(0, 0).alpha(), 0)
        for name in ("ic_launcher.xml", "ic_launcher_round.xml"):
            xml = (ROOT / "android/app/src/main/res/mipmap-anydpi-v26" / name).read_text(encoding="utf-8")
            self.assertIn('<monochrome android:drawable="@drawable/ic_launcher_monochrome" />', xml)


if __name__ == "__main__":
    unittest.main()
