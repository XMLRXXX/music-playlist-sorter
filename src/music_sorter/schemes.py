from __future__ import annotations

import copy
import random
import re
import time
import uuid
from collections import Counter
from pathlib import Path
from typing import Callable

from .labels import row_labels
from .providers.base import RiskControlError, RiskCooldownError
from .storage import now_text, read_json, song_key, write_json
from .taxonomy import (
    PERIOD_LABELS, TIME_PERIODS, UNCLASSIFIED_BIG, load_taxonomy,
    normalize_taxonomy, resolve_row_taxonomy,
)

Progress = Callable[[str], None]
CancelCheck = Callable[[], bool]


def empty_filter() -> dict:
    return {
        "genres": {"enabled": False, "big": [], "small": []},
        "artists": {"enabled": False, "names": []},
        "exclude_artists": {"enabled": False, "names": []},
        "time": {"enabled": False, "periods": [], "custom_start": None, "custom_end": None},
        "legacy": {"enabled": False, "names": []},
    }


def new_scheme(name: str = "", target: str = "new", playlist_id: str = "",
               filters: dict | None = None, enabled: bool = True,
               dedupe_mode: str = "same_playlist") -> dict:
    return {
        "id": uuid.uuid4().hex[:10],
        "name": (name or "").strip(),
        "target": target if target in ("new", "existing", "skip") else "new",
        "playlist_id": str(playlist_id or ""),
        "enabled": bool(enabled),
        "dedupe_mode": dedupe_mode if dedupe_mode in ("same_playlist", "primary_only") else "same_playlist",
        "filters": copy.deepcopy(filters) if filters else empty_filter(),
    }


def normalize_filter(filters: dict | None) -> dict:
    base = empty_filter()
    if not isinstance(filters, dict):
        return base
    for key in ("genres", "artists", "exclude_artists", "time", "legacy"):
        raw = filters.get(key)
        if isinstance(raw, dict):
            base[key].update(raw)
    base["genres"]["big"] = [str(x) for x in (base["genres"].get("big") or []) if str(x).strip()]
    raw_smalls = [str(x) for x in (base["genres"].get("small") or []) if str(x).strip()]
    migrated = list(base["genres"].get("migrated") or [])
    # 旧方案选过「喊麦」：按 v3 迁移到 Phonk 与 Drift，并在摘要中提示
    if "喊麦" in raw_smalls or "喊麦" in (base["genres"].get("big") or []):
        raw_smalls = [("Phonk 与 Drift" if x == "喊麦" else x) for x in raw_smalls if x != "喊麦"]
        if "Phonk 与 Drift" not in raw_smalls:
            raw_smalls.append("Phonk 与 Drift")
        base["genres"]["big"] = [x for x in base["genres"]["big"] if x != "喊麦"]
        if "喊麦" not in migrated:
            migrated.append("喊麦")
    # 去重保序
    seen = set()
    base["genres"]["small"] = [x for x in raw_smalls if not (x in seen or seen.add(x))]
    base["genres"].pop("migrated", None)
    if migrated:
        base["genres"]["migrated"] = migrated
    base["artists"]["names"] = [str(x) for x in (base["artists"].get("names") or []) if str(x).strip()]
    raw_excluded = [str(x).strip() for x in (base["exclude_artists"].get("names") or []) if str(x).strip()]
    seen_excluded = set()
    base["exclude_artists"]["names"] = [x for x in raw_excluded if not (x in seen_excluded or seen_excluded.add(x))]
    base["legacy"]["names"] = [str(x) for x in (base["legacy"].get("names") or []) if str(x).strip()]
    base["time"]["periods"] = [str(x) for x in (base["time"].get("periods") or []) if str(x) in PERIOD_LABELS]
    for key in ("custom_start", "custom_end"):
        try:
            v = base["time"].get(key)
            base["time"][key] = int(v) if v not in (None, "") else None
        except (TypeError, ValueError):
            base["time"][key] = None
    for key in ("genres", "artists", "time", "legacy"):
        base[key]["enabled"] = bool(base[key].get("enabled"))
    base["exclude_artists"]["enabled"] = bool(base["exclude_artists"].get("enabled")) or bool(base["exclude_artists"]["names"])
    return base


