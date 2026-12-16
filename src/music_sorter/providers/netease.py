from __future__ import annotations

import json
import secrets
import threading
import time
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import unquote

import requests
import segno

from .base import BaseProvider, ProviderError, format_comment_count, format_release_time
from .netease_crypto import eapi_encrypt, weapi_encrypt

EAPI_BASE = "https://interface.music.163.com"
WEAPI_BASE = "https://music.163.com"
UA_WEB = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
UA_APP = "NeteaseMusic 9.0.90/5038 (iPhone; iOS 16.2; zh_CN)"
OS_VER = "Microsoft-Windows-10-Professional-build-19045-64bit"


class NeteaseProvider(BaseProvider):
    platform = "netease"
    display_name = "网易云音乐"
    supports_rename = True

    def __init__(self, data_dir: Path):
        super().__init__(data_dir)
        self.dir = self.data_dir / "netease"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.cookie_path = self.dir / "netease_cookie.txt"
        self.qr_path = self.dir / "login_qr.png"
        self.device_path = self.dir / "device.json"
        self._lock = threading.Lock()
        self._state: dict = {"status": "idle", "message": "", "account": "", "qr_version": 0}
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self.cookies: dict[str, str] = {}
        self._status_cache: tuple[float, dict] | None = None
        self._track_index_cache: dict[str, tuple[float, list[int], dict]] = {}
        self._load_cookies()

    # ---------------- Cookie / 基础请求 ----------------
    def _load_cookies(self) -> None:
        if self.cookie_path.exists():
            raw = self.cookie_path.read_text(encoding="utf-8").strip()
            for part in raw.split(";"):
                part = part.strip()
                if "=" in part:
                    k, v = part.split("=", 1)
                    if k.strip():
                        self.cookies[k.strip()] = v.strip()

    def _save_cookies(self) -> None:
        raw = "; ".join(f"{k}={self.cookies[k]}" for k in sorted(self.cookies))
        self.cookie_path.parent.mkdir(parents=True, exist_ok=True)
        self.cookie_path.write_text(raw, encoding="utf-8")

    def _cookie_header(self) -> str:
        return "; ".join(f"{k}={v}" for k, v in self.cookies.items())

    def _device_id(self) -> str:
        if self.device_path.exists():
            try:
                d = json.loads(self.device_path.read_text(encoding="utf-8"))
                if d.get("deviceId"):
                    return str(d["deviceId"])
            except Exception:
                pass
        device_id = secrets.token_hex(16).upper()
        try:
            self.device_path.write_text(json.dumps({"deviceId": device_id}, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
        return device_id

    def _capture_cookies(self, response: requests.Response) -> None:
        changed = False
        for c in response.cookies:
            if c.name:
                self.cookies[c.name] = c.value
                changed = True
        if changed:
            self._save_cookies()
            self._status_cache = None

    def _request(self, method: str, url: str, **kwargs) -> dict:
        last_error = None
        timeout = kwargs.pop("timeout", 20)
        for attempt in range(3):
            try:
                resp = requests.request(method, url, timeout=timeout, **kwargs)
                self._capture_cookies(resp)
                if resp.status_code >= 400:
                    raise ProviderError(f"网易云接口 HTTP {resp.status_code}")
                try:
                    data = resp.json()
                except Exception as e:
                    raise ProviderError(f"网易云接口返回不是 JSON：{e}")
                if not isinstance(data, dict):
                    raise ProviderError("网易云接口返回格式异常")
                return data
            except requests.RequestException as e:
                last_error = e
                if attempt < 2:
                    time.sleep(1.0 + attempt)
                    continue
        raise ProviderError(f"网易云网络请求失败：{last_error}")

    def _weapi(self, uri: str, data: dict) -> dict:
        payload = dict(data)
        payload["e_r"] = False
        payload["csrf_token"] = self.cookies.get("__csrf", "")
        encrypted = weapi_encrypt(payload)
        headers = {
            "User-Agent": UA_WEB,
            "Referer": "https://music.163.com/",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        cookie = self._cookie_header()
        if cookie:
            headers["Cookie"] = cookie
        return self._request("POST", WEAPI_BASE + "/weapi/" + uri[len("/api/"):], data=encrypted, headers=headers)

    def _eapi(self, uri: str, data: dict) -> dict:
        header = {
            "osver": OS_VER,
            "deviceId": self._device_id(),
            "os": "pc",
            "appver": "3.1.17.204416",
            "versioncode": "140",
            "mobilename": "",
            "buildver": str(int(time.time()))[:10],
            "resolution": "1920x1080",
            "__csrf": self.cookies.get("__csrf", ""),
            "channel": "netease",
            "requestId": f"{int(time.time() * 1000)}_{secrets.randbelow(10000):04d}",
        }
        for k in ("MUSIC_U", "MUSIC_A", "NMTID"):
            if self.cookies.get(k):
                header[k] = self.cookies[k]
        payload = dict(data)
        payload["e_r"] = False
        payload["header"] = header
        encrypted = eapi_encrypt(uri, payload)
        headers = {
            "User-Agent": UA_APP,
            "Content-Type": "application/x-www-form-urlencoded",
        }
        cookie = self._cookie_header()
        if cookie:
            headers["Cookie"] = cookie
        return self._request("POST", EAPI_BASE + "/eapi/" + uri[len("/api/"):], data=encrypted, headers=headers)

    @staticmethod
    def _check_code(data: dict, default_msg: str = "网易云接口调用失败") -> dict:
        code = int(data.get("code", 0) or 0)
        if code not in (200, 0):
            raise ProviderError(f"{data.get('message') or data.get('msg') or default_msg}（code={code}）")
        return data

    # ---------------- 账号 / 登录 ----------------
    def _account(self) -> dict:
        data = self._weapi("/api/nuser/account/get", {})
        code = int(data.get("code", 0) or 0)
        if code != 200:
            return {"logged_in": False, "user_id": "", "nickname": ""}
        account = data.get("account") or {}
        profile = data.get("profile") or {}
        uid = account.get("id") or profile.get("userId") or ""
        if not uid:
            return {"logged_in": False, "user_id": "", "nickname": ""}
        return {"logged_in": True, "user_id": str(uid), "nickname": profile.get("nickname") or account.get("userName") or ""}

    def status(self) -> dict:
        cached = self._status_cache
        if cached and time.time() - cached[0] < 5:
            return dict(cached[1])
        if not self.cookies.get("MUSIC_U"):
            result = {"platform": self.platform, "logged_in": False, "account": "", "user_id": ""}
            self._status_cache = (time.time(), result)
            return dict(result)
        try:
            acct = self._account()
            result = {
                "platform": self.platform,
                "logged_in": bool(acct["logged_in"]),
                "account": acct["nickname"] or (f"网易云账号 {acct['user_id']}" if acct["user_id"] else ""),
                "user_id": acct["user_id"],
            }
        except Exception as e:
            result = {"platform": self.platform, "logged_in": False, "account": "", "user_id": "", "error": str(e)}
        self._status_cache = (time.time(), result)
        return dict(result)

    def clear_login(self) -> None:
        self.cancel_login()
        self.cookies = {}
        try:
            if self.cookie_path.exists():
                self.cookie_path.unlink()
        except Exception:
            pass
        self._status_cache = None

    def login_state(self) -> dict:
        with self._lock:
            return dict(self._state)

    def cancel_login(self) -> None:
        self._cancel.set()
        with self._lock:
            if self._state.get("status") in ("waiting", "scanned"):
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
            if self._state.get("status") in ("waiting", "scanned") and self._thread and self._thread.is_alive():
                return dict(self._state)
            self._cancel.clear()
            self._state = {"status": "starting", "message": "正在生成二维码…", "account": "", "qr_version": int(time.time() * 1000)}
            self._thread = threading.Thread(target=self._login_worker, name="netease-login", daemon=True)
            self._thread.start()
            return dict(self._state)

    def _login_worker(self) -> None:
        try:
            self._login_loop()
        except Exception as e:
            self._set_state(status="error", message=f"登录流程出错：{e}")

    def _new_qr(self) -> str:
        res = self._eapi("/api/login/qrcode/unikey", {"type": 3})
        if int(res.get("code", 0) or 0) != 200 or not res.get("unikey"):
            raise ProviderError(f"获取网易云二维码失败：{res.get('message') or res.get('msg') or res}")
        key = str(res["unikey"])
        url = f"https://music.163.com/login?codekey={key}"
        segno.make(url).save(str(self.qr_path), scale=8, border=2)
        self._set_state(qr_version=int(time.time() * 1000))
        return key

    def _login_loop(self) -> None:
        deadline = time.time() + 300
        last_code = None
        try:
            key = self._new_qr()
        except Exception as e:
            self._set_state(status="error", message=str(e))
            return
        self._set_state(status="waiting", message="请用网易云音乐 App 扫码，并在手机上确认登录")

        while time.time() < deadline:
            if self._cancel.is_set():
                self._set_state(status="cancelled", message="已取消登录")
                return
            try:
                res = self._eapi("/api/login/qrcode/client/login", {"key": key, "type": 3})
            except Exception as e:
                self._set_state(message=f"查询扫码状态出错，稍后重试：{e}")
                time.sleep(2)
                continue
            code = int(res.get("code", 0) or 0)
            if code == 803:
                if not self.cookies.get("MUSIC_U"):
                    self._set_state(status="error", message="网易云登录成功但未拿到 MUSIC_U Cookie，请重试")
                    return
                self._save_cookies()
                self._status_cache = None
                try:
                    acct = self._account()
                    uid, nick = acct["user_id"], acct["nickname"]
                except Exception:
                    uid, nick = "", ""
                self._set_state(
                    status="success",
                    message="网易云音乐登录成功",
                    account=nick or (f"网易云账号 {uid}" if uid else "网易云音乐"),
                    user_id=uid,
                    qr_version=int(time.time() * 1000),
                )
                return
            if code == 800:
                self._set_state(status="expired", message="二维码已过期，正在刷新…")
                try:
                    key = self._new_qr()
                    last_code = None
                    self._set_state(status="waiting", message="二维码已刷新，请重新扫码")
                except Exception as e:
                    self._set_state(status="error", message=str(e))
                    return
            elif code == 802 and code != last_code:
                self._set_state(status="scanned", message="已扫码，请在手机上点击确认")
                last_code = code
            elif code == 801 and code != last_code:
                self._set_state(status="waiting", message="等待扫码…")
                last_code = code
            elif code not in (800, 801, 802, 803):
                if code != last_code:
                    self._set_state(message=f"扫码状态：{res.get('message') or code}")
                    last_code = code
            time.sleep(2)
        self._set_state(status="expired", message="等待扫码超时，请重新点击登录")

    # ---------------- 歌单 ----------------
    def _uid(self) -> str:
        st = self.status()
        if not st.get("logged_in") or not st.get("user_id"):
            raise ProviderError("还没有登录网易云音乐，请先扫码登录")
        return str(st["user_id"])

    def list_playlists(self) -> list[dict]:
        uid = self._uid()
        playlists: list[dict] = []
        seen: set[str] = set()
        offset = 0
        limit = 200
        for _ in range(60):
            data = self._weapi("/api/user/playlist", {
                "uid": uid, "limit": limit, "offset": offset, "includeVideo": True,
            })
            self._check_code(data, "读取网易云歌单失败")
            rows = data.get("playlist") or []
            for pl in rows:
                pid = str(pl.get("id") or "")
                if not pid or pid in seen:
                    continue
                seen.add(pid)
                special = int(pl.get("specialType") or 0)
                subscribed = bool(pl.get("subscribed"))
                kind = "liked" if special == 5 else ("subscribed" if subscribed else "created")
                playlists.append({
                    "id": pid,
                    "name": str(pl.get("name") or ""),
                    "track_count": int(pl.get("trackCount") or 0),
                    "special_type": special,
                    "subscribed": subscribed,
                    "kind": kind,
                })
            if not rows or len(rows) < limit or not data.get("more"):
                break
            offset += len(rows)
        return playlists

    def _playlist_detail(self, playlist_id: str) -> dict:
        data = self._weapi("/api/v6/playlist/detail", {"id": playlist_id, "n": 100000, "s": 8})
        self._check_code(data, "读取网易云歌单详情失败")
        return data.get("playlist") or {}

    def _fetch_playlist_tracks(self, playlist_id: str, progress: Callable[[str], None] | None = None,
                               cancel_check: Callable[[], bool] | None = None,
                               on_partial=None) -> list[dict]:
        cached = self._track_index_cache.get(str(playlist_id))
        detail = None
        if cached and time.time() - cached[0] < 600:
            _, track_ids, meta = cached
        else:
            detail = self._playlist_detail(playlist_id)
            raw_ids = detail.get("trackIds") or []
            track_ids = []
            for item in raw_ids:
                try:
                    track_ids.append(int(item.get("id") if isinstance(item, dict) else item))
                except (TypeError, ValueError):
                    continue
            if not track_ids:
                for item in detail.get("tracks") or []:
                    try:
                        track_ids.append(int(item.get("id")))
                    except (TypeError, ValueError, AttributeError):
                        continue
            meta = {"id": str(playlist_id), "name": detail.get("name") or "", "track_count": len(track_ids)}
            self._track_index_cache[str(playlist_id)] = (time.time(), track_ids, meta)

        songs_by_id: dict[str, dict] = {}
        if detail and detail.get("tracks"):
            for s in detail["tracks"]:
                if s and s.get("id") is not None:
                    songs_by_id[str(s["id"])] = s

        def _row_for(tid: int) -> dict | None:
            s = songs_by_id.get(str(tid))
            if not s:
                return None
            artists = s.get("ar") or s.get("artists") or []
            artist = " / ".join(str(a.get("name") or "") for a in artists if isinstance(a, dict) and a.get("name"))
            album_obj = s.get("al") or s.get("album") or {}
            album = album_obj.get("name", "") if isinstance(album_obj, dict) else ""
            publish = s.get("publishTime")
            if not publish and isinstance(album_obj, dict):
                publish = album_obj.get("publishTime")
            return {
                "歌名": str(s.get("name") or ""),
                "歌手": artist,
                "专辑": str(album or ""),
                "song_id": str(s.get("id") or tid),
                "mid": "",
                "song_type": "0",
                "发行时间": format_release_time(publish),
            }

        rows: list[dict] = []
        total_ids = len(track_ids)
        chunk_size = 200
        for i in range(0, total_ids, chunk_size):
            if cancel_check and cancel_check():
                raise ProviderError("已停止")
            ids = track_ids[i:i + chunk_size]
            need_ids = [tid for tid in ids if str(tid) not in songs_by_id]
            if need_ids:
                c = json.dumps([{"id": tid} for tid in need_ids], separators=(",", ":"))
                data = self._weapi("/api/v3/song/detail", {"c": c})
                self._check_code(data, "读取网易云歌曲详情失败")
                for s in data.get("songs") or []:
                    if s and s.get("id") is not None:
                        songs_by_id[str(s["id"])] = s
            chunk_rows = [row for tid in ids if (row := _row_for(tid)) is not None]
            rows.extend(chunk_rows)
            if on_partial and chunk_rows:
                on_partial(chunk_rows, len(rows), total_ids)
            if progress:
                progress(f"已读取曲目详情 {min(i + chunk_size, total_ids)}/{total_ids}")
            if i + chunk_size < total_ids:
                time.sleep(0.05)

        return rows

    def fetch_liked_songs(self, progress=None, cancel_check=None, on_partial=None) -> list[dict]:
        playlists = self.list_playlists()
        liked = next((p for p in playlists if p.get("special_type") == 5), None)
        if liked is None:
            liked = next((p for p in playlists if "喜欢的音乐" in (p.get("name") or "")), None)
        if liked is None:
            raise ProviderError("找不到网易云「我喜欢的音乐」歌单")
        if progress:
            progress(f"找到「{liked['name']}」，歌单 ID {liked['id']}")
        return self._fetch_playlist_tracks(liked["id"], progress=progress, cancel_check=cancel_check, on_partial=on_partial)

    def create_playlist(self, name: str) -> dict:
        data = self._weapi("/api/playlist/create", {"name": name, "privacy": "0", "type": "NORMAL"})
        self._check_code(data, f"创建歌单「{name}」失败")
        pl = data.get("playlist") or {}
        pid = pl.get("id") or data.get("id")
        if not pid:
            raise ProviderError(f"创建歌单「{name}」失败：返回中没有歌单 ID")
        return {"id": str(pid), "name": name}

    def add_tracks(self, playlist_id: str, rows: Iterable[dict], batch: int = 100,
                   sleep: float = 1.0, progress=None, cancel_check=None) -> dict:
        rows = list(rows)
        items = []
        failed = []
        for r in rows:
            sid = str(r.get("song_id") or "").strip()
            if not sid.isdigit():
                failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "没有有效的网易云歌曲 ID"})
            else:
                items.append((int(sid), r))

        ok_count = 0
        cancelled = False
        for i in range(0, len(items), max(1, batch)):
            if cancel_check and cancel_check():
                cancelled = True
                for _, r in items[i:]:
                    failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "已停止"})
                break
            chunk = items[i:i + max(1, batch)]
            ids = [sid for sid, _ in chunk]
            ok = False
            last_err = ""
            for attempt in range(2):
                try:
                    data = self._weapi("/api/playlist/track/add", {
                        "id": int(playlist_id),
                        "tracks": json.dumps([{"type": 3, "id": str(sid)} for sid in ids], separators=(",", ":")),
                    })
                    code = int(data.get("code", 0) or 0)
                    if code == 200:
                        ok = True
                        break
                    last_err = str(data.get("message") or data.get("msg") or f"code={code}")
                    # 旧接口回退：/api/playlist/manipulate/tracks
                    try:
                        alt = self._eapi("/api/playlist/manipulate/tracks", {
                            "op": "add",
                            "pid": playlist_id,
                            "trackIds": json.dumps([str(sid) for sid in ids], separators=(",", ":")),
                            "imme": "true",
                        })
                        if int(alt.get("code", 0) or 0) == 200:
                            ok = True
                            break
                        last_err = str(alt.get("message") or alt.get("msg") or f"code={alt.get('code')}")
                    except Exception as e2:
                        last_err = f"{last_err}；回退失败：{e2}"
                    time.sleep(1.5 * (attempt + 1))
                except Exception as e:
                    last_err = str(e)
                    time.sleep(1.5 * (attempt + 1))
            if ok:
                ok_count += len(chunk)
            else:
                for _, r in chunk:
                    failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": f"接口返回失败：{last_err}"})
            if progress:
                progress(f"已提交 {min(i + len(chunk), len(items))}/{len(items)} 首，成功 {ok_count} 首")
            if i + len(chunk) < len(items):
                time.sleep(max(0.3, sleep))
        return {"submitted": len(items), "ok": ok_count, "failed": failed, "cancelled": cancelled}

    def delete_playlist(self, playlist_id: str, force: bool = False) -> dict:
        playlists = self.list_playlists()
        target = next((p for p in playlists if str(p["id"]) == str(playlist_id)), None)
        if not target:
            raise ProviderError("找不到指定歌单")
        if target["track_count"] > 0 and not force:
            raise ProviderError(f"歌单「{target['name']}」里还有 {target['track_count']} 首歌，不能直接删除")
        data = self._weapi("/api/playlist/remove", {"id": playlist_id})
        self._check_code(data, "删除网易云歌单失败")
        return {"ok": True, "name": target["name"]}

    # ---------------- 2.0 歌单与喜欢管理 ----------------
    def list_tracks(self, playlist_id: str, progress=None, cancel_check=None, on_partial=None) -> list[dict]:
        return self._fetch_playlist_tracks(str(playlist_id), progress=progress, cancel_check=cancel_check, on_partial=on_partial)

    def _find_playlist(self, playlist_id: str) -> dict | None:
        return next((p for p in self.list_playlists() if str(p.get("id")) == str(playlist_id)), None)

    def remove_tracks(self, playlist_id: str, rows, batch: int = 100, sleep: float = 0.6, progress=None, cancel_check=None) -> dict:
        rows = list(rows)
        items, failed = [], []
        for r in rows:
            sid = str(r.get("song_id") or "").strip()
            if sid.isdigit():
                items.append((sid, r))
            else:
                failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "没有有效的网易云歌曲 ID"})
        ok_count = 0
        cancelled = False
        for i in range(0, len(items), max(1, batch)):
            if cancel_check and cancel_check():
                cancelled = True
                for _, r in items[i:]:
                    failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "已停止"})
                break
            chunk = items[i:i + max(1, batch)]
            ids = [sid for sid, _ in chunk]
            ok = False
            last_err = ""
            try:
                data = self._weapi("/api/playlist/track/delete", {
                    "id": int(playlist_id) if str(playlist_id).isdigit() else playlist_id,
                    "tracks": json.dumps([{"type": 3, "id": sid} for sid in ids], separators=(",", ":")),
                })
                if int(data.get("code", 0) or 0) == 200:
                    ok = True
                else:
                    last_err = str(data.get("message") or data.get("msg") or f"code={data.get('code')}")
            except Exception as e:
                last_err = str(e)
            if not ok:
                try:
                    alt = self._eapi("/api/playlist/manipulate/tracks", {
                        "op": "del", "pid": str(playlist_id),
                        "trackIds": json.dumps(ids, separators=(",", ":")), "imme": "true",
                    })
                    if int(alt.get("code", 0) or 0) == 200:
                        ok = True
                    else:
                        last_err = str(alt.get("message") or alt.get("msg") or f"code={alt.get('code')}")
                except Exception as e:
                    last_err = f"{last_err}；回退失败：{e}"
            if ok:
                ok_count += len(chunk)
            else:
                for _, r in chunk:
                    failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": f"接口返回失败：{last_err}"})
            if progress:
                progress(f"已移除 {min(i + len(chunk), len(items))}/{len(items)} 首，成功 {ok_count} 首")
            if i + len(chunk) < len(items):
                time.sleep(max(0.2, sleep))
        # 清理曲目缓存
        self._track_index_cache.pop(str(playlist_id), None)
        return {"submitted": len(items), "ok": ok_count, "failed": failed, "cancelled": cancelled}

    def rename_playlist(self, playlist_id: str, new_name: str) -> dict:
        new_name = (new_name or "").strip()
        if not new_name:
            raise ProviderError("歌单名称不能为空")
        target = self._find_playlist(playlist_id)
        if not target:
            raise ProviderError("找不到指定歌单")
        if target.get("kind") != "created" or target.get("special_type"):
            raise ProviderError("只能重命名自建歌单；喜欢歌单和收藏歌单不可改名")
        old_name = target.get("name", "")
        last_err = ""
        attempts = [
            ("batch", lambda: self._weapi("/api/batch", {
                "/api/playlist/update/name": json.dumps({"id": int(playlist_id) if str(playlist_id).isdigit() else playlist_id, "name": new_name}, ensure_ascii=False),
            })),
            ("direct", lambda: self._weapi("/api/playlist/update/name", {
                "id": int(playlist_id) if str(playlist_id).isdigit() else playlist_id, "name": new_name,
            })),
        ]
        for _name, fn in attempts:
            try:
                data = fn()
                code = int(data.get("code", 0) or 0)
                if code == 200:
                    return {"ok": True, "id": str(playlist_id), "old_name": old_name, "name": new_name}
                last_err = str(data.get("message") or data.get("msg") or f"code={code}")
            except Exception as e:
                last_err = str(e)
        raise ProviderError(f"网易云音乐重命名歌单失败：{last_err}")

    def _like_operation(self, rows, like: bool, sleep: float, progress=None, cancel_check=None) -> dict:
        rows = list(rows)
        ok_count = 0
        failed = []
        cancelled = False
        for idx, r in enumerate(rows):
            if cancel_check and cancel_check():
                cancelled = True
                for rest in rows[idx:]:
                    failed.append({"歌名": rest.get("歌名", ""), "歌手": rest.get("歌手", ""), "原因": "已停止"})
                break
            sid = str(r.get("song_id") or "").strip()
            if not sid.isdigit():
                failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "没有有效的网易云歌曲 ID"})
                continue
            ok = False
            last_err = ""
            try:
                data = self._weapi("/api/radio/like", {
                    "alg": "itembased", "trackId": sid, "like": bool(like), "time": "3",
                })
                if int(data.get("code", 0) or 0) == 200:
                    ok = True
                else:
                    last_err = str(data.get("message") or data.get("msg") or f"code={data.get('code')}")
            except Exception as e:
                last_err = str(e)
            if ok:
                ok_count += 1
            else:
                failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": last_err})
            if progress and (idx % 5 == 0 or idx == len(rows) - 1):
                progress(f"已处理 {idx + 1}/{len(rows)} 首，成功 {ok_count} 首")
            if idx + 1 < len(rows):
                time.sleep(max(0.15, sleep))
        return {"submitted": len(rows), "ok": ok_count, "failed": failed, "cancelled": cancelled}

    def like_tracks(self, rows, batch: int = 50, sleep: float = 0.4, progress=None, cancel_check=None) -> dict:
        return self._like_operation(rows, True, sleep, progress, cancel_check)

    def unlike_tracks(self, rows, batch: int = 50, sleep: float = 0.4, progress=None, cancel_check=None) -> dict:
        return self._like_operation(rows, False, sleep, progress, cancel_check)

    # ---------------- 2.1 直接播放 / 歌词 / 评论 ----------------
    def play_url(self, row: dict, quality: str = "standard") -> dict:
        sid = str(row.get("song_id") or "").strip()
        if not sid.isdigit():
            raise ProviderError("这首歌缺少有效的网易云歌曲 ID，无法播放")
        song: dict = {}
        try:
            detail = self._weapi("/api/v3/song/detail", {"c": json.dumps([{"id": int(sid)}])})
            songs = detail.get("songs") or []
            if songs:
                song = songs[0] or {}
        except Exception:
            song = {}

        al = song.get("al") or song.get("album") or {}
        if not isinstance(al, dict):
            al = {}
        cover = str(al.get("picUrl") or al.get("pic_url") or "")
        try:
            duration_ms = int(song.get("dt") or song.get("duration") or 0)
        except (TypeError, ValueError):
            duration_ms = 0
        try:
            fee = int(song.get("fee") or 0)
        except (TypeError, ValueError):
            fee = 0
        vip = fee in (1, 4)

        if str(quality).lower() == "sq":
            candidates = [
                ("SQ", "lossless", "flac"),
                ("HQ", "exhigh", "mp3"),
                ("标准", "standard", "mp3"),
            ]
        else:
            candidates = [("标准", "standard", "mp3")]

        label_by_level = {
            "lossless": "SQ", "hires": "SQ",
            "exhigh": "HQ", "higher": "HQ",
            "standard": "标准",
        }
        saw_ok = False
        for label, level, enc in candidates:
            try:
                data = self._weapi(
                    "/api/song/enhance/player/url/v1",
                    {"ids": json.dumps([int(sid)]), "level": level, "encodeType": enc},
                )
            except Exception:
                continue
            if int(data.get("code", 0) or 0) != 200:
                continue
            saw_ok = True
            arr = data.get("data") or []
            item = arr[0] if arr else {}
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            if not url:
                continue
            if url.startswith("http://"):
                url = "https://" + url[len("http://"):]
            actual_level = str(item.get("level") or "").lower()
            actual_label = label_by_level.get(actual_level) or label
            if actual_label == "SQ":
                actual_key = "sq"
            elif actual_label == "HQ":
                actual_key = "hq"
            else:
                actual_key = "standard"
            trial = bool(item.get("freeTrialInfo"))
            try:
                item_dur = int(item.get("time") or 0)
            except (TypeError, ValueError):
                item_dur = 0
            return {
                "url": url,
                "quality_label": actual_label,
                "quality_level": actual_key,
                "vip": vip,
                "cover_url": cover,
                "duration_ms": item_dur or duration_ms,
                "trial": trial,
                "requested_quality": str(quality).lower(),
                "encode_type": str(item.get("type") or enc or ""),
            }

        if saw_ok:
            raise ProviderError("网易云没有返回播放地址：可能是 VIP/付费歌曲、无版权或已下架，请确认当前账号可以播放这首歌")
        raise ProviderError("获取网易云播放地址失败，请检查网络后重试")

    def lyrics(self, row: dict) -> str:
        sid = str(row.get("song_id") or "").strip()
        if not sid.isdigit():
            return ""
        try:
            data = self._weapi("/api/song/lyric", {"id": int(sid), "lv": -1, "kv": -1, "tv": -1})
            lrc = (data.get("lrc") or {}) if isinstance(data, dict) else {}
            return str(lrc.get("lyric") or "")
        except Exception:
            return ""

    def comment_count(self, row: dict) -> dict:
        sid = str(row.get("song_id") or "").strip()
        if not sid.isdigit():
            return {"count": 0, "display": ""}
        try:
            headers = {"User-Agent": UA_WEB, "Referer": "https://music.163.com/"}
            cookie = self._cookie_header()
            if cookie:
                headers["Cookie"] = cookie
            data = self._request(
                "GET",
                f"https://music.163.com/api/v1/resource/comments/R_SO_4_{sid}",
                params={"limit": 1, "offset": 0},
                headers=headers,
                timeout=12,
            )
            total = int(data.get("total") or 0)
            return {"count": total, "display": format_comment_count(total)}
        except Exception:
            return {"count": 0, "display": ""}

    def hot_comments(self, row: dict, limit: int = 20) -> list[dict]:
        sid = str(row.get("song_id") or "").strip()
        if not sid.isdigit():
            return []
        limit = max(1, min(int(limit or 20), 50))
        headers = {"User-Agent": UA_WEB, "Referer": "https://music.163.com/"}
        cookie = self._cookie_header()
        if cookie:
            headers["Cookie"] = cookie
        data = self._request(
            "GET",
            f"https://music.163.com/api/v1/resource/comments/R_SO_4_{sid}",
            params={"limit": limit, "offset": 0},
            headers=headers,
            timeout=15,
        )
        raw = data.get("hotComments") or data.get("comments") or []
        out = []
        for it in list(raw)[:limit]:
            if not isinstance(it, dict):
                continue
            user = it.get("user") or {}
            nick = str(user.get("nickname") or "匿名用户") if isinstance(user, dict) else "匿名用户"
            content = str(it.get("content") or "")
            if not content.strip():
                continue
            try:
                likes = int(it.get("likedCount") or 0)
            except (TypeError, ValueError):
                likes = 0
            out.append({"user": nick, "content": content, "likes": likes})
        return out

    def web_url(self, row: dict) -> str:
        sid = str(row.get("song_id") or "").strip()
        if sid:
            return f"https://music.163.com/#/song?id={sid}"
        return "https://music.163.com/"

