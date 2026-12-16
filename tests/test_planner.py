from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from music_sorter.planner import build_plan, run_apply, verify_playlists


class FakeProvider:
    platform = "qq"

    def __init__(self, playlists=None):
        self.playlists = [dict(p) for p in (playlists or [])]
        self.created = []
        self.added = []
        self._next_id = 100

    def list_playlists(self):
        return [dict(p) for p in self.playlists]

    def create_playlist(self, name):
        self._next_id += 1
        p = {"id": str(self._next_id), "name": name, "track_count": 0}
        self.playlists.append(p)
        self.created.append(name)
        return dict(p)

    def add_tracks(self, playlist_id, rows, batch=50, sleep=0.0, progress=None, cancel_check=None):
        rows = list(rows)
        self.added.append((str(playlist_id), len(rows)))
        for p in self.playlists:
            if str(p["id"]) == str(playlist_id):
                p["track_count"] = int(p["track_count"]) + len(rows)
        return {"submitted": len(rows), "ok": len(rows), "failed": [], "cancelled": False}


ROWS = [
    {"歌名": "p1", "歌手": "a", "分类": "phonk"},
    {"歌名": "p2", "歌手": "b", "分类": "phonk"},
    {"歌名": "a1", "歌手": "c", "分类": "日系ACG"},
    {"歌名": "a2", "歌手": "d", "分类": "日系ACG"},
    {"歌名": "a3", "歌手": "e", "分类": "日系ACG"},
    {"歌名": "g1", "歌手": "f", "分类": "古风"},
    {"歌名": "u1", "歌手": "g", "分类": "待定"},
]


class PlannerTest(unittest.TestCase):
    def test_plan_and_apply(self):
        provider = FakeProvider([
            {"id": "10", "name": "phonk", "track_count": 3},
            {"id": "11", "name": "日系ACG", "track_count": 2},
        ])
        plan = build_plan(provider, ROWS)
        self.assertEqual(plan["total_target"], 6)
        by_cat = {c["category"]: c for c in plan["categories"]}
        self.assertNotIn("待定", by_cat)
        self.assertTrue(by_cat["phonk"]["exists"])
        self.assertEqual(by_cat["phonk"]["action"], "add_to_existing")
        self.assertTrue(by_cat["古风"]["will_create"])

        dry = run_apply(provider, ROWS, dry_run=True)
        self.assertTrue(dry["dry_run"])
        self.assertEqual(provider.created, [])
        self.assertEqual(provider.added, [])

        with tempfile.TemporaryDirectory() as tmp:
            report_path = Path(tmp) / "apply_report.json"
            result = run_apply(provider, ROWS, report_path=report_path, sleep=0)
            self.assertEqual(result["total_submitted"], 6)
            self.assertEqual(result["total_ok"], 6)
            self.assertEqual(provider.created, ["古风"])
            self.assertTrue(report_path.exists())
            # 第二次执行时不应再次创建古风歌单
            result2 = run_apply(provider, ROWS, report_path=report_path, sleep=0)
            self.assertEqual(provider.created, ["古风"])
            self.assertEqual(result2["total_ok"], 6)

    def test_qq_phonk_missing_not_created(self):
        provider = FakeProvider([{"id": "11", "name": "日系ACG", "track_count": 2}])
        plan = build_plan(provider, ROWS)
        by_cat = {c["category"]: c for c in plan["categories"]}
        self.assertFalse(by_cat["phonk"]["will_create"])
        self.assertEqual(by_cat["phonk"]["action"], "skip_missing")
        with tempfile.TemporaryDirectory() as tmp:
            result = run_apply(provider, ROWS, report_path=Path(tmp) / "r.json", sleep=0)
            self.assertNotIn("phonk", provider.created)
            self.assertIn("phonk", result["report"]["categories"])
            self.assertIn("不自动新建", result["report"]["categories"]["phonk"]["error"])
            self.assertEqual(result["total_ok"], 4)  # 日系ACG 3 + 古风 1

    def test_only_filter_and_verify(self):
        provider = FakeProvider([{"id": "11", "name": "日系ACG", "track_count": 3}])
        result = run_apply(provider, ROWS, only=["日系ACG"], sleep=0)
        self.assertEqual(provider.created, [])
        self.assertEqual(result["total_ok"], 3)
        # 让日系ACG 恰好 3 首；其余分类未建/未加
        provider.playlists = [{"id": "11", "name": "日系ACG", "track_count": 3}]
        verify = verify_playlists(provider, ROWS)
        rows = {r["category"]: r for r in verify["rows"]}
        self.assertEqual(rows["日系ACG"]["status"], "ok")
        self.assertEqual(rows["古风"]["status"], "missing_playlist")
        self.assertEqual(rows["phonk"]["status"], "missing_playlist")
        self.assertFalse(verify["all_ok"])


if __name__ == "__main__":
    unittest.main()