def normalize_scheme(scheme: dict) -> dict:
    s = new_scheme(
        str(scheme.get("name") or ""),
        subject if (subject := str(scheme.get("target") or "new")) in ("new", "existing", "skip") else "new",
        str(scheme.get("playlist_id") or ""),
        normalize_filter(scheme.get("filters")),
        bool(scheme.get("enabled", True)),
        str(scheme.get("dedupe_mode") or "same_playlist"),
    )
    s["id"] = str(scheme.get("id") or s["id"])
    return s


def filter_enabled(filters: dict | None) -> bool:
    f = normalize_filter(filters)
    return bool(
        f["genres"]["enabled"] or f["artists"]["enabled"]
        or f["exclude_artists"]["names"]
        or f["time"]["enabled"] or f["legacy"]["enabled"]
    )


def primary_artist(artist: str) -> str:
    text = (artist or "").strip()
    if not text:
        return "未知歌手"
    parts = [p.strip() for p in re.split(r"\s*/\s*", text) if p.strip()]
    return parts[0] if parts else text


def artist_counts(rows: list[dict]) -> list[tuple[str, int]]:
    c = Counter(primary_artist(r.get("歌手", "")) for r in rows)
    return sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))


def release_year(row: dict) -> int | None:
    text = str(row.get("发行时间") or "").strip()
    m = re.search(r"(19|20)\d{2}", text)
    if not m:
        return None
    year = int(m.group(0))
    if year < 1900 or year > 2100:
        return None
    return year


def year_period(year: int | None) -> str:
    if year is None:
        return "unknown"
    if year >= 2020:
        return "2020s"
    for key, _label, lo, hi in TIME_PERIODS:
        if key == "unknown":
            continue
        if lo is not None and hi is not None and lo <= year <= hi:
            return key
        if lo is not None and hi is None and year >= lo:
            return key
        if lo is None and hi is not None and year <= hi:
            return key
    return "earlier"


def _genre_match(row: dict, genres: dict, taxonomy: list[dict], primary_only: bool = False) -> bool:
    labels = row_labels(row, taxonomy)
    if primary_only:
        labels = labels[:1]
    bigs = set(genres.get("big") or [])
    smalls = set(genres.get("small") or [])
    for big, small in labels:
        if big in bigs or small in smalls:
            return True
    return False


def _artist_match(row: dict, artists: dict) -> bool:
    names = artists.get("names") or []
    if not names:
        return False
    first = primary_artist(row.get("歌手", ""))
    # 主歌手精确匹配；也允许整串包含所勾选的主歌手（避免“A / B”写法的边界差异）
    return first in names


def _time_match(row: dict, time_f: dict) -> bool:
    year = release_year(row)
    periods = time_f.get("periods") or []
    if year is None:
        return "unknown" in periods
    for key in periods:
        if year_period(year) == key:
            return True
    lo = time_f.get("custom_start")
    hi = time_f.get("custom_end")
    try:
        lo_i = int(lo) if lo is not None else None
        hi_i = int(hi) if hi is not None else None
    except (TypeError, ValueError):
        lo_i = hi_i = None
    if lo_i is not None and hi_i is not None:
        return lo_i <= hi_i and lo_i <= year <= hi_i
    if lo_i is not None:
        return year >= lo_i
    if hi_i is not None:
        return year <= hi_i
    return False


def match_row(row: dict, filters: dict | None, taxonomy: list[dict] | None = None,
              primary_only: bool = False) -> bool:
    f = normalize_filter(filters)
    tax = normalize_taxonomy(taxonomy) if taxonomy is not None else load_taxonomy()
    active = False
    if f["genres"]["enabled"]:
        active = True
        if not _genre_match(row, f["genres"], tax, primary_only=primary_only):
            return False
    if f["artists"]["enabled"]:
        active = True
        if not _artist_match(row, f["artists"]):
            return False
    excluded_artists = f["exclude_artists"].get("names") or []
    if excluded_artists:
        active = True
        if primary_artist(row.get("歌手", "")) in excluded_artists:
            return False
    if f["time"]["enabled"]:
        active = True
        if not _time_match(row, f["time"]):
            return False
    if f["legacy"]["enabled"]:
        active = True
        if (row.get("分类") or "").strip() not in (f["legacy"].get("names") or []):
            return False
    return active


