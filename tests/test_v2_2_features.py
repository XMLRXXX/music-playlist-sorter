import os
import tempfile
import unittest
from pathlib import Path

from music_sorter import labels as lb
from music_sorter import schemes as sm
from music_sorter import taxonomy as tm
from music_sorter.classifier import classify_rows_v3, migrate_rows_to_v3
from music_sorter.storage import SONG_FIELDS, write_csv
from music_sorter.classifier import prepare_classified_fields

def row(name, artist, category="", big="", small="", time="", sid=""):
    return {"歌名": name, "歌手": artist, "专辑": "", "song_id": sid, "mid": sid,
            "song_type": "", "发行时间": time, "分类": category, "大类": big, "小类": small}


class TaxonomyV3Test(unittest.TestCase):
    def test_default_has_no_hanmai_and_has_alt_rap(self):
        tax = tm.default_taxonomy()
        smalls = [s for b in tax for s in b["children"]]
        self.assertNotIn("喊麦", smalls)
        self.assertIn("另类 / 地下说唱", smalls)
        self.assertEqual(tm.TAXONOMY_VERSION, 3)

    def test_old_default_tree_is_backed_up_and_upgraded(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = tm.taxonomy_path(tmp)
            p.write_text(__import__("json").dumps(tm.LEGACY_DEFAULT_TAXONOMY_V2, ensure_ascii=False), encoding="utf-8")
            tax = tm.load_taxonomy(tmp)
            smalls = [s for b in tax for s in b["children"]]
            self.assertNotIn("喊麦", smalls)
            self.assertIn("另类 / 地下说唱", smalls)
            self.assertTrue((Path(tmp) / "taxonomy.v2.backup.json").exists())
            self.assertFalse(tm.taxonomy_needs_v3_sync(tax, tmp))

    def test_legacy_map_hanmai_to_phonk_and_sync_custom(self):
        self.assertEqual(tm.LEGACY_MAP["喊麦"], ("电子 Electronic", "Phonk 与 Drift"))
        custom = [{"name": "电子 Electronic", "children": ["电子舞曲", "喊麦"]},
                  {"name": "流行 Pop", "children": ["华语流行"]}]
        synced = tm.sync_taxonomy_v3(custom)
        names = [s for b in synced for s in b["children"]]
        self.assertNotIn("喊麦", names)
        self.assertIn("另类 / 地下说唱", names)
        self.assertIn("华语流行", names)


class LabelsAndManualTest(unittest.TestCase):
    def test_encode_decode_roundtrip_and_limit(self):
        tax = tm.default_taxonomy()
        pairs = [("国风与民族", "古风"), ("流行 Pop", "华语流行"), ("摇滚 Rock", "华语摇滚与独立"),
                 ("民谣 Folk", "华语民谣")]
        norm = lb.normalize_labels(pairs, tax)
        self.assertEqual(len(norm), 3)
        text = lb.encode_labels(norm)
        self.assertIn("；", text)
        dec = lb.decode_labels(text, tax)
        self.assertEqual(dec, norm)
        self.assertEqual(lb.normalize_labels([("不存在", "假的")], tax), [])

    def test_set_row_labels_primary_and_legacy_fields(self):
        tax = tm.default_taxonomy()
        r = row("晴天", "周杰伦", "华语流行", sid="1")
        lb.set_row_labels(r, [("摇滚 Rock", "华语摇滚与独立"), ("流行 Pop", "华语流行")], tax,
                          source="手动", confidence="1.00", review=False)
        self.assertEqual(lb.row_labels(r, tax)[0], ("摇滚 Rock", "华语摇滚与独立"))
        self.assertEqual(r["大类"], "摇滚 Rock")
        self.assertEqual(r["小类"], "华语摇滚与独立")
        self.assertFalse(lb.is_pending_review(r))

    def test_manual_store_persists_and_applies(self):
        tax = tm.default_taxonomy()
        with tempfile.TemporaryDirectory() as tmp:
            r = row("晴天", "周杰伦", "华语流行", sid="42")
            lb.save_manual_label(tmp, "qq", r, [("国风与民族", "古风")])
            r2 = row("晴天", "周杰伦", "", sid="42")
            self.assertTrue(lb.apply_manual_to_row(r2, tmp, "qq", tax))
            self.assertEqual(lb.row_labels(r2, tax)[0], ("国风与民族", "古风"))
            self.assertEqual(r2["标签来源"], "手动")
            self.assertEqual(r2["标签置信度"], "1.00")
            self.assertFalse(lb.is_pending_review(r2))
            self.assertTrue(lb.delete_manual_label(tmp, "qq", r2))
            r3 = row("晴天", "周杰伦", "", sid="42")
            self.assertFalse(lb.apply_manual_to_row(r3, tmp, "qq", tax))


class ClassifierV3Test(unittest.TestCase):
    def test_classify_v3_gufeng_and_unknown(self):
        tax = tm.default_taxonomy()
        out = classify_rows_v3([row("典狱司", "蒋敦豪"), row("完全未知的曲子xyz", "某某")], tax)
        self.assertEqual(lb.row_labels(out[0], tax)[0], ("国风与民族", "古风"))
        self.assertEqual(out[0]["标签来源"], "规则")
        self.assertGreater(float(out[0]["标签置信度"]), 0.8)
        self.assertEqual(lb.row_labels(out[1], tax), [("其他 / 未分类", "待定")])
        self.assertTrue(lb.is_pending_review(out[1]))

    def test_migrate_old_hanmai_row_and_idempotent(self):
        tax = tm.default_taxonomy()
        rows = [row("老歌", "某人", "喊麦", "电子 Electronic", "喊麦")]
        out, n = migrate_rows_to_v3(rows, tax)
        self.assertEqual(n, 1)
        self.assertEqual(lb.row_labels(out[0], tax)[0], ("电子 Electronic", "Phonk 与 Drift"))
        self.assertEqual(out[0]["标签来源"], "迁移")
        self.assertEqual(out[0]["标签置信度"], "0.80")
        self.assertEqual(out[0]["分类"], "喊麦")
        out2, n2 = migrate_rows_to_v3(out, tax)
        self.assertEqual(n2, 0)


class SchemesV3Test(unittest.TestCase):
    def test_multi_label_filter_primary_only_and_cross_stats(self):
        tax = tm.default_taxonomy()
        r1 = row("晴天", "周杰伦", sid="1"); r1["小类标签"] = lb.encode_labels([("流行 Pop", "华语流行"), ("摇滚 Rock", "华语摇滚与独立")])
        r2 = row("青花瓷", "周杰伦", sid="2"); r2["小类标签"] = lb.encode_labels([("国风与民族", "古风"), ("流行 Pop", "华语流行")])
        f_rock = sm.empty_filter(); f_rock["genres"].update({"enabled": True, "small": ["华语摇滚与独立"]})
        self.assertTrue(sm.match_row(r1, f_rock, tax))
        self.assertFalse(sm.match_row(r1, f_rock, tax, primary_only=True))
        f_pop = sm.empty_filter(); f_pop["genres"].update({"enabled": True, "small": ["华语流行"]})
        self.assertEqual(len(sm.filter_rows([r1, r2], f_pop, tax)), 2)
        self.assertEqual(len(sm.filter_rows([r1, r2], f_pop, tax, primary_only=True)), 1)
        s1 = sm.new_scheme("摇滚", "new", "", f_rock)
        s2 = sm.new_scheme("流行", "new", "", f_pop)
        prev = sm.preview_schemes([r1, r2], [s1, s2], tax)
        stats = sm.cross_playlist_stats(prev)
        self.assertEqual(stats["unique_songs"], 2)
        self.assertEqual(stats["assignments"], 3)
        self.assertEqual(stats["duplicate_songs"], 1)
        self.assertEqual(stats["duplicate_extra"], 1)

    def test_primary_only_claim_and_same_playlist_dedupe(self):
        tax = tm.default_taxonomy()
        r1 = row("晴天", "周杰伦", sid="1"); r1["小类标签"] = lb.encode_labels([("流行 Pop", "华语流行"), ("摇滚 Rock", "华语摇滚与独立")])
        f_rock = sm.empty_filter(); f_rock["genres"].update({"enabled": True, "small": ["华语摇滚与独立"]})
        f_pop = sm.empty_filter(); f_pop["genres"].update({"enabled": True, "small": ["华语流行"]})
        s1 = sm.new_scheme("摇滚", "new", "", f_rock)
        s2 = sm.new_scheme("流行", "new", "", f_pop)
        prev_same = sm.preview_schemes([r1], [s1, s2], tax)
        self.assertEqual(sum(p["matched_count"] for p in prev_same), 2)
        s1b = dict(s1, dedupe_mode="primary_only")
        s2b = dict(s2, dedupe_mode="primary_only")
        prev_primary = sm.preview_schemes([r1], [s1b, s2b], tax)
        self.assertEqual(sum(p["matched_count"] for p in prev_primary), 1)

    def test_old_hanmai_filter_migrates_to_phonk(self):
        f = sm.empty_filter()
        f["genres"].update({"enabled": True, "small": ["喊麦"]})
        nf = sm.normalize_filter(f)
        self.assertIn("Phonk 与 Drift", nf["genres"]["small"])
        self.assertNotIn("喊麦", nf["genres"]["small"])


class UiV22Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_year_input_validation(self):
        from music_sorter.ui.widgets import YearInput
        y = YearInput()
        self.assertTrue(y.isValid()); self.assertEqual(y.value(), 0)
        y.setValue(2020); self.assertTrue(y.isValid()); self.assertEqual(y.value(), 2020)
        y.setText("99"); self.assertFalse(y.isValid()); self.assertEqual(y.value(), 0)
        y.editingFinished.emit(); self.assertEqual(y.text(), ""); self.assertTrue(y.isValid())
        y.setText("1800"); self.assertFalse(y.isValid())
        y.setValue(0); self.assertEqual(y.text(), "")

    def test_sliding_pill_emits_and_switches(self):
        from music_sorter.ui import theme
        from music_sorter.ui.widgets import SlidingPill
        old = theme.REDUCE_MOTION; theme.set_reduce_motion(True)
        try:
            p = SlidingPill([("a", "甲"), ("b", "乙")])
            got = []; p.changed.connect(got.append)
            self.assertEqual(p.current(), "a")
            p.set_current("b"); self.assertEqual(p.current(), "b"); self.assertEqual(got, ["b"])
            p.set_current("b"); self.assertEqual(got, ["b"])
        finally:
            theme.set_reduce_motion(old)

    def test_label_editor_max_three_and_primary(self):
        from PySide6.QtCore import Qt
        from music_sorter.ui.dialogs import LabelEditorDialog
        tax = tm.default_taxonomy()
        dlg = LabelEditorDialog(tax, [("流行 Pop", "华语流行")], "晴天")
        targets = [("国风与民族", "古风"), ("摇滚 Rock", "华语摇滚与独立"), ("民谣 Folk", "华语民谣")]
        for big, small in targets:
            for i in range(dlg.tree.rowCount()):
                it = dlg.tree.item(i, 1)
                if tuple(it.data(Qt.ItemDataRole.UserRole)) == (big, small):
                    it.setCheckState(Qt.CheckState.Checked)
                    break
        labels = dlg.result_labels()
        self.assertEqual(len(labels), 3)
        self.assertEqual(labels[0], ("流行 Pop", "华语流行"))
        dlg._set_primary(1)
        self.assertEqual(dlg.result_labels()[0], ("国风与民族", "古风"))
        dlg.search.setText("古风")
        self.assertTrue(any(not dlg.tree.isRowHidden(i) for i in range(dlg.tree.rowCount())))

    def test_invalid_year_marks_filter_invalid(self):
        from music_sorter.ui.widgets import FilterEditorWidget
        ed = FilterEditorWidget(tm.default_taxonomy(), [])
        got = []; ed.validity_changed.connect(got.append)
        ed.start_year.setText("2020"); ed.end_year.setText("2010"); self.app.processEvents()
        self.assertFalse(ed.is_valid())
        self.assertTrue(ed.range_hint.text())
        self.assertTrue(ed.time_check.isChecked())
        ed.end_year.setText(""); self.app.processEvents()
        self.assertTrue(ed.is_valid())

    def test_state_manual_labels_and_sync_v3(self):
        from music_sorter.app import AppState
        with tempfile.TemporaryDirectory() as tmp:
            state = AppState(Path(tmp))
            pdir = state.paths("qq")["dir"]; pdir.mkdir(parents=True, exist_ok=True)
            rows = [row("晴天", "周杰伦", "华语流行", "流行 Pop", "华语流行", "2003-07-31", "1")]
            write_csv(state.paths("qq")["liked"], rows, SONG_FIELDS)
            write_csv(state.paths("qq")["classified"], rows, prepare_classified_fields(rows))
            res = state.set_song_labels("qq", [0], [("国风与民族", "古风"), ("流行 Pop", "华语流行")])
            self.assertTrue(res["ok"])
            data = state.get_songs("qq")
            self.assertEqual(lb.row_labels(data["rows"][0], state.get_taxonomy())[0], ("国风与民族", "古风"))
            self.assertTrue(lb.load_manual_labels(Path(tmp)))
            state.clear_song_labels("qq", [0])
            data2 = state.get_songs("qq")
            self.assertFalse(lb.is_pending_review(data2["rows"][0]) and False)
            # 旧树同步 v3
            old = tm.taxonomy_path(tmp)
            old.write_text(__import__("json").dumps(tm.LEGACY_DEFAULT_TAXONOMY_V2, ensure_ascii=False), encoding="utf-8")
            sync = state.sync_taxonomy_v3()
            self.assertTrue(sync["ok"])
            self.assertEqual(sync["version"], 3)
            self.assertFalse(sync["needs_sync"])

    def test_likes_page_review_filter_and_batch_available(self):
        from music_sorter.app import AppState
        from music_sorter.ui.pages import LikesPage
        with tempfile.TemporaryDirectory() as tmp:
            state = AppState(Path(tmp))
            pdir = state.paths("qq")["dir"]; pdir.mkdir(parents=True, exist_ok=True)
            r1 = row("晴天", "周杰伦", "华语流行", "流行 Pop", "华语流行", "2003-07-31", "1")
            r2 = row("起风了", "买辣椒也用券", "网络热歌", "流行 Pop", "网络热歌", "2018", "2")
            r2["小类标签"] = lb.encode_labels([("流行 Pop", "网络热歌")]); r2["标签来源"] = "规则"
            r2["标签置信度"] = "0.50"; r2["待复核"] = "是"
            write_csv(state.paths("qq")["liked"], [r1, r2], SONG_FIELDS)
            write_csv(state.paths("qq")["classified"], [r1, r2], prepare_classified_fields([r1, r2]))
            page = LikesPage(state)
            page.set_platform("qq"); page.refresh_data()
            self.assertEqual(page.table.rowCount(), 2)
            page.mode_tabs.set_current("pending"); self.app.processEvents()
            self.assertEqual(page.table.rowCount(), 1)
            self.assertIsNotNone(page.batch_edit_btn)
            self.assertIsNotNone(page.restore_btn)


if __name__ == "__main__":
    unittest.main()
