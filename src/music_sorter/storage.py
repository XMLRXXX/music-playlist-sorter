from __future__ import annotations

import csv
import json
import time
from pathlib import Path
from typing import Any, Iterable

from .config import app_data_dir, platform_dir

SONG_FIELDS = ["歌名", "歌手", "专辑", "song_id", "mid", "song_type", "发行时间"]
CLASSIFIED_FIELDS = SONG_FIELDS + [
    "分类", "大类", "小类", "小类标签", "标签来源", "标签置信度", "待复核",
]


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
        "schemes": pdir / "schemes.json",
        "schemes_report": pdir / "schemes_report.json",
        "schemes_verify": pdir / "schemes_verify.json",
        "backups": pdir / "backups",
        "unliked_history": pdir / "unliked_history.json",
        "likes_playlist_map": pdir / "likes_playlist_map.json",
        "likes_join_report": pdir / "likes_join_report.json",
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


def backup_file(path: Path | str, suffix: str = "backup") -> Path | None:
    """复制一份备份文件；默认只备份一次，避免重复覆盖最初版本。"""
    import shutil

    path = Path(path)
    if not path.exists():
        return None
    if path.suffix:
        backup = path.with_name(f"{path.stem}.{suffix}{path.suffix}")
    else:
        backup = path.with_name(f"{path.name}.{suffix}")
    if backup.exists():
        return backup
    try:
        shutil.copy2(path, backup)
        return backup
    except Exception:
        return None

def append_operation_log(data_dir: Path | str, platform: str, action: str, detail: dict, ok: bool = True) -> None:
    """写入操作记录（最多保留最近 200 条），用于界面查看与恢复提示。"""
    path = Path(data_dir) / "operation_log.json"
    logs = read_json(path, [])
    if not isinstance(logs, list):
        logs = []
    logs.append({
        "time": now_text(),
        "platform": platform,
        "action": action,
        "ok": bool(ok),
        "detail": detail,
    })
    write_json(path, logs[-200:])


def read_operation_log(data_dir: Path | str) -> list[dict]:
    logs = read_json(Path(data_dir) / "operation_log.json", [])
    return logs if isinstance(logs, list) else []


def safe_filename(name: str) -> str:
    keep = []
    for ch in (name or ""):
        if ch.isalnum() or ch in "-_":
            keep.append(ch)
        elif ch in " /\\":
            keep.append("_")
    return "".join(keep).strip("_")[:40] or "playlist"
