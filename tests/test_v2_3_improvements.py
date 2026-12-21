"""v2.3 改进：悬停提示、悬层滚动条、预览试听、实际音质档位小窗。"""
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, QPoint, Qt, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QTableWidget, QTableWidgetItem, QWidget

from music_sorter import schemes as sm
from music_sorter.quality import (
    format_quality_size, make_quality, normalize_available_qualities, normalize_quality,
)
from music_sorter.ui import theme


class _PlayerStub(QObject):
    track_changed = Signal(object)
    playback_changed = Signal(bool)
    loading_changed = Signal(bool)
    position_changed = Signal(int, int)
    volume_changed = Signal(int)
    quality_changed = Signal(str, str)
    qualities_changed = Signal(object)
    liked_changed = Signal(bool)
    comments_ready = Signal(object)
    cover_changed = Signal(object)
    lyrics_loaded = Signal(object)
    queue_changed = Signal(object)
    shuffle_changed = Signal(bool)
    message = Signal(str)
    error = Signal(str)

    def __init__(self):
        super().__init__()
        self.shuffle = False
        self.quality_mode = "standard"
        self._volume = 70
        self.quality_calls = []

    def volume(self):
        return self._volume

    def set_shuffle(self, value):
        self.shuffle = bool(value)

    def set_volume(self, value):
        self._volume = int(value)

    def set_quality(self, mode):
        self.quality_mode = str(mode)
        self.quality_calls.append(str(mode))

    def seek(self, value):
        pass

    def toggle_play(self):
        pass

    def previous(self):
        pass

    def next(self):
        pass

    def toggle_like(self):
        pass

    def toggle_mute(self):
        pass


class QualityHelpersTest(unittest.TestCase):
    def test_normalize_and_format(self):
        self.assertEqual(normalize_quality("SQ"), "sq")
        self.assertEqual(normalize_quality("hq"), "hq")
        self.assertEqual(normalize_quality("exhigh"), "hq")
        self.assertEqual(normalize_quality("weird"), "standard")
        self.assertEqual(format_quality_size(17.8 * 1024 * 1024), "17.8M")
        self.assertEqual(format_quality_size(0), "")
        items = normalize_available_qualities([
            {"mode": "sq", "size_bytes": 18600000},
            {"mode": "standard", "size_bytes": 4000000},
            {"mode": "hq", "size_bytes": 8000000, "vip": True},
            {"mode": "sq", "size_bytes": 1000},
        ])
        self.assertEqual([i["mode"] for i in items], ["standard", "hq", "sq"])
        self.assertEqual(items[2]["size_bytes"], 18600000)
        self.assertTrue(items[1]["vip"])
        self.assertEqual(items[1]["label"], "HQ")
        self.assertEqual(items[1]["desc"], "高品质")


class TooltipAndScrollbarTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(theme.build_stylesheet())

    def test_elided_label_does_not_set_native_tooltip(self):
        from music_sorter.ui.widgets import ElidedLabel
        label = ElidedLabel("这是一首名字特别特别特别长的歌曲")
        label.resize(80, 24)
        label.show()
        self.app.processEvents()
        self.assertFalse(label.toolTip())
        self.assertTrue(label._is_elided())
        # 未截断时不弹自绘提示
        short = ElidedLabel("短歌名")
        short.resize(200, 24)
        short.show()
        self.app.processEvents()
        self.assertFalse(short._is_elided())
        label.close()
        short.close()

    def test_auto_hide_scrollbar_overlays_inside_viewport(self):
        from music_sorter.ui.widgets import install_auto_hide_scrollbar
        table = QTableWidget(60, 2)
        table.resize(420, 300)
        table.show()
        self.app.processEvents()
        overlay = install_auto_hide_scrollbar(table)
        for i in range(60):
            for j in range(2):
                table.setItem(i, j, QTableWidgetItem(f"r{i}c{j}"))
        self.app.processEvents()
        overlay.show_bar()
        QTest.qWait(220)
        self.assertEqual(table.verticalScrollBarPolicy(), Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.assertTrue(overlay.isVisible())
        # 悬层在 viewport 内部，不会顶出卡片边缘
        self.assertTrue(table.viewport().rect().contains(overlay.geometry()))
        self.assertLess(overlay.geometry().right(), table.viewport().width())
        QTest.qWait(1500)
        self.assertFalse(overlay.isVisible())
        table.close()


class PreviewPlaybackTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(theme.build_stylesheet())

    def test_preview_row_click_emits_full_queue_and_edit_does_not(self):
        from music_sorter.app import AppState
        from music_sorter.ui.wizard import WizardPage
        from music_sorter.ui.widgets import ElidedLabel
        with tempfile.TemporaryDirectory() as tmp:
            w = WizardPage(AppState(Path(tmp)), "qq")
            w.rows = [
                {"歌名": f"歌曲{i}", "歌手": "歌手", "专辑": "专辑", "song_id": str(i), "分类": "华语流行", "大类": "流行 Pop", "小类": "华语流行"}
                for i in range(10)
            ]
            w.taxonomy = w.state.get_taxonomy()
            matched = list(w.rows)
            emitted = []
            w.play_requested.connect(lambda *args: emitted.append(args))
            row = w._make_result_row(w.rows[0], 0, matched, 3)
            row.show()
            self.app.processEvents()
            # 点击歌名文字（ElidedLabel 子控件）也应触发试听
            title = row.findChild(ElidedLabel)
            self.assertIsNotNone(title)
            QTest.mouseClick(title, Qt.MouseButton.LeftButton, pos=QPoint(4, 4))
            self.app.processEvents()
            self.assertEqual(len(emitted), 1)
            self.assertEqual(emitted[0][0], "qq")
            self.assertEqual(len(emitted[0][1]), 10)
            self.assertEqual(emitted[0][2], 3)
            self.assertTrue(emitted[0][3])
            self.assertIs(emitted[0][1][3], matched[3])

            # 点击「改分类」按钮不应触发试听
            w._edit_song_labels = lambda index: None
            buttons = [b for b in row.findChildren(type(row).__mro__[0]) if False]
            edit_btn = next(b for b in row.findChildren(__import__("PySide6.QtWidgets", fromlist=["QPushButton"]).QPushButton)
                            if b.text() == "改分类")
            QTest.mouseClick(edit_btn, Qt.MouseButton.LeftButton)
            self.app.processEvents()
            self.assertEqual(len(emitted), 1)
            row.close()
            w.close()

    def test_quick_look_double_click_emits(self):
        from music_sorter.ui.dialogs import QuickLookDialog
        rows = [{"歌名": "歌一", "歌手": "甲", "专辑": "", "分类": "", "大类": "", "小类": ""},
                {"歌名": "歌二", "歌手": "乙", "专辑": "", "分类": "", "大类": "", "小类": ""}]
        dlg = QuickLookDialog("命中歌曲", "共 2 首", rows, [], None)
        got = []
        dlg.play_requested.connect(lambda q, i: got.append((q, i)))
        dlg._on_row_double_clicked(1, 0)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0][1], 1)
        self.assertEqual(got[0][0][1]["歌名"], "歌二")
        dlg.close()


class QualityPopupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setStyleSheet(theme.build_stylesheet())

    def test_popup_lists_only_available_with_sizes_and_order(self):
        from music_sorter.ui.player import GlassPopupCard, QualityPopup
        items = normalize_available_qualities([
            {"mode": "standard", "size_bytes": 4 * 1024 * 1024},
            {"mode": "sq", "size_bytes": 30 * 1024 * 1024, "vip": True},
        ])
        popup = QualityPopup(items, current_mode="sq")
        self.assertEqual([w.mode for w in popup.item_widgets], ["sq", "standard"])
        # 卡片使用自绘毛玻璃，不再走 QSS 方形/硬描边卡片
        self.assertIsInstance(popup.card, GlassPopupCard)
        self.assertEqual(popup.card.objectName(), "qualityGlassCard")
        self.assertEqual(popup.findChildren(QFrame, "qualityPopupCard"), [])
        texts = [lab.text() for lab in popup.findChildren(QLabel)]
        self.assertIn("SQ", texts)
        self.assertIn("标准", texts)
        self.assertTrue(any("无损品质（30.0M）" in t for t in texts))
        self.assertTrue(any("标准品质（4.0M）" in t for t in texts))
        got = []
        popup.quality_selected.connect(got.append)
        QTest.mouseClick(popup.item_widgets[1], Qt.MouseButton.LeftButton)
        self.assertEqual(got, ["standard"])
        popup.close()

    def test_playerbar_button_shows_actual_and_popup_switches_quality(self):
        from music_sorter.ui.player import PlayerBar
        stub = _PlayerStub()
        bar = PlayerBar(stub)
        bar.show()
        self.app.processEvents()
        # 请求 SQ，但歌曲实际只有 HQ/标准 → 按钮显示实际档位 HQ
        stub.qualities_changed.emit({
            "available": [
                {"mode": "standard", "size_bytes": 4 * 1024 * 1024},
                {"mode": "hq", "size_bytes": 10 * 1024 * 1024, "vip": True},
            ],
            "actual_mode": "hq", "actual_label": "HQ", "requested": "sq", "loading": False,
        })
        self.app.processEvents()
        self.assertEqual(bar.quality_btn.text(), "HQ")
        bar._open_quality_popup()
        self.app.processEvents()
        popup = bar._quality_popup
        self.assertIsNotNone(popup)
        self.assertEqual([w.mode for w in popup.item_widgets], ["hq", "standard"])
        QTest.mouseClick(popup.item_widgets[1], Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertEqual(stub.quality_calls[-1], "standard")
        bar.close()

    def test_provider_quality_availability_lists_real_sizes(self):
        from music_sorter.providers.qq import QQProvider
        class P:
            pay_play = 1
            pay_month = 0
        class File:
            media_mid = "m"
            size_128mp3 = 4 * 1024 * 1024
            size_320mp3 = 0
            size_192ogg = 0
            size_192aac = 0
            size_flac = 28 * 1024 * 1024
            size_new = [0, 0, 0, 9 * 1024 * 1024, 0, 0]
        class Track:
            file = File()
            pay = P()
        items = QQProvider._available_qualities(Track())
        self.assertEqual([i["mode"] for i in items], ["standard", "hq", "sq"])
        self.assertEqual(items[1]["size_bytes"], 9 * 1024 * 1024)
        self.assertEqual(items[2]["size_bytes"], 28 * 1024 * 1024)
        self.assertTrue(items[1]["vip"])


if __name__ == "__main__":
    unittest.main()
