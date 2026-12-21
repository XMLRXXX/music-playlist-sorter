"""Android 0.5.30 回归：分类与筛选新增「剔除歌手」。"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WWW = ROOT / "android" / "app" / "src" / "main" / "assets" / "www"
MANIFEST = ROOT / "android" / "app" / "src" / "main" / "AndroidManifest.xml"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def extract_function(source: str, name: str) -> str:
    marker = f"function {name}("
    start = source.index(marker)
    brace = source.index("{", start)
    depth = 0
    quote = ""
    escaped = False
    for i in range(brace, len(source)):
        ch = source[i]
        if quote:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                quote = ""
            continue
        if ch in ("'", '"', "`"):
            quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return source[start:i + 1]
    raise AssertionError(f"未找到完整函数：{name}")


class AndroidV0530Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = read(WWW / "app.js")
        cls.css = read(WWW / "style.css")
        cls.manifest = read(MANIFEST)

    def test_version_and_docs_no_drift(self):
        code = int(re.search(r'android:versionCode="(\d+)"', self.manifest).group(1))
        ver_text = re.search(r'android:versionName="([^"]+)"', self.manifest).group(1)
        self.assertGreaterEqual(code, 55)
        self.assertGreaterEqual(tuple(int(x) for x in ver_text.split(".")), (0, 5, 30))
        self.assertEqual(re.search(r"const APP_VERSION = '([^']+)';", self.js).group(1), ver_text)
        desktop = re.search(r"const DESKTOP_VERSION = '([^']+)';", self.js).group(1)
        self.assertGreaterEqual(tuple(int(x) for x in desktop.split(".")), (2, 7, 2))
        self.assertIn(f'__version__ = "{desktop}"', read(ROOT / "src/music_sorter/__init__.py"))
        self.assertIn(f'version = "{desktop}"', read(ROOT / "pyproject.toml"))
        changelog = read(ROOT / "CHANGELOG.md")
        self.assertIn("## Android 手机版 0.5.30", changelog)
        self.assertIn("## Windows 桌面版 2.7.2", changelog)
        self.assertLess(changelog.index("## Android 手机版 0.5.30"), changelog.index("## Android 手机版 0.5.29"))
        seg = changelog[changelog.index("## Android 手机版 0.5.30"):changelog.index("## Windows 桌面版 2.7.1")]
        self.assertIn("剔除歌手", seg)
        self.assertIn(f"MusicSorter-Android-v{ver_text}.apk", read(ROOT / "README.md"))
        self.assertIn("test_android_v0_5_30.py", read(ROOT / "docs/DEV.md"))

    def test_exclude_artist_ui_and_wire_up(self):
        for snippet in [
            "excludeArtists: []",
            "out.excludeArtists = arr(src.excludeArtists)",
            "function rowMatchesExcludeArtistFilter(row, f)",
            "rowMatchesExcludeArtistFilter(row, ff)",
            "!f.excludeArtists.length",
            "function wizardExcludedArtistSummary(f)",
            "function wizardExcludedCount(f, rows)",
            "function openWizardExcludeArtistSheet()",
            'data-action="open-wizard-exclude-artist"',
            'data-action="wz-toggle-exclude-artist"',
            "case 'open-wizard-exclude-artist': openWizardExcludeArtistSheet(); break;",
            "case 'wz-toggle-exclude-artist': wzToggleExcludeArtist(el.dataset.artist); break;",
            "e.target.id === 'wz-exclude-artist-search'",
            "function wizardExcludeArtistListHtml()",
            "已剔除 ' + excludedCount + ' 首",
        ]:
            self.assertIn(snippet, self.js)
        # 名称只出现在剔除相关入口，不混入旧「选择歌手」弹层
        self.assertIn('<div class="sheet-title">选择要剔除的歌手</div>', self.js)

    def test_css_and_js_syntax(self):
        self.assertEqual(self.css.count("{"), self.css.count("}"))
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        proc = subprocess.run([node, "--check", str(WWW / "app.js")],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])

    def test_filter_behavior_with_node(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        names = [
            "rowPrimaryArtist", "emptyFilter", "normalizeFilter", "rowMatchesExcludeArtistFilter",
            "rowsForFilter", "filterIsEmpty", "wizardExcludedArtistSummary", "wizardExcludedCount",
        ]
        funcs = "\n".join(extract_function(self.js, n) for n in names)
        script = """
