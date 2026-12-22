from __future__ import annotations

import asyncio
import json
import re
import threading
import time
from pathlib import Path
from typing import Callable, Iterable

from .base import BaseProvider, ProviderError, format_comment_count, format_release_time
from ..storage import read_csv, read_json
from ..vip import empty_vip, parse_qq_vip_info, vip_payload


class QQProvider(BaseProvider):
    platform = "qq"
    display_name = "QQ 音乐"

    def __init__(self, data_dir: Path):
        super().__init__(data_dir)
        self.dir = self.data_dir / "qq"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.cred_path = self.dir / "credential.json"
        self.device_path = self.dir / "device.json"
        self.qr_path = self.dir / "login_qr.png"
        self._lock = threading.Lock()
        self._device_lock = threading.Lock()
        self._state = {"status": "idle", "message": "", "account": "", "qr_version": 0}
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._status_cache: tuple[float, dict] | None = None
        self._vip_known: dict = empty_vip()
        self._vip_override: bool | None = None
        self._vip_fetched_at: float = 0.0
        self._detail_id_map: dict[str, str] = {}
        self._play_detail_cache: dict[str, tuple[float, object]] = {}

    # ---------------- 凭证 ----------------
    def _save_credential(self, cred) -> None:
        data = cred.model_dump(by_alias=True)
        self.cred_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        self._status_cache = None
        self._vip_known = empty_vip()
        self._vip_override = None
        self._vip_fetched_at = 0.0

    def _vip_fields(self, parsed: dict | None = None) -> dict:
        """合并本次会员结果与上次已知状态；未知时保留旧值，不误判成非会员。"""
        if self._vip_override is not None:
            return {
                "vip": bool(self._vip_override),
                "vip_tier": "" if not self._vip_override else str(self._vip_known.get("tier") or "VIP"),
                "vip_expire": 0 if not self._vip_override else int(self._vip_known.get("expire_ms") or 0),
            }
        if isinstance(parsed, dict) and parsed.get("vip") is not None:
            self._vip_known = vip_payload(parsed.get("vip"), parsed.get("tier"), parsed.get("expire_ms"))
            self._vip_fetched_at = time.time()
        known = self._vip_known or empty_vip()
        return {
            "vip": known.get("vip"),
            "vip_tier": str(known.get("tier") or ""),
            "vip_expire": int(known.get("expire_ms") or 0),
        }

    def mark_vip_status(self, vip: bool) -> None:
        """播放到试听片段时由播放器校正账号会员状态；退出登录时清除。"""
        self._vip_override = bool(vip)
        self._vip_known = vip_payload(bool(vip))
        self._vip_fetched_at = time.time()
        self._status_cache = None

    def _load_credential(self):
        if not self.cred_path.exists():
            return None
        from qqmusic_api.models.request import Credential
        data = json.loads(self.cred_path.read_text(encoding="utf-8"))
        return Credential.model_validate(data)

    def _ensure_device_file(self) -> str:
        """为 QQ 音乐客户端固定一份本机设备指纹。

        qqmusic-api 的 Client() 在未传 device_path 时会在内存里随机生成一套
        OpenUDID / IMEI，每次登录都像一台全新设备，反复扫码很容易触发
        「登录设备超限」(20279)。把设备信息落到数据目录后，同一份数据目录的
        每次扫码、每次启动都复用同一台设备身份。
        """
        with self._device_lock:
            if not self.device_path.exists():
                try:
                    from qqmusic_api.utils.device import DeviceManager

                    async def _init():
                        await DeviceManager(self.device_path).get_device()

                    asyncio.run(_init())
                except Exception:
                    pass
        return str(self.device_path)

    def _make_client(self, credential=None):
        from qqmusic_api import Client
        return Client(credential=credential, device_path=self._ensure_device_file())

    async def _authed(self):
        cred = self._load_credential()
        if cred is None:
            raise ProviderError("还没有登录 QQ 音乐，请先扫码登录")
        client = self._make_client(cred)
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
            result = {
                "platform": self.platform, "logged_in": False, "account": "", "user_id": "",
                **self._vip_fields(empty_vip()),
            }
            result["vip"], result["vip_tier"], result["vip_expire"] = None, "", 0
            self._status_cache = (time.time(), result)
            return dict(result)
        try:
            need_vip = (
                self._vip_override is None
                and (self._vip_known.get("vip") is None or time.time() - self._vip_fetched_at >= 60)
            )

            async def probe():
                cred = self._load_credential()
                if cred is None:
                    return False, "", empty_vip()
                client = self._make_client(cred)
                try:
                    expired = await client.login.check_expired(cred)
                except Exception:
                    expired = False
                uid = str(getattr(cred, "musicid", "") or "")
                if expired:
                    return False, uid, empty_vip()
                # 专用会员接口 VipLogin.VipLoginInter / vip_login_base；
                # 拉取失败时返回未知，由 _vip_fields 保留上次已知状态。
                parsed = empty_vip()
                if need_vip:
                    try:
                        resp = await client.user.get_vip_info(credential=cred)
                        parsed = parse_qq_vip_info(resp)
                    except Exception:
                        parsed = empty_vip()
                return True, uid, parsed
            ok, uid, parsed = asyncio.run(probe())
            result = {
                "platform": self.platform,
                "logged_in": bool(ok),
                "account": f"QQ 音乐账号 {uid}" if uid else "",
                "user_id": uid,
                **self._vip_fields(parsed if ok else empty_vip()),
            }
            if not ok:
                result["vip"], result["vip_tier"], result["vip_expire"] = None, "", 0
        except Exception as e:
            result = {"platform": self.platform, "logged_in": False, "account": "", "user_id": "", "error": str(e)}
            result.update(self._vip_fields(empty_vip()))
        self._status_cache = (time.time(), result)
        return dict(result)

    def has_session(self) -> bool:
        return self.cred_path.exists()

    def clear_login(self) -> None:
        """退出 QQ 音乐登录：先通知服务端注销当前设备，再清理本地凭证。"""
        self.cancel_login()
        cred = None
        try:
            cred = self._load_credential()
        except Exception:
            cred = None
        if cred is not None:
            async def run():
                client = self._make_client(cred)
                await client.login.logout(cred)

            try:
                asyncio.run(run())
            except Exception:
                # 网络异常或凭证已过期时仍然允许清理本地登录，避免卡在退出流程里。
                pass
        try:
            if self.cred_path.exists():
                self.cred_path.unlink()
        except Exception:
            pass
        self._status_cache = None
        self._vip_known = empty_vip()
        self._vip_override = None
        self._vip_fetched_at = 0.0
        self._set_state(status="idle", message="已退出登录", account="", qr_version=int(time.time() * 1000))

    # ---------------- 扫码登录 ----------------
    def login_state(self) -> dict:
        with self._lock:
            return dict(self._state)

    def cancel_login(self) -> None:
        self._cancel.set()
        with self._lock:
            if self._state.get("status") in ("waiting", "scanned", "confirmed"):
                self._state.update({"status": "cancelled", "message": "已取消登录"})

    def close(self) -> None:
        """关闭窗口时取消扫码登录，并短暂等待后台登录线程退出。"""
        try:
            self.cancel_login()
        except Exception:
            pass
        th = getattr(self, "_thread", None)
        try:
            if th is not None and th.is_alive() and th is not threading.current_thread():
                th.join(timeout=0.6)
        except Exception:
            pass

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
        from qqmusic_api.core import (
            LoginAccountRestrictedError,
            LoginDeviceLimitError,
            LoginError,
            LoginRateLimitError,
        )
        from qqmusic_api.modules.login import QRLoginType, QRCodeLoginEvents

        client = self._make_client()
        deadline = time.time() + 300
        last_event = None
        qr = None
        fail_count = 0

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
            except LoginDeviceLimitError:
                self._set_state(
                    status="device_limit",
                    message=(
                        "QQ 音乐登录设备已达上限（20279）。请打开手机 QQ 音乐「我的 → 设置 → "
                        "设备管理 / 账号与安全 → 已登录设备」，移除一台不用的设备（或退出其他电脑端），"
                        "再重新扫码登录。"
                    ),
                )
                return
            except LoginAccountRestrictedError as e:
                code = getattr(e, "code", "") or ""
                self._set_state(
                    status="restricted",
                    message=f"QQ 音乐账号受限，暂时无法登录（{code or '受限'}）。请在官方 App 查看账号状态。",
                )
                return
            except LoginRateLimitError:
                self._set_state(
                    status="rate_limited",
                    message="QQ 音乐登录操作过于频繁（104604），请等几分钟后重新扫码登录。",
                )
                return
            except LoginError as e:
                # 已扫码后业务校验失败（参数错误/账号绑定异常等）时二维码已消费，不能继续轮询。
                self._set_state(status="error", message=f"QQ 音乐登录失败：{e}")
                return
            except Exception as e:
                fail_count += 1
                if fail_count >= 3:
                    self._set_state(status="error", message=f"查询扫码状态失败：{e}。请重新扫码登录。")
                    return
                self._set_state(message=f"查询扫码状态出错，稍后重试：{e}")
                await asyncio.sleep(2)
                continue
            fail_count = 0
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
            if cancel_check and cancel_check():
                for _, _, r in items:
                    failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "已停止"})
                return {"submitted": 0, "ok": 0, "failed": failed, "cancelled": True}
            cred, client = await self._authed()
            ok_count = 0
            submitted = 0
            cancelled = False
            step = max(1, batch)
            for i in range(0, len(items), step):
                if cancel_check and cancel_check():
                    cancelled = True
                    for _, _, r in items[i:]:
                        failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "已停止"})
                    break
                chunk = items[i:i + step]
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
                        # 限流等待期间也响应“停止任务”，最多等 1 秒就检查一次。
                        slept = 0.0
                        while slept < wait:
                            if cancel_check and cancel_check():
                                cancelled = True
                                break
                            await asyncio.sleep(min(1.0, wait - slept))
                            slept += 1.0
                        if cancelled:
                            break
                    except Exception as e:
                        if progress:
                            progress(f"添加第 {i + 1}-{i + len(chunk)} 首出错：{e}")
                        ok = False
                        break
                if cancelled:
                    for _, _, r in items[i:]:
                        failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "已停止"})
                    break
                submitted += len(chunk)
                if ok:
                    ok_count += len(chunk)
                else:
                    for _, _, r in chunk:
                        failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "接口返回失败或被风控拦截"})
                if progress:
                    progress(f"已提交 {submitted}/{len(items)} 首，成功 {ok_count} 首")
                if cancel_check and cancel_check():
                    cancelled = True
                    for _, _, r in items[i + len(chunk):]:
                        failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "已停止"})
                    break
                await asyncio.sleep(sleep)
            return {"submitted": submitted, "ok": ok_count, "failed": failed, "cancelled": cancelled}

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

    # ---------------- 2.1 直接播放 / 歌词 / 评论 ----------------
    @staticmethod
    def _available_qualities(track) -> list[dict]:
        from ..quality import make_quality

        file_obj = getattr(track, "file", None)
        if file_obj is None:
            return []

        def to_int(value) -> int:
            try:
                return max(0, int(value or 0))
            except (TypeError, ValueError):
                return 0

        def first_size(*names) -> int:
            for name in names:
                val = to_int(getattr(file_obj, name, 0))
                if val > 0:
                    return val
            return 0

        size_new = list(getattr(file_obj, "size_new", None) or [])

        def new_size(idx: int) -> int:
            return to_int(size_new[idx]) if 0 <= idx < len(size_new) else 0

        size_std = first_size("size_128mp3")
        size_hq = first_size("size_320mp3", "size_192ogg", "size_192aac")
        if size_hq <= 0:
            size_hq = new_size(3)  # OGG 320k
        size_sq = first_size("size_flac")
        if size_sq <= 0:
            size_sq = new_size(5)  # OGG 640k（SQ 无损）

        pay = getattr(track, "pay", None)
        vip = bool(to_int(getattr(pay, "pay_play", 0)) > 0 or to_int(getattr(pay, "pay_month", 0)) > 0)
        out: list[dict] = []
        if size_std > 0:
            out.append(make_quality("standard", size_std, False))
        if size_hq > 0:
            out.append(make_quality("hq", size_hq, vip))
        if size_sq > 0:
            out.append(make_quality("sq", size_sq, vip))
        return out

    def play_url(self, row: dict, quality: str = "standard") -> dict:
        async def run():
            from qqmusic_api.modules.song import SongFileInfo, SongFileType

            cred, client = await self._authed()
            sid = str(row.get("song_id") or "").strip()
            mid_row = str(row.get("mid") or "").strip()
            value = int(sid) if sid.isdigit() else mid_row
            if not value:
                raise ProviderError("这首歌缺少 QQ 音乐歌曲 ID，无法播放")

            cache_key = f"{sid}|{mid_row}"
            cached = self._play_detail_cache.get(cache_key)
            if cached and time.time() - cached[0] < 1800:
                track = cached[1]
            else:
                detail = await client.song.get_detail(value)
                track = getattr(detail, "track", None)
                if track is None:
                    raise ProviderError("没有找到这首歌的详情，可能已下架")
                self._play_detail_cache[cache_key] = (time.time(), track)

            file_obj = getattr(track, "file", None)
            media_mid = str(getattr(file_obj, "media_mid", "") or "").strip() or str(getattr(track, "mid", "") or mid_row).strip()
            song_mid = str(getattr(track, "mid", "") or mid_row).strip()
            if not song_mid:
                raise ProviderError("这首歌缺少 QQ 音乐 mid，无法获取播放地址")
            try:
                stype = int(getattr(track, "type", 0) or 0)
            except (TypeError, ValueError):
                stype = int(str(row.get("song_type") or "0") or 0)

            requested = str(quality or "standard").strip().lower()
            if requested == "sq":
                candidates = [
                    ("SQ", "sq", SongFileType.FLAC),
                    ("SQ", "sq", SongFileType.OGG_640),
                    ("HQ", "hq", SongFileType.MP3_320),
                    ("HQ", "hq", SongFileType.OGG_320),
                    ("HQ", "hq", SongFileType.ACC_192),
                    ("标准", "standard", SongFileType.MP3_128),
                ]
            elif requested == "hq":
                candidates = [
                    ("HQ", "hq", SongFileType.MP3_320),
                    ("HQ", "hq", SongFileType.OGG_320),
                    ("HQ", "hq", SongFileType.ACC_192),
                    ("标准", "standard", SongFileType.MP3_128),
                ]
            else:
                candidates = [
                    ("标准", "standard", SongFileType.MP3_128),
                    ("标准", "standard", SongFileType.ACC_192),
                ]
            available = self._available_qualities(track)

            sips: list[str] = []
            try:
                cdn = await client.song.get_cdn_dispatch()
                sips = [str(x) for x in (getattr(cdn, "sip", None) or []) if x]
            except Exception:
                sips = []
            if not sips:
                sips = ["https://isure.stream.qqmusic.qq.com/", "https://ws.stream.qqmusic.qq.com/"]

            last_result = None
            last_err = None
            for label, level, ftype in candidates:
                info = SongFileInfo(mid=song_mid, file_type=ftype, song_type=stype, media_mid=media_mid or None)
                try:
                    resp = await client.song.get_song_urls(file_info=[info], file_type=ftype, credential=cred)
                except Exception as e:  # 某个音质请求失败时继续降级
                    last_err = e
                    continue
                items = list(getattr(resp, "data", None) or [])
                if not items:
                    continue
                u = items[0]
                try:
                    result_code = int(getattr(u, "result", 0) or 0)
                except (TypeError, ValueError):
                    result_code = None
                if result_code not in (None, 0) and last_result in (None, 0):
                    last_result = result_code
                purl = str(getattr(u, "purl", "") or "").strip()
                if not purl:
                    continue
                if purl.startswith("http"):
                    url = purl
                else:
                    url = sips[0].rstrip("/") + "/" + purl.lstrip("/")
                if not url:
                    continue

                cover = ""
                try:
                    cover = str(track.cover_url() or "")
                except Exception:
                    cover = ""
                try:
                    duration_ms = int(float(getattr(track, "interval", 0) or 0) * 1000)
                except (TypeError, ValueError):
                    duration_ms = 0
                pay = getattr(track, "pay", None)
                vip = bool(
                    int(getattr(pay, "pay_play", 0) or 0) > 0
                    or int(getattr(pay, "pay_month", 0) or 0) > 0
                )
                filename = str(getattr(u, "filename", "") or "").upper()
                trial = filename.startswith("RS02")
                return {
                    "url": url,
                    "quality_label": label,
                    "quality_level": level,
                    "vip": vip,
                    "cover_url": cover,
                    "duration_ms": duration_ms,
                    "trial": trial,
                    "requested_quality": requested,
                    "available_qualities": available,
                }

            if last_result == 104003:
                raise ProviderError("这首歌需要 VIP 或版权授权，当前账号无法播放")
            if last_result == 104013:
                raise ProviderError("这首歌的播放设备受限，当前账号无法播放")
            if last_result == 104004:
                raise ProviderError("QQ 音乐暂时没有返回播放地址（VKey 获取失败），请稍后重试")
            if last_err is not None:
                raise ProviderError(f"获取 QQ 音乐播放地址失败：{last_err}")
            raise ProviderError("当前账号拿不到这首歌的播放地址：可能是 VIP/付费歌曲、版权受限或已下架")

        try:
            return asyncio.run(run())
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(f"获取 QQ 音乐播放地址失败：{e}") from e

    def lyrics(self, row: dict) -> str:
        async def run():
            cred, client = await self._authed()
            sid = str(row.get("song_id") or "").strip()
            mid = str(row.get("mid") or "").strip()
            try:
                stype = int(str(row.get("song_type") or "1") or 1)
            except (TypeError, ValueError):
                stype = 1
            value = int(sid) if sid.isdigit() else mid
            for candidate in (value, mid):
                if not candidate:
                    continue
                try:
                    resp = await client.lyric.get_lyric(candidate, song_type=stype, qrc=False)
                    text = str(getattr(resp, "lyric", "") or "")
                    if text.strip():
                        return text
                except Exception:
                    continue
            return ""
        try:
            return asyncio.run(run())
        except Exception:
            return ""

    def lyrics_document(self, row: dict) -> dict:
        """分别取普通 LRC 与解密后的 QRC 逐字歌词；QRC 不可用时仅返回 LRC。"""
        async def run():
            cred, client = await self._authed()
            sid = str(row.get("song_id") or "").strip()
            mid = str(row.get("mid") or "").strip()
            try:
                stype = int(str(row.get("song_type") or "1") or 1)
            except (TypeError, ValueError):
                stype = 1
            value = int(sid) if sid.isdigit() else mid
            lrc_text = ""
            for candidate in (value, mid):
                if not candidate:
                    continue
                try:
                    resp = await client.lyric.get_lyric(candidate, song_type=stype, qrc=False)
                    text = str(getattr(resp, "lyric", "") or "")
                    if text.strip():
                        lrc_text = text
                        break
                except Exception:
                    continue
            word_text = ""
            for candidate in (value, mid):
                if not candidate:
                    continue
                try:
                    resp = await client.lyric.get_lyric(candidate, song_type=stype, qrc=True)
                    text = str(getattr(resp, "lyric", "") or "")
                    if "LyricContent" in text or re.search(r"\[\d+,\d+\]\(", text):
                        word_text = text
                        break
                except Exception:
                    continue
            return {"lrc": lrc_text, "word": word_text}
        try:
            return asyncio.run(run())
        except Exception:
            return {"lrc": "", "word": ""}

    def comment_count(self, row: dict) -> dict:
        async def run():
            cred, client = await self._authed()
            sid = str(row.get("song_id") or "").strip()
            if not sid.isdigit():
                return {"count": 0, "display": ""}
            resp = await client.comment.get_comment_count(biz_id=int(sid))
            count = 0
            display = ""
            layers = [resp, getattr(resp, "response", None), getattr(resp, "data", None)]
            for obj in layers:
                if obj is None:
                    continue
                if isinstance(obj, dict):
                    if not count and obj.get("count") is not None:
                        try:
                            count = int(obj.get("count") or 0)
                        except (TypeError, ValueError):
                            count = 0
                    if not display and obj.get("count_view") is not None:
                        display = str(obj.get("count_view") or "")
                else:
                    if not count and getattr(obj, "count", None) is not None:
                        try:
                            count = int(getattr(obj, "count") or 0)
                        except (TypeError, ValueError):
                            count = 0
                    if not display and getattr(obj, "count_view", None) is not None:
                        display = str(getattr(obj, "count_view") or "")
                if count:
                    break
            return {"count": count, "display": display or format_comment_count(count)}
        try:
            return asyncio.run(run())
        except Exception:
            return {"count": 0, "display": ""}

    def hot_comments(self, row: dict, limit: int = 20) -> list[dict]:
        async def run():
            cred, client = await self._authed()
            sid = str(row.get("song_id") or "").strip()
            if not sid.isdigit():
                return []
            resp = await client.comment.get_hot_comments(
                biz_id=int(sid), page_num=1, page_size=max(1, min(int(limit or 20), 50))
            )
            if isinstance(resp, (list, tuple)):
                items = list(resp)
            else:
                items = (
                    getattr(resp, "comments", None)
                    or getattr(resp, "data", None)
                    or getattr(resp, "items", None)
                    or []
                )
                if not isinstance(items, (list, tuple)):
                    try:
                        items = list(items)
                    except TypeError:
                        items = []
            out = []
            for it in items[:max(1, int(limit or 20))]:
                nick = str(getattr(it, "nick", "") or "")
                if not nick:
                    user = getattr(it, "user", None)
                    nick = str(getattr(user, "nick", "") or "") if user is not None else ""
                content = str(getattr(it, "content", "") or "")
                if not content.strip():
                    continue
                try:
                    likes = int(getattr(it, "praise_num", 0) or 0)
                except (TypeError, ValueError):
                    likes = 0
                out.append({"user": nick or "匿名用户", "content": content, "likes": likes})
            return out
        try:
            return asyncio.run(run())
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(f"读取 QQ 音乐评论失败：{e}") from e

    def web_url(self, row: dict) -> str:
        from urllib.parse import quote
        mid = str(row.get("mid") or "").strip()
        if mid:
            return f"https://y.qq.com/n/ryqq/songDetail/{mid}"
        q = f"{row.get('歌名', '')} {row.get('歌手', '')}".strip()
        return ("https://y.qq.com/n/ryqq/search?w=" + quote(q)) if q else "https://y.qq.com/"


    # ---------------- 在线歌手主页（2.9.0） ----------------
    def artist_capabilities(self) -> dict:
        return {
            "detail": True,
            "hot_songs": True,
            "all_songs": True,
            "albums": True,
            "album_songs": True,
        }

    @staticmethod
    def _artist_song_row(song, artist_id: str = "") -> dict:
        album = getattr(song, "album", None)
        singers = getattr(song, "singer", None) or []
        names = [str(getattr(s, "name", "") or "") for s in singers if str(getattr(s, "name", "") or "")]
        pay = getattr(song, "pay", None)
        vip = bool(
            pay is not None and (
                int(getattr(pay, "pay_play", 0) or 0) > 0
                or int(getattr(pay, "pay_month", 0) or 0) > 0
            )
        )
        try:
            duration_ms = int(getattr(song, "interval", 0) or 0) * 1000
        except (TypeError, ValueError):
            duration_ms = 0
        pub = str(getattr(song, "time_public", "") or "")
        if not pub and album is not None:
            pub = str(getattr(album, "time_public", "") or "")
        album_mid = str(getattr(album, "mid", "") or "") if album is not None else ""
        return {
            "song_id": str(getattr(song, "id", "") or ""),
            "mid": str(getattr(song, "mid", "") or ""),
            "song_type": int(getattr(song, "type", 0) or 0),
            "歌名": str(getattr(song, "name", "") or getattr(song, "title", "") or "未知歌曲"),
            "歌手": " / ".join(names) or "未知歌手",
            "专辑": str(getattr(album, "name", "") or "") if album is not None else "",
            "专辑mid": album_mid,
            "发行时间": format_release_time(pub),
            "duration_ms": duration_ms,
            "vip": vip,
            "sourcePlatform": "qq",
            "platformArtistId": str(artist_id or ""),
        }

    def search_artists(self, name: str, limit: int = 5) -> list[dict]:
        q = str(name or "").strip()
        if not q:
            return []
        async def run():
            cred, client = await self._authed()
            from qqmusic_api.modules.search import SearchType
            resp = await client.search.search_by_type(q, SearchType.SINGER, num=max(1, min(int(limit or 5), 10)), page=1)
            rows = []
            for s in list(getattr(resp, "singer", []) or []):
                mid = str(getattr(s, "mid", "") or "").strip()
                if not mid:
                    continue
                pic = str(getattr(s, "pic", "") or "").replace("http://", "https://")
                rows.append({
                    "platformArtistId": mid,
                    "platformArtistNumId": str(getattr(s, "id", "") or ""),
                    "name": str(getattr(s, "name", "") or getattr(s, "title", "") or "").strip(),
                    "avatar": pic,
                    "area": "",
                    "fans": None,
                    "songCount": int(getattr(s, "song_num", 0) or 0),
                    "albumCount": int(getattr(s, "album_num", 0) or 0),
                    "sourcePlatform": "qq",
                })
                if len(rows) >= limit:
                    break
            return rows
        try:
            return asyncio.run(run())
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(f"搜索 QQ 音乐歌手失败：{e}") from e

    def artist_detail(self, artist_id: str) -> dict:
        mid = str(artist_id or "").strip()
        if not mid:
            raise ProviderError("缺少 QQ 音乐歌手 MID")
        async def run():
            cred, client = await self._authed()
            resp = await client.singer.get_desc([mid])
            lst = list(getattr(resp, "singer_list", []) or [])
            if not lst:
                raise ProviderError("QQ 音乐没有找到这位歌手")
            s = lst[0]
            basic = getattr(s, "basic_info", None)
            ex = getattr(s, "ex_info", None)
            pic = getattr(s, "pic", None)
            avatar = ""
            if pic is not None:
                avatar = str(getattr(pic, "pic", "") or getattr(pic, "big_white", "") or "")
            avatar = avatar.replace("http://", "https://")
            hot = []
            total_songs = 0
            try:
                sr = await client.singer.get_songs_list(mid, 10, 1)
                hot = [self._artist_song_row(x, mid) for x in list(getattr(sr, "song_list", []) or [])]
                total_songs = int(getattr(sr, "total_num", 0) or 0)
            except Exception:
                hot = []
            return {
                "sourcePlatform": "qq",
                "platformArtistId": mid,
                "platformArtistNumId": str(getattr(basic, "id", "") or ""),
                "name": str(getattr(basic, "name", "") or getattr(basic, "title", "") or "未知歌手"),
                "avatar": avatar,
                "area": str(getattr(ex, "area", "") or "") if ex is not None else "",
                "fans": None,
                "description": str(getattr(ex, "desc", "") or "") if ex is not None else "",
                "foreignName": str(getattr(ex, "foreign_name", "") or "") if ex is not None else "",
                "birthday": str(getattr(ex, "birthday", "") or "") if ex is not None else "",
                "tags": [x for x in str(getattr(ex, "tag", "") or "").split(",") if x] if ex is not None else [],
                "songCount": total_songs,
                "albumCount": None,
                "hotSongs": hot,
                "capabilities": self.artist_capabilities(),
            }
        try:
            return asyncio.run(run())
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(f"加载 QQ 音乐歌手资料失败：{e}") from e

    def artist_songs(self, artist_id: str, page: int = 1, page_size: int = 30,
                     order: str = "hot") -> dict:
        mid = str(artist_id or "").strip()
        if not mid:
            raise ProviderError("缺少 QQ 音乐歌手 MID")
        page = max(1, int(page or 1))
        size = max(1, min(int(page_size or 30), 60))
        async def run():
            cred, client = await self._authed()
            r = await client.singer.get_songs_list(mid, size, page, order=(2 if order == "time" else 1))
            items = [self._artist_song_row(x, mid) for x in list(getattr(r, "song_list", []) or [])]
            total = int(getattr(r, "total_num", 0) or 0)
            return {"sourcePlatform": "qq", "platformArtistId": mid, "items": items,
                    "total": total, "page": page, "pageSize": size,
                    "has_more": bool(items) and page * size < total}
        try:
            return asyncio.run(run())
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(f"加载 QQ 音乐歌手歌曲失败：{e}") from e

    def artist_albums(self, artist_id: str, page: int = 1, page_size: int = 30) -> dict:
        mid = str(artist_id or "").strip()
        if not mid:
            raise ProviderError("缺少 QQ 音乐歌手 MID")
        page = max(1, int(page or 1))
        size = max(1, min(int(page_size or 30), 60))
        async def run():
            cred, client = await self._authed()
            r = await client.singer.get_album_list(mid, size, page)
            items = []
            for a in list(getattr(r, "album_list", []) or []):
                amid = str(getattr(a, "mid", "") or "").strip()
                items.append({
                    "platformAlbumId": amid,
                    "name": str(getattr(a, "name", "") or getattr(a, "title", "") or "未知专辑"),
                    "cover": f"https://y.gtimg.cn/music/photo_new/T002R300x300M000{amid}.jpg" if amid else "",
                    "year": format_release_time(getattr(a, "time_public", "")),
                    "trackCount": int(getattr(a, "total_num", 0) or 0),
                    "sourcePlatform": "qq",
                })
            total = int(getattr(r, "total", 0) or 0)
            return {"sourcePlatform": "qq", "platformArtistId": mid, "items": items,
                    "total": total, "page": page, "pageSize": size,
                    "has_more": bool(items) and page * size < total}
        try:
            return asyncio.run(run())
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(f"加载 QQ 音乐歌手专辑失败：{e}") from e

    def album_songs(self, album_id: str, page: int = 1, page_size: int = 50) -> dict:
        amid = str(album_id or "").strip()
        if not amid:
            raise ProviderError("缺少 QQ 音乐专辑 MID")
        page = max(1, int(page or 1))
        size = max(1, min(int(page_size or 50), 80))
        async def run():
            cred, client = await self._authed()
            r = await client.album.get_song(amid, size, page)
            items = [self._artist_song_row(x) for x in list(getattr(r, "song_list", []) or [])]
            total = int(getattr(r, "total_num", 0) or 0)
            album = {}
            try:
                d = await client.album.get_detail(amid)
                a = getattr(d, "album", None)
                if a is not None:
                    album = {
                        "platformAlbumId": amid,
                        "name": str(getattr(a, "name", "") or ""),
                        "cover": f"https://y.gtimg.cn/music/photo_new/T002R300x300M000{amid}.jpg",
                        "year": format_release_time(getattr(a, "time_public", "")),
                        "sourcePlatform": "qq",
                    }
            except Exception:
                album = {}
            return {"sourcePlatform": "qq", "platformAlbumId": amid, "album": album,
                    "items": items, "total": total, "page": page, "pageSize": size,
                    "has_more": bool(items) and page * size < total}
        try:
            return asyncio.run(run())
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(f"加载 QQ 音乐专辑歌曲失败：{e}") from e
