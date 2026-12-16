from __future__ import annotations

from pathlib import Path

from .base import BaseProvider, ProviderError
from .netease import NeteaseProvider
from .qq import QQProvider


def create_provider(platform: str, data_dir: Path) -> BaseProvider:
    if platform == "qq":
        return QQProvider(data_dir)
    if platform == "netease":
        return NeteaseProvider(data_dir)
    raise ProviderError(f"不支持的平台：{platform}")


__all__ = ["BaseProvider", "ProviderError", "QQProvider", "NeteaseProvider", "create_provider"]