def filter_rows(rows: list[dict], filters: dict | None, taxonomy: list[dict] | None = None,
                primary_only: bool = False, exclude_keys: set[str] | None = None) -> list[dict]:
    exclude = exclude_keys or set()
    out = []
    for r in rows:
        if exclude and song_key(r) in exclude:
            continue
        if match_row(r, filters, taxonomy, primary_only=primary_only):
            out.append(r)
    return out


def summarize_filter(filters: dict | None) -> str:
    f = normalize_filter(filters)
    parts: list[str] = []
    if f["genres"]["enabled"]:
        bits = []
        bigs = f["genres"].get("big") or []
        smalls = f["genres"].get("small") or []
        if bigs:
            bits.append("大类：" + "、".join(bigs))
        if smalls:
            bits.append("小类：" + "、".join(smalls))
        if f["genres"].get("migrated"):
            bits.append("原「喊麦」已自动迁移为 Phonk 与 Drift")
        parts.append("流派（" + "；".join(bits) + "）" if bits else "流派（未选择）")
    if f["artists"]["enabled"]:
        names = f["artists"].get("names") or []
        shown = "、".join(names[:4]) + (" 等" if len(names) > 4 else "")
        parts.append("歌手：" + (shown or "未选择"))
    excluded = f["exclude_artists"].get("names") or []
    if excluded:
        shown = "、".join(excluded[:4]) + (" 等" if len(excluded) > 4 else "")
        parts.append("剔除歌手：" + shown)
    if f["time"]["enabled"]:
        bits = [PERIOD_LABELS.get(k, k) for k in (f["time"].get("periods") or [])]
        lo, hi = f["time"].get("custom_start"), f["time"].get("custom_end")
        if lo is not None or hi is not None:
            bits.append(f"自定义 {lo if lo is not None else '不限'}–{hi if hi is not None else '不限'}")
        parts.append("上线时间：" + ("、".join(bits) if bits else "未选择"))
    if f.get("legacy", {}).get("enabled"):
        names = f["legacy"].get("names") or []
        parts.append("旧分类：" + ("、".join(names) if names else "未选择"))
    return " · ".join(parts) if parts else "未设置筛选条件"


def validate_scheme(scheme: dict) -> str:
    s = normalize_scheme(scheme)
    target = s["target"]
    if target == "skip":
        return ""
    if not s["name"]:
        return "请填写歌单名称"
    if len(s["name"]) > 80:
        return "歌单名称太长（最多 80 个字符）"
    if not filter_enabled(s["filters"]):
        return "请至少启用一个筛选条件"
    if target == "existing" and not s["playlist_id"]:
        return "请选择要使用的已有歌单"
    tf = s["filters"].get("time") or {}
    if tf.get("enabled"):
        lo, hi = tf.get("custom_start"), tf.get("custom_end")
        if lo is not None and hi is not None and int(lo) > int(hi):
            return "自定义年份范围有误：起始年不能大于结束年"
    return ""


def load_schemes(data_dir: Path | str, platform: str) -> list[dict]:
    path = Path(data_dir) / platform / "schemes.json"
    raw = read_json(path, [])
    if not isinstance(raw, list):
        raw = []
    return [normalize_scheme(s) for s in raw if isinstance(s, dict)]


def save_schemes(data_dir: Path | str, platform: str, schemes: list[dict]) -> None:
    path = Path(data_dir) / platform / "schemes.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, [normalize_scheme(s) for s in schemes])


def playlist_key_set(rows: list[dict] | None) -> set[str]:
    return {song_key(r) for r in (rows or [])}


