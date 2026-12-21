from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import time
from pathlib import Path


def _close_boot_splash() -> None:
    """关闭 PyInstaller 启动画面（仅打包后的 EXE 存在 pyi_splash 模块）。"""
    try:
        import pyi_splash  # type: ignore
        pyi_splash.close()
    except Exception:
        pass


def _apply_scale_from_config(data_dir: str | Path | None = None) -> None:
    """读取设置页 ui.scale，通过 QT_SCALE_FACTOR 在下次启动生效。"""
    try:
        from ..config import app_data_dir, load_config
        cfg = load_config(Path(data_dir) if data_dir else app_data_dir())
        ui = cfg.get("ui") if isinstance(cfg.get("ui"), dict) else {}
        scale = str(ui.get("scale") or "auto").strip()
        if scale and scale != "auto":
            val = float(scale)
            if 0.5 <= val <= 3.0:
                os.environ["QT_SCALE_FACTOR"] = scale
    except Exception:
        pass


def _configure_windows_font_engine(platform: str | None = None, env=None) -> bool:
    """Windows 默认改用 GDI 字体引擎，走系统 ClearType 亚像素渲染。

    Qt 6.8+ 在 Windows 默认使用 DirectWrite，150% 缩放下小号中文比 Chromium
    的 ClearType 更细更灰；GDI 引擎（Qt 6.8+ 仍保留）能恢复 Windows 原生
    ClearType 清晰度。仅在未指定平台或平台为 windows 时追加参数，不干扰
    offscreen 测试或其他自定义 QPA 平台。
    """
    platform = sys.platform if platform is None else platform
    env = os.environ if env is None else env
    if not str(platform).startswith("win"):
        return False
    current = str(env.get("QT_QPA_PLATFORM") or "").strip()
    if not current:
        env["QT_QPA_PLATFORM"] = "windows:fontengine=gdi"
        return True
    base, _, options = current.partition(":")
    if base.strip() != "windows":
        return False
    parts = [p for p in options.split(":") if p]
    if any(p.startswith("fontengine=") for p in parts):
        return False
    parts.append("fontengine=gdi")
    env["QT_QPA_PLATFORM"] = base + ":" + ":".join(parts)
    return True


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
        try:
            # QtWebEngine 要求在创建 QApplication 前设置共享 OpenGL 上下文。
            QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
        except Exception:
            pass
        try:
            # 保留 Windows 125%/150% 的分数 DPR（PassThrough），避免 Round 把 150% 变成 200%、
            # 把 125% 变成 100%；文字清晰度由 Per-Monitor V2、pt 字号向量字体和 SVG 图标保证。
            QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
        except Exception:
            pass
    except Exception:
        pass


def _windows_font_smoothing_text() -> str:
    if not sys.platform.startswith("win"):
        return ""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop") as key:
            def _q(name: str) -> str:
                try:
                    return str(winreg.QueryValueEx(key, name)[0])
                except OSError:
                    return ""
            smoothing = _q("FontSmoothing")
            smoothing_type = _q("FontSmoothingType")
        enabled = smoothing not in ("", "0")
        kind = {"1": "standard", "2": "cleartype"}.get(smoothing_type, "unknown:" + (smoothing_type or "unset"))
        return f"windows_font_smoothing={'on' if enabled else 'off'} type={kind}"
    except Exception as e:
        return f"windows_font_smoothing_diag_error={e}"


