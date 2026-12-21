"""v2.2.2 播放栏：居中、进度条细轨道与禁用态视觉回归测试。"""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, QPoint, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QWidget

from music_sorter.ui import theme
from music_sorter.ui.player import PlayerBar, SeekSlider


class _PlayerStub(QObject):
    track_changed = Signal(object)
    playback_changed = Signal(bool)
    loading_changed = Signal(bool)
    position_changed = Signal(int, int)
    volume_changed = Signal(int)
    quality_changed = Signal(str, str)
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
        self._volume = 100

    def volume(self):
        return self._volume

    def set_shuffle(self, value):
        self.shuffle = bool(value)

    def set_volume(self, value):
        self._volume = int(value)

    def set_quality(self, mode):
        self.quality_mode = str(mode)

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


class PlayerBarLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setStyleSheet(theme.build_stylesheet())

    def _bar(self, width):
        bar = PlayerBar(_PlayerStub())
        bar.resize(width, theme.PLAYER_HEIGHT)
        bar.show()
        self.app.processEvents()
        self.addCleanup(bar.close)
        return bar

    def _center_x(self, bar, widget):
        return widget.mapTo(bar, QPoint(0, 0)).x() + widget.width() / 2.0

    def test_controls_and_progress_are_centered_on_bar_axis(self):
        for width in (1047, 945):
            bar = self._bar(width)
            self.app.processEvents()
            bar_center = width / 2.0
            play_x = self._center_x(bar, bar.play_btn)
            slider_x = self._center_x(bar, bar.seek_slider)
            self.assertLessEqual(abs(play_x - bar_center), 1.0, f"width={width}: play={play_x}")
            self.assertLessEqual(abs(slider_x - bar_center), 1.0, f"width={width}: slider={slider_x}")
            self.assertLessEqual(abs(play_x - slider_x), 1.0, f"width={width}: play={play_x} slider={slider_x}")

    def test_controls_do_not_overlap_progress_row(self):
        bar = self._bar(1047)
        play_top = bar.play_btn.mapTo(bar, QPoint(0, 0)).y()
        slider_top = bar.seek_slider.mapTo(bar, QPoint(0, 0)).y()
        gap = slider_top - (play_top + bar.play_btn.height())
        self.assertGreaterEqual(gap, 3)
        self.assertEqual(bar.height(), 84)
        self.assertEqual(theme.PLAYER_HEIGHT, 84)

    def test_disabled_seek_slider_uses_thin_track(self):
        theme.apply_theme(self.app, "light")
        expected_track = QColor(theme.TRACK_OFF).name()
        host = QWidget()
        host.setObjectName("host")
        host.setAutoFillBackground(True)
        host.setStyleSheet("QWidget#host { background: #ffffff; }")
        slider = SeekSlider(host)
        slider.move(10, 10)
        slider.resize(300, 20)
        slider.setRange(0, 0)
        slider.setEnabled(False)
        host.resize(320, 40)
        host.show()
        self.app.processEvents()
        try:
            image = slider.grab().toImage()
            track_rows = [
                y for y in range(image.height())
                if QColor(image.pixel(150, y)).name() == expected_track
            ]
            self.assertEqual(len(track_rows), 4, f"disabled track rows={track_rows}")
            self.assertEqual(track_rows, [8, 9, 10, 11])
        finally:
            host.close()


if __name__ == "__main__":
    unittest.main()
