from __future__ import annotations

import csv
import json
import time
from pathlib import Path
from typing import Any, Iterable

from .config import app_data_dir, platform_dir

SONG_FIELDS = ["歌名", "歌手", "专辑", "song_id", "mid", "song_type"]
CLASSIFIED_FIELDS = SONG_FIELDS + ["分类"]


def now_text() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def read_csv(path: Path | str) -> list[dict[str, str]]:
    path = Path(path)
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path | str, rows: Iterable[dict], fieldnames: list[str] | None = None) -> int:
    path = Path(path)
    rows = list(rows)
    if fieldnames is None:
        fieldnames = list(rows[0].keys()) if rows else CLASSIFIED_FIELDS
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fieldnames})
    return len(rows)


def read_json(path: Path | str, default: Any = None) -> Any:
    path = Path(path)
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(path: Path | str, data: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def platform_paths(platform: str, data_dir: Path | None = None) -> dict[str, Path]:
    root = data_dir or app_data_dir()
    pdir = platform_dir(platform, root)
    return {
        "dir": pdir,
        "liked": pdir / "liked_songs.csv",
        "classified": pdir / "classified_songs.csv",
        "meta": pdir / "export_meta.json",
        "apply_report": pdir / "apply_report.json",
        "verify_report": pdir / "verify_report.json",
        "updates": pdir / "new_songs.json",
        "login_qr": pdir / "login_qr.png",
        "credential": pdir / "credential.json",
        "cookie": pdir / "netease_cookie.txt",
    }


def song_key(row: dict) -> str:
    """用于比较新旧快照的稳定键。"""
    sid = str(row.get("song_id") or "").strip()
    if sid:
        return f"id:{sid}"
    mid = str(row.get("mid") or "").strip()
    if mid:
        return f"mid:{mid}"
    return f"ta:{(row.get('歌名') or '').strip()}|{(row.get('歌手') or '').strip()}"


def diff_snapshots(old_rows: list[dict], new_rows: list[dict]) -> dict[str, list[dict]]:
    old_map = {song_key(r): r for r in old_rows}
    new_map = {song_key(r): r for r in new_rows}
    added = [r for k, r in new_map.items() if k not in old_map]
    removed = [r for k, r in old_map.items() if k not in new_map]
    return {"added": added, "removed": removed}


def ensure_song_columns(rows: list[dict]) -> list[dict]:
    out = []
    for r in rows:
        item = {k: "" for k in CLASSIFIED_FIELDS}
        for k in CLASSIFIED_FIELDS:
            if k in r and r[k] is not None:
                item[k] = str(r[k])
        out.append(item)
    return out