def _ui_diag_text(app) -> str:
    from PySide6.QtGui import QFontInfo, QGuiApplication
    from . import theme
    lines = [
        f"platform={sys.platform}",
        f"QT_SCALE_FACTOR={os.environ.get('QT_SCALE_FACTOR', '') or '(unset)'}",
        f"QT_QPA_PLATFORM={os.environ.get('QT_QPA_PLATFORM', '') or '(default)'}",
        f"requested_families={theme.FONT_STACK}",
        f"typography_dpr={theme._FONT_DPR:.4f}",
        f"font_px_map=" + ", ".join(
            f"{pt}pt->{theme.aligned_font_px(pt)}px({theme.aligned_font_px(pt) * theme._FONT_DPR:g}dpx)"
            for pt in (8, 9, 10, 11, 12, 14, 16, 20, 30)
        ),
    ]
    smoothing = _windows_font_smoothing_text()
    if smoothing:
        lines.append(smoothing)
    try:
        f = theme.font(10)
        fi = QFontInfo(f)
        w_theme = getattr(fi.weight(), "value", fi.weight())
        lines.append(
            f"theme.font(10)->family={fi.family()} pointSize={fi.pointSize()} weight={int(w_theme)} "
            f"pixelSize={fi.pixelSize()} hinting={f.hintingPreference()} strategy={f.styleStrategy()}"
        )
        af = app.font()
        afi = QFontInfo(af)
        w_app = getattr(afi.weight(), "value", afi.weight())
        lines.append(f"app.font()->family={afi.family()} pointSize={afi.pointSize()} weight={int(w_app)}")
    except Exception as e:
        lines.append(f"font_diag_error={e}")
    try:
        for screen in QGuiApplication.screens():
            g = screen.geometry()
            lines.append(
                f"screen={screen.name()} dpr={screen.devicePixelRatio():.4f} "
                f"logicalDpi={screen.logicalDotsPerInch():.1f} physicalDpi={screen.physicalDotsPerInch():.1f} "
                f"geometry={g.width()}x{g.height()}@({g.x()},{g.y()})"
            )
    except Exception as e:
        lines.append(f"screen_diag_error={e}")
    return "\n".join(lines) + "\n"


def _prepare_app():
    from PySide6.QtWidgets import QApplication
    from . import theme
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("MusicSorter")
    app.setOrganizationName("MusicSorter")
    app.setStyle("Fusion")
    theme.configure_typography()
    app.setFont(theme.font(10))
    theme.apply_theme(app)
    app.setWindowIcon(theme.app_icon())
    return app


def _apply_app_config(state) -> None:
    try:
        from PySide6.QtWidgets import QApplication
        from ..config import load_config
        from . import theme
        cfg = load_config(state.data_dir)
        theme.set_reduce_motion(bool(cfg.get("reduce_motion", False)))
        ui = cfg.get("ui") if isinstance(cfg.get("ui"), dict) else {}
        theme.apply_theme(QApplication.instance(), str(ui.get("theme") or "system"))
    except Exception:
        pass


def _windows_session_id() -> int:
    """当前 Windows 登录会话 ID；非 Windows 或获取失败时返回 0。"""
    if not sys.platform.startswith("win"):
        return 0
    try:
        import ctypes
        sid = ctypes.c_ulong(0)
        if ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(sid)):
            return int(sid.value)
    except Exception:
        pass
    return 0


def _instance_keys(session_id: int | None = None) -> tuple[Path, str]:
    """单实例锁按「临时目录 + Windows 会话」隔离，避免另一桌面/远程会话里的后台实例挡住本会话启动。"""
    temp_root = Path(tempfile.gettempdir())
    sid = _windows_session_id() if session_id is None else int(session_id)
    token = hashlib.sha1(f"{temp_root}|session:{sid}".encode("utf-8")).hexdigest()[:12]
    filename = "MusicSorter-instance.lock" if sid == 0 else f"MusicSorter-instance-s{sid}.lock"
    return temp_root / filename, f"MusicSorter-single-{token}"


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
            screenshot: str | None = None, page: str = "wizard", gallery: bool = False,
            ui_diag: bool = False) -> int:
    if self_test or screenshot or (ui_diag and sys.platform.startswith("linux")):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _apply_scale_from_config(data_dir)
    _configure_windows_font_engine()
    _configure_high_dpi()
    app = _prepare_app()
    if ui_diag:
        _close_boot_splash()
        text = _ui_diag_text(app)
        print(text, flush=True)
        try:
            from ..config import app_data_dir
            out_dir = Path(data_dir) if data_dir else app_data_dir()
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / "ui_diag.txt").write_text(text, encoding="utf-8")
        except Exception:
            pass
        return 0
    if gallery:
        from .gallery import GalleryWindow
        _close_boot_splash()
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
        _close_boot_splash()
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
        _close_boot_splash()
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
    try:
        app.processEvents()
    except Exception:
        pass
    _close_boot_splash()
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
