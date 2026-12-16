import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def mkrow(title, artist, sid, **extra):
    row = {
        "歌名": title, "歌手": artist, "专辑": "", "song_id": str(sid),
        "mid": "", "song_type": "0", "发行时间": "2020",
        "分类": "", "大类": "", "小类": "", "小类标签": "",
        "标签来源": "", "标签置信度": "", "待复核": "",
    }
    row.update(extra)
    return row


def classified_row(title, artist, sid, big, small, tags="", review=""):
    return mkrow(title, artist, sid, 大类=big, 小类=small, 小类标签=tags, 待复核=review)


class FakeProvider:
    platform = "qq"

    def __init__(self, playlists, tracks=None):
        self.playlists = [dict(p) for p in playlists]
        self.tracks = {str(k): [dict(r) for r in v] for k, v in (tracks or {}).items()}
        self.add_calls = []
        self.list_tracks_calls = 0

    def list_playlists(self):
        return [dict(p) for p in self.playlists]

    def list_tracks(self, pid):
        self.list_tracks_calls += 1
        if str(pid) not in self.tracks:
            raise RuntimeError("playlist not found")
        return [dict(r) for r in self.tracks[str(pid)]]

    def add_tracks(self, pid, rows, batch=50, sleep=0.6, progress=None, cancel_check=None):
        rows = [dict(r) for r in rows]
        self.add_calls.append((str(pid), rows))
        self.tracks.setdefault(str(pid), []).extend(rows)
        if progress:
            progress(f"added {len(rows)}")
        return {"submitted": len(rows), "ok": len(rows), "failed": [], "cancelled": False}


class LikesJoinCoreTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_unclassified_helper(self):
        from music_sorter.labels import is_unclassified
        from music_sorter.taxonomy import default_taxonomy

        tax = default_taxonomy()
        pending = classified_row("a", "x", 1, "其他 / 未分类", "待定")
        other = classified_row("b", "x", 2, "其他 / 未分类", "其他风格")
        with_extra = classified_row(
            "c", "x", 3, "其他 / 未分类", "待定",
            tags="其他 / 未分类/待定；流行 Pop/华语流行")
        normal = classified_row("d", "x", 4, "流行 Pop", "华语流行", tags="流行 Pop/华语流行")
        self.assertTrue(is_unclassified(pending, tax))
        self.assertTrue(is_unclassified(other, tax))
        self.assertFalse(is_unclassified(with_extra, tax))
        self.assertFalse(is_unclassified(normal, tax))

    def test_prepare_groups_primary_only_dedupe_and_skip_unclassified(self):
        from music_sorter.likes_join import prepare_likes_groups
        from music_sorter.taxonomy import default_taxonomy

        tax = default_taxonomy()
        r1 = classified_row(
            "a", "x", 1, "国风与民族", "古风",
            tags="国风与民族/古风；流行 Pop/华语流行")
        r2 = classified_row("b", "x", 2, "流行 Pop", "华语流行", tags="流行 Pop/华语流行")
        r3 = classified_row("c", "x", 3, "其他 / 未分类", "待定")
        dup = dict(r1)
        prepared = prepare_likes_groups([r1, r2, r3, dup], tax)
        self.assertEqual([g["key"] for g in prepared["groups"]],
                         ["流行 Pop/华语流行", "国风与民族/古风"])
        # 多标签歌曲只按主分类归入古风，不会进入附加标签的华语流行组
        self.assertEqual([r["歌名"] for r in prepared["groups"][0]["rows"]], ["b"])
        self.assertEqual([r["歌名"] for r in prepared["groups"][1]["rows"]], ["a"])
        self.assertEqual([r["歌名"] for r in prepared["skipped"]], ["c"])
        self.assertEqual(prepared["total"], 3)

    def test_mapping_persistence_and_initial_resolution(self):
        from music_sorter.likes_join import (
            load_playlist_mapping, remember_valid_choices, resolve_initial_choices,
            save_playlist_mapping,
        )
        from music_sorter.taxonomy import default_taxonomy

        with tempfile.TemporaryDirectory() as tmp:
            playlists = [
                {"id": "p1", "name": "古风", "kind": "created", "track_count": 2},
                {"id": "p2", "name": "华语流行", "kind": "created", "track_count": 3},
                {"id": "like", "name": "古风", "kind": "liked", "track_count": 99},
            ]
            save_playlist_mapping(tmp, "qq", {
                "国风与民族/古风": {"playlist_id": "p1", "playlist_name": "古风"},
                "摇滚 Rock/华语摇滚与独立": {"playlist_id": "deleted", "playlist_name": "旧摇滚歌单"},
            })
            loaded = load_playlist_mapping(tmp, "qq")
            self.assertEqual(loaded["国风与民族/古风"]["playlist_id"], "p1")
            self.assertEqual(loaded["摇滚 Rock/华语摇滚与独立"]["playlist_name"], "旧摇滚歌单")

            groups = [
                {"key": "国风与民族/古风", "small": "古风"},
                {"key": "欣赏默认/华语流行", "small": "华语流行"},
                {"key": "摇滚 Rock/华语摇滚与独立", "small": "华语摇滚与独立"},
            ]
            init = resolve_initial_choices(groups, playlists, loaded)
            self.assertEqual(init["国风与民族/古风"]["playlist_id"], "p1")
            self.assertFalse(init["国风与民族/古风"]["invalid_saved"])
            # 没有记忆时自动匹配同名自建歌单（排除只读喜欢歌单）
            self.assertEqual(init["欣赏默认/华语流行"]["playlist_id"], "p2")
            self.assertTrue(init["欣赏默认/华语流行"]["auto_matched"])
            # 记忆里的歌单已不存在：不静默换成别的，必须提示重选
            self.assertEqual(init["摇滚 Rock/华语摇滚与独立"]["playlist_id"], "")
            self.assertTrue(init["摇滚 Rock/华语摇滚与独立"]["invalid_saved"])

            choices = {
                "国风与民族/古风": "p2",
                "欣赏默认/华语流行": "p2",
                "摇滚 Rock/华语摇滚与独立": "p1",
            }
            remember_valid_choices(tmp, "qq", groups, choices, playlists)
            loaded2 = load_playlist_mapping(tmp, "qq")
            self.assertEqual(loaded2["国风与民族/古风"]["playlist_id"], "p2")
            self.assertEqual(loaded2["欣赏默认/华语流行"]["playlist_id"], "p2")
            self.assertEqual(loaded2["摇滚 Rock/华语摇滚与独立"]["playlist_id"], "p1")

    def test_preview_and_apply_join_with_backup_and_dedupe(self):
        from music_sorter.classifier import prepare_classified_fields
        from music_sorter.likes_join import (
            build_join_preview, prepare_likes_groups, run_likes_join, summarize_join_preview,
        )
        from music_sorter.storage import read_json, read_csv, write_csv
        from music_sorter.taxonomy import default_taxonomy

        tax = default_taxonomy()
        rows = [
            classified_row("古风A", "甲", 1, "国风与民族", "古风", tags="国风与民族/古风"),
            classified_row("古风B", "甲", 2, "国风与民族", "古风", tags="国风与民族/古风"),
            classified_row("流行C", "乙", 3, "流行 Pop", "华语流行", tags="流行 Pop/华语流行"),
            classified_row("摇滚D", "丙", 4, "摇滚 Rock", "华语摇滚与独立", tags="摇滚 Rock/华语摇滚与独立"),
            classified_row("待定E", "丁", 5, "其他 / 未分类", "待定"),
        ]
        prepared = prepare_likes_groups(rows, tax)
        groups = prepared["groups"]
        playlists = [
            {"id": "p1", "name": "古风", "kind": "created", "track_count": 1},
            {"id": "p2", "name": "华语流行", "kind": "created", "track_count": 0},
        ]
        provider = FakeProvider(playlists, {"p1": [rows[0]], "p2": []})
        choices = {
            "国风与民族/古风": "p1",
            "流行 Pop/华语流行": "p2",
            "摇滚 Rock/华语摇滚与独立": "",
        }
        previews = build_join_preview(provider, groups, choices, playlists=playlists)
        by_key = {p["key"]: p for p in previews}
        self.assertEqual(by_key["国风与民族/古风"]["status"], "ready")
        self.assertEqual(by_key["国风与民族/古风"]["will_add_count"], 1)
        self.assertEqual(by_key["国风与民族/古风"]["already_count"], 1)
        self.assertEqual(by_key["流行 Pop/华语流行"]["will_add_count"], 1)
        self.assertEqual(by_key["摇滚 Rock/华语摇滚与独立"]["status"], "unmapped")
        summary = summarize_join_preview(previews, skipped_unclassified=len(prepared["skipped"]))
        self.assertEqual(summary["will_add"], 2)
        self.assertEqual(summary["already"], 1)
        self.assertEqual(summary["skipped_unclassified"], 1)
        self.assertEqual(summary["skipped_unmapped"], 1)
        self.assertEqual(summary["target_playlists"], 2)

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            paths = {
                "classified": data_dir / "qq" / "classified_songs.csv",
            }
            paths["classified"].parent.mkdir(parents=True, exist_ok=True)
            write_csv(paths["classified"], rows, prepare_classified_fields(rows))
            before = paths["classified"].read_text(encoding="utf-8")
            res = run_likes_join(provider, previews, data_dir, "qq", batch=10, sleep=0.0)
            self.assertEqual(res["total_ok"], 2)
            self.assertEqual(res["total_submitted"], 2)
            self.assertFalse(res["cancelled"])
            self.assertTrue(Path(res["backup"]).exists())
            backup = read_json(res["backup"], {})
            self.assertIn("p1", backup["playlists"])
            self.assertIn("p2", backup["playlists"])
            self.assertEqual([r["歌名"] for r in backup["playlists"]["p1"]["tracks"]], ["古风A"])
            # 按词库顺序处理：流行 Pop 在国风与民族之前
            self.assertEqual(provider.add_calls, [
                ("p2", [rows[2]]),
                ("p1", [rows[1]]),
            ])
            report = read_json(Path(tmp) / "qq" / "likes_join_report.json", {})
            self.assertEqual(report["total_ok"], 2)
            self.assertEqual(report["groups"]["国风与民族/古风"]["status"], "done")
            # 不修改喜欢/分类数据
            self.assertEqual(paths["classified"].read_text(encoding="utf-8"), before)

            # 再预览应全部已在歌单，第二次执行不会重复添加
            previews2 = build_join_preview(provider, groups, choices, playlists=playlists)
            by_key2 = {p["key"]: p for p in previews2}
            self.assertEqual(by_key2["国风与民族/古风"]["status"], "already")
            self.assertEqual(by_key2["国风与民族/古风"]["will_add_count"], 0)
            self.assertEqual(by_key2["流行 Pop/华语流行"]["status"], "already")
            calls_n = len(provider.add_calls)
            run_likes_join(provider, previews2, data_dir, "qq", batch=10, sleep=0.0)
            self.assertEqual(len(provider.add_calls), calls_n)

    def test_preview_expired_target(self):
        from music_sorter.likes_join import build_join_preview, prepare_likes_groups
        from music_sorter.taxonomy import default_taxonomy
        tax = default_taxonomy()
        rows = [classified_row("古风A", "甲", 1, "国风与民族", "古风")]
        groups = prepare_likes_groups(rows, tax)["groups"]
        provider = FakeProvider([{"id": "p1", "name": "古风", "kind": "created"}])
        previews = build_join_preview(provider, groups, {"国风与民族/古风": "missing"}, playlists=provider.playlists)
        self.assertEqual(previews[0]["status"], "expired")
        self.assertIn("失效", previews[0]["note"])
        self.assertEqual(previews[0]["will_add_count"], 0)

    def test_join_dialog_mapping_ui_initial_state(self):
        from music_sorter.ui.likes_join_dialog import JoinExistingPlaylistDialog
        from music_sorter.taxonomy import default_taxonomy
        with tempfile.TemporaryDirectory() as tmp:
            rows = [classified_row("古风A", "甲", 1, "国风与民族", "古风")]
            tax = default_taxonomy()
            state = SimpleNamespace(data_dir=Path(tmp))
            with patch.object(JoinExistingPlaylistDialog, "_load_playlists", lambda self: None):
                dlg = JoinExistingPlaylistDialog(state, "qq", rows, tax)
            dlg.playlists = [
                {"id": "p1", "name": "古风", "kind": "created", "track_count": 1},
                {"id": "p2", "name": "别的歌单", "kind": "created", "track_count": 0},
            ]
            with patch("music_sorter.ui.likes_join_dialog.load_playlist_mapping", return_value={
                "国风与民族/古风": {"playlist_id": "gone", "playlist_name": "旧古风歌单"},
            }):
                dlg._init_mapping()
            self.assertTrue(dlg.invalid_saved["国风与民族/古风"])
            self.assertEqual(dlg.combos["国风与民族/古风"].currentData(), "")
            self.assertIn("旧古风歌单", dlg.combos["国风与民族/古风"].currentText())
            self.assertIn("已失效", dlg.mapping_warning.text())
            self.assertEqual(dlg.stack.currentIndex(), 1)
            dlg.deleteLater()
            self.app.processEvents()

    def test_likes_page_unclassified_filter_batch_select_and_keep_selection(self):
        from music_sorter.app import AppState
        from music_sorter.classifier import prepare_classified_fields
        from music_sorter.storage import write_csv
        from music_sorter.ui.pages import LikesPage
        from music_sorter.labels import is_unclassified, row_labels
        with tempfile.TemporaryDirectory() as tmp:
            state = AppState(Path(tmp))
            r1 = classified_row("晴天", "周杰伦", 1, "流行 Pop", "华语流行", tags="流行 Pop/华语流行")
            r2 = classified_row("未分类A", "歌手A", 2, "其他 / 未分类", "待定",
                                tags="其他 / 未分类/待定", review="是")
            r3 = classified_row("未分类B", "歌手B", 3, "其他 / 未分类", "待定",
                                tags="其他 / 未分类/待定", review="是")
            write_csv(state.paths("qq")["liked"], [r1, r2, r3], list(r1.keys()))
            write_csv(state.paths("qq")["classified"], [r1, r2, r3],
                      prepare_classified_fields([r1, r2, r3]))
            page = LikesPage(state)
            page.set_platform("qq")
            page.refresh_data()
            self.assertEqual(page.table.rowCount(), 3)
            self.assertIn("未分类 2", page.mode_tabs._options[1][1])
            page.mode_tabs.set_current("unclassified")
            self.app.processEvents()
            self.assertEqual(page.table.rowCount(), 2)
            # 表头全选
            hdr = page.table.horizontalHeaderItem(0)
            hdr.setCheckState(__import__("PySide6.QtCore", fromlist=["Qt"]).Qt.CheckState.Checked)
            page._on_header_clicked(0)
            self.assertEqual(len(page._checked_rows()), 2)
            self.assertTrue(page.join_btn.isEnabled())
            self.assertIn("加入已有歌单（2）", page.join_btn.text())

            seen_initial = {}

            class FakeLabelDialog:
                def __init__(self, taxonomy, initial, title, parent):
                    seen_initial["initial"] = list(initial)
                def exec(self):
                    return 1
                def result_labels(self):
                    return [("国风与民族", "古风")]

            with patch("music_sorter.ui.pages.LabelEditorDialog", FakeLabelDialog):
                page._batch_edit_labels()
            self.assertEqual(seen_initial["initial"], [])
            self.assertEqual(page.filter_mode, "all")
            self.assertEqual(len(page._checked_rows()), 2)
            self.assertTrue(all(not is_unclassified(r, page.state.get_taxonomy()) for r in page._checked_rows()))
            self.assertEqual(row_labels(page._checked_rows()[0], page.state.get_taxonomy())[0],
                             ("国风与民族", "古风"))
            self.assertIn("未分类 0", page.mode_tabs._options[1][1])

    def test_splash_asset_and_close_helper(self):
        from music_sorter.ui.entry import _close_boot_splash
        self.assertTrue((Path(__file__).resolve().parent.parent / "packaging" / "splash.png").exists())
        _close_boot_splash()  # 源码运行时没有 pyi_splash，也不应抛错


if __name__ == "__main__":
    unittest.main()
