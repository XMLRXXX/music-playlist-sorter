from __future__ import annotations

import random
import time
from pathlib import Path
from typing import Callable

from .labels import is_unclassified, label_path, row_labels
from .providers.base import RiskControlError, RiskCooldownError
from .storage import now_text, platform_paths, read_json, song_key, write_json
from .taxonomy import UNCLASSIFIED_BIG, normalize_taxonomy

Progress = Callable[[str], None]
CancelCheck = Callable[[], bool]


def editable_playlists(playlists: list[dict] | None) -> list[dict]:
    """只允许把歌曲追加到自建（可编辑）歌单，喜欢/收藏只读歌单不作为目标。"""
    out = []
    for p in playlists or []:
        if not isinstance(p, dict):
            continue
        kind = str(p.get("kind") or "created")
        if kind == "created" and str(p.get("id") or "").strip():
            out.append(p)
    return out


def prepare_likes_groups(rows: list[dict], taxonomy: list[dict] | None = None) -> dict:
    """把选中的喜欢歌曲按主分类（大类/小类）分组；未分类歌曲单独跳过。

    只取每首歌的第一个标签（主分类），不会按附加标签重复进多个歌单。
    """
    tax = normalize_taxonomy(taxonomy)
    order = [(big["name"], small) for big in tax for small in (big.get("children") or [])]
    buckets: dict[tuple[str, str], list[dict]] = {}
    skipped: list[dict] = []
    seen: set[str] = set()
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        key = song_key(row)
        if key in seen:
            continue
        seen.add(key)
        labels = row_labels(row, tax)
        primary = labels[0] if labels else (UNCLASSIFIED_BIG, "待定")
        if is_unclassified(row, tax) or primary[0] == UNCLASSIFIED_BIG:
            skipped.append(row)
            continue
        buckets.setdefault(primary, []).append(row)
    groups: list[dict] = []
    for big, small in order:
        group_rows = buckets.pop((big, small), None)
        if group_rows:
            groups.append({
                "key": label_path(big, small),
                "big": big,
                "small": small,
                "rows": group_rows,
                "count": len(group_rows),
            })
    # 理论上 row_labels 只会返回词库里存在的分类；这里兜底防止自定义词库顺序异常时丢组
    for (big, small), group_rows in buckets.items():
        groups.append({
            "key": label_path(big, small),
            "big": big,
            "small": small,
            "rows": group_rows,
            "count": len(group_rows),
        })
    return {"groups": groups, "skipped": skipped, "total": len(seen)}


def load_playlist_mapping(data_dir: Path | str, platform: str) -> dict[str, dict]:
    """读取「小类 → 已有歌单」记忆：{分类路径: {playlist_id, playlist_name}}。"""
    path = platform_paths(platform, Path(data_dir))["likes_playlist_map"]
    raw = read_json(path, {})
    items = raw.get("items") if isinstance(raw, dict) else {}
    out: dict[str, dict] = {}
    if isinstance(items, dict):
        for key, value in items.items():
            if not isinstance(value, dict):
                continue
            pid = str(value.get("playlist_id") or "").strip()
            if pid:
                out[str(key)] = {
                    "playlist_id": pid,
                    "playlist_name": str(value.get("playlist_name") or "").strip(),
                }
    return out


def save_playlist_mapping(data_dir: Path | str, platform: str, mapping: dict[str, dict]) -> Path:
    path = platform_paths(platform, Path(data_dir))["likes_playlist_map"]
    path.parent.mkdir(parents=True, exist_ok=True)
    clean: dict[str, dict] = {}
    for key, value in (mapping or {}).items():
        if not isinstance(value, dict):
            continue
        pid = str(value.get("playlist_id") or "").strip()
        if not pid:
            continue
        clean[str(key)] = {
            "playlist_id": pid,
            "playlist_name": str(value.get("playlist_name") or "").strip(),
        }
    write_json(path, {"version": 1, "updated_at": now_text(), "items": clean})
    return path


