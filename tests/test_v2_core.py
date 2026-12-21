import os
import tempfile
import unittest
from pathlib import Path

from music_sorter import schemes as sm
from music_sorter import taxonomy as tm
from music_sorter.storage import read_json, write_csv, write_json, song_key
from music_sorter.classifier import classify_rows_v2, prepare_classified_fields
from music_sorter.rules import Rules


def make_row(name, artist, category="", big="", small="", time=""):
    return {"歌名": name, "歌手": artist, "专辑": "", "song_id": "", "mid": "", "song_type": "",
            "发行时间": time, "分类": category, "大类": big, "小类": small}


class FakeProvider:
    platform = "qq"

    def __init__(self, fail_names=None):
        self._seq = 0
        self.playlists = []
        self.tracks = {}
        self.calls = []
        self.fail_names = set(fail_names or [])

    def _next_id(self):
        self._seq += 1
        return f"pl{self._seq}"

    def add_existing(self, name, kind="created", tracks=None):
        pid = self._next_id()
        self.playlists.append({"id": pid, "name": name, "track_count": 0, "kind": kind})
        self.tracks[pid] = list(tracks or [])
        self._sync(pid)
        return pid

    def _sync(self, pid):
        for p in self.playlists:
            if str(p["id"]) == str(pid):
                p["track_count"] = len(self.tracks.get(pid, []))

    def status(self):
        return {"platform": self.platform, "logged_in": True, "account": "测试账号", "user_id": "1"}

    def list_playlists(self):
        return [dict(p) for p in self.playlists]

    def list_tracks(self, pid):
        return [dict(r) for r in self.tracks.get(str(pid), [])]

    def create_playlist(self, name, description="", privacy=0):
        self.calls.append(("create", name))
        pid = self.add_existing(name, "created")
        return {"id": pid, "name": name, "track_count": 0}

    def add_tracks(self, pid, rows, batch=50, sleep=0.0, progress=None, cancel_check=None):
        self.calls.append(("add", str(pid), [r["歌名"] for r in rows]))
        ok, failed = 0, []
        for r in rows:
            if r.get("歌名") in self.fail_names:
                failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "模拟失败"})
                continue
            self.tracks.setdefault(str(pid), []).append(dict(r))
            ok += 1
        self._sync(pid)
        return {"submitted": len(rows), "ok": ok, "failed": failed, "cancelled": False}


class TaxonomyTest(unittest.TestCase):
    def test_default_shape_and_persistence(self):
        tax = tm.default_taxonomy()
        self.assertEqual(len(tax), 9)
        self.assertEqual(sum(len(b["children"]) for b in tax), 33)
        self.assertEqual(tm.map_legacy_to_taxonomy("华语流行", tax), ("流行 Pop", "华语流行"))
        self.assertEqual(tm.map_legacy_to_taxonomy("phonk", tax), ("电子 Electronic", "Phonk 与 Drift"))
        self.assertEqual(tm.map_legacy_to_taxonomy("未知旧类", tax)[0], "其他 / 未分类")

        tax2 = tm.add_big(tax, "二次元")
        tax2 = tm.add_small(tax2, "二次元", "VOCALOID")
        self.assertEqual(tax2[-2]["name"], "二次元")
        tax2 = tm.rename_small(tax2, "二次元", "VOCALOID", "V家")
        self.assertIn("V家", tm.taxonomy_lookup(tax2)["二次元"])
        tax2 = tm.delete_small(tax2, "二次元", "V家")
        self.assertEqual(tm.taxonomy_lookup(tax2)["二次元"], [])
        tax2 = tm.delete_big(tax2, "二次元")
        self.assertEqual(len(tax2), 9)
        with self.assertRaises(ValueError):
            tm.add_big(tax, "流行 Pop")
        with self.assertRaises(ValueError):
            tm.rename_big(tax, "其他 / 未分类", "新名字")
        with self.assertRaises(ValueError):
            tm.add_small(tax, "流行 Pop", "华语流行")

        with tempfile.TemporaryDirectory() as tmp:
            tm.save_taxonomy(tax2, tmp)
            loaded = tm.load_taxonomy(tmp)
            self.assertEqual(loaded, tm.normalize_taxonomy(tax2))

    def test_classify_v2_and_reapply(self):
        rows = [make_row("晴天", "周杰伦"), make_row("青花瓷", "周杰伦")]
        result = classify_rows_v2(rows, Rules())
        self.assertIn("大类", result[0])
        self.assertIn("小类", result[0])
        self.assertEqual(result[0]["分类"], "华语流行")
        # 删除小类后重新映射，不丢歌曲
        tax = tm.default_taxonomy()
        self.assertEqual((result[0]["大类"], result[0]["小类"]), ("流行 Pop", "华语流行"))
        tax2 = tm.delete_small(tax, result[0]["大类"], result[0]["小类"])
        mapped = [dict(r) for r in result]
        tm.apply_taxonomy(mapped, tax2)
        self.assertEqual(len(mapped), 2)
        self.assertTrue(all(r["大类"] in tm.taxonomy_lookup(tax2) for r in mapped))


