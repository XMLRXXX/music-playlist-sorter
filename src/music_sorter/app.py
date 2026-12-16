from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import APP_NAME, __version__
from .classifier import (
    classify_rows, classify_rows_v2, count_categories, count_taxonomy, prepare_classified_fields,
    reapply_taxonomy_rows,
)
from .config import PLATFORM_NAMES, PLATFORMS, app_data_dir, load_config, user_rules_dir, web_dir
from .planner import build_plan, run_apply, verify_playlists
from .providers import ProviderError, create_provider
from .rules import CATEGORY_DESC, CATEGORY_ORDER, UNKNOWN, Rules
from . import schemes as schemes_mod
from . import taxonomy as taxonomy_mod
from .storage import (
    CLASSIFIED_FIELDS, SONG_FIELDS, diff_snapshots, ensure_song_columns, now_text,
    platform_paths, read_csv, read_json, song_key, write_csv, write_json,
)


class JobCancelled(Exception):
    pass


class JobManager:
    def __init__(self):
        self._lock = threading.Lock()
        self._current: dict | None = None
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def cancel_event(self) -> threading.Event:
        return self._cancel

    def snapshot(self) -> dict:
        with self._lock:
            if not self._current:
                return {"status": "idle", "action": "", "platform": "", "logs": []}
            return json.loads(json.dumps(self._current, ensure_ascii=False))

    def running(self) -> bool:
        with self._lock:
            return bool(self._current and self._current.get("status") == "running")

    def start(self, action: str, platform: str, fn) -> dict:
        with self._lock:
            if self._current and self._current.get("status") == "running":
                raise RuntimeError("已有任务正在运行，请等待完成或先停止")
            self._cancel = threading.Event()
            job = {
                "id": uuid.uuid4().hex[:12],
                "action": action,
                "platform": platform,
                "status": "running",
                "message": "任务开始…",
                "logs": [],
                "result": None,
                "error": "",
                "started_at": now_text(),
                "finished_at": "",
            }
            self._current = job
            cancel = self._cancel

            def log(msg: str) -> None:
                line = f"[{time.strftime('%H:%M:%S')}] {msg}"
                with self._lock:
                    if self._current is job:
                        job["message"] = str(msg)
                        job["logs"].append(line)
                        if len(job["logs"]) > 300:
                            del job["logs"][:-300]

            def runner() -> None:
                try:
                    result = fn(log, cancel)
                    with self._lock:
                        if job["status"] == "running":
                            job["status"] = "done"
                            job["result"] = result
                            job["message"] = "任务完成"
                except JobCancelled:
                    with self._lock:
                        job["status"] = "cancelled"
                        job["message"] = "任务已停止"
                except ProviderError as e:
                    if cancel.is_set() and str(e) in ("已停止", "已取消", "cancelled"):
                        with self._lock:
                            job["status"] = "cancelled"
                            job["message"] = "任务已停止"
                    else:
                        log(f"失败：{e}")
                        with self._lock:
                            job["status"] = "error"
                            job["error"] = str(e)
                            job["message"] = str(e)
                except Exception as e:
                    log(f"出错：{type(e).__name__}: {e}")
                    with self._lock:
                        job["status"] = "error"
                        job["error"] = f"{type(e).__name__}: {e}"
                        job["message"] = str(e)
                finally:
                    with self._lock:
                        job["finished_at"] = now_text()
                    self._thread = None

            self._thread = threading.Thread(target=runner, daemon=True, name=f"job-{action}")
            self._thread.start()
            return json.loads(json.dumps(job, ensure_ascii=False))

    def cancel(self) -> dict:
        self._cancel.set()
        with self._lock:
            if self._current and self._current.get("status") == "running":
                self._current["message"] = "正在停止…"
        return self.snapshot()