def resolve_initial_choices(groups: list[dict], playlists: list[dict] | None,
                            saved_mapping: dict[str, dict] | None) -> dict[str, dict]:
    """为每个分类组计算初始歌单选择。

    - 有记忆映射且目标歌单仍存在：直接预选；
    - 有记忆映射但目标歌单已不存在：不自动改成别的歌单，标记 invalid_saved 提示重选；
    - 没有记忆映射：若账号里存在同名歌单，自动预选；否则留空。
    """
    editable = editable_playlists(playlists)
    by_id = {str(p.get("id")): p for p in editable}
    saved = saved_mapping or {}
    out: dict[str, dict] = {}
    for group in groups or []:
        key = group["key"]
        rec = saved.get(key) if isinstance(saved, dict) else None
        if isinstance(rec, dict) and str(rec.get("playlist_id") or "").strip():
            pid = str(rec["playlist_id"]).strip()
            saved_name = str(rec.get("playlist_name") or "").strip()
            if pid in by_id:
                out[key] = {
                    "playlist_id": pid,
                    "invalid_saved": False,
                    "saved_name": saved_name,
                    "auto_matched": False,
                }
            else:
                out[key] = {
                    "playlist_id": "",
                    "invalid_saved": True,
                    "saved_name": saved_name,
                    "auto_matched": False,
                }
            continue
        same_name = next((p for p in editable if str(p.get("name") or "").strip() == group.get("small")), None)
        out[key] = {
            "playlist_id": str(same_name.get("id")) if same_name else "",
            "invalid_saved": False,
            "saved_name": "",
            "auto_matched": bool(same_name),
        }
    return out


def remember_valid_choices(data_dir: Path | str, platform: str, groups: list[dict],
                           choices: dict[str, str], playlists: list[dict] | None) -> dict[str, dict]:
    """把当前有效的选择按小类写回记忆文件（仅保存此时仍存在的自建歌单）。"""
    editable = editable_playlists(playlists)
    by_id = {str(p.get("id")): p for p in editable}
    mapping = load_playlist_mapping(data_dir, platform)
    for group in groups or []:
        key = group["key"]
        pid = str((choices or {}).get(key) or "")
        if pid and pid in by_id:
            mapping[key] = {
                "playlist_id": pid,
                "playlist_name": str(by_id[pid].get("name") or ""),
            }
    save_playlist_mapping(data_dir, platform, mapping)
    return mapping


def build_join_preview(provider, groups: list[dict], choices: dict[str, str],
                       playlists: list[dict] | None = None,
                       progress: Progress | None = None) -> list[dict]:
    """生成预览：每个小类对应目标歌单后的将新增 / 已在歌单 / 跳过数量。"""
    log = progress or (lambda _m: None)
    playlists = provider.list_playlists() if playlists is None else playlists
    editable = editable_playlists(playlists)
    by_id = {str(p.get("id")): p for p in editable}
    track_cache: dict[str, list[dict]] = {}
    out: list[dict] = []
    for group in groups or []:
        key = group["key"]
        pid = str((choices or {}).get(key) or "").strip()
        rows = list(group.get("rows") or [])
        base = {
            "key": key,
            "big": group.get("big", ""),
            "small": group.get("small", ""),
            "count": len(rows),
            "rows": rows,
            "playlist_id": pid,
            "playlist_name": by_id.get(pid, {}).get("name", "") if pid in by_id else "",
            "current_count": 0,
            "will_add_count": 0,
            "already_count": 0,
            "skipped_count": len(rows),
            "will_add_rows": [],
            "status": "unmapped",
            "note": "",
        }
        if not pid:
            base["note"] = "未选择歌单，将跳过"
            out.append(base)
            continue
        entry = by_id.get(pid)
        if entry is None:
            base["status"] = "expired"
            base["playlist_name"] = ""
            base["note"] = "原映射歌单已失效，请重新选择"
            out.append(base)
            continue
        base["playlist_name"] = str(entry.get("name") or "")
        if pid not in track_cache:
            log(f"读取已有歌单「{entry.get('name', '')}」曲目…")
            try:
                track_cache[pid] = provider.list_tracks(pid)
            except Exception as e:  # noqa: BLE001
                track_cache[pid] = None  # type: ignore[assignment]
                base["status"] = "error"
                base["note"] = f"读取歌单曲目失败：{e}"
                out.append(base)
                continue
        tracks = track_cache.get(pid)
        if tracks is None:
            base["status"] = "error"
            base["note"] = "读取歌单曲目失败"
            out.append(base)
            continue
        existing_keys = {song_key(r) for r in tracks}
        will_add = [r for r in rows if song_key(r) not in existing_keys]
        already = len(rows) - len(will_add)
        base.update({
            "current_count": len(tracks),
            "will_add_rows": will_add,
            "will_add_count": len(will_add),
            "already_count": already,
            "skipped_count": 0,
            "status": "ready" if will_add else "already",
            "note": f"将新增 {len(will_add)} 首" if will_add else "已在歌单，无需新增",
        })
        out.append(base)
    return out


