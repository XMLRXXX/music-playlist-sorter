from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable, Iterable

Progress = Callable[[str], None]


class ProviderError(RuntimeError):
    """可以直接展示给用户的平台错误。"""


class BaseProvider(ABC):
    platform: str = ""
    display_name: str = ""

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
        """返回统一歌曲行：歌名,歌手,专辑,song_id,mid,song_type。"""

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

    def close(self) -> None:
        pass