const PERIODS = [];
const state = { likes: [
  { key: '1', title: '晴天', artist: '周杰伦', big: '流行 Pop', small: '华语流行', year: '2001' },
  { key: '2', title: '江南', artist: '林俊杰', big: '流行 Pop', small: '华语流行', year: '2004' },
  { key: '3', title: '合作曲', artist: '林俊杰 / 周杰伦', big: '流行 Pop', small: '华语流行', year: '2020' },
  { key: '4', title: '古风', artist: '音阙诗听', big: '国风与民族', small: '古风', year: '2022' },
  { key: '5', title: '另一首', artist: '周杰伦 & 方文山', big: '流行 Pop', small: '华语流行', year: '2008' }
] };
function isUnclassified(r) { return !r.big; }
function primaryLabel(r) { return { big: r.big, small: r.small }; }
function rowYear(r) { const m = String(r.year || '').match(/(19|20)\\d{2}/); return m ? parseInt(m[0], 10) : null; }
function rowMatchesGenre(row, f) {
  if (!f.bigs.length && !f.smalls.length) return true;
  if (isUnclassified(row)) return false;
  const main = primaryLabel(row);
  return !!(main && ((main.big && f.bigs.indexOf(main.big) >= 0) || (main.small && f.smalls.indexOf(main.small) >= 0)));
}
function rowMatchesArtistFilter(row, f) {
  if (!f.artists.length) return true;
  const prim = rowPrimaryArtist(row);
  return f.artists.indexOf(prim) >= 0 || f.artists.indexOf(String(row.artist || '')) >= 0;
}
function rowMatchesPeriodFilter() { return true; }
function cloneFilter(f) { return JSON.parse(JSON.stringify(f)); }
__FUNCS__
const fOnly = normalizeFilter({ excludeArtists: ['周杰伦'] });
const fBoth = normalizeFilter({ artists: ['周杰伦', '林俊杰'], excludeArtists: ['周杰伦'] });
const fGenre = normalizeFilter({ smalls: ['华语流行'], excludeArtists: ['周杰伦'] });
const fOld = normalizeFilter({ artists: ['周杰伦'] });
const out = {
  empty: emptyFilter(),
  oldExcluded: fOld.excludeArtists,
  only: rowsForFilter(fOnly).map(r => r.title),
  both: rowsForFilter(fBoth).map(r => r.title),
  genre: rowsForFilter(fGenre).map(r => r.title),
  onlyEmpty: filterIsEmpty(fOnly),
  summary: wizardExcludedArtistSummary(fOnly),
  removed: wizardExcludedCount(fOnly, rowsForFilter(fOnly)),
};
console.log(JSON.stringify(out));
""".replace("__FUNCS__", funcs)
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as fh:
            fh.write(script)
            path = fh.name
        try:
            proc = subprocess.run([node, path], capture_output=True, text=True, encoding="utf-8", timeout=30)
        finally:
            Path(path).unlink(missing_ok=True)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        out = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(out["empty"]["excludeArtists"], [])
        self.assertEqual(out["oldExcluded"], [])
        self.assertEqual(out["only"], ["江南", "合作曲", "古风"])
        self.assertEqual(out["both"], ["江南", "合作曲"])
        self.assertEqual(out["genre"], ["江南", "合作曲"])
        self.assertFalse(out["onlyEmpty"])
        self.assertEqual(out["summary"], "已剔除：周杰伦")
        self.assertEqual(out["removed"], 2)


if __name__ == "__main__":
    unittest.main()