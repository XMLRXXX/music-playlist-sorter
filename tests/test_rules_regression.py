from __future__ import annotations

import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from music_sorter.classifier import classify_rows
from music_sorter.rules import Rules
from music_sorter.storage import read_csv


EXPECTED_883 = {
    "华语流行": 461,
    "华语独立摇滚": 96,
    "电子纯音乐": 92,
    "网络热歌": 47,
    "日系ACG": 43,
    "phonk": 40,
    "欧美流行": 39,
    "古风": 24,
    "粤语金曲": 19,
    "K-POP": 18,
    "喊麦": 4,
}


class RulesRegressionTest(unittest.TestCase):
    def test_883_old_snapshot_regression(self):
        fixture = ROOT / "tests" / "fixtures" / "songs_classified_883.csv"
        rows = read_csv(fixture)
        self.assertEqual(len(rows), 883)
        rules = Rules(user_dir=Path(tempfile.mkdtemp(prefix="ms-user-rules-")))
        out = classify_rows(rows, rules, use_llm=False)
        counts = dict(Counter(r["分类"] for r in out))
        self.assertEqual(counts, EXPECTED_883)
        mismatches = [
            (a["歌名"], a["歌手"], a["分类"], b["分类"])
            for a, b in zip(rows, out)
            if a["分类"] != b["分类"]
        ]
        self.assertEqual(mismatches, [], f"旧 883 首回归不一致：{mismatches[:5]}")

    def test_override_priority(self):
        with tempfile.TemporaryDirectory() as tmp:
            rules = Rules(user_dir=Path(tmp))
            rules.add_override("古风", "测试歌曲", "测试歌手")
            self.assertEqual(rules.classify("测试歌曲", "测试歌手"), "古风")
            # 人工覆盖优先级高于歌手映射 / 关键词
            self.assertEqual(Rules(user_dir=Path(tmp)).classify("测试歌曲", "测试歌手"), "古风")


if __name__ == "__main__":
    unittest.main()