def summarize_join_preview(previews: list[dict], skipped_unclassified: int = 0) -> dict:
    will = sum(int(p.get("will_add_count", 0) or 0) for p in previews or [])
    already = sum(int(p.get("already_count", 0) or 0) for p in previews or [])
    skipped_mapped = sum(int(p.get("skipped_count", 0) or 0) for p in previews or []
                         if p.get("status") in ("unmapped", "expired", "error"))
    return {
        "will_add": will,
        "already": already,
        "skipped": skipped_mapped + int(skipped_unclassified or 0),
        "skipped_unclassified": int(skipped_unclassified or 0),
        "skipped_unmapped": skipped_mapped,
        "target_playlists": len({str(p.get("playlist_id")) for p in previews or []
                                 if p.get("playlist_id") and int(p.get("will_add_count", 0) or 0) > 0}),
    }


def run_likes_join(provider, previews: list[dict], data_dir: Path | str, platform: str,
                   report_path: Path | str | None = None, batch: int = 50, sleep: float = 0.6,
                   progress: Progress | None = None,
                   cancel_check: CancelCheck | None = None) -> dict:
    """把预览中的新增歌曲追加到已有歌单：先备份目标歌单原曲目、自动去重、只追加不删除。"""
    log = progress or (lambda _m: None)
    is_cancelled = cancel_check or (lambda: False)
    paths = platform_paths(platform, Path(data_dir))
    report_file = Path(report_path) if report_path else paths["likes_join_report"]
    backup_dir = paths["backups"]
    backup_file = backup_dir / f"likes_join_{now_text().replace('-', '').replace(':', '').replace(' ', '_')}.json"
    report: dict = {
        "platform": platform,
        "updated_at": now_text(),
        "backup": "",
        "groups": {},
        "total_ok": 0,
        "total_submitted": 0,
    }
    total_ok = 0
    total_submitted = 0
    risk_blocked = False
    risk_error = ""
    cancelled = False
    backup_payload: dict = {"time": now_text(), "platform": platform, "playlists": {}}
    backup_written = False

    playlists = provider.list_playlists()
    by_id = {str(p.get("id")): p for p in editable_playlists(playlists)}
    existing_cache: dict[str, list[dict]] = {}
    backed_up_ids: set[str] = set()

    def _ensure_backup(pid: str, tracks: list[dict]) -> None:
        nonlocal backup_written
        if pid in backed_up_ids:
            return
        entry = by_id.get(pid) or {}
        backup_payload["playlists"][pid] = {
            "name": str(entry.get("name") or ""),
            "count": len(tracks),
            "tracks": tracks,
        }
        backup_dir.mkdir(parents=True, exist_ok=True)
        write_json(backup_file, backup_payload)
        backed_up_ids.add(pid)
        backup_written = True
        report["backup"] = str(backup_file)

    try:
        for preview in previews or []:
            key = str(preview.get("key") or preview.get("small") or "")
            name = str(preview.get("small") or preview.get("playlist_name") or key)
            rows = list(preview.get("rows") or [])
            pid = str(preview.get("playlist_id") or "").strip()
            if risk_blocked:
                report["groups"][key] = {
                    "key": key, "name": name, "playlist_id": pid, "playlist_name": "",
                    "target": len(rows), "submitted": 0, "ok": 0, "failed": [],
                    "status": "not_run", "reason": "网易云风控中止，未执行", "updated_at": now_text(),
                }
                continue
            if not pid or preview.get("status") in ("unmapped", "expired", "error") or not rows:
                report["groups"][key] = {
                    "key": key, "name": name, "playlist_id": pid, "playlist_name": "",
                    "target": len(rows), "submitted": 0, "ok": 0, "failed": [],
                    "status": "skipped", "reason": preview.get("note") or "已跳过",
                    "updated_at": now_text(),
                }
                continue
            entry = by_id.get(pid)
            if entry is None:
                report["groups"][key] = {
                    "key": key, "name": name, "playlist_id": pid, "playlist_name": "",
                    "target": len(rows), "submitted": 0, "ok": 0,
                    "failed": [{"原因": "目标歌单已失效"}], "status": "error",
                    "reason": "原映射歌单已失效，请重新选择", "updated_at": now_text(),
                }
                log(f"「{name}」目标歌单已失效，跳过")
                continue
            if is_cancelled():
                cancelled = True
                report["groups"][key] = {
                    "key": key, "name": name, "playlist_id": pid,
                    "playlist_name": str(entry.get("name") or ""), "target": len(rows),
                    "submitted": 0, "ok": 0, "failed": [], "status": "cancelled",
                    "updated_at": now_text(),
                }
                break
            if pid not in existing_cache:
                try:
                    log(f"读取歌单「{entry.get('name', '')}」最新曲目并备份…")
                    existing_cache[pid] = provider.list_tracks(pid)
                except Exception as e:  # noqa: BLE001
                    report["groups"][key] = {
                        "key": key, "name": name, "playlist_id": pid,
                        "playlist_name": str(entry.get("name") or ""), "target": len(rows),
                        "submitted": 0, "ok": 0,
                        "failed": [{"原因": str(e)}], "status": "error", "updated_at": now_text(),
                    }
                    log(f"「{name}」读取目标歌单失败：{e}")
                    continue
            tracks = existing_cache[pid]
            _ensure_backup(pid, tracks)
            existing_keys = {song_key(r) for r in tracks}
            to_add = [r for r in rows if song_key(r) not in existing_keys]
            already = len(rows) - len(to_add)
            playlist_name = str(entry.get("name") or "")
            if not to_add:
                log(f"「{name}」→「{playlist_name}」：已在歌单 {already} 首，无需新增")
                report["groups"][key] = {
                    "key": key, "name": name, "playlist_id": pid, "playlist_name": playlist_name,
                    "target": len(rows), "already_count": already, "submitted": 0, "ok": 0,
                    "failed": [], "status": "already", "updated_at": now_text(),
                }
                continue
            log(f"「{name}」→「{playlist_name}」：待新增 {len(to_add)} 首（跳过已存在 {already} 首）")
            try:
                res = provider.add_tracks(
                    pid, to_add, batch=batch, sleep=sleep,
                    progress=lambda msg, nm=name, pn=playlist_name: log(f"[{nm} → {pn}] {msg}"),
                    cancel_check=cancel_check,
                )
            except (RiskControlError, RiskCooldownError) as e:
                risk_blocked = True
                risk_error = str(e)
                res = {"submitted": 0, "ok": 0, "cancelled": False, "risk_blocked": True,
                       "failed": [{"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": str(e)}
                                  for r in to_add]}
                log(f"「{name}」触发网易云风控：{e}")
            except Exception as e:  # noqa: BLE001
                res = {"submitted": len(to_add), "ok": 0, "cancelled": False,
                       "failed": [{"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": str(e)}
                                  for r in to_add]}
                log(f"「{name}」追加失败：{e}")
            ok_n = int(res.get("ok", 0) or 0)
            total_ok += ok_n
            total_submitted += int(res.get("submitted", 0) or 0)
            group_risk = bool(res.get("risk_blocked"))
            if group_risk:
                risk_blocked = True
                risk_error = str(res.get("risk_error") or risk_error or "网易云风控拦截")
            report["groups"][key] = {
                "key": key, "name": name, "playlist_id": pid, "playlist_name": playlist_name,
                "target": len(rows), "already_count": already, "to_add": len(to_add),
                "submitted": int(res.get("submitted", 0) or 0), "ok": ok_n,
                "failed": res.get("failed", []),
                "status": "risk_blocked" if group_risk else (
                    "cancelled" if res.get("cancelled") else ("done" if ok_n == len(to_add) else "partial")
                ),
                "updated_at": now_text(),
            }
            if group_risk:
                report["groups"][key]["error"] = risk_error
            log(f"「{name}」提交 {res.get('submitted', 0)} 首，成功 {ok_n} 首，失败/跳过 {len(res.get('failed', []))} 首")
            if group_risk:
                log("网易云风控中止：后续分类未执行。")
                break
            if res.get("cancelled"):
                cancelled = True
                log("任务已停止，可稍后重新执行续传。")
                break
            if getattr(provider, "platform", "") == "netease" and preview is not (previews or [])[-1]:
                delay = random.uniform(10.0, 15.0)
                log(f"为避免请求过密，等待 {delay:.1f} 秒后继续…")
                deadline = time.time() + delay
                while time.time() < deadline:
                    if is_cancelled():
                        cancelled = True
                        break
                    time.sleep(0.2)
                if cancelled:
                    break
    finally:
        report["total_ok"] = total_ok
        report["total_submitted"] = total_submitted
        report["updated_at"] = now_text()
        report["cancelled"] = cancelled
        if risk_blocked:
            report["risk_blocked"] = True
            report["risk_error"] = risk_error
        report_file.parent.mkdir(parents=True, exist_ok=True)
        write_json(report_file, report)

    out = {
        "total_ok": total_ok,
        "total_submitted": total_submitted,
        "cancelled": cancelled,
        "report": report,
        "backup": str(backup_file) if backup_written else "",
    }
    if risk_blocked:
        out["risk_blocked"] = True
        out["risk_error"] = risk_error
    return out