def preview_scheme(rows: list[dict], scheme: dict, taxonomy: list[dict] | None = None,
                   playlists: list[dict] | None = None,
                   existing_tracks: list[dict] | None = None,
                   claimed_keys: set[str] | None = None) -> dict:
    s = normalize_scheme(scheme)
    primary_only = s.get("dedupe_mode") == "primary_only"
    matched = filter_rows(rows, s["filters"], taxonomy, primary_only=primary_only,
                          exclude_keys=claimed_keys if primary_only else None)
    error = validate_scheme(s)
    playlists = playlists or []
    entry = None
    if s["target"] == "existing":
        entry = next((p for p in playlists if str(p.get("id")) == str(s["playlist_id"])), None)
        if entry is None:
            error = error or "所选已有歌单不存在，请刷新歌单列表后重新选择"
    elif s["target"] == "new":
        entry = next((p for p in playlists if (p.get("name") or "") == s["name"]
                      and p.get("kind", "created") == "created"), None)
    action = "skip"
    note = ""
    if s["target"] == "skip":
        action = "skip"
        note = "已设置为跳过"
    elif s["target"] == "existing":
        action = "add_to_existing"
        if entry:
            note = "添加到已有歌单，保留原名"
    elif s["target"] == "new":
        if entry is not None:
            action = "add_to_existing"
            note = "账号中已有同名歌单，将直接使用已有歌单（不重复新建）"
        else:
            action = "create_then_add"
            note = "将新建歌单"

    will_add = list(matched)
    already_count = 0
    if entry is not None and existing_tracks is not None:
        keys = playlist_key_set(existing_tracks)
        will_add = [r for r in matched if song_key(r) not in keys]
        already_count = len(matched) - len(will_add)
    current_count = int(entry.get("track_count", 0) or 0) if entry else 0
    return {
        "id": s["id"],
        "name": s["name"],
        "target": s["target"],
        "playlist_id": str(entry.get("id")) if entry else "",
        "playlist_name": str(entry.get("name")) if entry else "",
        "action": action,
        "action_label": {
            "create_then_add": "新建并添加",
            "add_to_existing": "添加到已有歌单",
            "skip": "跳过",
        }.get(action, action),
        "note": note,
        "error": error,
        "summary": summarize_filter(s["filters"]),
        "enabled": bool(s.get("enabled", True)),
        "dedupe_mode": s.get("dedupe_mode", "same_playlist"),
        "matched_count": len(matched),
        "will_add_count": len(will_add),
        "already_count": already_count,
        "current_count": current_count,
        "expected_total": current_count + len(will_add) if action != "skip" else current_count,
        "matched_rows": matched,
        "will_add_rows": will_add,
        "filters": s["filters"],
    }


def preview_schemes(rows: list[dict], schemes: list[dict], taxonomy: list[dict] | None = None,
                    playlists: list[dict] | None = None,
                    existing_tracks_map: dict[str, list[dict]] | None = None) -> list[dict]:
    existing_tracks_map = existing_tracks_map or {}
    out = []
    claimed: set[str] = set()
    for raw in schemes:
        s = normalize_scheme(raw)
        tracks = None
        if s.get("target") == "existing":
            pid = str(s.get("playlist_id") or "")
        elif s.get("target") == "new":
            hit = next((p for p in (playlists or []) if (p.get("name") or "") == s["name"]
                        and p.get("kind", "created") == "created"), None)
            pid = str(hit.get("id")) if hit else ""
        else:
            pid = ""
        if pid and pid in existing_tracks_map:
            tracks = existing_tracks_map[pid]
        preview = preview_scheme(rows, s, taxonomy, playlists, tracks,
                                 claimed_keys=claimed if s.get("dedupe_mode") == "primary_only" else None)
        out.append(preview)
        if s.get("dedupe_mode") == "primary_only" and s.get("enabled", True) and s.get("target") != "skip":
            claimed.update(song_key(r) for r in preview.get("matched_rows") or [])
    return out


