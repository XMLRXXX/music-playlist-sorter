from __future__ import annotations

import hashlib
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


def _apply_app_config(state) -> None:
    try:
        from ..config import load_config
        from . import theme
        cfg = load_config(state.data_dir)
        theme.set_reduce_motion(bool(cfg.get("reduce_motion", False)))
    except Exception:
        pass


def _instance_keys() -> tuple[Path, str]:
    temp_root = Path(tempfile.gettempdir())
    token = hashlib.sha1(str(temp_root).encode("utf-8")).hexdigest()[:12]
    return temp_root / "MusicSorter-instance.lock", f"MusicSorter-single-{token}"


def _notify_existing_instance(server_name: str) -> bool:
    from PySide6.QtNetwork import QLocalSocket
    sock = QLocalSocket()
    sock.connectToServer(server_name)
    if not sock.waitForConnected(350):
        return False
    try:
        sock.write(b"activate")
        sock.flush()
        sock.waitForBytesWritten(300)
    except Exception:
        pass
    finally:
        try:
            sock.disconnectFromServer()
        except Exception:
            pass
    return True


def _acquire_single_instance():
    from PySide6.QtCore import QLockFile
    from PySide6.QtNetwork import QLocalServer
    lock_path, server_name = _instance_keys()
    lock = QLockFile(str(lock_path))
    if not lock.tryLock(250):
        _notify_existing_instance(server_name)
        return None, None, server_name
    server = QLocalServer()
    try:
        QLocalServer.removeServer(server_name)
    except Exception:
        pass
    try:
        server.listen(server_name)
    except Exception:
        pass
    return lock, server, server_name


def run_gui(data_dir: str | Path | None = None, self_test: bool = False,
            screenshot: str | None = None, page: str = "wizard", gallery: bool = False) -> int:
    if self_test or screenshot:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _configure_high_dpi()
    app = _prepare_app()
    if gallery:
        from .gallery import GalleryWindow
        win = GalleryWindow()
        win.show()
        if screenshot:
            deadline = time.time() + 1.0
            while time.time() < deadline:
                app.processEvents()
                time.sleep(0.02)
            win.grab().save(screenshot)
            win.close()
            return 0
        return int(app.exec())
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

    if screenshot:
        from .main_window import MainWindow
        state = AppState(Path(data_dir) if data_dir else None)
        _apply_app_config(state)
        win = MainWindow(state)
        win.show()
        win.show_page(page)
        deadline = time.time() + 1.0
        while time.time() < deadline:
            app.processEvents()
            time.sleep(0.02)
        win.grab().save(screenshot)
        win.close()
        return 0

    # 先抢单实例锁再加载主窗口（QtMultimedia / 播放器模块较重），
    # 第二次启动可快速把已有窗口唤到前台并退出。
    lock, server, _server_name = _acquire_single_instance()
    if lock is None:
        # 已有实例在运行（已通知其回到前台），跳过 Qt 析构直接退出。
        os._exit(0)
    from .main_window import MainWindow
    state = AppState(Path(data_dir) if data_dir else None)
    _apply_app_config(state)
    win = MainWindow(state)
    win._force_exit_on_close = True
    if server is not None and server.isListening():
        def on_activate():
            try:
                while server.hasPendingConnections():
                    sock = server.nextPendingConnection()
                    if sock is not None:
                        try:
                            sock.waitForReadyRead(100)
                            sock.readAll()
                        except Exception:
                            pass
                        try:
                            sock.disconnectFromServer()
                        except Exception:
                            pass
            except Exception:
                pass
            win.bring_to_front()
        server.newConnection.connect(on_activate)
    win.show()
    rc = int(app.exec())
    try:
        win._perform_shutdown()
    except Exception:
        pass
    try:
        if server is not None:
            server.close()
    except Exception:
        pass
    try:
        lock.unlock()
    except Exception:
        pass
    # QtMultimedia / FFmpeg 的对象析构在部分 Windows 机器上可能卡住退出；
    # 数据已在 closeEvent 里保存并清理完毕，这里直接结束进程避免残留。
    os._exit(rc)
    return rc
