"""桌面端在线歌手主页：严格跟随当前平台与账号，不跨平台补充资料。"""
from __future__ import annotations

import random

import requests
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QPushButton, QSizePolicy, QTabBar, QVBoxLayout, QWidget,
)

from . import theme
from .player import ElidedLabel
from .widgets import install_auto_hide_scrollbar, make_label, secondary_button
from .workers import run_task
from ..providers.base import ProviderError


class ArtistPage(QWidget):
    back_requested = Signal()

    def __init__(self, controller, artist_service, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.service = artist_service
        self.setObjectName("artistPage")
        self._token = 0
        self._platform = ""
        self._account = ""
        self._artist_id = ""
        self._name = ""
        self._detail: dict = {}
        self._songs: list[dict] = []
        self._all_songs: list[dict] = []
        self._albums: list[dict] = []
        self._all_songs_total = 0
        self._albums_total = 0
        self._all_songs_page = 1
        self._albums_page = 1
        self._all_songs_has_more = False
        self._albums_has_more = False
        self._loading_more = False
        self._all_songs_error = ""
        self._album_error = ""
        self._album: dict = {}
        self._album_tracks: list[dict] = []
        self._desc_expanded = False
        self._tab = "hot"
        self._avatar_pix = QPixmap()
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        self.back_btn = QPushButton("返回")
        self.back_btn.setObjectName("npSmallBtn")
        self.back_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_btn.clicked.connect(self._go_back)
        self.title_label = make_label("歌手主页", "npHeaderTitle")
        self.platform_badge = make_label("", "npBadge")
        self.source_hint = make_label("", "tinyMuted")
        header.addWidget(self.back_btn)
        header.addWidget(self.title_label)
        header.addWidget(self.platform_badge)
        header.addStretch(1)
        header.addWidget(self.source_hint)
        root.addLayout(header)

        hero = QFrame()
        hero.setObjectName("artistHero")
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(22, 20, 22, 20)
        hl.setSpacing(20)
        self.avatar = QLabel("♪")
        self.avatar.setObjectName("artistAvatar")
        self.avatar.setFixedSize(112, 112)
        self.avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hl.addWidget(self.avatar, 0, Qt.AlignmentFlag.AlignTop)
        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(8)
        self.name_label = QLabel("")
        self.name_label.setObjectName("npTrackTitle")
        self.name_label.setWordWrap(True)
        info.addWidget(self.name_label)
        self.meta_label = make_label("", "artistMeta")
        info.addWidget(self.meta_label)
        self.tags_label = make_label("", "npBadge")
        self.tags_label.hide()
        info.addWidget(self.tags_label, 0, Qt.AlignmentFlag.AlignLeft)
        self.desc_label = QLabel("")
        self.desc_label.setWordWrap(True)
        self.desc_label.setObjectName("artistBio")
        self.desc_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        info.addWidget(self.desc_label)
        self.desc_toggle = QPushButton("展开简介")
        self.desc_toggle.setObjectName("npSmallBtn")
        self.desc_toggle.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.desc_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.desc_toggle.clicked.connect(self._toggle_desc)
        self.desc_toggle.hide()
        info.addWidget(self.desc_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        hl.addLayout(info, 1)
        root.addWidget(hero)

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(8)
        self.play_all_btn = secondary_button("播放全部")
        self.play_all_btn.setObjectName("artistPrimaryBtn")
        self.shuffle_btn = secondary_button("随机播放")
        self.shuffle_btn.setObjectName("npActionBtn")
        self.refresh_btn = secondary_button("刷新")
        self.refresh_btn.setObjectName("npSmallBtn")
        for btn in (self.play_all_btn, self.shuffle_btn, self.refresh_btn):
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(38)
        self.play_all_btn.clicked.connect(lambda: self._play_from(0, False))
        self.shuffle_btn.clicked.connect(lambda: self._play_from(0, True))
        self.refresh_btn.clicked.connect(lambda: self.open_artist(self._platform, self._name, self._artist_id, refresh=True))
        actions.addWidget(self.play_all_btn)
        actions.addWidget(self.shuffle_btn)
        actions.addStretch(1)
        actions.addWidget(self.refresh_btn)
        root.addLayout(actions)

        self.tabs = QTabBar()
        self.tabs.setObjectName("artistTabs")
        self.tabs.setExpanding(False)
        self.tabs.setUsesScrollButtons(False)
        self.tabs.setDrawBase(False)
        self.tabs.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tabs.addTab("热门歌曲")
        self.tabs.addTab("全部歌曲")
        self.tabs.addTab("专辑")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        root.addWidget(self.tabs)

        self.status_label = make_label("", "tinyMuted")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        self.album_bar = QFrame()
        self.album_bar.setObjectName("npPanel")
        ab = QHBoxLayout(self.album_bar)
        ab.setContentsMargins(12, 8, 12, 8)
        self.album_back = QPushButton("返回歌手专辑")
        self.album_back.setObjectName("npSmallBtn")
        self.album_back.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.album_back.setCursor(Qt.CursorShape.PointingHandCursor)
        self.album_back.clicked.connect(self._back_to_artist_tabs)
        self.album_title = ElidedLabel("", mode=Qt.TextElideMode.ElideRight)
        self.album_title.setObjectName("npSectionTitle")
        ab.addWidget(self.album_back)
        ab.addWidget(self.album_title, 1)
        self.album_bar.hide()
        root.addWidget(self.album_bar)

        self.track_list = QListWidget()
        self.track_list.setObjectName("artistListFrame")
        self.track_list.setWordWrap(False)
        self.track_list.setUniformItemSizes(False)
        self.track_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.track_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.track_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.track_list.itemDoubleClicked.connect(self._on_item_activated)
        self.track_list.itemActivated.connect(self._on_item_activated)
        install_auto_hide_scrollbar(self.track_list)
        root.addWidget(self.track_list, 1)

        self.album_list = QListWidget()
        self.album_list.setObjectName("artistListFrame")
        self.album_list.setWordWrap(False)
        self.album_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.album_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.album_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.album_list.itemDoubleClicked.connect(self._on_album_activated)
        self.album_list.itemActivated.connect(self._on_album_activated)
        install_auto_hide_scrollbar(self.album_list)
        self.album_list.hide()
        root.addWidget(self.album_list, 1)

        self.load_more_btn = secondary_button("加载更多")
        self.load_more_btn.setObjectName("npSmallBtn")
        self.load_more_btn.setFixedHeight(38)
        self.load_more_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.load_more_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.load_more_btn.clicked.connect(self._load_more)
        self.load_more_btn.hide()
        root.addWidget(self.load_more_btn, 0, Qt.AlignmentFlag.AlignHCenter)

    # ---------- 入口 ----------
    def open_artist(self, platform: str, name: str, artist_id: str = "",
                    account: str = "", refresh: bool = False) -> None:
        platform = str(platform or "").strip()
        name = str(name or "").strip()
        artist_id = str(artist_id or "").strip()
        self._token += 1
        token = self._token
        self._platform = platform
        self._account = str(account or "")
        self._name = name
        self._artist_id = artist_id
        self._detail = {}
        self._songs = []
        self._all_songs = []
        self._albums = []
        self._all_songs_total = 0
        self._albums_total = 0
        self._all_songs_page = 1
        self._albums_page = 1
        self._all_songs_has_more = False
        self._albums_has_more = False
        self._loading_more = False
        self._all_songs_error = ""
        self._album_error = ""
        self._album = {}
        self._album_tracks = []
        self._tab = "hot"
        self._desc_expanded = False
        self._avatar_pix = QPixmap()
        self.platform_badge.setText(self.service.platform_name(platform))
        self.source_hint.setText(f"资料来自 {self.service.platform_name(platform)}" if platform else "")
        self.title_label.setText(name or "歌手主页")
        self.name_label.setText(name or "正在加载歌手资料…")
        self.meta_label.setText("")
        self.desc_label.setText("")
        self.desc_toggle.hide()
        self.tags_label.hide()
        self.avatar.setPixmap(QPixmap())
        self.avatar.setText((name[:1] if name else "♪"))
        self._show_loading("正在读取当前平台的歌手资料…")
        self.tabs.setEnabled(False)
        self.play_all_btn.setEnabled(False)
        self.shuffle_btn.setEnabled(False)
        self._set_list_mode("tracks")

        def work(_log):
            if not self.service.is_logged_in(platform):
                raise ProviderError(f"还没有登录{self.service.platform_name(platform)}，请先在该平台登录后查看在线歌手主页")
            aid = artist_id
            if not aid:
                hit = self.service.find_artist(platform, name)
                if not hit:
                    raise ProviderError(f"没有在{self.service.platform_name(platform)}找到「{name}」")
                aid = str(hit.get("platformArtistId") or "")
            detail = self.service.detail(platform, aid, refresh=refresh)
            caps = dict(detail.get("capabilities") or {})
            out = {"detail": detail, "songs": list(detail.get("hotSongs") or []), "albums": []}
            if caps.get("all_songs"):
                try:
                    out["all_songs"] = self.service.songs(platform, aid, 1, 50, "hot", refresh=refresh)
                except Exception:
                    out["all_songs"] = {"items": [], "error": "全部歌曲暂不可用"}
            if caps.get("albums"):
                try:
                    out["albums_page"] = self.service.albums(platform, aid, 1, 30, refresh=refresh)
                except Exception:
                    out["albums_page"] = {"items": [], "error": "专辑列表暂不可用"}
            else:
                out["albums_page"] = {"items": [], "error": "当前平台暂不支持歌手专辑列表"}
            return out

        def done(result):
            if token != self._token:
                return
            self._apply_result(result or {}, refresh)

        def failed(msg):
            if token != self._token:
                return
            self._show_error(str(msg))

        run_task(self, work, done, failed)

    def _apply_result(self, result: dict, refresh: bool) -> None:
        detail = dict(result.get("detail") or {})
        if detail.get("sourcePlatform") != self._platform:
            self._show_error("平台上下文已变化，请从当前平台重新打开歌手主页")
            return
        self._detail = detail
        self._artist_id = str(detail.get("platformArtistId") or self._artist_id)
        self._name = str(detail.get("name") or self._name)
        self._detail = detail
        self._songs = [dict(r, sourcePlatform=self._platform) for r in result.get("songs") or [] if isinstance(r, dict)]
        all_page = result.get("all_songs") or {}
        self._all_songs = [dict(r, sourcePlatform=self._platform) for r in all_page.get("items") or [] if isinstance(r, dict)]
        albums_page = result.get("albums_page") or {}
        self._albums = [dict(a, sourcePlatform=self._platform) for a in albums_page.get("items") or [] if isinstance(a, dict)]
        self._album_error = str(albums_page.get("error") or "")
        self._all_songs_error = str(all_page.get("error") or "")
        self._all_songs_total = int(all_page.get("total") or 0) or len(self._all_songs)
        self._albums_total = int(albums_page.get("total") or 0) or len(self._albums)
        self._all_songs_page = 1
        self._albums_page = 1
        self._all_songs_has_more = bool(all_page.get("hasMore", all_page.get("has_more")))
        self._albums_has_more = bool(albums_page.get("hasMore", albums_page.get("has_more")))
        self._loading_more = False

        self.title_label.setText(self._name or "歌手主页")
        self.name_label.setText(self._name or "未知歌手")
        self.avatar.setText((self._name[:1] if self._name else "♪"))
        self.platform_badge.setText(detail.get("platformName") or self.service.platform_name(self._platform))
        self.source_hint.setText(f"资料来自 {detail.get('platformName') or self.service.platform_name(self._platform)}")
        meta = []
        if detail.get("area"):
            meta.append(str(detail["area"]))
        if detail.get("fans") not in (None, ""):
            try:
                n = int(detail.get("fans"))
                meta.append(f"{n / 10000:.1f} 万粉丝" if n >= 10000 else f"{n} 粉丝")
            except (TypeError, ValueError):
                pass
        if detail.get("songCount"):
            meta.append(f"{int(detail['songCount'])} 首歌曲")
        if detail.get("albumCount"):
            meta.append(f"{int(detail['albumCount'])} 张专辑")
        self.meta_label.setText(" · ".join(meta) or "当前平台未提供更多资料")
        tags = []
        if detail.get("foreignName"):
            tags.append(str(detail["foreignName"]))
        tags.extend(str(x) for x in list(detail.get("aliases") or [])[:3] if str(x).strip())
        self.tags_label.setText(" / ".join(tags))
        self.tags_label.setVisible(bool(tags))
        desc = str(detail.get("description") or detail.get("briefDesc") or "").strip()
        self._desc_full = desc
        self._desc_expanded = False
        self._render_desc()
        self.desc_toggle.setVisible(bool(desc))
        caps = dict(detail.get("capabilities") or {})
        self.tabs.setEnabled(True)
        self.tabs.setTabEnabled(0, bool(caps.get("hot_songs", True)))
        self.tabs.setTabEnabled(1, bool(caps.get("all_songs")))
        self.tabs.setTabEnabled(2, bool(caps.get("albums")))
        self._album = {}
        self._album_tracks = []
        self.album_bar.hide()
        self._tab = "hot"
        self.tabs.blockSignals(True)
        self.tabs.setCurrentIndex(0)
        self.tabs.blockSignals(False)
        self._update_tab_labels()
        self._set_list_mode("tracks")
        self._render_current_track_tab()
        self._load_avatar(str(detail.get("avatar") or ""))

    def _update_tab_labels(self) -> None:
        hot_n = len(self._songs)
        all_n = self._all_songs_total or len(self._all_songs)
        album_n = self._albums_total or len(self._albums)
        self.tabs.setTabText(0, f"热门歌曲 {hot_n}" if hot_n else "热门歌曲")
        self.tabs.setTabText(1, f"全部歌曲 {all_n}" if all_n else "全部歌曲")
        self.tabs.setTabText(2, f"专辑 {album_n}" if album_n else "专辑")

    def _render_desc(self) -> None:
        full = str(getattr(self, "_desc_full", "") or "")
        if not full:
            self.desc_label.setText("")
            return
        if self._desc_expanded or len(full) <= 140:
            self.desc_label.setText(full)
            self.desc_toggle.setText("收起简介")
            self.desc_toggle.setVisible(len(full) > 140)
        else:
            self.desc_label.setText(full[:140].rstrip() + "…")
            self.desc_toggle.setText("展开简介")
            self.desc_toggle.setVisible(True)

    def _toggle_desc(self) -> None:
        self._desc_expanded = not self._desc_expanded
        self._render_desc()

    def _load_avatar(self, url: str) -> None:
        if not url:
            return
        token = self._token
        referer = "https://y.qq.com/" if self._platform == "qq" else "https://music.163.com/"

        def work(_log):
            r = requests.get(url, timeout=8, headers={"User-Agent": "Mozilla/5.0", "Referer": referer})
            r.raise_for_status()
            return r.content if len(r.content) > 100 else b""

        def done(data):
            if token != self._token or not data:
                return
            pix = QPixmap()
            if not pix.loadFromData(data):
                return
            self._avatar_pix = pix
            self.avatar.setText("")
            self.avatar.setPixmap(pix.scaled(
                QSize(112, 112), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            ))

        run_task(self, work, done, lambda _msg: None)

    # ---------- 展示 ----------
    def _show_loading(self, text: str) -> None:
        self.status_label.setText(text)
        self.status_label.show()
        self.track_list.clear()
        self.album_list.clear()
        self.track_list.show()
        self.album_list.hide()

    def _show_error(self, message: str) -> None:
        self.status_label.setText(f"无法加载在线歌手主页：{message}\n请确认当前平台的登录状态后重试。")
        self.status_label.show()
        self.track_list.clear()
        self.album_list.clear()
        self.play_all_btn.setEnabled(False)
        self.shuffle_btn.setEnabled(False)
        self.load_more_btn.hide()

    def _show_empty(self, text: str) -> None:
        self.status_label.setText(text)
        self.status_label.setVisible(bool(text))

    def _on_tab_changed(self, index: int) -> None:
        if not self._detail:
            return
        self._back_to_artist_tabs(reset_tab=False)
        self._tab = "hot" if index == 0 else ("all" if index == 1 else "albums")
        if self._tab == "albums":
            self._set_list_mode("albums")
            self._render_albums()
        else:
            self._set_list_mode("tracks")
            self._render_current_track_tab()
        self._update_load_more()

    def _update_load_more(self) -> None:
        if not hasattr(self, "load_more_btn"):
            return
        show = bool(
            self._detail and not self._album and self._tab in ("all", "albums") and (
                (self._tab == "all" and self._all_songs_has_more) or
                (self._tab == "albums" and self._albums_has_more)
            )
        )
        if show:
            self.load_more_btn.setText("正在加载…" if self._loading_more else (
                "加载更多歌曲" if self._tab == "all" else "加载更多专辑"
            ))
            self.load_more_btn.setEnabled(not self._loading_more)
        self.load_more_btn.setVisible(show)

    def _set_list_mode(self, mode: str) -> None:
        if mode == "albums":
            self.track_list.hide()
            self.album_list.show()
            self.album_bar.hide()
        else:
            self.album_list.hide()
            self.track_list.show()

    def _back_to_artist_tabs(self, reset_tab: bool = True) -> None:
        if reset_tab:
            self._album = {}
            self._album_tracks = []
        self.album_bar.hide()
        if self._tab == "albums":
            self._set_list_mode("albums")
            self._render_albums()
        else:
            self._set_list_mode("tracks")

    def _current_track_rows(self) -> list[dict]:
        if self._album_tracks:
            return self._album_tracks
        if self._tab == "all":
            return self._all_songs
        return self._songs

    def _render_current_track_tab(self) -> None:
        rows = self._songs if self._tab == "hot" else self._all_songs
        if not rows:
            if self._tab == "all" and self._all_songs_error:
                self._show_empty(self._all_songs_error)
            else:
                self._show_empty("当前平台没有返回可展示的歌曲")
            self._fill_tracks([])
            self._update_load_more()
            return
        self.status_label.hide()
        self._fill_tracks(rows)
        self.play_all_btn.setEnabled(True)
        self.shuffle_btn.setEnabled(True)
        self._update_load_more()

    def _fill_tracks(self, rows: list[dict]) -> None:
        self.track_list.clear()
        for idx, row in enumerate(rows):
            title = str(row.get("歌名") or row.get("title") or "未知歌曲")
            artist = str(row.get("歌手") or row.get("artist") or "")
            album = str(row.get("专辑") or row.get("album") or "")
            year = str(row.get("发行时间") or row.get("year") or "")[:4]
            vip = bool(row.get("vip"))
            badges = []
            if vip:
                badges.append("VIP")
            if not self._is_playable(row):
                badges.append("可能不可播")
            sub = " · ".join([x for x in (artist, album, year) if x])
            text = f"{idx + 1:02d}  {title}" + (f"  [{' / '.join(badges)}]" if badges else "")
            item = QListWidgetItem(text + (f"\n       {sub}" if sub else ""))
            item.setData(Qt.ItemDataRole.UserRole, idx)
            item.setSizeHint(QSize(200, 56))
            if not self._is_playable(row):
                item.setForeground(QColor(theme.TEXT_TERTIARY))
            self.track_list.addItem(item)

    def _is_playable(self, row: dict) -> bool:
        if self._platform == "qq":
            return bool(str(row.get("mid") or "").strip() or str(row.get("song_id") or "").strip())
        return bool(str(row.get("song_id") or "").strip())

    def _render_albums(self) -> None:
        self.album_list.clear()
        if not self._albums:
            self._show_empty(self._album_error or "当前平台没有返回可展示的专辑")
            self._update_load_more()
            return
        self.status_label.hide()
        for idx, a in enumerate(self._albums):
            name = str(a.get("name") or "未知专辑")
            year = str(a.get("year") or "")[:4]
            count = a.get("trackCount")
            sub = " · ".join([x for x in (year, f"{count} 首" if count else "") if x])
            item = QListWidgetItem(f"{idx + 1:02d}  {name}" + (f"\n       {sub}" if sub else ""))
            item.setData(Qt.ItemDataRole.UserRole, idx)
            item.setSizeHint(QSize(200, 56))
            self.album_list.addItem(item)
        self._update_load_more()

    # ---------- 操作 ----------
    def _play_from(self, index: int, random_mode: bool) -> None:
        rows = self._current_track_rows()
        playable = [dict(r) for r in rows if self._is_playable(r)]
        if not playable:
            return
        order = list(range(len(playable)))
        if random_mode and len(order) > 1:
            random.shuffle(order)
        platform = self._platform
        for row in playable:
            row["_platform"] = platform
            row["sourcePlatform"] = platform
        self.controller.play_queue(platform, playable, order[0] if order else 0)
        if random_mode:
            try:
                from .player import PLAY_MODE_RANDOM
                if hasattr(self.controller, "set_play_mode"):
                    self.controller.set_play_mode(PLAY_MODE_RANDOM)
            except Exception:
                pass

    def _load_more(self) -> None:
        if self._loading_more or not self._detail or not self._artist_id:
            return
        if self._tab == "all":
            if not self._all_songs_has_more:
                return
            page = self._all_songs_page + 1
            platform, artist_id = self._platform, self._artist_id
            token = self._token
            self._loading_more = True
            self._update_load_more()

            def work(_log):
                return self.service.songs(platform, artist_id, page, 50, "hot")

            def done(result):
                if token != self._token:
                    return
                self._loading_more = False
                if str((result or {}).get("sourcePlatform") or "") != platform:
                    self._update_load_more()
                    return
                seen = {str(r.get("song_id") or r.get("mid") or "") for r in self._all_songs}
                for row in (result or {}).get("items") or []:
                    if not isinstance(row, dict):
                        continue
                    key = str(row.get("song_id") or row.get("mid") or "")
                    if key and key in seen:
                        continue
                    seen.add(key)
                    self._all_songs.append(dict(row, sourcePlatform=platform))
                self._all_songs_page = page
                self._all_songs_total = int((result or {}).get("total") or self._all_songs_total)
                self._all_songs_has_more = bool((result or {}).get("hasMore", (result or {}).get("has_more")))
                self._update_tab_labels()
                self._render_current_track_tab()

            def failed(msg):
                if token != self._token:
                    return
                self._loading_more = False
                self._update_load_more()
                self.status_label.setText(f"加载更多失败：{msg}")
                self.status_label.show()

            run_task(self, work, done, failed)
            return
        if self._tab == "albums":
            if not self._albums_has_more:
                return
            page = self._albums_page + 1
            platform, artist_id = self._platform, self._artist_id
            token = self._token
            self._loading_more = True
            self._update_load_more()

            def work(_log):
                return self.service.albums(platform, artist_id, page, 30)

            def done(result):
                if token != self._token:
                    return
                self._loading_more = False
                if str((result or {}).get("sourcePlatform") or "") != platform:
                    self._update_load_more()
                    return
                seen = {str(a.get("platformAlbumId") or a.get("name") or "") for a in self._albums}
                for album in (result or {}).get("items") or []:
                    if not isinstance(album, dict):
                        continue
                    key = str(album.get("platformAlbumId") or album.get("name") or "")
                    if key and key in seen:
                        continue
                    seen.add(key)
                    self._albums.append(dict(album, sourcePlatform=platform))
                self._albums_page = page
                self._albums_total = int((result or {}).get("total") or self._albums_total)
                self._albums_has_more = bool((result or {}).get("hasMore", (result or {}).get("has_more")))
                self._update_tab_labels()
                self._render_albums()

            def failed(msg):
                if token != self._token:
                    return
                self._loading_more = False
                self._update_load_more()
                self.status_label.setText(f"加载更多失败：{msg}")
                self.status_label.show()

            run_task(self, work, done, failed)

    def _on_item_activated(self, item: QListWidgetItem) -> None:
        idx = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(idx, int):
            return
        rows = self._current_track_rows()
        if not (0 <= idx < len(rows)):
            return
        row = dict(rows[idx])
        if not self._is_playable(row):
            return
        platform = self._platform
        row["_platform"] = platform
        row["sourcePlatform"] = platform
        queue = []
        for r in rows:
            if not self._is_playable(r):
                continue
            rr = dict(r)
            rr["_platform"] = platform
            rr["sourcePlatform"] = platform
            queue.append(rr)
        try:
            qidx = next(i for i, r in enumerate(queue) if self._rows_same(r, row))
        except StopIteration:
            qidx = 0
        self.controller.play_queue(platform, queue, qidx)

    @staticmethod
    def _rows_same(a: dict, b: dict) -> bool:
        for k in ("mid", "song_id"):
            if str(a.get(k) or "") and str(a.get(k) or "") == str(b.get(k) or ""):
                return True
        return False

    def _on_album_activated(self, item: QListWidgetItem) -> None:
        idx = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(idx, int) or not (0 <= idx < len(self._albums)):
            return
        album = dict(self._albums[idx])
        self._album = album
        self._token += 1
        token = self._token
        self.album_title.setText(str(album.get("name") or "专辑"))
        self.album_bar.show()
        self.load_more_btn.hide()
        self._set_list_mode("tracks")
        self.track_list.clear()
        self.status_label.setText("正在加载专辑曲目…")
        self.status_label.show()
        platform = self._platform

        def work(_log):
            return self.service.album_songs(platform, str(album.get("platformAlbumId") or ""), 1, 60)

        def done(result):
            if token != self._token:
                return
            if str((result or {}).get("sourcePlatform") or "") != platform:
                self._show_error("平台上下文已变化，请重新进入专辑")
                return
            self._album_tracks = [dict(r, sourcePlatform=platform) for r in (result or {}).get("items") or [] if isinstance(r, dict)]
            if not self._album_tracks:
                self._show_empty("这张专辑暂时没有可展示的曲目")
                return
            self.status_label.hide()
            self._fill_tracks(self._album_tracks)
            self.play_all_btn.setEnabled(True)
            self.shuffle_btn.setEnabled(True)

        def failed(msg):
            if token != self._token:
                return
            self._show_empty(str(msg))

        run_task(self, work, done, failed)

    def _go_back(self) -> None:
        if self._album:
            self._back_to_artist_tabs(reset_tab=True)
            if self._tab != "albums":
                self._render_current_track_tab()
            return
        self.back_requested.emit()

    def shutdown(self) -> None:
        self._token += 1
