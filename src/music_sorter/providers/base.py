from __future__ import annotations

import re
import time
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable

Progress = Callable[[str], None]
PartialCallback = Callable[[list[dict], int, int | None], None]


class ProviderError(RuntimeError):
    """可以直接展示给用户的平台错误。"""


class RiskControlError(ProviderError):
    """平台服务端风控拦截（如网易云「环境异常/操作被拦截」）。"""

    def __init__(self, message: str, *, platform: str = "", code: str = "",
                 raw_message: str = "", detected_at: float | None = None,
                 source: str = ""):
        super().__init__(message)
        self.platform = platform
        self.code = str(code or "")
        self.raw_message = str(raw_message or message)
        self.detected_at = float(detected_at or time.time())
        self.source = str(source or "")


class RiskCooldownError(ProviderError):
    """处于平台风控冷却期，本地直接拦截，不发出任何网络请求。"""

    def __init__(self, message: str, *, platform: str = "", state: dict | None = None):
        super().__init__(message)
        self.platform = platform
        self.state = dict(state or {})


class BaseProvider(ABC):
    platform: str = ""
    display_name: str = ""
    supports_rename: bool = False

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)

    @abstractmethod
    def status(self) -> dict:
        """返回 {logged_in, account, user_id, ...}，不应在未登录时抛异常。"""

    @abstractmethod
    def start_login(self) -> dict:
        """启动扫码登录线程，返回当前登录状态。"""

    @abstractmethod
    def login_state(self) -> dict:
        """返回 {status, message, account, qr_version, ...}。"""

    @abstractmethod
    def cancel_login(self) -> None:
        ...

    def clear_login(self) -> None:
        raise ProviderError("当前平台不支持清除登录")

    @abstractmethod
    def list_playlists(self) -> list[dict]:
        """返回 [{id, name, track_count, ...}]。"""

    @abstractmethod
    def fetch_liked_songs(self, progress: Progress | None = None,
                          cancel_check: Callable[[], bool] | None = None) -> list[dict]:
        """返回统一歌曲行：歌名,歌手,专辑,song_id,mid,song_type,发行时间。"""

    @abstractmethod
    def create_playlist(self, name: str) -> dict:
        """新建歌单，返回 {id, name}。"""

    @abstractmethod
    def add_tracks(self, playlist_id: str, rows: Iterable[dict], batch: int = 50,
                   sleep: float = 0.6, progress: Progress | None = None,
                   cancel_check: Callable[[], bool] | None = None) -> dict:
        """批量加歌，返回 {submitted, ok, failed:[{歌名,歌手,原因}]}。"""

    def delete_playlist(self, playlist_id: str, force: bool = False) -> dict:
        raise ProviderError("当前平台暂不支持删除歌单")

    def list_tracks(self, playlist_id: str, progress: Progress | None = None,
                    cancel_check: Callable[[], bool] | None = None,
                    on_partial: PartialCallback | None = None) -> list[dict]:
        """读取指定歌单内的全部曲目，字段同 fetch_liked_songs。

        on_partial(chunk_rows, loaded, total) 可选：每读到一批就回调一次，供界面边读边显示。
        """
        raise ProviderError("当前平台暂不支持读取歌单曲目")

    def cached_tracks(self, playlist_id: str) -> list[dict] | None:
        """可选的本地快照；有则界面可先秒开，再从账号刷新最新数据。"""
        return None

    def remove_tracks(self, playlist_id: str, rows: Iterable[dict], batch: int = 50,
                      sleep: float = 0.5, progress: Progress | None = None,
                      cancel_check: Callable[[], bool] | None = None) -> dict:
        """从歌单移除曲目，返回 {submitted, ok, failed:[{歌名,歌手,原因}]}。"""
        raise ProviderError("当前平台暂不支持移除歌单曲目")

    def rename_playlist(self, playlist_id: str, new_name: str) -> dict:
        """重命名自建歌单。"""
        raise ProviderError("当前平台暂不支持歌单重命名")

    def like_tracks(self, rows: Iterable[dict], batch: int = 50, sleep: float = 0.5,
                    progress: Progress | None = None,
                    cancel_check: Callable[[], bool] | None = None) -> dict:
        """批量重新喜欢。"""
        raise ProviderError("当前平台暂不支持重新喜欢")

    def unlike_tracks(self, rows: Iterable[dict], batch: int = 50, sleep: float = 0.5,
                      progress: Progress | None = None,
                      cancel_check: Callable[[], bool] | None = None) -> dict:
        """批量取消喜欢。"""
        raise ProviderError("当前平台暂不支持取消喜欢")

    # ---------------- 2.1 直接播放 / 歌词 / 评论 ----------------
    def play_url(self, row: dict, quality: str = "standard") -> dict:
        """获取可直接播放的音频地址与展示信息。

        返回：{url, quality_label, quality_level, vip, cover_url, duration_ms, trial, available_qualities}
        quality: standard / hq / sq。平台没有对应音质时应自动降级并在 quality_label 里体现实际音质。
        available_qualities: [{mode, label, desc, size_bytes, vip}]，只列歌曲真实拥有的档位。
        """
        raise ProviderError("当前平台暂不支持直接播放")

    def lyrics(self, row: dict) -> str:
        """返回原始 LRC 歌词文本；没有歌词时返回空串。"""
        return ""

    def comment_count(self, row: dict) -> dict:
        """返回 {count, display}，失败时可返回空展示，不应打断播放。"""
        return {"count": 0, "display": ""}

    def hot_comments(self, row: dict, limit: int = 20) -> list[dict]:
        """返回热评列表 [{user, content, likes}]。"""
        return []

    def web_url(self, row: dict) -> str:
        """歌曲对应的平台网页地址。"""
        return ""

    # ---------------- 在线歌手主页（2.9.0） ----------------
    def artist_capabilities(self) -> dict:
        """平台歌手主页能力矩阵；不支持的项必须明确标记。"""
        return {
            "detail": False,
            "hot_songs": False,
            "all_songs": False,
            "albums": False,
            "album_songs": False,
        }

    def search_artists(self, name: str, limit: int = 5) -> list[dict]:
        """按当前平台搜索歌手，返回 [{platformArtistId, name, avatar, area, fans}]。"""
        raise ProviderError(f"{self.display_name or '当前平台'}暂不支持在线歌手搜索")

    def artist_detail(self, artist_id: str) -> dict:
        """返回当前平台歌手资料与热门歌曲；不得借用另一平台数据。"""
        raise ProviderError(f"{self.display_name or '当前平台'}暂不支持在线歌手资料")

    def artist_songs(self, artist_id: str, page: int = 1, page_size: int = 30,
                     order: str = "hot") -> dict:
        """返回 {items, total, has_more, page}，items 为统一歌曲行。"""
        raise ProviderError(f"{self.display_name or '当前平台'}暂不支持在线歌手歌曲列表")

    def artist_albums(self, artist_id: str, page: int = 1, page_size: int = 30) -> dict:
        """返回 {items, total, has_more, page}，items 为统一专辑行。"""
        raise ProviderError(f"{self.display_name or '当前平台'}暂不支持在线歌手专辑列表")

    def album_songs(self, album_id: str, page: int = 1, page_size: int = 50) -> dict:
        """返回 {items, total, has_more, page, album}。"""
        raise ProviderError(f"{self.display_name or '当前平台'}暂不支持在线专辑曲目")

    def close(self) -> None:
        pass

def format_release_time(value) -> str:
    """把平台返回的发行/上线时间统一成 YYYY-MM-DD（无法判断时返回纯年份或空串）。"""
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > 1e12:
            ts /= 1000.0
        if ts > 0:
            try:
                return time.strftime("%Y-%m-%d", time.localtime(ts))
            except Exception:
                return ""
        return ""
    text = str(value).strip()
    if not text or text in ("0", "0000-00-00"):
        return ""
    m = re.search(r"((?:19|20)\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})", text)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return datetime(y, mo, d).strftime("%Y-%m-%d")
        except ValueError:
            return f"{y:04d}"
    m = re.search(r"((?:19|20)\d{2})[-/.年](\d{1,2})", text)
    if m:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}"
    m = re.search(r"(19|20)\d{2}", text)
    if m:
        return m.group(0)
    if text.isdigit():
        return format_release_time(int(text))
    return ""

def format_comment_count(count) -> str:
    """把评论数压缩成界面友好的短文本。"""
    try:
        n = int(count or 0)
    except (TypeError, ValueError):
        return ""
    if n <= 0:
        return ""
    if n >= 100000:
        return "999+"
    if n >= 10000:
        text = f"{n / 10000:.1f}万"
        return text.replace(".0万", "万")
    return str(n)

