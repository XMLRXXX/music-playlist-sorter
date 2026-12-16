"""网易云音乐官方网页登录窗口（借鉴 Mineradio 的 persist partition 做法）。

用内嵌的官方 https://music.163.com/#/login 页面让用户扫码，官方页面自己的二维码
不走第三方接口，登录成功后从该窗口的 Cookie 中捕获 MUSIC_U 并保存到本机会话。
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QCoreApplication, QDateTime, QEvent, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QNetworkCookie
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QVBoxLayout, QWidget,
)
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView

from .widgets import make_label, primary_button, secondary_button

LOGIN_URL = "https://music.163.com/#/login"
NETEASE_LOGIN_PARTITION = "music-sorter-netease-login"
ALLOWED_COOKIE_DOMAINS = ("163.com", "music.163.com", "netease.com")


def is_allowed_netease_url(url: QUrl) -> bool:
    host = (url.host() or "").lower()
    if not host:
        return True
    return any(host == d or host.endswith("." + d) for d in ALLOWED_COOKIE_DOMAINS)


def cookie_domain_allowed(domain: str) -> bool:
    host = (domain or "").lstrip(".").lower()
    if not host:
        return True
    return any(host == d or host.endswith("." + d) for d in ALLOWED_COOKIE_DOMAINS)


class NeteaseWebPage(QWebEnginePage):
    """只允许官方域名在窗口内跳转，其余链接交给系统浏览器。"""

    def acceptNavigationRequest(self, url: QUrl, nav_type, is_main_frame: bool) -> bool:  # noqa: N802
        if is_main_frame and not is_allowed_netease_url(url):
            QDesktopServices.openUrl(url)
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    def createWindow(self, window_type):  # noqa: N802
        # 不弹额外窗口；外链由系统浏览器打开。
        return None


class NeteaseWebLoginDialog(QDialog):
    """网易云官方网页登录模态窗口。

    login_succeeded(dict) 在拿到 MUSIC_U 并写入 provider 会话后发出。
    """

    login_succeeded = Signal(dict)

    def __init__(self, provider, parent: QWidget | None = None):
        super().__init__(parent)
        self.provider = provider
        self._cookies: dict[str, str] = {}
        self._completed = False
        self._attempted_profile = False
        self._web_shutdown = False
        self.setWindowTitle("登录网易云音乐 · 官方网页登录")
        self.setModal(True)
        self.resize(980, 760)
        self.setMinimumSize(820, 620)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(8)
        title = make_label("登录网易云音乐（官方网页）", "pageTitle")
        root.addWidget(title)
        hint = make_label(
            "这是网易云官方登录页，请直接在窗口里用手机网易云音乐 App 扫码并确认；"
            "成功后会自动读取登录会话并关闭窗口。会话只保存在本机，不经过第三方接口二维码。",
            "muted", wrap=True,
        )
        root.addWidget(hint)

        self.view = QWebEngineView(self)
        self.view.setMinimumHeight(420)
        root.addWidget(self.view, 1)

        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        self.status_label = make_label("正在加载网易云官方登录页…", "tinyMuted")
        self.status_label.setWordWrap(True)
        bottom.addWidget(self.status_label, 1)
        self.clear_btn = secondary_button("清除网页登录状态")
        self.clear_btn.clicked.connect(self._clear_web_session)
        self.finish_btn = primary_button("我已完成登录")
        self.finish_btn.clicked.connect(self._manual_finish)
        self.cancel_btn = secondary_button("取消")
        self.cancel_btn.clicked.connect(self.reject)
        bottom.addWidget(self.clear_btn)
        bottom.addWidget(self.finish_btn)
        bottom.addWidget(self.cancel_btn)
        root.addLayout(bottom)

        self._setup_web_engine()

    def _setup_web_engine(self) -> None:
        raw_dir = getattr(self.provider, "web_profile_dir", None)
        if not raw_dir:
            self.status_label.setText("无法定位本机登录会话目录。")
            return
        profile_dir = Path(raw_dir)
        profile_dir.mkdir(parents=True, exist_ok=True)
        cache_dir = profile_dir / "cache"
        cache_dir.mkdir(parents=True, exist_ok=True)

        self.profile = QWebEngineProfile(NETEASE_LOGIN_PARTITION, self)
        self.profile.setPersistentStoragePath(str(profile_dir))
        self.profile.setCachePath(str(cache_dir))
        try:
            self.profile.setPersistentCookiesPolicy(
                QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies
            )
        except Exception:
            pass
        store = self.profile.cookieStore()
        store.cookieAdded.connect(self._on_cookie_added)
        store.cookieRemoved.connect(self._on_cookie_removed)
        try:
            store.loadAllCookies()
        except Exception:
            pass
        self.page = NeteaseWebPage(self.profile, self)
        self.view.setPage(self.page)
        self.view.loadFinished.connect(self._on_load_finished)
        self.view.setUrl(QUrl(LOGIN_URL))
        self._load_poll = QTimer(self)
        self._load_poll.setInterval(1000)
        self._load_poll.timeout.connect(self._check_after_load)
        self._load_poll.start()

    @staticmethod
    def _cookie_bytes(value) -> str:
        try:
            if isinstance(value, (bytes, bytearray)):
                return value.decode("utf-8", errors="ignore")
            if hasattr(value, "data"):
                d = value.data()
                return d.decode("utf-8", errors="ignore") if isinstance(d, (bytes, bytearray)) else str(d)
            return str(value)
        except Exception:
            return ""

    def _on_cookie_added(self, cookie: QNetworkCookie) -> None:
        try:
            domain = str(cookie.domain() or "")
            if not cookie_domain_allowed(domain):
                return
            exp = cookie.expirationDate()
            if exp.isValid() and exp < QDateTime.currentDateTime():
                return
            name = self._cookie_bytes(cookie.name()).strip()
            value = self._cookie_bytes(cookie.value())
            if not name or not value:
                return
            self._cookies[name] = value
            if name == "MUSIC_U":
                self.status_label.setText("已获取登录会话，正在同步…")
                QTimer.singleShot(250, self._complete_from_cookies)
        except Exception:
            pass

    def _on_cookie_removed(self, cookie: QNetworkCookie) -> None:
        try:
            name = self._cookie_bytes(cookie.name()).strip()
            if name and name in self._cookies:
                self._cookies.pop(name, None)
        except Exception:
            pass

    def _on_load_finished(self, ok: bool) -> None:
        if ok:
            self.status_label.setText("请用手机网易云音乐 App 扫描页面里的二维码，并在手机上确认。")
        else:
            self.status_label.setText("官方登录页加载失败，请检查网络后点击下方「清除网页登录状态」重试。")

    def _check_after_load(self) -> None:
        """兜底：有些版本不会为已存在的持久 Cookie 再次触发 cookieAdded。"""
        if self._completed:
            return
        if self._cookies.get("MUSIC_U"):
            self._complete_from_cookies()

    def _collect_cookie_header(self) -> str:
        # 新扫码得到的 Cookie 优先；若窗口复用了旧的持久会话、信号未触发，
        # 则把本机已保存的旧会话作为兜底合并。
        if self._cookies.get("MUSIC_U"):
            return self._cookies_to_header(self._cookies)
        if self.provider.has_session():
            merged = dict(getattr(self.provider, "cookies", {}) or {})
            merged.update(self._cookies)
            return self._cookies_to_header(merged)
        return self._cookies_to_header(self._cookies)

    @staticmethod
    def _cookies_to_header(cookies: dict[str, str]) -> str:
        from ..providers.netease import normalize_cookie_header
        return normalize_cookie_header(cookies)

    def _complete_from_cookies(self) -> None:
        if self._completed:
            return
        raw = self._collect_cookie_header()
        if "MUSIC_U=" not in raw:
            self.status_label.setText("还没有检测到登录会话，请先在页面中完成扫码并确认。")
            return
        try:
            info = self.provider.import_cookie_header(raw, verify=False)
        except Exception as e:
            self.status_label.setText(f"保存登录会话失败：{e}")
            return
        self._completed = True
        try:
            self._load_poll.stop()
        except Exception:
            pass
        self.login_succeeded.emit(dict(info or {}))
        self.accept()

    def _manual_finish(self) -> None:
        if "MUSIC_U=" not in self._collect_cookie_header():
            self.status_label.setText("还没有检测到登录会话。请在页面中完成扫码并确认后再点此按钮。")
            return
        self._complete_from_cookies()

    def _clear_web_session(self) -> None:
        try:
            self.profile.cookieStore().deleteAllCookies()
        except Exception:
            pass
        try:
            self.profile.clearHttpCache()
        except Exception:
            pass
        try:
            self.page.runJavaScript(
                "try{localStorage.clear();sessionStorage.clear();}catch(e){}"
            )
        except Exception:
            pass
        try:
            self.provider.clear_login()
        except Exception:
            pass
        self._cookies.clear()
        self._completed = False
        self.status_label.setText("已清除网页登录状态，正在重新打开官方登录页…")
        QTimer.singleShot(400, lambda: self.view.setUrl(QUrl(LOGIN_URL)))

    def shutdown_web(self) -> None:
        """关闭对话框时先销毁 view/page，再销毁 profile，释放 QtWebEngineProcess。"""
        if self._web_shutdown:
            return
        self._web_shutdown = True
        try:
            self._load_poll.stop()
        except Exception:
            pass
        try:
            self.view.stop()
        except Exception:
            pass
        try:
            self.view.hide()
        except Exception:
            pass
        try:
            self.view.setParent(None)
            self.view.deleteLater()
            self.page.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        except Exception:
            pass
        try:
            self.profile.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        except Exception:
            pass

    def done(self, result: int) -> None:  # noqa: D401
        self.shutdown_web()
        super().done(result)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.shutdown_web()
        super().closeEvent(event)


class CookieImportDialog(QDialog):
    """粘贴官方网页登录会话兜底：必须包含 MUSIC_U，只保存在本机。"""

    login_succeeded = Signal(dict)

    def __init__(self, provider, parent: QWidget | None = None):
        super().__init__(parent)
        self.provider = provider
        self.setWindowTitle("粘贴网易云网页会话")
        self.setModal(True)
        self.resize(620, 420)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(8)
        root.addWidget(make_label("粘贴网易云网页会话", "sectionTitle"))
        root.addWidget(make_label(
            "适用于官方网页登录窗口打不开时的兜底。请先在电脑浏览器打开并登录 "
            "https://music.163.com，然后复制该站点的 Cookie（必须包含 MUSIC_U）；"
            "可以直接粘贴整段 Cookie，也可以只粘贴 MUSIC_U=...。会话只保存在本机。",
            "muted", wrap=True,
        ))
        self.edit = QPlainTextEdit()
        self.edit.setPlaceholderText("MUSIC_U=...; __csrf=...")
        self.edit.setMinimumHeight(150)
        root.addWidget(self.edit, 1)
        self.error_label = make_label("", "tinyMuted")
        self.error_label.setWordWrap(True)
        root.addWidget(self.error_label)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel_btn = secondary_button("取消")
        cancel_btn.clicked.connect(self.reject)
        import_btn = primary_button("导入并登录")
        import_btn.clicked.connect(self._do_import)
        row.addWidget(cancel_btn)
        row.addWidget(import_btn)
        root.addLayout(row)

    def _do_import(self) -> None:
        from ..providers.netease import parse_cookie_pairs
        raw = self.edit.toPlainText().strip()
        pairs = parse_cookie_pairs(raw)
        if not str(pairs.get("MUSIC_U") or "").strip():
            self.error_label.setText("内容里没有找到非空的 MUSIC_U，请复制完整的网易云登录 Cookie 后重试。")
            return
        try:
            info = self.provider.import_cookie_header(raw, verify=False)
        except Exception as e:
            self.error_label.setText(str(e))
            return
        self.login_succeeded.emit(dict(info or {}))
        self.accept()