def cross_playlist_stats(previews: list[dict]) -> dict:
    """统计跨歌单重复：同一首歌进入多个不同启用歌单的情况。"""
    counts: Counter[str] = Counter()
    total_assignments = 0
    for p in previews or []:
        if not p or p.get("target") == "skip" or p.get("error") or not p.get("enabled", True):
            continue
        rows = p.get("will_add_rows")
        if rows is None:
            rows = p.get("matched_rows") or []
        keys = {song_key(r) for r in rows}
        total_assignments += len(keys)
        for k in keys:
            counts[k] += 1
    duplicated = [k for k, n in counts.items() if n >= 2]
    return {
        "unique_songs": len(counts),
        "assignments": total_assignments,
        "duplicate_songs": len(duplicated),
        "duplicate_extra": max(0, total_assignments - len(counts)),
    }


def _rollback_created_playlist(provider, entry: dict, name: str, log) -> bool:
    """停止任务时撤回刚建好、还没有写入任何歌曲的空歌单。"""
    delete_playlist = getattr(provider, "delete_playlist", None)
    pid = str((entry or {}).get("id") or "")
    if delete_playlist is None or not pid:
        return False
    try:
        delete_playlist(pid)
    except Exception as e:  # noqa: BLE001
        log(f"新建的空歌单「{name}」未能自动撤回（{e}），可在「歌单管理」里手动删除")
        return False
    log(f"任务已停止，已撤回刚新建的空歌单「{name}」")
    return True


def make_scheme_apply_report(platform: str) -> dict:
    return {"platform": platform, "updated_at": now_text(), "schemes": {}}


