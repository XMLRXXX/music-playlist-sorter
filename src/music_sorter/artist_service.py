"""在线歌手主页数据服务：严格按平台 + 账号隔离，不跨平台补资料。"""
from __future__ import annotations

import re
import threading
import time
from typing import Any

from .providers.base import ProviderError

PLATFORM_NAMES = {"qq": "QQ 音乐", "netease": "网易云音乐"}
CACHE_TTL_SECONDS = 600
CACHE_MAX_ENTRIES = 48


def _norm_name(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip()).lower()


class ArtistService:
    def __init__(self, state, clock=None):
        self.state = state
        self._clock = clock or time.time
        self._lock = threading.RLock()
        self._cache: dict[tuple[str, str, str, str], tuple[float, Any]] = {}
        self._accounts: dict[str, str] = {}

    # ---------- 基础隔离 ----------
    def platform_name(self, platform: str) -> str:
        return PLATFORM_NAMES.get(str(platform or ""), str(platform or ""))

    def provider(self, platform: str):
        p = str(platform or "").strip()
        if p not in PLATFORM_NAMES:
            raise ProviderError("未知的音乐平台")
        provider = self.state.platform(p)
        if provider is None:
            raise ProviderError(f"{self.platform_name(p)}暂不可用")
        return provider

    def account_key(self, platform: str) -> str:
        p = str(platform or "").strip()
        try:
            st = self.provider(p).status() or {}
        except Exception:
            return ""
        if not st.get("logged_in"):
            return ""
        return str(st.get("user_id") or st.get("account") or "logged-in")

    def is_logged_in(self, platform: str) -> bool:
        try:
            st = self.provider(platform).status() or {}
            return bool(st.get("logged_in"))
        except Exception:
            return False

    def capabilities(self, platform: str) -> dict:
        try:
            p = self.provider(platform)
            caps = p.artist_capabilities() if hasattr(p, "artist_capabilities") else {}
            return {
                "detail": bool(caps.get("detail")),
                "hot_songs": bool(caps.get("hot_songs")),
                "all_songs": bool(caps.get("all_songs")),
                "albums": bool(caps.get("albums")),
                "album_songs": bool(caps.get("album_songs")),
            }
        except Exception:
            return {"detail": False, "hot_songs": False, "all_songs": False,
                    "albums": False, "album_songs": False}

    def _scope(self, platform: str) -> tuple[str, str]:
        acct = self.account_key(platform)
        with self._lock:
            prev = self._accounts.get(platform)
            if prev is not None and prev != acct:
                self._drop_platform_locked(platform)
            self._accounts[platform] = acct
        return str(platform), acct

    def _drop_platform_locked(self, platform: str) -> None:
        for k in [key for key in self._cache if key[0] == platform]:
            self._cache.pop(k, None)

    def clear_cache(self, platform: str | None = None, account: str | None = None) -> None:
        with self._lock:
            if not platform and account is None:
                self._cache.clear()
                self._accounts.clear()
                return
            for key in list(self._cache.keys()):
                if (not platform or key[0] == platform) and (account is None or key[1] == str(account)):
                    self._cache.pop(key, None)

    def _get(self, platform: str, account: str, artist_id: str, kind: str):
        key = (str(platform), str(account), str(artist_id), str(kind))
        with self._lock:
            hit = self._cache.get(key)
            if hit and self._clock() - hit[0] <= CACHE_TTL_SECONDS:
                return hit[1]
            if hit:
                self._cache.pop(key, None)
        return None

    def _put(self, platform: str, account: str, artist_id: str, kind: str, value: Any) -> Any:
        key = (str(platform), str(account), str(artist_id), str(kind))
        with self._lock:
            if len(self._cache) >= CACHE_MAX_ENTRIES:
                oldest = min(self._cache, key=lambda k: self._cache[k][0])
                self._cache.pop(oldest, None)
            self._cache[key] = (self._clock(), value)
        return value

    def _require_login(self, platform: str):
        provider = self.provider(platform)
        acct = self._scope(platform)[1]
        if not acct:
            raise ProviderError(f"还没有登录{self.platform_name(platform)}，请先登录后查看在线歌手主页")
        return provider, acct

    def _annotate(self, platform: str, payload: dict) -> dict:
        out = dict(payload or {})
        out["sourcePlatform"] = platform
        out["platformName"] = self.platform_name(platform)
        out["capabilities"] = {**self.capabilities(platform), **dict(out.get("capabilities") or {})}
        return out

    # ---------- 查询 ----------
    def search_artists(self, platform: str, name: str, limit: int = 5) -> list[dict]:
        provider, _acct = self._require_login(platform)
        rows = provider.search_artists(name, limit=limit) or []
        out = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            item = dict(row)
            item["sourcePlatform"] = platform
            item["platformName"] = self.platform_name(platform)
            out.append(item)
        return out

    def find_artist(self, platform: str, name: str) -> dict | None:
        target = _norm_name(name)
        rows = self.search_artists(platform, name, limit=8)
        if not rows:
            return None
        for row in rows:
            if _norm_name(row.get("name")) == target:
                return row
        for row in rows:
            cand = _norm_name(row.get("name"))
            if cand and (target in cand or cand in target):
                return row
        return rows[0]

    def detail(self, platform: str, artist_id: str, *, refresh: bool = False) -> dict:
        platform = str(platform or "").strip()
        artist_id = str(artist_id or "").strip()
        if not artist_id:
            raise ProviderError("缺少歌手 ID")
        provider, acct = self._require_login(platform)
        if not refresh:
            cached = self._get(platform, acct, artist_id, "detail")
            if cached is not None:
                return dict(cached)
        if not self.capabilities(platform).get("detail"):
            raise ProviderError(f"{self.platform_name(platform)}暂不支持在线歌手资料")
        data = provider.artist_detail(artist_id)
        result = self._annotate(platform, data)
        result["accountKey"] = acct
        result["fetchedAt"] = int(self._clock() * 1000)
        self._put(platform, acct, artist_id, "detail", result)
        return dict(result)

    def songs(self, platform: str, artist_id: str, page: int = 1, page_size: int = 30,
              order: str = "hot", *, refresh: bool = False) -> dict:
        platform = str(platform or "").strip()
        artist_id = str(artist_id or "").strip()
        provider, acct = self._require_login(platform)
        page = max(1, int(page or 1))
        kind = f"songs:{page}:{int(page_size or 30)}:{order}"
        if not refresh:
            cached = self._get(platform, acct, artist_id, kind)
            if cached is not None:
                return dict(cached)
        if not self.capabilities(platform).get("all_songs"):
            raise ProviderError(f"{self.platform_name(platform)}暂不支持在线歌手全部歌曲")
        data = provider.artist_songs(artist_id, page=page, page_size=page_size, order=order)
        result = self._annotate(platform, data)
        result["items"] = [self._annotate_track(platform, x) for x in list(result.get("items") or [])]
        self._put(platform, acct, artist_id, kind, result)
        return dict(result)

    def albums(self, platform: str, artist_id: str, page: int = 1, page_size: int = 30,
               *, refresh: bool = False) -> dict:
        platform = str(platform or "").strip()
        artist_id = str(artist_id or "").strip()
        provider, acct = self._require_login(platform)
        page = max(1, int(page or 1))
        kind = f"albums:{page}:{int(page_size or 30)}"
        if not refresh:
            cached = self._get(platform, acct, artist_id, kind)
            if cached is not None:
                return dict(cached)
        if not self.capabilities(platform).get("albums"):
            raise ProviderError(f"{self.platform_name(platform)}暂不支持在线歌手专辑列表")
        data = provider.artist_albums(artist_id, page=page, page_size=page_size)
        result = self._annotate(platform, data)
        self._put(platform, acct, artist_id, kind, result)
        return dict(result)

    def album_songs(self, platform: str, album_id: str, page: int = 1, page_size: int = 50,
                    *, refresh: bool = False) -> dict:
        platform = str(platform or "").strip()
        album_id = str(album_id or "").strip()
        provider, acct = self._require_login(platform)
        page = max(1, int(page or 1))
        kind = f"album:{page}:{int(page_size or 50)}"
        if not refresh:
            cached = self._get(platform, acct, album_id, kind)
            if cached is not None:
                return dict(cached)
        if not self.capabilities(platform).get("album_songs"):
            raise ProviderError(f"{self.platform_name(platform)}暂不支持在线专辑曲目")
        data = provider.album_songs(album_id, page=page, page_size=page_size)
        result = self._annotate(platform, data)
        result["items"] = [self._annotate_track(platform, x) for x in list(result.get("items") or [])]
        self._put(platform, acct, album_id, kind, result)
        return dict(result)

    def _annotate_track(self, platform: str, row: dict) -> dict:
        out = dict(row or {})
        out.setdefault("sourcePlatform", platform)
        out["sourcePlatform"] = platform
        return out
