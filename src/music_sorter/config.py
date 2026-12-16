from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from . import APP_NAME

PLATFORMS = ("qq", "netease")
PLATFORM_NAMES = {"qq": "QQ 音乐", "netease": "网易云音乐"}


def resource_dir() -> Path:
    """返回打包后或源码运行时的资源目录。"""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass) / "music_sorter"
    return Path(__file__).resolve().parent


def default_rules_dir() -> Path:
    return resource_dir() / "resources" / "rules"


def web_dir() -> Path:
    return resource_dir() / "web"


def app_data_dir() -> Path:
    override = os.environ.get("MUSIC_SORTER_DATA_DIR")
    if override:
        path = Path(override).expanduser()
    elif sys.platform == "win32":
        root = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        path = Path(root) / APP_NAME
    elif sys.platform == "darwin":
        path = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        root = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        path = Path(root) / APP_NAME.lower()
    path.mkdir(parents=True, exist_ok=True)
    return path


def platform_dir(platform: str, data_dir: Path | None = None) -> Path:
    root = data_dir or app_data_dir()
    path = root / platform
    path.mkdir(parents=True, exist_ok=True)
    return path


def user_rules_dir(data_dir: Path | None = None) -> Path:
    root = data_dir or app_data_dir()
    path = root / "rules"
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_config(data_dir: Path | None = None) -> dict[str, Any]:
    root = data_dir or app_data_dir()
    path = root / "config.json"
    if not path.exists():
        default = resource_dir() / "resources" / "default_config.json"
        try:
            data = json.loads(default.read_text(encoding="utf-8"))
        except Exception:
            data = {"llm": {"base_url": "", "api_key": "", "model": ""}}
        try:
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
        return data
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"llm": {"base_url": "", "api_key": "", "model": ""}}


def save_config(data: dict[str, Any], data_dir: Path | None = None) -> None:
    root = data_dir or app_data_dir()
    path = root / "config.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")