def run_schemes(provider, rows: list[dict], schemes: list[dict], taxonomy: list[dict] | None = None,
                report_path: Path | str | None = None, batch: int = 50, sleep: float = 0.6,
                progress: Progress | None = None, cancel_check: CancelCheck | None = None) -> dict:
    log = progress or (lambda _m: None)
    is_cancelled = cancel_check or (lambda: False)
    playlists = provider.list_playlists()
    report_path = Path(report_path) if report_path else None
    report = make_scheme_apply_report(provider.platform)
    total_ok = total_submitted = 0
    claimed: set[str] = set()
    risk_blocked = False
    risk_error = ""
    pause_before_next = False
    for raw_scheme in schemes:
        if risk_blocked:
            break
        s = normalize_scheme(raw_scheme)
        if not s.get("enabled", True) or s["target"] == "skip":
            report["schemes"][s["id"]] = {
                "id": s["id"], "name": s["name"], "target": 0, "submitted": 0, "ok": 0,
                "failed": [], "status": "skipped", "updated_at": now_text(),
            }
            continue
        err = validate_scheme(s)
        primary_only = s.get("dedupe_mode") == "primary_only"
        matched = filter_rows(rows, s["filters"], taxonomy, primary_only=primary_only,
                              exclude_keys=claimed if primary_only else None)
        if not err:
            # 通过校验的方案（无论是否已存在歌单）先占用主分类歌单名额
            if primary_only:
                claimed.update(song_key(r) for r in matched)
        if err:
            log(f"「{s['name'] or '未命名'}」配置不完整：{err}")
            report["schemes"][s["id"]] = {
                "id": s["id"], "name": s["name"], "target": len(matched), "submitted": 0,
                "ok": 0, "failed": [{"原因": err}], "error": err, "status": "error",
                "updated_at": now_text(),
            }
            continue
        if is_cancelled():
            report["schemes"][s["id"]] = {
                "id": s["id"], "name": s["name"], "target": len(matched), "submitted": 0,
                "ok": 0, "failed": [], "status": "cancelled", "updated_at": now_text(),
            }
            break

        if pause_before_next and getattr(provider, "platform", "") == "netease" and not is_cancelled():
            delay = random.uniform(10.0, 15.0)
            log(f"为避免请求过密，等待 {delay:.1f} 秒后继续下一个方案…")
            time.sleep(delay)
        pause_before_next = False

        entry = None
        created_new = False
        if s["target"] == "existing":
            entry = next((p for p in playlists if str(p.get("id")) == str(s["playlist_id"])), None)
            if entry is None:
                msg = "所选已有歌单不存在，可能已被删除"
                log(f"「{s['name']}」{msg}")
                report["schemes"][s["id"]] = {
                    "id": s["id"], "name": s["name"], "target": len(matched), "submitted": 0,
                    "ok": 0, "failed": [{"原因": msg}], "error": msg, "status": "error",
                    "updated_at": now_text(),
                }
                continue
        elif s["target"] == "new":
            entry = next((p for p in playlists if (p.get("name") or "") == s["name"]
                          and p.get("kind", "created") == "created"), None)
            if entry is not None:
                log(f"账号里已有同名歌单「{s['name']}」，直接添加，不重复新建")
            else:
                if is_cancelled():
                    break
                log(f"新建歌单「{s['name']}」…")
                try:
                    entry = provider.create_playlist(s["name"])
                    entry["track_count"] = 0
                    playlists.append(entry)
                    created_new = True
                except (RiskControlError, RiskCooldownError) as e:
                    risk_blocked = True
                    risk_error = str(e)
                    msg = f"网易云风控中止：{e}"
                    log(f"「{s['name']}」{msg}；后续方案未执行")
                    report["schemes"][s["id"]] = {
                        "id": s["id"], "name": s["name"], "target": len(matched), "submitted": 0,
                        "ok": 0, "failed": [{"原因": msg}], "error": msg, "status": "risk_blocked",
                        "updated_at": now_text(),
                    }
                    if report_path:
                        write_json(report_path, report)
                    break
                except Exception as e:
                    msg = f"创建歌单失败：{e}"
                    log(f"「{s['name']}」{msg}")
                    report["schemes"][s["id"]] = {
                        "id": s["id"], "name": s["name"], "target": len(matched), "submitted": 0,
                        "ok": 0, "failed": [{"原因": msg}], "error": msg, "status": "error",
                        "updated_at": now_text(),
                    }
                    if report_path:
                        write_json(report_path, report)
                    continue

        if is_cancelled():
            if created_new:
                _rollback_created_playlist(provider, entry, s["name"], log)
            report["schemes"][s["id"]] = {
                "id": s["id"], "name": s["name"], "target": len(matched), "submitted": 0,
                "ok": 0, "failed": [], "status": "cancelled", "updated_at": now_text(),
            }
            if report_path:
                write_json(report_path, report)
            break

        existing_rows: list[dict] = []
        try:
            existing_rows = provider.list_tracks(entry["id"])
        except Exception as e:
            log(f"「{s['name']}」读取已有曲目失败（将不去重直接尝试添加）：{e}")
            existing_rows = []
        if is_cancelled():
            if created_new:
                _rollback_created_playlist(provider, entry, s["name"], log)
            report["schemes"][s["id"]] = {
                "id": s["id"], "name": s["name"], "target": len(matched), "submitted": 0,
                "ok": 0, "failed": [], "status": "cancelled", "updated_at": now_text(),
            }
            if report_path:
                write_json(report_path, report)
            break
        keys = playlist_key_set(existing_rows)
        to_add = [r for r in matched if song_key(r) not in keys]
        already = len(matched) - len(to_add)
        current_count = len(existing_rows) if existing_rows else int(entry.get("track_count", 0) or 0)
        log(f"「{s['name']}」命中 {len(matched)} 首，已在歌单 {already} 首，待添加 {len(to_add)} 首")
        entry_for_report = {
            "id": s["id"], "name": s["name"], "playlist_id": str(entry.get("id", "")),
            "playlist_name": str(entry.get("name", "")), "target": len(matched),
            "already_count": already, "to_add": len(to_add), "current_before": current_count,
            "submitted": 0, "ok": 0, "failed": [], "status": "running", "updated_at": now_text(),
        }
        if not to_add:
            entry_for_report.update({
                "status": "done", "expected_total": current_count,
                "updated_at": now_text(),
            })
            report["schemes"][s["id"]] = entry_for_report
            if report_path:
                write_json(report_path, report)
            log(f"「{s['name']}」无需添加")
            continue
        try:
            res = provider.add_tracks(entry["id"], to_add, batch=batch, sleep=sleep,
                                      progress=lambda msg, nm=s["name"]: log(f"[{nm}] {msg}"),
                                      cancel_check=cancel_check)
        except (RiskControlError, RiskCooldownError) as e:
            risk_blocked = True
            risk_error = str(e)
            res = {"submitted": 0, "ok": 0, "cancelled": False, "risk_blocked": True,
                   "failed": [{"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": str(e)} for r in to_add]}
        except Exception as e:
            res = {"submitted": len(to_add), "ok": 0, "cancelled": False,
                   "failed": [{"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": str(e)} for r in to_add]}
        ok_n = int(res.get("ok", 0) or 0)
        total_ok += ok_n
        total_submitted += int(res.get("submitted", 0) or 0)
        scheme_risk = bool(res.get("risk_blocked"))
        if scheme_risk:
            risk_blocked = True
            risk_error = str(res.get("risk_error") or risk_error or "网易云风控拦截")
        entry_for_report.update({
            "submitted": int(res.get("submitted", 0) or 0),
            "ok": ok_n,
            "failed": res.get("failed", []),
            "status": "risk_blocked" if scheme_risk else ("cancelled" if res.get("cancelled") else ("done" if ok_n == len(to_add) else "partial")),
            "expected_total": current_count + ok_n,
            "updated_at": now_text(),
        })
        if scheme_risk:
            entry_for_report["error"] = risk_error
        report["schemes"][s["id"]] = entry_for_report
        if report_path:
            write_json(report_path, report)
        log(f"「{s['name']}」提交 {res.get('submitted', 0)} 首，成功 {ok_n} 首，失败/跳过 {len(res.get('failed', []))} 首")
        if scheme_risk:
            log(f"网易云风控中止：{risk_error}；后续方案未执行，已进入 24 小时冷却。")
            break
        if res.get("cancelled"):
            if created_new and ok_n == 0:
                _rollback_created_playlist(provider, entry, s["name"], log)
            elif created_new and ok_n > 0:
                log(f"任务已停止；歌单「{s['name']}」已保留，可稍后再次同步续传。")
            else:
                log("任务已停止，可稍后重新执行续传。")
            break
        pause_before_next = True
    if risk_blocked:
        for raw_scheme in schemes:
            s = normalize_scheme(raw_scheme)
            if s["id"] in report["schemes"] or not s.get("enabled", True) or s["target"] == "skip":
                continue
            report["schemes"][s["id"]] = {
                "id": s["id"], "name": s["name"], "target": 0, "submitted": 0, "ok": 0,
                "failed": [{"原因": "网易云风控中止，未执行"}], "status": "not_run", "updated_at": now_text(),
            }
    report["updated_at"] = now_text()
    if risk_blocked:
        report["risk_blocked"] = True
        report["risk_error"] = risk_error
    if report_path:
        write_json(report_path, report)
    out = {
        "total_submitted": total_submitted,
        "total_ok": total_ok,
        "report": report,
        "cancelled": is_cancelled(),
    }
    if risk_blocked:
        out["risk_blocked"] = True
        out["risk_error"] = risk_error
    return out