class FilterTest(unittest.TestCase):
    def setUp(self):
        self.tax = tm.default_taxonomy()
        self.rows = [
            make_row("华1", "周杰伦 / 方文山", "华语流行", "流行 Pop", "华语流行", "2021-05-01"),
            make_row("华2", "林俊杰", "华语流行", "流行 Pop", "华语流行", "2015-01-01"),
            make_row("古1", "音阙诗听", "古风", "国风与民族", "古风", "2022"),
            make_row("ph1", "某歌手", "phonk", "电子 Electronic", "Phonk 与 Drift", "2020-01-01"),
            make_row("未1", "无名", "", "", "", ""),
        ]

    def test_same_dimension_or(self):
        f = sm.empty_filter()
        f["genres"].update({"enabled": True, "small": ["华语流行", "古风"]})
        got = [r["歌名"] for r in sm.filter_rows(self.rows, f, self.tax)]
        self.assertEqual(got, ["华1", "华2", "古1"])

    def test_big_genre_and_cross_dimension_and(self):
        f = sm.empty_filter()
        f["genres"].update({"enabled": True, "big": ["流行 Pop"]})
        f["artists"].update({"enabled": True, "names": ["周杰伦"]})
        got = [r["歌名"] for r in sm.filter_rows(self.rows, f, self.tax)]
        self.assertEqual(got, ["华1"])  # 主歌手取“/”前第一段

    def test_artist_primary(self):
        f = sm.empty_filter()
        f["artists"].update({"enabled": True, "names": ["周杰伦", "某歌手"]})
        got = [r["歌名"] for r in sm.filter_rows(self.rows, f, self.tax)]
        self.assertEqual(got, ["华1", "ph1"])
        self.assertNotIn("方文山", [n for n, _ in sm.artist_counts(self.rows)])

    def test_time_period_custom_and_unknown(self):
        f = sm.empty_filter()
        f["time"].update({"enabled": True, "periods": ["2020s"]})
        self.assertEqual([r["歌名"] for r in sm.filter_rows(self.rows, f, self.tax)], ["华1", "古1", "ph1"])

        f = sm.empty_filter()
        f["time"].update({"enabled": True, "periods": [], "custom_start": 2015, "custom_end": 2016})
        self.assertEqual([r["歌名"] for r in sm.filter_rows(self.rows, f, self.tax)], ["华2"])
        # 旧逻辑会和 2021 误命中，这里必须为 False
        self.assertFalse(sm.match_row(self.rows[0], f, self.tax))
        self.assertFalse(sm.match_row(self.rows[2], f, self.tax))

        f = sm.empty_filter()
        f["time"].update({"enabled": True, "periods": ["unknown"]})
        self.assertEqual([r["歌名"] for r in sm.filter_rows(self.rows, f, self.tax)], ["未1"])

        f = sm.empty_filter()
        f["time"].update({"enabled": True, "periods": [], "custom_start": 2020})
        self.assertEqual([r["歌名"] for r in sm.filter_rows(self.rows, f, self.tax)], ["华1", "古1", "ph1"])

    def test_legacy_and_no_active_filter(self):
        f = sm.empty_filter()
        self.assertEqual(sm.filter_rows(self.rows, f, self.tax), [])
        f["legacy"].update({"enabled": True, "names": ["古风", "phonk"]})
        self.assertEqual([r["歌名"] for r in sm.filter_rows(self.rows, f, self.tax)], ["古1", "ph1"])

    def test_validate_and_normalize(self):
        s = sm.new_scheme("", "new", "", None)
        self.assertIn("歌单名称", sm.validate_scheme(s))
        s["name"] = "我的歌单"
        self.assertIn("筛选条件", sm.validate_scheme(s))
        s["filters"]["genres"].update({"enabled": True, "small": ["华语流行"]})
        self.assertEqual(sm.validate_scheme(s), "")
        s["target"] = "existing"
        self.assertIn("已有歌单", sm.validate_scheme(s))
        s["target"] = "new"
        s["filters"]["time"].update({"enabled": True, "custom_start": 2022, "custom_end": 2010})
        self.assertIn("起始年", sm.validate_scheme(s))
        self.assertEqual(sm.validate_scheme({"name": "", "target": "skip", "filters": {}}), "")
        norm = sm.normalize_scheme({"name": "  X  ", "target": "bad", "filters": {"time": {"periods": ["bad", "2020s"]}}})
        self.assertEqual(norm["name"], "X")
        self.assertEqual(norm["target"], "new")
        self.assertEqual(norm["filters"]["time"]["periods"], ["2020s"])

    def test_preview_same_name_and_existing(self):
        f = sm.empty_filter()
        f["artists"].update({"enabled": True, "names": ["林俊杰", "周杰伦"]})
        s = sm.new_scheme("已有歌单", "new", "", f)
        playlists = [{"id": "p1", "name": "已有歌单", "kind": "created", "track_count": 1}]
        tracks = {"p1": [self.rows[0]]}
        p = sm.preview_scheme(self.rows, s, self.tax, playlists, tracks["p1"])
        self.assertEqual(p["action"], "add_to_existing")
        self.assertEqual(p["matched_count"], 2)
        self.assertEqual(p["already_count"], 1)
        self.assertEqual(p["will_add_count"], 1)
        self.assertEqual(p["expected_total"], 2)

        # preview_schemes 也要把同名可编辑歌单的已有曲目传进去
        ps = sm.preview_schemes(self.rows, [s], self.tax, playlists, tracks)
        self.assertEqual(ps[0]["will_add_count"], 1)

        # 同名但属于“喜欢/收藏”只读歌单时不复用，应新建
        liked = [{"id": "p2", "name": "已有歌单", "kind": "liked", "track_count": 2}]
        p2 = sm.preview_scheme(self.rows, s, self.tax, liked, None)
        self.assertEqual(p2["action"], "create_then_add")

        s2 = sm.new_scheme("改名了", "existing", "p1", f)
        p3 = sm.preview_scheme(self.rows, s2, self.tax, playlists, tracks["p1"])
        self.assertEqual(p3["action"], "add_to_existing")
        self.assertEqual(p3["playlist_id"], "p1")
        s3 = sm.new_scheme("失效", "existing", "nope", f)
        self.assertIn("不存在", sm.preview_scheme(self.rows, s3, self.tax, playlists)["error"])

    def test_save_load_schemes(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = sm.empty_filter(); f["genres"].update({"enabled": True, "big": ["流行 Pop"]})
            s = sm.new_scheme("流行", "new", "", f)
            sm.save_schemes(tmp, "qq", [s])
            loaded = sm.load_schemes(tmp, "qq")
            self.assertEqual(loaded[0]["id"], s["id"])
            self.assertEqual(loaded[0]["filters"]["genres"]["big"], ["流行 Pop"])
            self.assertEqual(sm.load_schemes(tmp, "netease"), [])


class RunSchemesTest(unittest.TestCase):
    def setUp(self):
        self.tax = tm.default_taxonomy()
        self.rows = [
            make_row("A1", "甲", "华语流行", "流行 Pop", "华语流行", "2021"),
            make_row("A2", "乙", "华语流行", "流行 Pop", "华语流行", "2022"),
            make_row("B1", "丙", "古风", "国风与民族", "古风", "2021"),
            make_row("B2", "丁", "phonk", "电子 Electronic", "Phonk 与 Drift", "2020"),
        ]

    def _f(self, **genres):
        f = sm.empty_filter(); f["genres"].update({"enabled": True, **genres}); return f

    def test_run_create_reuse_dedupe_and_verify(self):
        p = FakeProvider()
        existing_id = p.add_existing("旧歌单", tracks=[self.rows[0]])
        existing_b_id = p.add_existing("国风收藏", tracks=[])
        p.add_existing("喜欢", kind="liked", tracks=[self.rows[0]])
        f_hua = self._f(small=["华语流行"])
        f_gu = self._f(small=["古风"])
        schemes = [
            sm.new_scheme("新歌单", "new", "", f_hua),
            sm.new_scheme("旧歌单", "new", "", f_hua),  # 同名已存在：复用，只加差量
            sm.new_scheme("随便", "existing", existing_b_id, f_gu),
            sm.new_scheme("忽略我", "skip", "", f_hua),
            {"id": "bad", "name": "", "target": "new", "filters": f_hua},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            report_path = Path(tmp) / "report.json"
            res = sm.run_schemes(p, self.rows, schemes, self.tax, report_path, batch=10, sleep=0)
            report = read_json(report_path)
            self.assertTrue(report_path.exists())
            self.assertEqual(res["total_ok"], 2 + 1 + 1)
            self.assertEqual(len([x for x in p.playlists if x["name"] == "新歌单"]), 1)
            new_pl = next(x for x in p.playlists if x["name"] == "新歌单")
            self.assertEqual(new_pl["track_count"], 2)
            old_pl = next(x for x in p.playlists if str(x["id"]) == str(existing_id))
            self.assertEqual(old_pl["track_count"], 2)  # 原有 1 + 差量 1
            e_old = next(e for e in report["schemes"].values() if e.get("name") == "旧歌单")
            self.assertEqual((e_old["already_count"], e_old["to_add"], e_old["expected_total"]), (1, 1, 2))
            self.assertEqual(report["schemes"]["bad"]["status"], "error")
            self.assertEqual(report["schemes"]["bad"]["error"], "请填写歌单名称")
            # skip 不新建、不添加
            self.assertFalse(any(x[0] == "create" and x[1] == "忽略我" for x in p.calls))

            verify = sm.verify_schemes(p, report)
            self.assertTrue(verify["all_ok"], verify)

            # 再跑一次：幂等，不重复新建，不再添加
            creates_before = len([c for c in p.calls if c[0] == "create"])
            res2 = sm.run_schemes(p, self.rows, [schemes[0]], self.tax, batch=10, sleep=0)
            self.assertEqual(res2["total_ok"], 0)
            self.assertEqual(len([c for c in p.calls if c[0] == "create"]), creates_before)
            self.assertEqual(new_pl["track_count"], 2)

            # 数量不一致 / 歌单丢失的核对
            for pl in p.playlists:
                if pl["name"] == "新歌单":
                    pl["track_count"] = 1
            verify2 = sm.verify_schemes(p, report)
            self.assertFalse(verify2["all_ok"])
            self.assertTrue(any(r["status"] == "different" for r in verify2["rows"]))
            bad_id = next(k for k, e in report["schemes"].items() if e.get("playlist_id") == existing_b_id)
            report["schemes"][bad_id]["playlist_id"] = "gone"
            verify3 = sm.verify_schemes(p, report)
            self.assertTrue(any(r["status"] == "missing_playlist" for r in verify3["rows"]))

    def test_partial_failure_report_and_cancel(self):
        p = FakeProvider(fail_names={"A2"})
        s = sm.new_scheme("部分成功", "new", "", self._f(small=["华语流行"]))
        res = sm.run_schemes(p, self.rows, [s], self.tax, batch=10, sleep=0)
        rep = res["report"]["schemes"][s["id"]]
        self.assertEqual(rep["status"], "partial")
        self.assertEqual((rep["ok"], len(rep["failed"]), rep["expected_total"]), (1, 1, 1))
        self.assertEqual(rep["failed"][0]["歌名"], "A2")
        # 已取消：不开始后续歌单
        p2 = FakeProvider()
        res2 = sm.run_schemes(p2, self.rows, [s], self.tax, batch=10, sleep=0, cancel_check=lambda: True)
        self.assertEqual(res2["total_ok"], 0)
        self.assertEqual(res2["report"]["schemes"][s["id"]]["status"], "cancelled")
        self.assertFalse(any(c[0] == "create" for c in p2.calls))


class AppStateV2Test(unittest.TestCase):
    def test_state_taxonomy_and_schemes_roundtrip(self):
        from music_sorter.app import AppState
        from music_sorter.storage import SONG_FIELDS, write_csv
        with tempfile.TemporaryDirectory() as tmp:
            state = AppState(Path(tmp))
            tax = state.get_taxonomy()
            self.assertEqual(len(tax), 9)
            tax2 = tm.add_big(tax, "我的大类")
            saved = state.save_taxonomy(tax2)
            self.assertEqual(len(saved), 10)
            self.assertEqual(len(state.get_taxonomy()), 10)
            f = sm.empty_filter(); f["genres"].update({"enabled": True, "big": ["流行 Pop"]})
            s = sm.new_scheme("我的歌单", "new", "", f)
            state.save_schemes_for("qq", [s])
            loaded = state.get_schemes("qq")
            self.assertEqual(loaded[0]["name"], "我的歌单")
            self.assertEqual(state.get_schemes("netease"), [])
            # 写入旧分类歌曲后 get_songs 自动补 大类/小类
            pdir = state.paths("qq")["dir"]; pdir.mkdir(parents=True, exist_ok=True)
            rows = [make_row("X", "Y", "古风")]
            write_csv(state.paths("qq")["classified"], rows, prepare_classified_fields(rows))
            data = state.get_songs("qq")
            self.assertEqual(data["rows"][0]["大类"], "国风与民族")
            self.assertEqual(data["rows"][0]["小类"], "古风")

    def test_state_apply_and_verify_jobs(self):
        import time
        from music_sorter.app import AppState
        from music_sorter.storage import write_csv as wcsv
        with tempfile.TemporaryDirectory() as tmp:
            state = AppState(Path(tmp))
            p = FakeProvider()
            p.add_existing("已有", tracks=[])
            state.providers["qq"] = p
            rows = [make_row("晴天", "周杰伦", "华语流行", "流行 Pop", "华语流行", "2021"),
                    make_row("七里香", "周杰伦", "华语流行", "流行 Pop", "华语流行", "2004"),
                    make_row("青花瓷", "周杰伦", "古风", "国风与民族", "古风", "2007")]
            paths = state.paths("qq"); paths["dir"].mkdir(parents=True, exist_ok=True)
            wcsv(paths["liked"], rows, __import__("music_sorter.storage", fromlist=["SONG_FIELDS"]).SONG_FIELDS)
            wcsv(paths["classified"], rows, prepare_classified_fields(rows))
            f = sm.empty_filter(); f["artists"].update({"enabled": True, "names": ["周杰伦"]})
            f2 = sm.empty_filter(); f2["genres"].update({"enabled": True, "small": ["古风"]})
            schemes = [sm.new_scheme("周杰伦", "new", "", f), sm.new_scheme("古风合集", "existing", "pl1", f2)]
            state.start_job("apply_schemes", "qq", {"schemes": schemes, "batch": 10, "sleep": 0})
            deadline = time.time() + 5
            while state.jobs.running() and time.time() < deadline:
                time.sleep(0.02)
            snap = state.jobs.snapshot()
            self.assertEqual(snap["status"], "done", snap)
            self.assertEqual(snap["result"]["total_ok"], 4)
            self.assertTrue(paths["schemes_report"].exists())
            state.start_job("verify_schemes", "qq", {})
            deadline = time.time() + 5
            while state.jobs.running() and time.time() < deadline:
                time.sleep(0.02)
            snap = state.jobs.snapshot()
            self.assertEqual(snap["status"], "done", snap)
            self.assertTrue(snap["result"]["all_ok"], snap["result"])
            self.assertTrue(paths["schemes_verify"].exists())


class UiSmokeTest(unittest.TestCase):
    def test_main_window_offscreen_and_filter_editor(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from PySide6.QtWidgets import QApplication
        except Exception as e:  # pragma: no cover
            self.skipTest(f"PySide6 not available: {e}")
        from music_sorter.app import AppState
        from music_sorter.ui.main_window import MainWindow
        from music_sorter.ui.widgets import FilterEditorWidget
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            state = AppState(Path(tmp))
            pdir = state.paths("qq")["dir"]; pdir.mkdir(parents=True, exist_ok=True)
            rows = [make_row("华1", "周杰伦", "华语流行", "流行 Pop", "华语流行", "2021"),
                    make_row("古1", "某歌手", "古风", "国风与民族", "古风", "2022")]
            write_csv(state.paths("qq")["classified"], rows, prepare_classified_fields(rows))
            win = MainWindow(state)
            self.assertEqual(set(win.pages), {"wizard", "playlist", "likes", "taxonomy", "settings", "nowplaying", "artist"})
            win.show_page("taxonomy")
            self.assertEqual(win.taxonomy_page.tree.topLevelItemCount(), 9)
            win.show_page("likes")
            self.assertEqual(win.likes_page.table.rowCount(), 2)
            win.show_page("settings")
            win.close()

            ed = FilterEditorWidget(tm.default_taxonomy(), rows, sm.empty_filter())
            ed.genre_check.setChecked(True)
            top = ed.tree.topLevelItem(0)
            top.setCheckState(0, __import__("PySide6.QtCore", fromlist=["Qt"]).Qt.CheckState.Checked)
            f = ed.get_filter()
            self.assertTrue(f["genres"]["enabled"])
            self.assertEqual(f["genres"]["big"], ["流行 Pop"])
            self.assertEqual(len(sm.filter_rows(rows, f, tm.default_taxonomy())), 1)
            # 只勾一个小类 => 父级半选，get_filter 返回 small
            ed2 = FilterEditorWidget(tm.default_taxonomy(), rows, sm.empty_filter())
            ed2.genre_check.setChecked(True)
            ed2.tree.topLevelItem(0).child(0).setCheckState(0, __import__("PySide6.QtCore", fromlist=["Qt"]).Qt.CheckState.Checked)
            f2 = ed2.get_filter()
            self.assertEqual(f2["genres"]["small"], ["华语流行"])
            self.assertEqual(f2["genres"]["big"], [])

    def test_wizard_preview_and_scheme_cards(self):
        import time
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from music_sorter.app import AppState
        from music_sorter.ui.wizard import WizardPage
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            state = AppState(Path(tmp))
            p = FakeProvider(); p.add_existing("已有歌单", tracks=[])
            state.providers["qq"] = p
            rows = [make_row("晴天", "周杰伦", "华语流行", "流行 Pop", "华语流行", "2021"),
                    make_row("青花瓷", "周杰伦", "古风", "国风与民族", "古风", "2007")]
            paths = state.paths("qq"); paths["dir"].mkdir(parents=True, exist_ok=True)
            write_csv(paths["classified"], rows, prepare_classified_fields(rows))
            f = sm.empty_filter(); f["artists"].update({"enabled": True, "names": ["周杰伦"]})
            saved = sm.new_scheme("测试方案", "new", "", f)
            state.save_schemes_for("qq", [saved])
            w = WizardPage(state, "qq")
            w.account_status = {"logged_in": True, "account": "测试", "user_id": "1"}
            w._go_to(3)
            deadline = time.time() + 2
            while time.time() < deadline:
                app.processEvents(); time.sleep(0.01)
            w._save_schemes_now()
            w._go_to(4)
            deadline = time.time() + 3
            while w._preview_loading and time.time() < deadline:
                app.processEvents(); time.sleep(0.01)
            self.assertEqual(len(w.previews), 1)
            self.assertEqual(w.previews[0]["matched_count"], 2)
            self.assertEqual(w.preview_table.rowCount(), 1)
            self.assertEqual(w.preview_table.item(0, 1).text(), "测试方案")
            # 同步操作卡固定在滚动区外，默认窗口无需滚到底部即可点到「开始同步」
            self.assertFalse(w.preview_scroll.isAncestorOf(w.apply_btn))
            w.close()

    def test_sync_step_actions_side_by_side_and_log_pinned(self):
        import time
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from PySide6.QtWidgets import QApplication
        except Exception as e:  # pragma: no cover
            self.skipTest(f"PySide6 not available: {e}")
        from music_sorter.app import AppState
        from music_sorter.ui.main_window import MainWindow
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            state = AppState(Path(tmp))
            state.providers["qq"] = FakeProvider()
            pdir = state.paths("qq")["dir"]; pdir.mkdir(parents=True, exist_ok=True)
            rows = [make_row("华1", "周杰伦", "华语流行", "流行 Pop", "华语流行", "2021")]
            write_csv(state.paths("qq")["classified"], rows, prepare_classified_fields(rows))
            win = MainWindow(state)
            win.resize(1360, 860)
            win.show()
            w = win.pages["wizard"]
            w.account_status = {"logged_in": True, "account": "测试", "user_id": "1"}
            w._reload_data()
            w._update_sync_ui()
            w._go_to(1)
            deadline = time.time() + 0.3
            while time.time() < deadline:
                app.processEvents(); time.sleep(0.01)
            a, b = w.sync_btn.geometry(), w.import_btn.geometry()
            self.assertFalse(a.intersects(b))
            self.assertLess(a.right(), b.left())
            self.assertFalse(w.sync_scroll.isAncestorOf(w.sync_log))
            self.assertTrue(w.sync_log.isVisibleTo(w))
            win.close()

    def test_likes_select_all_header_states(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from PySide6.QtCore import Qt
            from PySide6.QtWidgets import QApplication
        except Exception as e:  # pragma: no cover
            self.skipTest(f"PySide6 not available: {e}")
        from music_sorter.app import AppState
        from music_sorter.ui.main_window import MainWindow
        from music_sorter.ui.widgets import SelectAllHeaderView
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            state = AppState(Path(tmp))
            pdir = state.paths("qq")["dir"]; pdir.mkdir(parents=True, exist_ok=True)
            rows = [make_row("华1", "周杰伦", "华语流行", "流行 Pop", "华语流行", "2021"),
                    make_row("古1", "某歌手", "古风", "国风与民族", "古风", "2022")]
            write_csv(state.paths("qq")["classified"], rows, prepare_classified_fields(rows))
            win = MainWindow(state)
            win.show_page("likes")
            lp = win.likes_page
            tbl = lp.table
            self.assertIsInstance(tbl.horizontalHeader(), SelectAllHeaderView)
            hdr = tbl.horizontalHeaderItem(0)
            self.assertEqual(hdr.checkState(), Qt.CheckState.Unchecked)
            tbl.item(0, 0).setCheckState(Qt.CheckState.Checked)
            self.assertEqual(hdr.checkState(), Qt.CheckState.PartiallyChecked)
            lp._on_header_clicked(0)
            self.assertEqual(hdr.checkState(), Qt.CheckState.Checked)
            self.assertEqual(
                sum(tbl.item(i, 0).checkState() == Qt.CheckState.Checked for i in range(tbl.rowCount())),
                tbl.rowCount())
            lp._on_header_clicked(0)
            self.assertEqual(hdr.checkState(), Qt.CheckState.Unchecked)
            self.assertEqual(
                sum(tbl.item(i, 0).checkState() == Qt.CheckState.Checked for i in range(tbl.rowCount())), 0)
            win.close()

    def test_genre_tree_checkbox_pixel_aligned_and_clickable(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            import math
            from PySide6.QtCore import Qt, QRectF
            from PySide6.QtGui import QColor, QImage, QPainter
            from PySide6.QtTest import QTest
            from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionViewItem
        except Exception as e:  # pragma: no cover
            self.skipTest(f"PySide6 is unavailable: {e}")
        from music_sorter.ui import theme
        from music_sorter.ui.widgets import (
            FilterEditorWidget, GenreCheckDelegate, paint_clean_check_indicator,
        )
        app = QApplication.instance() or QApplication([])
        prev_mode = theme.preferred_mode()
        try:
            theme.apply_theme(app, "light")
            ed = FilterEditorWidget(tm.default_taxonomy(), [], sm.empty_filter())
            self.assertIsInstance(ed.tree.itemDelegate(), GenreCheckDelegate)
            ed.resize(620, 760)
            ed.show()
            app.processEvents()
            tree = ed.tree
            top = tree.topLevelItem(0)
            child = top.child(0)
            idx = tree.indexFromItem(child)
            opt = QStyleOptionViewItem()
            tree.itemDelegate().initStyleOption(opt, idx)
            opt.widget = tree
            opt.rect = tree.visualItemRect(child)
            check_rect = tree.style().subElementRect(QStyle.SubElement.SE_ItemViewItemCheckIndicator, opt, tree)
            self.assertEqual((check_rect.width(), check_rect.height()), (16, 16))
            QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton,
                             Qt.KeyboardModifier.NoModifier, check_rect.center())
            app.processEvents()
            self.assertEqual(child.checkState(0), Qt.CheckState.Checked)
            self.assertEqual(top.checkState(0), Qt.CheckState.PartiallyChecked)
            self.assertTrue(ed.genre_check.isChecked())
            QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton,
                             Qt.KeyboardModifier.NoModifier, check_rect.center())
            app.processEvents()
            self.assertEqual(child.checkState(0), Qt.CheckState.Unchecked)
            self.assertEqual(top.checkState(0), Qt.CheckState.Unchecked)
            self.assertFalse(ed.genre_check.isChecked())
            ed.close()

            for mode in ("light", "dark"):
                theme.apply_theme(app, mode)
                border_hex = QColor(theme.BORDER_STRONG).name()
                fill_hex = QColor(theme.INPUT_BG).name()
                for dpr in (1.0, 1.25, 1.5, 1.75, 2.0):
                    img = QImage(128, 128, QImage.Format.Format_ARGB32_Premultiplied)
                    img.fill(Qt.GlobalColor.transparent)
                    img.setDevicePixelRatio(dpr)
                    painter = QPainter(img)
                    paint_clean_check_indicator(
                        painter, QRectF(0, 0, 128 / dpr, 128 / dpr),
                        Qt.CheckState.Unchecked, enabled=True,
                    )
                    painter.end()
                    side = max(8, int(math.floor(16 * dpr + 0.5)))
                    x0 = (128 - side) // 2
                    stroke = max(1, int(math.floor(1.25 * dpr + 0.5)))
                    # 边框外沿必须紧贴整数设备像素，不允许半透明虚边
                    self.assertEqual(img.pixelColor(x0 - 1, 64).alpha(), 0, (mode, dpr))
                    self.assertEqual(img.pixelColor(x0 + side, 64).alpha(), 0, (mode, dpr))
                    self.assertEqual(img.pixelColor(64, x0 - 1).alpha(), 0, (mode, dpr))
                    self.assertEqual(img.pixelColor(64, x0 + side).alpha(), 0, (mode, dpr))
                    for i in range(stroke):
                        self.assertEqual(img.pixelColor(x0 + i, 64).name(), border_hex, (mode, dpr, i))
                        self.assertEqual(img.pixelColor(x0 + side - 1 - i, 64).name(), border_hex, (mode, dpr, i))
                    self.assertEqual(img.pixelColor(x0 + stroke, 64).name(), fill_hex, (mode, dpr))
                    self.assertEqual(img.pixelColor(64, x0 + stroke).name(), fill_hex, (mode, dpr))

            theme.apply_theme(app, "dark")
            img = QImage(128, 128, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(Qt.GlobalColor.transparent)
            img.setDevicePixelRatio(1.5)
            painter = QPainter(img)
            paint_clean_check_indicator(
                painter, QRectF(0, 0, 128 / 1.5, 128 / 1.5),
                Qt.CheckState.Checked, enabled=True,
            )
            painter.end()
            white_pixels = [
                img.pixelColor(x, y)
                for x in range(56, 72) for y in range(56, 72)
                if img.pixelColor(x, y).red() > 220 and img.pixelColor(x, y).green() > 220
                and img.pixelColor(x, y).blue() > 220
            ]
            self.assertTrue(white_pixels)
        finally:
            theme.apply_theme(app, prev_mode)



class FeedbackV201Test(unittest.TestCase):
    def _app(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from PySide6.QtWidgets import QApplication
        except Exception as e:  # pragma: no cover
            self.skipTest(f"PySide6 not available: {e}")
        return QApplication.instance() or QApplication([])

    def test_filter_children_always_enabled_and_auto_enable_parent(self):
        app = self._app()
        from PySide6.QtCore import Qt
        from music_sorter.ui.widgets import FilterEditorWidget
        tax = tm.default_taxonomy()
        rows = [make_row("华1", "周杰伦", "华语流行", "流行 Pop", "华语流行", "2021"),
                make_row("古1", "某歌手", "古风", "国风与民族", "古风", "2012")]
        ed = FilterEditorWidget(tax, rows, sm.empty_filter())
        self.assertTrue(ed.tree.isEnabled())
        self.assertTrue(ed.artist_btn.isEnabled())
        self.assertTrue(ed.start_year.isEnabled() and ed.end_year.isEnabled())
        self.assertTrue(all(c.isEnabled() for c in ed.period_checks.values()))

        top = ed.tree.topLevelItem(0)  # 流行 Pop
        top.child(0).setCheckState(0, Qt.CheckState.Checked)
        self.assertTrue(ed.genre_check.isChecked())
        self.assertEqual(top.checkState(0), Qt.CheckState.PartiallyChecked)
        f = ed.get_filter()
        self.assertEqual(f["genres"]["small"], ["华语流行"])
        self.assertEqual(f["genres"]["big"], [])
        self.assertEqual([r["歌名"] for r in sm.filter_rows(rows, f, tax)], ["华1"])

        # 全选同组小类 -> 父级勾选（整类命中）
        for i in range(1, top.childCount()):
            top.child(i).setCheckState(0, Qt.CheckState.Checked)
        self.assertEqual(top.checkState(0), Qt.CheckState.Checked)
        self.assertEqual(ed.get_filter()["genres"]["big"], [top.text(0)])

        # 关闭总开关只暂停，不锁住子项；再动子项自动启用；全部清空自动关闭
        ed.genre_check.setChecked(False)
        self.assertTrue(ed.tree.isEnabled())
        child = top.child(0)
        child.setCheckState(0, Qt.CheckState.Unchecked)
        self.assertTrue(ed.genre_check.isChecked())  # 还有其它小类被选中
        self.assertTrue(ed.tree.isEnabled())
        for i in range(1, top.childCount()):
            top.child(i).setCheckState(0, Qt.CheckState.Unchecked)
        self.assertFalse(ed.genre_check.isChecked())
        self.assertTrue(ed.tree.isEnabled())

        # 时间：直接勾时间段 / 填年份，自动启用；清空自动关闭
        ed.period_checks["2020s"].setChecked(True)
        self.assertTrue(ed.time_check.isChecked())
        self.assertEqual(ed.get_filter()["time"]["periods"], ["2020s"])
        ed.period_checks["2020s"].setChecked(False)
        self.assertFalse(ed.time_check.isChecked())
        ed.start_year.setValue(2020)
        self.assertTrue(ed.time_check.isChecked())
        self.assertEqual(ed.get_filter()["time"]["custom_start"], 2020)
        ed.start_year.setValue(0)
        self.assertFalse(ed.time_check.isChecked())

        # 歌手：选好歌手自动启用，清空自动关闭
        ed._apply_artist_selection(["周杰伦"])
        self.assertTrue(ed.artist_check.isChecked())
        self.assertEqual(ed.get_filter()["artists"]["names"], ["周杰伦"])
        ed._apply_artist_selection([])
        self.assertFalse(ed.artist_check.isChecked())

    def test_stable_combo_popup_has_full_height_on_first_open(self):
        app = self._app()
        from music_sorter.ui.widgets import StableComboBox
        cb = StableComboBox()
        cb.resize(330, 36)
        for i in range(20):
            cb.addItem(f"使用已有：歌单 {i}（{i} 首）", ("existing", str(i)))
        cb.show()
        app.processEvents()
        cb.showPopup()
        app.processEvents()
        popup = cb.view().window()
        self.assertTrue(popup.isVisible())
        self.assertEqual(popup.height(), StableComboBox.MAX_VISIBLE * StableComboBox.ROW_HEIGHT + 12)
        self.assertGreaterEqual(popup.width(), cb.width())
        cb.hidePopup()
        cb.close()

    def test_playlist_tracks_stream_incrementally_and_cache_first(self):
        import threading
        import time
        app = self._app()
        from music_sorter.ui.pages import PlaylistPage

        release = threading.Event()
        rows = [make_row(f"歌{i}", "周杰伦", "华语流行", "流行 Pop", "华语流行", "2021") for i in range(4)]
        cached_row = make_row("旧快照", "周杰伦", "华语流行", "流行 Pop", "华语流行", "2020")

        class StreamProvider:
            platform = "qq"
            supports_rename = False

            def list_playlists(self):
                return [{"id": "p1", "name": "测试歌单", "track_count": 4, "kind": "created"}]

            def cached_tracks(self, pid):
                return [cached_row]

            def list_tracks(self, pid, progress=None, cancel_check=None, on_partial=None):
                if on_partial:
                    on_partial(rows[:2], 2, 4)
                release.wait(3)
                if on_partial:
                    on_partial(rows[2:], 4, 4)
                return rows

        class State:
            providers = {"qq": StreamProvider()}

            def platform(self, name):
                return self.providers[name]

        page = PlaylistPage(State(), "qq")
        page.resize(900, 600)
        page.show()
        app.processEvents()
        p = page.playlists or {"id": "p1", "name": "测试歌单", "track_count": 4, "kind": "created"}
        page._select_playlist(p, reload_tracks=True)
        deadline = time.time() + 1.5
        while time.time() < deadline:
            app.processEvents()
            if page.track_table.rowCount() == 2:
                break
            time.sleep(0.01)
        # 本地快照先秒开；服务端第一批到达后替换快照，并显示进度
        self.assertEqual(page.track_table.rowCount(), 2)
        self.assertEqual(page.track_table.item(0, 1).text(), "歌0")
        self.assertIn("正在读取曲目", page.track_hint.text())
        self.assertIn("2 / 4", page.track_hint.text())
        self.assertTrue(page._track_loading)
        release.set()
        deadline = time.time() + 1.5
        while time.time() < deadline:
            app.processEvents()
            if not page._track_loading:
                break
            time.sleep(0.01)
        self.assertFalse(page._track_loading)
        self.assertEqual(page.track_table.rowCount(), 4)
        self.assertEqual([page.track_table.item(i, 1).text() for i in range(4)], ["歌0", "歌1", "歌2", "歌3"])
        page.close()

    def test_netease_streaming_emits_batches(self):
        from music_sorter.providers.netease import NeteaseProvider
        with tempfile.TemporaryDirectory() as tmp:
            prov = NeteaseProvider(Path(tmp))
            prov._playlist_detail = lambda pid: {"trackIds": [{"id": i} for i in range(1, 451)], "tracks": []}

            def fake_weapi(path, payload):
                if path == "/api/v3/song/detail":
                    import json as _json
                    ids = [int(x["id"]) for x in _json.loads(payload["c"])]
                    return {"code": 200, "songs": [
                        {"id": i, "name": f"歌{i}", "ar": [{"name": "某歌手"}], "al": {"name": "专辑", "publishTime": 1700000000000}}
                        for i in ids
                    ]}
                return {"code": 200}

            prov._weapi = fake_weapi
            chunks = []
            out = prov._fetch_playlist_tracks("p1", on_partial=lambda chunk, loaded, total: chunks.append((len(chunk), loaded, total)))
            self.assertEqual(len(out), 450)
            self.assertEqual(chunks, [(200, 200, 450), (200, 400, 450), (50, 450, 450)])
            self.assertEqual(out[0]["歌名"], "歌1")
            self.assertEqual(out[-1]["歌名"], "歌450")

    def test_qq_liked_streaming_emits_batches(self):
        import asyncio
        from types import SimpleNamespace
        from unittest import mock
        from music_sorter.providers.qq import QQProvider

        def song(sid):
            return SimpleNamespace(name=f"歌{sid}", singer=[SimpleNamespace(name="周杰伦")],
                                   album=SimpleNamespace(name="专辑"), id=sid, mid=f"m{sid}", type=0, time_public="2021-01-01")

        class UserApi:
            async def get_fav_song(self, **kwargs):
                page = kwargs["page"]
                if page == 1:
                    return SimpleNamespace(songs=[song(1), song(2)], total=3, hasmore=True)
                return SimpleNamespace(songs=[song(3)], total=3, hasmore=False)

        with tempfile.TemporaryDirectory() as tmp:
            prov = QQProvider(Path(tmp))

            async def fake_authed():
                return SimpleNamespace(musicid=1, encrypt_uin="euin"), SimpleNamespace(user=UserApi())

            prov._authed = fake_authed
            chunks = []
            async def no_sleep(_s):
                return None
            with mock.patch("music_sorter.providers.qq.asyncio.sleep", no_sleep):
                rows = prov.fetch_liked_songs(on_partial=lambda chunk, loaded, total: chunks.append((len(chunk), loaded, total)))
            self.assertEqual(len(rows), 3)
            self.assertEqual(chunks, [(2, 2, 3), (1, 3, 3)])
            self.assertEqual(rows[0]["歌名"], "歌1")

    def test_legacy_template_button_removed(self):
        app = self._app()
        from music_sorter.app import AppState
        from music_sorter.ui.wizard import WizardPage
        with tempfile.TemporaryDirectory() as tmp:
            w = WizardPage(AppState(Path(tmp)), "qq")
            self.assertFalse(hasattr(w, "tpl_legacy_btn"))
            self.assertTrue(hasattr(w, "tpl_small_btn"))
            self.assertTrue(hasattr(w, "tpl_artist_btn"))
            self.assertTrue(hasattr(w, "tpl_time_btn"))
            w.close()

if __name__ == "__main__":
    unittest.main()
