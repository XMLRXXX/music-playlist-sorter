from __future__ import annotations

import random
import time
from collections import Counter
from pathlib import Path
from typing import Callable

from .providers.base import RiskControlError, RiskCooldownError
from .rules import CATEGORY_ORDER, UNKNOWN
from .storage import now_text, write_json

Progress = Callable[[str], None]
CancelCheck = Callable[[], bool]


def group_rows_by_category(rows: list[dict]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {}
    for r in rows:
        cat = (r.get("分类") or "").strip()
        if not cat or cat == UNKNOWN:
            continue
        groups.setdefault(cat, []).append(r)
    return groups


def ordered_categories(groups: dict[str, list[dict]]) -> list[str]:
    return [c for c in CATEGORY_ORDER if c in groups] + [c for c in groups if c not in CATEGORY_ORDER]


def build_plan(provider, rows: list[dict], playlists: list[dict] | None = None) -> dict:
    groups = group_rows_by_category(rows)
    order = ordered_categories(groups)
    if playlists is None:
        playlists = provider.list_playlists()
    by_name: dict[str, list[dict]] = {}
    for p in playlists:
        by_name.setdefault(p.get("name") or "", []).append(p)

    categories = []
    for cat in order:
        matches = by_name.get(cat, [])
        entry = matches[0] if matches else None
        items = groups[cat]
        qq_phonk_no_create = (entry is None and cat == "phonk" and getattr(provider, "platform", "") == "qq")
        note = ""
        if len(matches) > 1:
            note = "已有同名歌单多个，将使用第一个"
        elif qq_phonk_no_create:
            note = "QQ 音乐中 phonk 不自动新建，需账号已有 phonk 歌单；缺失时将跳过"
        categories.append({
            "category": cat,
            "target": len(items),
            "exists": entry is not None,
            "playlist_id": entry.get("id", "") if entry else "",
            "playlist_name": entry.get("name", "") if entry else "",
            "current_count": int(entry.get("track_count", 0) or 0) if entry else 0,
            "will_create": entry is None and not qq_phonk_no_create,
            "duplicate_count": max(0, len(matches) - 1),
            "action": "add_to_existing" if entry else ("skip_missing" if qq_phonk_no_create else "create_then_add"),
            "note": note,
        })
    return {
        "platform": provider.platform,
        "total_target": sum(c["target"] for c in categories),
        "categories": categories,
        "generated_at": now_text(),
    }


def run_apply(provider, rows: list[dict], report_path: Path | str | None = None,
              dry_run: bool = False, only: list[str] | None = None,
              batch: int = 50, sleep: float = 0.6,
              progress: Progress | None = None,
              cancel_check: CancelCheck | None = None) -> dict:
    log = progress or (lambda _msg: None)
    is_cancelled = cancel_check or (lambda: False)
    groups = group_rows_by_category(rows)
    order = ordered_categories(groups)
    if only:
        wanted = [x.strip() for x in only if x and x.strip()]
        order = [c for c in order if c in wanted]
        if not order:
            raise RuntimeError("指定的分类没有对应歌曲或名称写错了")

    playlists = provider.list_playlists()
    by_name: dict[str, dict] = {}
    for p in playlists:
        by_name.setdefault(p.get("name") or "", p)

    plan = build_plan(provider, rows, playlists=playlists)
    if dry_run:
        return {"dry_run": True, "plan": plan, "report": None}

    report_path = Path(report_path) if report_path else None
    report = {"platform": provider.platform, "updated_at": now_text(), "categories": {}}
    if report_path and report_path.exists():
        try:
            import json
            old = json.loads(report_path.read_text(encoding="utf-8"))
            if isinstance(old, dict) and isinstance(old.get("categories"), dict):
                report = old
                report["platform"] = provider.platform
        except Exception:
            pass

    total_ok = 0
    total_submitted = 0
    risk_blocked = False
    risk_error = ""
    pause_before_next = False
    for cat in order:
        if risk_blocked:
            break
        songs = groups[cat]
        entry = by_name.get(cat)
        if entry is None:
            if is_cancelled():
                log("已停止，不再新建歌单")
                break
            if pause_before_next and getattr(provider, "platform", "") == "netease":
                time.sleep(random.uniform(10.0, 15.0))
                pause_before_next = False
            if cat == "phonk" and getattr(provider, "platform", "") == "qq":
                msg = "按约定 QQ 音乐不自动新建 phonk 歌单；账号里未找到同名歌单，已跳过"
                log(f"「phonk」{msg}")
                report["categories"][cat] = {
                    "error": msg,
                    "target": len(songs),
                    "submitted": 0,
                    "ok": 0,
                    "failed": [],
                    "updated_at": now_text(),
                }
                if report_path:
                    write_json(report_path, report)
                continue
            log(f"新建歌单「{cat}」…")
            try:
                entry = provider.create_playlist(cat)
                entry["track_count"] = 0
                by_name[cat] = entry
            except (RiskControlError, RiskCooldownError) as e:
                risk_blocked = True
                risk_error = str(e)
                report["categories"][cat] = {
                    "error": f"网易云风控中止：{e}", "target": len(songs), "submitted": 0,
                    "ok": 0, "failed": [], "status": "risk_blocked", "updated_at": now_text(),
                }
                log(f"创建歌单「{cat}」触发网易云风控：{e}；后续分类未执行")
                if report_path:
                    write_json(report_path, report)
                break
            except Exception as e:
                log(f"创建歌单「{cat}」失败：{e}")
                report["categories"][cat] = {
                    "error": f"创建歌单失败：{e}",
                    "target": len(songs),
                    "submitted": 0,
                    "ok": 0,
                    "failed": [],
                    "updated_at": now_text(),
                }
                if report_path:
                    write_json(report_path, report)
                continue

        if pause_before_next and getattr(provider, "platform", "") == "netease":
            time.sleep(random.uniform(10.0, 15.0))
        pause_before_next = False
        log(f"「{cat}」目标 {len(songs)} 首，歌单 ID {entry.get('id')}，已有 {entry.get('track_count', 0)} 首")
        try:
            res = provider.add_tracks(entry["id"], songs, batch=batch, sleep=sleep,
                                      progress=lambda msg, c=cat: log(f"[{c}] {msg}"),
                                      cancel_check=cancel_check)
        except (RiskControlError, RiskCooldownError) as e:
            risk_blocked = True
            risk_error = str(e)
            log(f"「{cat}」加歌触发网易云风控：{e}")
            res = {"submitted": 0, "ok": 0, "risk_blocked": True, "risk_error": str(e),
                   "failed": [{"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": str(e)} for r in songs]}
        except Exception as e:
            log(f"「{cat}」加歌失败：{e}")
            res = {"submitted": 0, "ok": 0, "failed": [
                {"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": str(e)} for r in songs
            ]}
        total_ok += int(res.get("ok", 0))
        total_submitted += int(res.get("submitted", 0))
        scheme_risk = bool(res.get("risk_blocked"))
        if scheme_risk:
            risk_blocked = True
            risk_error = str(res.get("risk_error") or risk_error or "网易云风控拦截")
        report["categories"][cat] = {
            "playlist_id": str(entry.get("id", "")),
            "target": len(songs),
            "submitted": int(res.get("submitted", 0)),
            "ok": int(res.get("ok", 0)),
            "failed": res.get("failed", []),
            "updated_at": now_text(),
        }
        if scheme_risk:
            report["categories"][cat]["status"] = "risk_blocked"
            report["categories"][cat]["error"] = risk_error
        if report_path:
            write_json(report_path, report)
        log(f"「{cat}」提交 {res.get('submitted', 0)} 首，成功 {res.get('ok', 0)} 首，失败/跳过 {len(res.get('failed', []))} 首")
        if scheme_risk:
            log(f"网易云风控中止：{risk_error}；后续分类未执行，已进入 24 小时冷却。")
            break
        if res.get("cancelled"):
            log("任务已停止，可稍后重新执行续传。")
            break
        pause_before_next = True

    if risk_blocked:
        for cat in order:
            if cat not in report["categories"]:
                report["categories"][cat] = {
                    "target": len(groups[cat]), "submitted": 0, "ok": 0,
                    "failed": [], "status": "not_run", "error": "网易云风控中止，未执行",
                    "updated_at": now_text(),
                }
        report["risk_blocked"] = True
        report["risk_error"] = risk_error
    report["updated_at"] = now_text()
    if report_path:
        write_json(report_path, report)
    out = {
        "dry_run": False,
        "total_submitted": total_submitted,
        "total_ok": total_ok,
        "report": report,
        "cancelled": is_cancelled(),
    }
    if risk_blocked:
        out["risk_blocked"] = True
        out["risk_error"] = risk_error
    return out


def verify_playlists(provider, rows: list[dict]) -> dict:
    counts = Counter(
        (r.get("分类") or "").strip()
        for r in rows
        if (r.get("分类") or "").strip() and (r.get("分类") or "").strip() != UNKNOWN
    )
    playlists = provider.list_playlists()
    by_name: dict[str, list[dict]] = {}
    for p in playlists:
        by_name.setdefault(p.get("name") or "", []).append(p)
    result_rows = []
    for cat in CATEGORY_ORDER:
        if cat not in counts:
            continue
        target = counts[cat]
        matches = by_name.get(cat, [])
        p = matches[0] if matches else None
        actual = int(p.get("track_count", 0) or 0) if p else None
        if p is None:
            status = "missing_playlist"
            diff = target
        elif actual == target:
            status = "ok"
            diff = 0
        else:
            status = "different"
            diff = target - actual
        result_rows.append({
            "category": cat,
            "target": target,
            "actual": actual,
            "playlist_id": p.get("id", "") if p else "",
            "status": status,
            "diff": diff,
        })
    return {
        "platform": provider.platform,
        "updated_at": now_text(),
        "rows": result_rows,
        "all_ok": all(r["status"] == "ok" for r in result_rows),
    }