def verify_schemes(provider, report: dict | None) -> dict:
    report = report or {}
    entries = report.get("schemes") or {}
    playlists = provider.list_playlists()
    by_id = {str(p.get("id")): p for p in playlists}
    rows = []
    for sid, e in entries.items():
        if e.get("status") in ("skipped", "error"):
            continue
        pid = str(e.get("playlist_id") or "")
        p = by_id.get(pid)
        actual = int(p.get("track_count", 0) or 0) if p else None
        expected = e.get("expected_total")
        if p is None:
            status = "missing_playlist"
            diff = -int(e.get("target", 0) or 0)
        elif expected is not None and actual == int(expected):
            status = "ok"
            diff = 0
        else:
            status = "different"
            diff = (actual - int(expected)) if expected is not None else None
        rows.append({
            "id": sid,
            "name": e.get("name", ""),
            "playlist_id": pid,
            "playlist_name": p.get("name", "") if p else e.get("playlist_name", ""),
            "target": int(e.get("target", 0) or 0),
            "ok": int(e.get("ok", 0) or 0),
            "expected": int(expected) if expected is not None else None,
            "actual": actual,
            "status": status,
            "diff": diff,
            "playlist_missing": p is None,
        })
    return {"updated_at": now_text(), "rows": rows, "all_ok": all(r["status"] == "ok" for r in rows)}
