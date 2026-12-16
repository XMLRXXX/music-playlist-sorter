from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path


def _configure_high_dpi() -> None:
    """在创建 QApplication 之前声明高 DPI 感知，避免 Windows 缩放时整窗被拉伸发虚。"""
    if sys.platform.startswith("win"):
        try:
            import ctypes
            try:
                ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
            except Exception:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass
    try:
        from PySide6.QtCore import Qt, QCoreApplication
        from PySide6.QtGui import QGuiApplication
        try:
            QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_UseHighDpiPixmaps, True)
        except Exception:
            pass
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    except Exception:
        pass


def _prepare_app():
    from PySide6.QtWidgets import QApplication
    from . import theme
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("MusicSorter")
    app.setOrganizationName("MusicSorter")
    app.setStyle("Fusion")
    app.setFont(theme.font(10))
    app.setStyleSheet(theme.build_stylesheet())
    app.setWindowIcon(theme.app_icon())
    return app


def run_gui(data_dir: str | Path | None = None, self_test: bool = False,
            screenshot: str | None = None, page: str = "wizard") -> int:
    if self_test or screenshot:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _configure_high_dpi()
    app = _prepare_app()
    from ..app import AppState

    if self_test:
        from .main_window import MainWindow
        with tempfile.TemporaryDirectory(prefix="music-sorter-selftest-") as tmp:
            state = AppState(Path(tmp))
            win = MainWindow(state)
            win.show()
            app.processEvents()
            for key in ("wizard", "playlist", "likes", "taxonomy", "settings"):
                win.show_page(key)
                app.processEvents()
            win.close()
            app.processEvents()
        return 0

    state = AppState(Path(data_dir) if data_dir else None)
    from .main_window import MainWindow
    win = MainWindow(state)
    if screenshot:
        win.show()
        win.show_page(page)
        deadline = time.time() + 1.0
        while time.time() < deadline:
            app.processEvents()
            time.sleep(0.02)
        win.grab().save(screenshot)
        win.close()
        return 0
    win.show()
    return int(app.exec())
