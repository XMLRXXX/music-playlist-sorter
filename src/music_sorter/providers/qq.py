from __future__ import annotations

import asyncio
import json
import threading
import time
from pathlib import Path
from typing import Callable, Iterable

from .base import BaseProvider, ProviderError, format_release_time
from ..storage import read_csv, read_json


class QQProvider(BaseProvider):
    platform = "qq"
    display_name = "QQ 音乐"

    def __init__(self, data_dir: Path):
        super().__init__(data_dir)
        self.dir = self.data_dir / "qq"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.cred_path = self.dir / "credential.json"
        self.qr_path = self.dir / "login_qr.png"
        self._lock = threading.Lock()
        self._state = {"status": "idle", "message": "", "account": "", "qr_version": 0}
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._status_cache: tuple[float, dict] | None = None
        self._detail_id_map: dict[str, str] = {}

    # ---------------- 凭证 ----------------
    def _save_credential(self, cred) -> None:
        data = cred.model_dump(by_alias=True)
        self.cred_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        self._status_cache = None

    def _load_credential(self):
        if not self.cred_path.exists():
            return None
        from qqmusic_api.models.request import Credential
        data = json.loads(self.cred_path.read_text(encoding="utf-8"))
        return Credential.model_validate(data)

    async def _authed(self):
        from qqmusic_api import Client
        cred = self._load_credential()
        if cred is None:
            raise ProviderError("还没有登录 QQ 音乐，请先扫码登录")
        client = Client(credential=cred)
        try:
            expired = await client.login.check_expired(cred)
        except Exception:
            expired = False
        if expired:
            raise ProviderError("QQ 音乐登录凭证已过期，请重新扫码登录")
        return cred, client

    def status(self) -> dict:
        cached = self._status_cache
        if cached and time.time() - cached[0] < 3:
            return dict(cached[1])
        if not self.cred_path.exists():
            result = {"platform": self.platform, "logged_in": False, "account": "", "user_id": ""}
            self._status_cache = (time.time(), result)
            return dict(result)
        try:
            async def probe():
                from qqmusic_api import Client
                cred = self._load_credential()
                if cred is None:
                    return False, ""
                client = Client(credential=cred)
                try:
                    expired = await client.login.check_expired(cred)
                except Exception:
                    expired = False
                return (not expired), str(getattr(cred, "musicid", "") or "")
            ok, uid = asyncio.run(probe())
            result = {
                "platform": self.platform,
                "logged_in": bool(ok),
                "account": f"QQ 音乐账号 {uid}" if uid else "",
                "user_id": uid,
            }
        except Exception as e:
            result = {"platform": self.platform, "logged_in": False, "account": "", "user_id": "", "error": str(e)}
        self._status_cache = (time.time(), result)
        return dict(result)

    def clear_login(self) -> None:
        self.cancel_login()
        try:
            if self.cred_path.exists():
                self.cred_path.unlink()
        except Exception:
            pass
        self._status_cache = None

    # ---------------- 扫码登录 ----------------
    def login_state(self) -> dict:
        with self._lock:
            return dict(self._state)

    def cancel_login(self) -> None:
        self._cancel.set()
        with self._lock:
            if self._state.get("status") in ("waiting", "scanned", "confirmed"):
                self._state.update({"status": "cancelled", "message": "已取消登录"})

    def _set_state(self, **kwargs) -> None:
        with self._lock:
            self._state.update(kwargs)

    def start_login(self) -> dict:
        with self._lock:
            if self._state.get("status") in ("waiting", "scanned", "confirmed") and self._thread and self._thread.is_alive():
                return dict(self._state)
            self._cancel.clear()
            self._state = {"status": "starting", "message": "正在生成二维码…", "account": "", "qr_version": int(time.time() * 1000)}
            self._thread = threading.Thread(target=self._login_worker, name="qq-login", daemon=True)
            self._thread.start()
            return dict(self._state)

    def _login_worker(self) -> None:
        try:
            asyncio.run(self._login_loop())
        except Exception as e:
            self._set_state(status="error", message=f"登录流程出错：{e}")

    async def _login_loop(self) -> None:
        from qqmusic_api import Client
        from qqmusic_api.modules.login import QRLoginType, QRCodeLoginEvents

        client = Client()
        deadline = time.time() + 300
        last_event = None
        qr = None

        async def new_qr():
            nonlocal qr
            qr = await client.login.get_qrcode(QRLoginType.QQ)
            self.qr_path.write_bytes(qr.data)
            self._set_state(qr_version=int(time.time() * 1000))

        try:
            await new_qr()
        except Exception as e:
            self._set_state(status="error", message=f"获取 QQ 音乐二维码失败：{e}")
            return
        self._set_state(status="waiting", message="请用手机 QQ 或 QQ 音乐 App 扫码，并在手机上确认")

        while time.time() < deadline:
            if self._cancel.is_set():
                self._set_state(status="cancelled", message="已取消登录")
                return
            try:
                res = await client.login.check_qrcode(qr)
            except Exception as e:
                self._set_state(message=f"查询扫码状态出错，稍后重试：{e}")
                await asyncio.sleep(2)
                continue
            ev = res.event
            if ev == QRCodeLoginEvents.DONE and res.credential is not None:
                self._save_credential(res.credential)
                uid = str(getattr(res.credential, "musicid", "") or "")
                self._set_state(status="success", message="QQ 音乐登录成功", account=f"QQ 音乐账号 {uid}".strip(), user_id=uid, qr_version=int(time.time() * 1000))
                return
            if ev == QRCodeLoginEvents.REFUSE:
                self._set_state(status="refused", message="手机端拒绝了登录")
                return
            if ev != last_event:
                if ev == QRCodeLoginEvents.SCAN:
                    self._set_state(status="waiting", message="请用手机 QQ 或 QQ 音乐 App 扫码，并在手机上确认")
                elif ev == QRCodeLoginEvents.CONF:
                    self._set_state(status="scanned", message="已扫码，请在手机上点击确认")
                elif ev == QRCodeLoginEvents.TIMEOUT:
                    self._set_state(status="expired", message="二维码已过期，正在刷新…")
                else:
                    self._set_state(message="等待扫码…")
                last_event = ev
            if ev == QRCodeLoginEvents.TIMEOUT:
                try:
                    await new_qr()
                    last_event = None
                    self._set_state(status="waiting", message="二维码已刷新，请重新扫码")
                except Exception as e:
                    self._set_state(status="error", message=f"刷新二维码失败：{e}")
                    return
            await asyncio.sleep(2)
        self._set_state(status="expired", message="等待扫码超时，请重新点击登录")

    # ---------------- 歌单 ----------------
    def list_playlists(self) -> list[dict]:
        async def run():
            cred, client = await self._authed()
            resp = await client.user.get_created_songlist(uin=cred.musicid, credential=cred)
            out = []
            liked_count = 0
            try:
                meta = read_json(self.dir / "export_meta.json", {}) or {}
                liked_rows = read_csv(self.dir / "liked_songs.csv")
                liked_count = len(liked_rows) or int(meta.get("count", 0) or 0)
            except Exception:
                liked_count = 0
            out.append({
                "id": "201", "dirid": "201", "songlist_id": "201",
                "name": "我喜欢的音乐", "track_count": liked_count, "kind": "liked",
            })
            for p in list(getattr(resp, "playlists", None) or []):
                out.append({
                    "id": str(getattr(p, "dirid", "") or getattr(p, "id", "") or ""),
                    "dirid": str(getattr(p, "dirid", "") or getattr(p, "id", "") or ""),
                    "songlist_id": str(getattr(p, "id", "") or getattr(p, "dirid", "") or ""),
                    "name": str(getattr(p, "title", "") or ""),
                    "track_count": int(getattr(p, "songnum", 0) or 0),
                    "kind": "created",
                })
                self._detail_id_map[str(out[-1]["id"])] = out[-1]["songlist_id"]
            return out
        try:
            return asyncio.run(run())
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(f"读取 QQ 音乐歌单失败：{e}") from e

    def fetch_liked_songs(self, progress=None, cancel_check=None, on_partial=None) -> list[dict]:
        async def run():
            cred, client = await self._authed()
            euin = getattr(cred, "encrypt_uin", None) or str(cred.musicid)
            rows: list[dict] = []
            page = 1
            total = None
            while True:
                if cancel_check and cancel_check():
                    raise ProviderError("已停止")
                resp = await client.user.get_fav_song(euin=euin, page=page, num=100, credential=cred)
                batch = list(resp.songs or [])
                total = getattr(resp, "total", None)
                chunk = [self._song_to_row(s) for s in batch]
                rows.extend(chunk)
                if on_partial and chunk:
                    on_partial(chunk, len(rows), total)
                if progress:
                    progress(f"第 {page} 页：+{len(chunk)}，累计 {len(rows)}/{total if total is not None else '?'}")
                if not getattr(resp, "hasmore", False) or not batch:
                    break
                page += 1
                await asyncio.sleep(0.4)
            return rows
        try:
            return asyncio.run(run())
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(f"导出 QQ 音乐「我喜欢」失败：{e}") from e

    def create_playlist(self, name: str) -> dict:
        async def run():
            cred, client = await self._authed()
            resp = await client.songlist.create(dirname=name, credential=cred)
            if getattr(resp, "retCode", None) != 0 or not getattr(resp, "dirid", None):
                raise ProviderError(f"创建歌单「{name}」失败（retCode={getattr(resp, 'retCode', '?')}）")
            return {"id": str(resp.dirid), "dirid": str(resp.dirid), "name": name}
        try:
            return asyncio.run(run())
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(f"创建 QQ 音乐歌单失败：{e}") from e

    def add_tracks(self, playlist_id: str, rows: Iterable[dict], batch: int = 50,
                   sleep: float = 0.6, progress=None, cancel_check=None) -> dict:
        if str(playlist_id) == "201":
            raise ProviderError("「我喜欢的音乐」为只读歌单，请到「喜欢管理」重新喜欢")
        rows = list(rows)
        items = []
        failed = []
        for r in rows:
            try:
                sid = int(str(r.get("song_id") or "0").strip())
                stype = int(str(r.get("song_type") or "0").strip())
            except (TypeError, ValueError):
                sid, stype = 0, 0
            if sid <= 0:
                failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "没有 song_id"})
            else:
                items.append((sid, stype, r))

        async def run():
            from qqmusic_api import RatelimitedError
            cred, client = await self._authed()
            ok_count = 0
            cancelled = False
            for i in range(0, len(items), max(1, batch)):
                if cancel_check and cancel_check():
                    cancelled = True
                    for _, _, r in items[i:]:
                        failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "已停止"})
                    break
                chunk = items[i:i + max(1, batch)]
                ok = None
                for attempt in range(3):
                    try:
                        ok = await client.songlist.add_songs(
                            dirid=int(playlist_id),
                            song_info=[(a, b) for a, b, _ in chunk],
                            credential=cred,
                        )
                        break
                    except RatelimitedError as e:
                        wait = 10 * (attempt + 1)
                        if progress:
                            progress(f"触发限流，等待 {wait} 秒后重试…")
                        await asyncio.sleep(wait)
                    except Exception as e:
                        if progress:
                            progress(f"添加第 {i + 1}-{i + len(chunk)} 首出错：{e}")
                        ok = False
                        break
                if ok:
                    ok_count += len(chunk)
                else:
                    for _, _, r in chunk:
                        failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "接口返回失败或被风控拦截"})
                if progress:
                    progress(f"已提交 {min(i + len(chunk), len(items))}/{len(items)} 首，成功 {ok_count} 首")
                await asyncio.sleep(sleep)
            return {"submitted": len(items), "ok": ok_count, "failed": failed, "cancelled": cancelled}

        try:
            return asyncio.run(run())
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(f"QQ 音乐加歌失败：{e}") from e

    def delete_playlist(self, playlist_id: str, force: bool = False) -> dict:
        if str(playlist_id) == "201":
            raise ProviderError("「我喜欢的音乐」为只读歌单，不能删除")
        playlists = self.list_playlists()
        target = next((p for p in playlists if str(p["id"]) == str(playlist_id)), None)
        if not target:
            raise ProviderError("找不到指定歌单")
        if target["track_count"] > 0 and not force:
            raise ProviderError(f"歌单「{target['name']}」里还有 {target['track_count']} 首歌，不能直接删除")

        async def run():
            cred, client = await self._authed()
            resp = await client.songlist.delete(int(playlist_id), credential=cred)
            return {"ok": getattr(resp, "retCode", 1) == 0, "retCode": getattr(resp, "retCode", None), "name": target["name"]}
        try:
            return asyncio.run(run())
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(f"删除 QQ 音乐歌单失败：{e}") from e

    # ---------------- 2.0 歌单与喜欢管理 ----------------
    @staticmethod
    def _song_to_row(s) -> dict:
        singers = " / ".join(x.name for x in (getattr(s, "singer", None) or []) if getattr(x, "name", None))
        album = ""
        if getattr(s, "album", None) is not None:
            album = getattr(s.album, "name", "") or ""
        return {
            "歌名": getattr(s, "name", "") or "",
            "歌手": singers,
            "专辑": album,
            "song_id": str(getattr(s, "id", "") or ""),
            "mid": getattr(s, "mid", "") or "",
            "song_type": str(getattr(s, "type", 0) or 0),
            "发行时间": format_release_time(getattr(s, "time_public", "")),
        }

    def cached_tracks(self, playlist_id: str) -> list[dict] | None:
        if str(playlist_id) != "201":
            return None
        try:
            rows = read_csv(self.dir / "liked_songs.csv")
            return rows or None
        except Exception:
            return None

    def list_tracks(self, playlist_id: str, progress=None, cancel_check=None, on_partial=None) -> list[dict]:
        if str(playlist_id) == "201":
            return self.fetch_liked_songs(progress=progress, cancel_check=cancel_check, on_partial=on_partial)

        async def run():
            cred, client = await self._authed()
            sid = self._detail_id_map.get(str(playlist_id), str(playlist_id))
            last_err = None
            attempts = ((int(sid), 0), (int(playlist_id), int(playlist_id)))
            for songlist_id, dirid in attempts:
                out: list[dict] = []
                page = 1
                try:
                    while True:
                        if cancel_check and cancel_check():
                            raise ProviderError("已停止")
                        req = client.songlist.get_detail(songlist_id=songlist_id, dirid=dirid, num=100, page=page)
                        resp = await req
                        batch = list(getattr(resp, "songs", None) or [])
                        chunk = [self._song_to_row(s) for s in batch]
                        out.extend(chunk)
                        total = getattr(resp, "total", None)
                        if on_partial and chunk:
                            on_partial(chunk, len(out), total)
                        if progress:
                            progress(f"第 {page} 页：+{len(chunk)}，累计 {len(out)}/{total if total is not None else '?'}")
                        if not batch or not getattr(resp, "hasmore", False):
                            break
                        page += 1
                        await asyncio.sleep(0.05)
                    return out
                except ProviderError:
                    raise
                except Exception as e:
                    last_err = e
                    # 已经读到部分曲目时不要换一套参数重试，避免界面重复
                    if out or page > 1:
                        raise ProviderError(f"读取 QQ 音乐歌单曲目失败：{e}") from e
                    continue
            raise ProviderError(f"读取 QQ 音乐歌单曲目失败：{last_err}")
        try:
            return asyncio.run(run())
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(f"读取 QQ 音乐歌单曲目失败：{e}") from e

    def _batch_song_operation(self, op_name: str, rows: Iterable[dict], batch: int,
                              sleep: float, progress=None, cancel_check=None,
                              dirid: str | None = None) -> dict:
        rows = list(rows)
        pairs, failed = [], []
        for r in rows:
            try:
                sid = int(str(r.get("song_id") or "0").strip())
                stype = int(str(r.get("song_type") or "0").strip())
            except (TypeError, ValueError):
                sid, stype = 0, 0
            if sid <= 0:
                failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "没有 song_id"})
            else:
                pairs.append((sid, stype, r))

        async def run():
            from qqmusic_api import RatelimitedError
            cred, client = await self._authed()
            api = getattr(client.songlist, op_name)
            ok_count = 0
            cancelled = False
            for i in range(0, len(pairs), max(1, batch)):
                if cancel_check and cancel_check():
                    cancelled = True
                    for _, _, r in pairs[i:]:
                        failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "已停止"})
                    break
                chunk = pairs[i:i + max(1, batch)]
                ok = None
                for attempt in range(3):
                    try:
                        if dirid is None:
                            ok = await api([(a, b) for a, b, _ in chunk], credential=cred)
                        else:
                            ok = await api(int(dirid), [(a, b) for a, b, _ in chunk], credential=cred)
                        break
                    except RatelimitedError:
                        wait = 8 * (attempt + 1)
                        if progress:
                            progress(f"触发限流，等待 {wait} 秒后重试…")
                        await asyncio.sleep(wait)
                    except Exception as e:
                        if progress:
                            progress(f"处理第 {i + 1}-{i + len(chunk)} 首出错：{e}")
                        ok = False
                        break
                if ok:
                    ok_count += len(chunk)
                else:
                    for _, _, r in chunk:
                        failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "接口返回失败或被风控拦截"})
                if progress:
                    progress(f"已处理 {min(i + len(chunk), len(pairs))}/{len(pairs)} 首，成功 {ok_count} 首")
                await asyncio.sleep(sleep)
            return {"submitted": len(pairs), "ok": ok_count, "failed": failed, "cancelled": cancelled}

        try:
            return asyncio.run(run())
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(f"QQ 音乐批量操作失败：{e}") from e

    def remove_tracks(self, playlist_id: str, rows, batch: int = 50, sleep: float = 0.5,
                      progress=None, cancel_check=None) -> dict:
        if str(playlist_id) == "201":
            raise ProviderError("「我喜欢的音乐」为只读歌单，请到「喜欢管理」取消喜欢")
        return self._batch_song_operation("del_songs", rows, batch, sleep, progress, cancel_check, dirid=str(playlist_id))

    def rename_playlist(self, playlist_id: str, new_name: str) -> dict:
        raise ProviderError("QQ 音乐接口暂不支持歌单重命名，请在手机 QQ 音乐里修改；其他编辑功能可正常使用")

    def like_tracks(self, rows, batch: int = 50, sleep: float = 0.5, progress=None, cancel_check=None) -> dict:
        return self._batch_song_operation("like_song", rows, batch, sleep, progress, cancel_check, dirid=None)

    def unlike_tracks(self, rows, batch: int = 50, sleep: float = 0.5, progress=None, cancel_check=None) -> dict:
        return self._batch_song_operation("unlike_song", rows, batch, sleep, progress, cancel_check, dirid=None)