class AppState:
    def __init__(self, data_dir: Path | None = None):
        self.data_dir = Path(data_dir) if data_dir else app_data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.providers = {p: create_provider(p, self.data_dir) for p in PLATFORMS}
        self.jobs = JobManager()
        self._rules_lock = threading.Lock()

    def rules(self) -> Rules:
        with self._rules_lock:
            return Rules(user_dir=user_rules_dir(self.data_dir))

    def paths(self, platform: str) -> dict[str, Path]:
        return platform_paths(platform, self.data_dir)

    def platform(self, platform: str):
        if platform not in self.providers:
            raise ProviderError(f"不支持的平台：{platform}")
        return self.providers[platform]

    # ---------- 只读 ----------
    def get_status(self, platform: str) -> dict:
        p = self.platform(platform)
        st = p.status()
        st["login_state"] = p.login_state()
        st["platform_name"] = PLATFORM_NAMES.get(platform, platform)
        return st

    def get_songs(self, platform: str) -> dict:
        paths = self.paths(platform)
        liked = read_csv(paths["liked"])
        classified = read_csv(paths["classified"])
        rows = classified if classified else ensure_song_columns(liked)
        if not classified and liked:
            for r in rows:
                r["分类"] = ""
        taxonomy = taxonomy_mod.load_taxonomy(self.data_dir)
        if classified:
            reapply_taxonomy_rows(rows, taxonomy)
        meta = read_json(paths["meta"], {}) or {}
        updates = read_json(paths["updates"], {}) or {}
        counts = count_categories(rows) if classified else {}
        pending = [r for r in rows if (r.get("分类") or "").strip() == UNKNOWN]
        return {
            "platform": platform,
            "has_liked": bool(liked),
            "has_classified": bool(classified),
            "total": len(rows),
            "rows": rows,
            "counts": counts,
            "taxonomy_counts": count_taxonomy(rows),
            "pending": pending,
            "pending_count": len(pending),
            "meta": meta,
            "updates": {
                "added": len(updates.get("added") or []),
                "removed": len(updates.get("removed") or []),
                "added_songs": (updates.get("added") or [])[:100],
            },
        }

    def get_plan(self, platform: str) -> dict:
        paths = self.paths(platform)
        rows = read_csv(paths["classified"])
        if not rows:
            raise ProviderError("还没有分类结果，请先拉取并分类")
        provider = self.platform(platform)
        return build_plan(provider, rows)

    def get_reports(self, platform: str) -> dict:
        paths = self.paths(platform)
        return {
            "platform": platform,
            "apply_report": read_json(paths["apply_report"], None),
            "verify_report": read_json(paths["verify_report"], None),
            "export_meta": read_json(paths["meta"], None),
            "updates": read_json(paths["updates"], None),
        }

    # ---------- 导入 / 人工归属 ----------
    def import_csv(self, platform: str, csv_text: str) -> dict:
        import csv as csvlib
        import io

        text = (csv_text or "").lstrip("\ufeff")
        reader = csvlib.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            raise ProviderError("CSV 文件为空或格式不正确")
        rows = []
        for raw in reader:
            item = {k: (raw.get(k) or "").strip() for k in SONG_FIELDS}
            if not item["歌名"]:
                continue
            if not item["song_id"] and raw.get("id"):
                item["song_id"] = str(raw.get("id")).strip()
            rows.append(item)
        if not rows:
            raise ProviderError("CSV 里没有可用歌曲")
        paths = self.paths(platform)
        write_csv(paths["liked"], rows, SONG_FIELDS)
        write_json(paths["meta"], {
            "platform": platform, "exported_at": now_text(), "count": len(rows), "source": "import",
        })
        for key in ("classified", "apply_report", "verify_report", "updates"):
            try:
                if paths[key].exists():
                    paths[key].unlink()
            except Exception:
                pass
        return {"imported": len(rows)}

    def assign_song(self, platform: str, index: int, category: str) -> dict:
        if category not in CATEGORY_ORDER:
            raise ProviderError(f"未知分类：{category}")
        paths = self.paths(platform)
        rows = read_csv(paths["classified"])
        if not rows:
            liked = read_csv(paths["liked"])
            if not liked:
                raise ProviderError("还没有歌曲数据")
            rows = classify_rows(liked, self.rules())
        if index < 0 or index >= len(rows):
            raise ProviderError("歌曲序号超出范围")
        row = rows[index]
        title, artist = row.get("歌名", ""), row.get("歌手", "")
        row["分类"] = category
        taxonomy = taxonomy_mod.load_taxonomy(self.data_dir)
        row["大类"], row["小类"] = taxonomy_mod.map_legacy_to_taxonomy(category, taxonomy)
        write_csv(paths["classified"], rows, prepare_classified_fields(rows))
        self.rules().add_override(category, title, artist)
        return {"ok": True, "index": index, "category": category, "counts": count_categories(rows),
                "big": row["大类"], "small": row["小类"]}

    # ---------- 2.0 分类树 / 歌单方案 ----------
    def get_taxonomy(self) -> list[dict]:
        return taxonomy_mod.load_taxonomy(self.data_dir)

    def save_taxonomy(self, taxonomy: list[dict]) -> list[dict]:
        saved = taxonomy_mod.save_taxonomy(taxonomy, self.data_dir)
        for platform in PLATFORMS:
            paths = self.paths(platform)
            for key in ("classified", "liked"):
                rows = read_csv(paths[key])
                if rows:
                    if key == "liked":
                        continue
                    reapply_taxonomy_rows(rows, saved)
                    write_csv(paths[key], rows, prepare_classified_fields(rows))
        return saved

    def get_schemes(self, platform: str) -> list[dict]:
        self.platform(platform)
        return schemes_mod.load_schemes(self.data_dir, platform)

    def save_schemes_for(self, platform: str, schemes: list[dict]) -> None:
        self.platform(platform)
        schemes_mod.save_schemes(self.data_dir, platform, schemes)

    # ---------- 后台任务 ----------
    def start_job(self, action: str, platform: str, options: dict | None = None) -> dict:
        options = options or {}
        self.platform(platform)
        if action == "export":
            fn = lambda log, cancel: self._job_export(platform, log, cancel)
        elif action == "sync":
            fn = lambda log, cancel: self._job_sync(platform, options, log, cancel)
        elif action == "classify":
            fn = lambda log, cancel: self._job_classify(platform, options, log, cancel)
        elif action == "apply":
            fn = lambda log, cancel: self._job_apply(platform, options, log, cancel)
        elif action == "apply_schemes":
            fn = lambda log, cancel: self._job_apply_schemes(platform, options, log, cancel)
        elif action == "verify":
            fn = lambda log, cancel: self._job_verify(platform, log, cancel)
        elif action == "verify_schemes":
            fn = lambda log, cancel: self._job_verify_schemes(platform, log, cancel)
        else:
            raise ProviderError(f"未知任务：{action}")
        return self.jobs.start(action, platform, fn)

    def _job_export(self, platform: str, log, cancel) -> dict:
        provider = self.platform(platform)
        st = provider.status()
        if not st.get("logged_in"):
            raise ProviderError("还没有登录，请先扫码登录")
        if cancel.is_set():
            raise JobCancelled()
        log("开始拉取「我喜欢的音乐」…")
        rows = provider.fetch_liked_songs(progress=log, cancel_check=cancel.is_set)
        if cancel.is_set():
            raise JobCancelled()
        paths = self.paths(platform)
        old_rows = read_csv(paths["liked"])
        diff = {"added": [], "removed": []}
        baseline = bool(old_rows)
        if old_rows:
            diff = diff_snapshots(old_rows, rows)
        write_csv(paths["liked"], rows, SONG_FIELDS)
        meta = {
            "platform": platform,
            "exported_at": now_text(),
            "count": len(rows),
            "source": "api",
            "compared_to_previous": baseline,
        }
        write_json(paths["meta"], meta)
        write_json(paths["updates"], {
            "updated_at": now_text(),
            "added": diff["added"],
            "removed": diff["removed"],
        })
        log(f"导出完成：共 {len(rows)} 首" + (f"，比上次新增 {len(diff['added'])} 首、减少 {len(diff['removed'])} 首" if baseline else "（首次快照）"))
        return {
            "count": len(rows),
            "added": len(diff["added"]) if baseline else 0,
            "removed": len(diff["removed"]) if baseline else 0,
            "added_songs": diff["added"][:50] if baseline else [],
            "removed_songs": diff["removed"][:50] if baseline else [],
            "baseline": not baseline,
        }

    def _job_sync(self, platform: str, options: dict, log, cancel) -> dict:
        exported = self._job_export(platform, log, cancel)
        if cancel.is_set():
            raise JobCancelled()
        classified = self._job_classify(platform, options, log, cancel)
        return {"export": exported, "classify": classified}

    def _job_classify(self, platform: str, options: dict, log, cancel) -> dict:
        paths = self.paths(platform)
        liked = read_csv(paths["liked"])
        if not liked:
            raise ProviderError("还没有「我喜欢的音乐」数据，请先拉取或导入 CSV")
        if cancel.is_set():
            raise JobCancelled()
        old_rows = read_csv(paths["classified"])
        old_map = {
            song_key(r): (
                (r.get("分类") or "").strip(),
                (r.get("大类") or "").strip(),
                (r.get("小类") or "").strip(),
            )
            for r in old_rows
        }
        rules = self.rules()
        taxonomy = taxonomy_mod.load_taxonomy(self.data_dir)
        use_llm = bool(options.get("use_llm"))
        rows = classify_rows_v2(liked, rules, taxonomy=taxonomy, use_llm=use_llm,
                                config=load_config(self.data_dir), log=log)
        # 保留之前人工/LLM 已确定但规则暂时归为待定的分类
        for r in rows:
            prev = old_map.get(song_key(r))
            if not prev:
                continue
            if r.get("分类") == UNKNOWN and prev[0] and prev[0] != UNKNOWN:
                r["分类"] = prev[0]
                r["大类"], r["小类"] = taxonomy_mod.resolve_row_taxonomy(
                    {"分类": prev[0], "大类": prev[1], "小类": prev[2]}, taxonomy
                )
        if cancel.is_set():
            raise JobCancelled()
        write_csv(paths["classified"], rows, prepare_classified_fields(rows))
        counts = count_categories(rows)
        tax_counts = count_taxonomy(rows)
        pending = [r for r in rows if (r.get("分类") or "").strip() == UNKNOWN]
        log(f"分类完成：共 {len(rows)} 首，待定 {len(pending)} 首")
        for entry in tax_counts:
            log(f"  {entry['big']}：{entry['total']} 首")
        return {
            "total": len(rows),
            "counts": counts,
            "taxonomy_counts": tax_counts,
            "pending_count": len(pending),
            "pending": pending[:200],
        }

    def _job_apply(self, platform: str, options: dict, log, cancel) -> dict:
        paths = self.paths(platform)
        rows = read_csv(paths["classified"])
        if not rows:
            raise ProviderError("还没有分类结果，请先分类")
        provider = self.platform(platform)
        st = provider.status()
        if not st.get("logged_in"):
            raise ProviderError("还没有登录，请先扫码登录")
        only = options.get("only") or None
        if isinstance(only, str):
            only = [x.strip() for x in only.split(",") if x.strip()]
        batch = int(options.get("batch") or (50 if platform == "qq" else 100))
        sleep = float(options.get("sleep") if options.get("sleep") is not None else (0.6 if platform == "qq" else 1.0))
        dry_run = bool(options.get("dry_run"))
        result = run_apply(
            provider, rows, report_path=paths["apply_report"],
            dry_run=dry_run, only=only, batch=batch, sleep=sleep,
            progress=log, cancel_check=cancel.is_set,
        )
        if dry_run:
            log("预览完成，没有修改账号。")
        else:
            log(f"本轮完成：成功 {result.get('total_ok', 0)} / 提交 {result.get('total_submitted', 0)} 首，明细已写入报告。")
        return result

    def _job_apply_schemes(self, platform: str, options: dict, log, cancel) -> dict:
        paths = self.paths(platform)
        rows = read_csv(paths["classified"])
        if not rows:
            raise ProviderError("还没有分类结果，请先拉取并分类")
        provider = self.platform(platform)
        st = provider.status()
        if not st.get("logged_in"):
            raise ProviderError("还没有登录，请先扫码登录")
        taxonomy = taxonomy_mod.load_taxonomy(self.data_dir)
        schemes = options.get("schemes")
        if not isinstance(schemes, list) or not schemes:
            schemes = schemes_mod.load_schemes(self.data_dir, platform)
        batch = int(options.get("batch") or (50 if platform == "qq" else 100))
        sleep = float(options.get("sleep") if options.get("sleep") is not None else (0.6 if platform == "qq" else 1.0))
        result = schemes_mod.run_schemes(
            provider, rows, schemes, taxonomy=taxonomy,
            report_path=paths["schemes_report"], batch=batch, sleep=sleep,
            progress=log, cancel_check=cancel.is_set,
        )
        log(f"同步完成：成功 {result.get('total_ok', 0)} / 提交 {result.get('total_submitted', 0)} 首。")
        return result

    def _job_verify_schemes(self, platform: str, log, cancel) -> dict:
        paths = self.paths(platform)
        report = read_json(paths["schemes_report"], None)
        if not report:
            raise ProviderError("还没有歌单同步记录，请先执行一次同步")
        provider = self.platform(platform)
        if not provider.status().get("logged_in"):
            raise ProviderError("还没有登录，请先扫码登录")
        result = schemes_mod.verify_schemes(provider, report)
        write_json(paths["schemes_verify"], result)
        for r in result["rows"]:
            log(f"{r['name']}：目标 {r['target']}，实际 {r['actual'] if r['actual'] is not None else '无歌单'}"
                + ("，OK" if r["status"] == "ok" else f"，差 {r['diff']}"))
        return result

    def _job_verify(self, platform: str, log, cancel) -> dict:
        paths = self.paths(platform)
        rows = read_csv(paths["classified"])
        if not rows:
            raise ProviderError("还没有分类结果")
        provider = self.platform(platform)
        st = provider.status()
        if not st.get("logged_in"):
            raise ProviderError("还没有登录，请先扫码登录")
        result = verify_playlists(provider, rows)
        write_json(paths["verify_report"], result)
        for r in result["rows"]:
            log(f"{r['category']}：目标 {r['target']}，实际 {r['actual'] if r['actual'] is not None else '无歌单'}"
                + ("，OK" if r["status"] == "ok" else f"，差 {r['diff']}"))
        return result


def make_handler(state: AppState):
    class Handler(BaseHTTPRequestHandler):
        server_version = f"{APP_NAME}/{__version__}"

        def log_message(self, fmt, *args):
            # 不在控制台刷访问日志，避免干扰 exe 运行
            return

        # ---------- 工具 ----------
        def _json(self, code: int, obj) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _bytes(self, code: int, body: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _body(self) -> dict:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            if length > 30 * 1024 * 1024:
                raise ProviderError("请求体过大")
            try:
                data = json.loads(raw.decode("utf-8"))
                return data if isinstance(data, dict) else {}
            except Exception:
                raise ProviderError("请求内容不是合法 JSON")

        def _query(self) -> dict:
            q = parse_qs(urlparse(self.path).query)
            return {k: (v[0] if v else "") for k, v in q.items()}

        # ---------- GET ----------
        def do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path
            try:
                if path in ("/", "/index.html"):
                    self._serve_static("index.html")
                    return
                if path in ("/app.js", "/style.css"):
                    self._serve_static(path.lstrip("/"))
                    return
                if path == "/favicon.ico":
                    self.send_response(204)
                    self.end_headers()
                    return
                q = self._query()
                if path == "/api/health":
                    self._json(200, {
                        "ok": True, "name": APP_NAME, "version": __version__,
                        "platforms": [{"id": p, "name": PLATFORM_NAMES[p]} for p in PLATFORMS],
                        "data_dir": str(state.data_dir),
                    })
                    return
                if path == "/api/rules":
                    self._json(200, {"categories": CATEGORY_ORDER, "descriptions": CATEGORY_DESC, "unknown": UNKNOWN})
                    return
                if path == "/api/status":
                    platform = q.get("platform", "qq")
                    self._json(200, state.get_status(platform))
                    return
                if path == "/api/login/state":
                    platform = q.get("platform", "qq")
                    p = state.platform(platform)
                    st = p.login_state()
                    st["logged_in"] = bool(p.status().get("logged_in"))
                    self._json(200, st)
                    return
                if path == "/api/login/qr":
                    platform = q.get("platform", "qq")
                    p = state.platform(platform)
                    qr_path = state.paths(platform)["login_qr"]
                    if not qr_path.exists():
                        self._json(404, {"error": "二维码还没有生成"})
                        return
                    self._bytes(200, qr_path.read_bytes(), "image/png")
                    return
                if path == "/api/songs":
                    self._json(200, state.get_songs(q.get("platform", "qq")))
                    return
                if path == "/api/plan":
                    self._json(200, state.get_plan(q.get("platform", "qq")))
                    return
                if path == "/api/reports":
                    self._json(200, state.get_reports(q.get("platform", "qq")))
                    return
                if path == "/api/job":
                    self._json(200, state.jobs.snapshot())
                    return
                if path == "/api/download/classified":
                    platform = q.get("platform", "qq")
                    p = state.paths(platform)["classified"]
                    if not p.exists():
                        self._json(404, {"error": "还没有分类结果文件"})
                        return
                    self._bytes(200, p.read_bytes(), "text/csv; charset=utf-8")
                    return
                self._json(404, {"error": "not found"})
            except ProviderError as e:
                self._json(400, {"error": str(e)})
            except Exception as e:
                self._json(500, {"error": f"{type(e).__name__}: {e}"})

        def _serve_static(self, name: str) -> None:
            file_path = web_dir() / name
            if not file_path.exists():
                self._json(404, {"error": "missing web asset"})
                return
            mime = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
            if name.endswith(".js"):
                mime = "application/javascript; charset=utf-8"
            elif name.endswith(".html"):
                mime = "text/html; charset=utf-8"
            elif name.endswith(".css"):
                mime = "text/css; charset=utf-8"
            self._bytes(200, file_path.read_bytes(), mime)

        # ---------- POST ----------
        def do_POST(self):
            path = urlparse(self.path).path
            try:
                body = self._body()
                if path == "/api/login/start":
                    p = state.platform(body.get("platform", "qq"))
                    self._json(200, p.start_login())
                    return
                if path == "/api/login/cancel":
                    p = state.platform(body.get("platform", "qq"))
                    p.cancel_login()
                    self._json(200, p.login_state())
                    return
                if path == "/api/login/clear":
                    p = state.platform(body.get("platform", "qq"))
                    p.clear_login()
                    self._json(200, {"ok": True})
                    return
                if path == "/api/import":
                    platform = body.get("platform", "qq")
                    result = state.import_csv(platform, body.get("csv", ""))
                    self._json(200, result)
                    return
                if path == "/api/jobs":
                    action = body.get("action", "")
                    platform = body.get("platform", "qq")
                    options = body.get("options") or {}
                    job = state.start_job(action, platform, options)
                    self._json(200, job)
                    return
                if path == "/api/jobs/cancel":
                    self._json(200, state.jobs.cancel())
                    return
                if path == "/api/songs/assign":
                    result = state.assign_song(
                        body.get("platform", "qq"),
                        int(body.get("index", -1)),
                        body.get("category", ""),
                    )
                    self._json(200, result)
                    return
                if path == "/api/shutdown":
                    self._json(200, {"ok": True})
                    threading.Thread(target=self.server.shutdown, daemon=True).start()
                    return
                self._json(404, {"error": "not found"})
            except ProviderError as e:
                self._json(400, {"error": str(e)})
            except RuntimeError as e:
                self._json(409, {"error": str(e)})
            except Exception as e:
                self._json(500, {"error": f"{type(e).__name__}: {e}"})

    return Handler


def serve(port: int = 17890, data_dir: Path | None = None, open_browser: bool = True) -> int:
    state = AppState(data_dir)
    handler = make_handler(state)
    server = None
    chosen = port
    for candidate in range(port, port + 20):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", candidate), handler)
            chosen = candidate
            break
        except OSError:
            continue
    if server is None:
        raise SystemExit("找不到可用端口")
    url = f"http://127.0.0.1:{chosen}/"
    print(f"{APP_NAME} {__version__} 已启动：{url}")
    print(f"数据目录：{state.data_dir}")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        for p in state.providers.values():
            try:
                p.close()
            except Exception:
                pass
    return 0


def cli_classify(args) -> int:
    from .config import default_rules_dir
    rules_dir = Path(args.rules) if args.rules else default_rules_dir()
    if args.user_rules:
        user_dir = Path(args.user_rules)
    elif args.data_dir:
        user_dir = Path(args.data_dir) / "rules"
    else:
        user_dir = Path.cwd() / ".no_user_rules"
    rules = Rules(rules_dir=rules_dir, user_dir=user_dir)
    rows = read_csv(args.input)
    if not rows:
        print("输入文件为空")
        return 2
    cfg = load_config(Path(args.data_dir)) if args.data_dir else {"llm": {}}
    out = classify_rows(rows, rules, use_llm=args.llm, config=cfg)
    fields = prepare_classified_fields(out)
    write_csv(args.output, out, fields)
    counts = count_categories(out)
    print(json.dumps({"total": len(out), "counts": counts}, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    if not args_list:
        args_list = ["gui"]
    elif args_list[0].startswith("-") and args_list[0] not in ("-h", "--help"):
        args_list = ["gui"] + args_list

    parser = argparse.ArgumentParser(prog="music-sorter", description="MusicSorter 2.0 — QQ 音乐 / 网易云音乐歌单分类整理")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_gui = sub.add_parser("gui", help="启动 PySide6 原生桌面窗口（默认）")
    p_gui.add_argument("--data-dir", default="")
    p_gui.add_argument("--self-test", action="store_true", help="无界面自检（打包冒烟测试用）")
    p_gui.add_argument("--screenshot", default="", help="渲染窗口截图到指定路径后退出")
    p_gui.add_argument("--page", default="wizard", choices=["wizard", "playlist", "likes", "taxonomy", "settings"])
    p_serve = sub.add_parser("serve", help="兼容旧版：启动本地网页控制台")
    p_serve.add_argument("--port", type=int, default=17890)
    p_serve.add_argument("--data-dir", default="")
    p_serve.add_argument("--no-browser", action="store_true")
    p_cls = sub.add_parser("classify", help="离线分类 CSV")
    p_cls.add_argument("--input", required=True)
    p_cls.add_argument("--output", required=True)
    p_cls.add_argument("--rules", default="")
    p_cls.add_argument("--user-rules", default="")
    p_cls.add_argument("--data-dir", default="")
    p_cls.add_argument("--llm", action="store_true")
    sub.add_parser("version", help="显示版本")

    args = parser.parse_args(args_list)
    if args.cmd == "version":
        print(__version__)
        return 0
    if args.cmd == "classify":
        return cli_classify(args)
    if args.cmd == "gui":
        from .ui.entry import run_gui
        return run_gui(Path(args.data_dir) if args.data_dir else None,
                       self_test=args.self_test,
                       screenshot=args.screenshot or None,
                       page=args.page)
    return serve(args.port, Path(args.data_dir) if args.data_dir else None, not args.no_browser)


if __name__ == "__main__":
    raise SystemExit(main())