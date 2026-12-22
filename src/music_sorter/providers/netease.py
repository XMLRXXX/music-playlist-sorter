from __future__ import annotations

import json
import random
import re
import secrets
import shutil
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import unquote

import requests
import segno

from .base import (
    BaseProvider, ProviderError, RiskControlError, RiskCooldownError,
    format_comment_count, format_release_time,
)
from .netease_crypto import eapi_encrypt, weapi_encrypt
from ..vip import empty_vip, parse_netease_vip_info, vip_payload

EAPI_BASE = "https://interface.music.163.com"
WEAPI_BASE = "https://music.163.com"
UA_WEB = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
UA_APP = "NeteaseMusic 9.0.90/5038 (iPhone; iOS 16.2; zh_CN)"
OS_VER = "Microsoft-Windows-10-Professional-build-19045-64bit"

# 网易云服务端风控提示词（命中任一即按风控拦截处理，不做重试或换接口）。
RISK_MESSAGE_KEYWORDS = (
    "环境异常", "操作被拦截", "操作频繁", "请求过于频繁", "账号异常", "风险",
    "稍后再试", "拦截", "频繁", "异常环境", "安全限制",
)
RISK_CODES = {"-460", "403", "405", "429"}
RISK_COOLDOWN_SECONDS = 24 * 3600

COOKIE_PRIORITY = (
    "MUSIC_U", "__csrf", "NMTID", "MUSIC_A", "__remember_me",
    "_ntes_nuid", "_ntes_nnid", "WEVNSM", "WNMCID", "JSESSIONID-WYYY",
)


def normalize_cookie_header(raw) -> str:
    """把粘贴的整段 Cookie / 单个 MUSIC_U / JSON 统一成 name=value; ...。"""
    if raw is None:
        return ""
    pairs: dict[str, str] = {}
    if isinstance(raw, dict):
        iterable = list(raw.items())
    elif isinstance(raw, (list, tuple)) and all(isinstance(x, (list, tuple)) and len(x) == 2 for x in raw):
        iterable = list(raw)
    else:
        text = str(raw).strip()
        if not text:
            return ""
        if text.startswith("{"):
            try:
                obj = json.loads(text)
                if isinstance(obj, dict):
                    iterable = list(obj.items())
                else:
                    iterable = []
            except Exception:
                iterable = []
        else:
            text = re.sub(r"(?im)^\s*cookie\s*:\s*", "", text)
            iterable = []
            for part in re.split(r"[;\r\n]+", text):
                part = part.strip()
                if "=" not in part:
                    continue
                k, v = part.split("=", 1)
                iterable.append((k, v))
    for k, v in iterable:
        key = str(k or "").strip().strip('"').strip("'")
        val = str(v if v is not None else "").strip()
        if val.startswith('"') and val.endswith('"') and len(val) >= 2:
            val = val[1:-1]
        if key and val != "":
            pairs[key] = val
    if not pairs:
        return ""
    ordered: list[str] = []
    seen: set[str] = set()
    for key in COOKIE_PRIORITY:
        if key in pairs:
            ordered.append(f"{key}={pairs[key]}")
            seen.add(key)
    for key, val in pairs.items():
        if key not in seen:
            ordered.append(f"{key}={val}")
    return "; ".join(ordered)


def parse_cookie_pairs(raw) -> dict[str, str]:
    normalized = normalize_cookie_header(raw)
    out: dict[str, str] = {}
    for part in normalized.split(";"):
        part = part.strip()
        if "=" in part:
            k, v = part.split("=", 1)
            if k.strip() and v.strip():
                out[k.strip()] = v.strip()
    return out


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
        self.web_profile_dir = self.dir / "web_login_profile"
        self.risk_path = self.data_dir / "netease_risk_state.json"
        self._lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._state: dict = {"status": "idle", "message": "", "account": "", "qr_version": 0}
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self.cookies: dict[str, str] = {}
        self._status_cache: tuple[float, dict] | None = None
        self._last_good_account: dict | None = None
        self._vip_known: dict = empty_vip()
        self._vip_override: bool | None = None
        self._vip_fetched_at: float = 0.0
        self._track_index_cache: dict[str, tuple[float, list[int], dict]] = {}
        self._load_cookies()

    # ---------------- Cookie / 基础请求 ----------------
    def _load_cookies(self) -> None:
        if self.cookie_path.exists():
            try:
                raw = self.cookie_path.read_text(encoding="utf-8").strip()
                self.cookies = parse_cookie_pairs(raw)
            except Exception:
                self.cookies = {}

    def _save_cookies(self) -> None:
        raw = normalize_cookie_header(self.cookies)
        self.cookie_path.parent.mkdir(parents=True, exist_ok=True)
        self.cookie_path.write_text(raw, encoding="utf-8")

    def _cookie_header(self) -> str:
        return normalize_cookie_header(self.cookies)

    def has_session(self) -> bool:
        return bool(str(self.cookies.get("MUSIC_U") or "").strip())

    # ---------------- 风控状态 / 冷却锁 ----------------
    def risk_state(self) -> dict | None:
        try:
            if not self.risk_path.exists():
                return None
            data = json.loads(self.risk_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("until_ts"):
                return data
        except Exception:
            pass
        return None

    def risk_info(self) -> dict:
        state = self.risk_state()
        now = time.time()
        until_ts = float((state or {}).get("until_ts") or 0)
        remaining = max(0.0, until_ts - now)
        active = bool(state and remaining > 0)
        return {
            "active": active,
            "state": state or {},
            "remaining_seconds": remaining,
            "remaining_hours": round(remaining / 3600.0, 1),
            "until": (state or {}).get("until", ""),
            "reason": (state or {}).get("reason", ""),
        }

    def in_cooldown(self) -> bool:
        return bool(self.risk_info().get("active"))

    def clear_risk_state(self) -> None:
        try:
            if self.risk_path.exists():
                self.risk_path.unlink()
        except Exception:
            pass

    def raise_if_cooldown(self, source: str = "") -> None:
        info = self.risk_info()
        if not info.get("active"):
            return
        hours = info.get("remaining_hours", 0)
        msg = (f"网易云账号处于风控冷却中（约剩 {hours:.1f} 小时）。"
               "为避免影响账号，软件已暂停所有网易云联网操作；请先在官方 App 确认状态并等待冷却结束。")
        raise RiskCooldownError(msg, platform=self.platform, state=info.get("state") or {})

    @classmethod
    def _risk_payload(cls, data) -> tuple[bool, str, str]:
        if isinstance(data, dict):
            texts = []
            for key in ("message", "msg", "error", "errMsg", "reason"):
                val = data.get(key)
                if val:
                    texts.append(str(val))
            text = " ".join(texts).strip()
            code = str(data.get("code", "") or data.get("status", "") or "")
            if any(k in text for k in RISK_MESSAGE_KEYWORDS) or code in RISK_CODES:
                return True, code, text or f"code={code}"
            return False, code, text
        text = str(data or "")
        if any(k in text for k in RISK_MESSAGE_KEYWORDS):
            return True, "", text
        return False, "", text

    @classmethod
    def _looks_like_risk_control(cls, data_or_text) -> bool:
        return bool(cls._risk_payload(data_or_text)[0])

    def _record_risk(self, raw_message: str, code: str = "", source: str = "") -> RiskControlError:
        now = time.time()
        until = now + RISK_COOLDOWN_SECONDS
        reason = str(raw_message or "检测到账号环境/操作异常").strip()[:300]
        state = {
            "blocked_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)),
            "until": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(until)),
            "blocked_at_ts": now,
            "until_ts": until,
            "reason": reason,
            "code": str(code or ""),
            "source": str(source or "netease"),
        }
        try:
            self.risk_path.parent.mkdir(parents=True, exist_ok=True)
            self.risk_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
        self._status_cache = None
        err = RiskControlError(
            f"网易云风控拦截：{reason}（已暂停后续操作并进入 24 小时冷却）",
            platform=self.platform, code=str(code or ""), raw_message=reason,
            detected_at=now, source=source,
        )
        return err

    def _raise_if_risk(self, data, source: str = "") -> None:
        hit, code, message = self._risk_payload(data)
        if hit:
            raise self._record_risk(message, code=code, source=source)

    @contextmanager
    def _write_guard(self, action: str = ""):
        """同一时刻只允许一个网易云写入任务，避免重复点击叠加请求。"""
        if not self._write_lock.acquire(blocking=False):
            raise ProviderError("已有网易云写入任务正在进行，请等待完成后重试。")
        try:
            self.raise_if_cooldown(action)
            yield
        finally:
            self._write_lock.release()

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
        try:
            cookies = response.cookies
        except Exception:
            cookies = []
        for c in cookies or []:
            name = getattr(c, "name", "")
            if name:
                self.cookies[str(name)] = str(getattr(c, "value", "") or "")
                changed = True
        if changed:
            self._save_cookies()
            self._status_cache = None

    def _request(self, method: str, url: str, **kwargs) -> dict:
        self.raise_if_cooldown(method)
        last_error = None
        timeout = kwargs.pop("timeout", 20)
        for attempt in range(3):
            try:
                resp = requests.request(method, url, timeout=timeout, **kwargs)
            except (requests.Timeout, requests.ConnectionError) as e:
                last_error = e
                if attempt < 2:
                    # 只有网络超时/连接失败才重试，退避 2s / 5s。
                    time.sleep(2.0 if attempt == 0 else 5.0)
                    continue
                raise ProviderError(f"网易云网络请求失败：{last_error}")
            except requests.RequestException as e:
                raise ProviderError(f"网易云网络请求失败：{e}")
            self._capture_cookies(resp)
            status = int(getattr(resp, "status_code", 0) or 0)
            if status in (403, 429):
                body_text = str(getattr(resp, "text", "") or "")[:300]
                raise self._record_risk(body_text or f"HTTP {status}", code=str(status), source=url)
            if status >= 400:
                body_text = str(getattr(resp, "text", "") or "")[:300]
                hit, code, message = self._risk_payload(body_text)
                if hit:
                    raise self._record_risk(message or body_text, code=code or str(status), source=url)
                raise ProviderError(f"网易云接口 HTTP {status}")
            try:
                data = resp.json()
            except Exception as e:
                raise ProviderError(f"网易云接口返回不是 JSON：{e}")
            if not isinstance(data, dict):
                raise ProviderError("网易云接口返回格式异常")
            self._raise_if_risk(data, source=url)
            return data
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

    def _check_code(self, data: dict, default_msg: str = "网易云接口调用失败") -> dict:
        self._raise_if_risk(data)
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

    def _fetch_vip(self, user_id: str) -> dict:
        """读取网易云专用会员接口；普通网络失败返回未知，风控异常交给 status() 统一处理。"""
        try:
            resp = self._weapi("/api/music-vip-membership/client/vip/info", {"userId": str(user_id or "")})
        except RiskControlError:
            raise
        except Exception:
            return empty_vip()
        return parse_netease_vip_info(resp)

    def mark_vip_status(self, vip: bool) -> None:
        """播放到试听片段时由播放器校正账号会员状态；退出登录时清除。"""
        self._vip_override = bool(vip)
        self._vip_known = vip_payload(bool(vip))
        self._vip_fetched_at = time.time()
        self._status_cache = None

    def _status_extra(self) -> dict:
        info = self.risk_info()
        return {
            "risk_cooldown": bool(info.get("active")),
            "risk": info,
            "can_write": not bool(info.get("active")),
        }

    def status(self) -> dict:
        extra = self._status_extra()
        cached = self._status_cache
        if cached and time.time() - cached[0] < 5:
            out = dict(cached[1])
            out.update(extra)
            return out
        if not self.has_session():
            result = {
                "platform": self.platform, "logged_in": False, "account": "", "user_id": "",
                "vip": None, "vip_tier": "", "vip_expire": 0, **extra,
            }
            self._status_cache = (time.time(), result)
            return dict(result)
        if extra.get("risk_cooldown"):
            acct = self._last_good_account or {}
            result = {
                "platform": self.platform,
                "logged_in": True,
                "account": acct.get("nickname") or "网易云用户",
                "user_id": str(acct.get("user_id") or ""),
                "pending_profile": not bool(acct),
                **self._vip_fields(),
                **extra,
            }
            return dict(result)
        try:
            acct = self._account()
            if acct.get("logged_in"):
                self._last_good_account = dict(acct)
                need_vip = (
                    self._vip_override is None
                    and (self._vip_known.get("vip") is None or time.time() - self._vip_fetched_at >= 60)
                )
                vip_info = self._fetch_vip(acct["user_id"]) if need_vip else empty_vip()
                result = {
                    "platform": self.platform,
                    "logged_in": True,
                    "account": acct["nickname"] or (f"网易云账号 {acct['user_id']}" if acct["user_id"] else ""),
                    "user_id": acct["user_id"],
                    "pending_profile": False,
                    **self._vip_fields(vip_info),
                    **extra,
                }
            else:
                # 参照 Mineradio：资料接口短暂没有 profile 时不清空 Cookie，先保持会话。
                last = self._last_good_account or {}
                result = {
                    "platform": self.platform,
                    "logged_in": True,
                    "account": last.get("nickname") or "网易云用户",
                    "user_id": str(last.get("user_id") or ""),
                    "pending_profile": True,
                    **self._vip_fields(),
                    **extra,
                }
        except RiskControlError as e:
            extra = self._status_extra()
            last = self._last_good_account or {}
            result = {
                "platform": self.platform, "logged_in": True,
                "account": last.get("nickname") or "网易云用户",
                "user_id": str(last.get("user_id") or ""),
                "pending_profile": True, "error": str(e), **self._vip_fields(), **extra,
            }
        except Exception as e:
            last = self._last_good_account or {}
            result = {
                "platform": self.platform, "logged_in": True,
                "account": last.get("nickname") or "网易云用户",
                "user_id": str(last.get("user_id") or ""),
                "pending_profile": True, "error": str(e), **self._vip_fields(), **extra,
            }
        self._status_cache = (time.time(), result)
        return dict(result)

    def clear_login(self) -> None:
        self.cancel_login()
        self.cookies = {}
        self._last_good_account = None
        self._vip_known = empty_vip()
        self._vip_override = None
        self._vip_fetched_at = 0.0
        try:
            if self.cookie_path.exists():
                self.cookie_path.unlink()
        except Exception:
            pass
        try:
            if self.web_profile_dir.exists():
                shutil.rmtree(self.web_profile_dir, ignore_errors=True)
        except Exception:
            pass
        self._status_cache = None
        with self._lock:
            self._state = {"status": "idle", "message": "已退出登录", "account": "", "qr_version": int(time.time() * 1000)}

    def import_cookie_header(self, raw, verify: bool = True) -> dict:
        """导入官方网页版登录会话（必须包含 MUSIC_U），失败不破坏旧会话。"""
        pairs = parse_cookie_pairs(raw)
        if not str(pairs.get("MUSIC_U") or "").strip():
            raise ProviderError("网易云 Cookie 缺少 MUSIC_U，请从 music.163.com 的登录会话重新复制。")
        self.cookies = pairs
        self._last_good_account = None
        self._vip_known = empty_vip()
        self._vip_override = None
        self._vip_fetched_at = 0.0
        return self._finish_login("已保存网易云网页会话", verify=verify)

    def _finish_login(self, success_message: str = "网易云音乐登录成功", verify: bool = True) -> dict:
        self._save_cookies()
        self._status_cache = None
        self._vip_known = empty_vip()
        self._vip_override = None
        self._vip_fetched_at = 0.0
        uid, nick = "", ""
        pending = False
        if verify:
            try:
                acct = self._account()
                if acct.get("logged_in"):
                    uid, nick = acct["user_id"], acct["nickname"]
                    self._last_good_account = dict(acct)
                else:
                    pending = True
            except Exception:
                pending = True
        else:
            pending = True
        account = nick or (f"网易云账号 {uid}" if uid else "网易云用户")
        message = "已登录，账号资料稍后刷新" if pending else success_message
        self._set_state(
            status="success",
            message=message,
            account=account,
            user_id=uid,
            pending_profile=pending,
            qr_version=int(time.time() * 1000),
        )
        return {"logged_in": True, "user_id": uid, "nickname": account, "pending_profile": pending}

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
        self.raise_if_cooldown("login")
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
        except RiskCooldownError as e:
            self._set_state(status="error", message=str(e))
        except Exception as e:
            self._set_state(status="error", message=f"登录流程出错：{e}")

    def _new_qr(self) -> str:
        # 备用接口二维码：必须走官方网页版 weapi + type=1，不再使用第三方 eapi + type=3。
        res = self._weapi("/api/login/qrcode/unikey", {"type": 1})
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
                res = self._weapi("/api/login/qrcode/client/login", {"key": key, "type": 1})
            except RiskCooldownError as e:
                self._set_state(status="error", message=str(e))
                return
            except RiskControlError as e:
                self._set_state(status="error", message=str(e))
                return
            except Exception as e:
                self._set_state(message=f"查询扫码状态出错，稍后重试：{e}")
                time.sleep(3)
                continue
            code = int(res.get("code", 0) or 0)
            if code == 803:
                # 参照 Mineradio：803 但没抓到 Cookie 时补查一次，再判断失败。
                if not self.has_session():
                    try:
                        time.sleep(1.0)
                        self._weapi("/api/login/qrcode/client/login", {"key": key, "type": 1})
                    except RiskCooldownError as e:
                        self._set_state(status="error", message=str(e))
                        return
                    except RiskControlError as e:
                        self._set_state(status="error", message=str(e))
                        return
                    except Exception:
                        pass
                if not self.has_session():
                    self._set_state(status="error", message="网易云登录成功但未拿到 MUSIC_U Cookie，请重试或改用官方网页登录")
                    return
                info = self._finish_login("网易云音乐登录成功")
                self._set_state(account=info.get("nickname") or "网易云音乐", user_id=info.get("user_id") or "")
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
            time.sleep(3)
        self._set_state(status="expired", message="等待扫码超时，请重新点击登录")

    # ---------------- 歌单 ----------------
    def _uid(self) -> str:
        st = self.status()
        if not st.get("logged_in"):
            raise ProviderError("还没有登录网易云音乐，请先登录")
        if not st.get("user_id"):
            raise ProviderError("网易云账号资料暂未获取到，请稍后重试或重新登录")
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

    @staticmethod
    def _jitter_sleep(base: float) -> None:
        base = float(base or 0)
        if base > 0:
            time.sleep(base * random.uniform(0.8, 1.2))

    def create_playlist(self, name: str) -> dict:
        with self._write_guard("create_playlist"):
            data = self._weapi("/api/playlist/create", {"name": name, "privacy": "0", "type": "NORMAL"})
            self._check_code(data, f"创建歌单「{name}」失败")
            pl = data.get("playlist") or {}
            pid = pl.get("id") or data.get("id")
            if not pid:
                raise ProviderError(f"创建歌单「{name}」失败：返回中没有歌单 ID")
            return {"id": str(pid), "name": name}

    def add_tracks(self, playlist_id: str, rows: Iterable[dict], batch: int = 20,
                   sleep: float = 2.5, progress=None, cancel_check=None) -> dict:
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
        submitted_count = 0
        cancelled = False
        risk_blocked = False
        risk_error = ""
        batch = max(1, int(batch or 20))
        with self._write_guard("add_tracks"):
            for i in range(0, len(items), batch):
                if cancel_check and cancel_check():
                    cancelled = True
                    for _, r in items[i:]:
                        failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "已停止"})
                    break
                chunk = items[i:i + batch]
                ids = [sid for sid, _ in chunk]
                submitted_count += len(chunk)
                ok = False
                last_err = ""
                try:
                    data = self._weapi("/api/playlist/track/add", {
                        "id": int(playlist_id),
                        "tracks": json.dumps([{"type": 3, "id": str(sid)} for sid in ids], separators=(",", ":")),
                    })
                    code = int(data.get("code", 0) or 0)
                    if code == 200:
                        ok = True
                    else:
                        last_err = str(data.get("message") or data.get("msg") or f"code={code}")
                except RiskControlError as e:
                    risk_blocked = True
                    risk_error = str(e)
                    for _, r in chunk:
                        failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": f"网易云风控中止：{e}"})
                    for _, r in items[i + len(chunk):]:
                        failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "网易云风控中止，未执行"})
                    if progress:
                        progress(f"触发网易云风控，已停止提交：已发送 {submitted_count}/{len(items)} 首，成功 {ok_count} 首")
                    break
                except Exception as e:
                    # 风控以外的失败不换接口、不重试，避免叠加请求；标记本批失败。
                    last_err = str(e)
                if ok:
                    ok_count += len(chunk)
                else:
                    for _, r in chunk:
                        failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": f"接口返回失败：{last_err}"})
                if progress:
                    progress(f"已提交 {min(i + len(chunk), len(items))}/{len(items)} 首，成功 {ok_count} 首")
                if i + len(chunk) < len(items) and not risk_blocked:
                    self._jitter_sleep(sleep)
        res = {"submitted": submitted_count, "ok": ok_count, "failed": failed, "cancelled": cancelled}
        if risk_blocked:
            res.update({"risk_blocked": True, "risk_error": risk_error})
        return res

    def delete_playlist(self, playlist_id: str, force: bool = False) -> dict:
        playlists = self.list_playlists()
        target = next((p for p in playlists if str(p["id"]) == str(playlist_id)), None)
        if not target:
            raise ProviderError("找不到指定歌单")
        if target["track_count"] > 0 and not force:
            raise ProviderError(f"歌单「{target['name']}」里还有 {target['track_count']} 首歌，不能直接删除")
        with self._write_guard("delete_playlist"):
            data = self._weapi("/api/playlist/remove", {"id": playlist_id})
            self._check_code(data, "删除网易云歌单失败")
            return {"ok": True, "name": target["name"]}

    # ---------------- 2.0 歌单与喜欢管理 ----------------
    def list_tracks(self, playlist_id: str, progress=None, cancel_check=None, on_partial=None) -> list[dict]:
        return self._fetch_playlist_tracks(str(playlist_id), progress=progress, cancel_check=cancel_check, on_partial=on_partial)

    def _find_playlist(self, playlist_id: str) -> dict | None:
        return next((p for p in self.list_playlists() if str(p.get("id")) == str(playlist_id)), None)

    def remove_tracks(self, playlist_id: str, rows, batch: int = 20, sleep: float = 2.0, progress=None, cancel_check=None) -> dict:
        rows = list(rows)
        items, failed = [], []
        for r in rows:
            sid = str(r.get("song_id") or "").strip()
            if sid.isdigit():
                items.append((sid, r))
            else:
                failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "没有有效的网易云歌曲 ID"})
        ok_count = 0
        submitted_count = 0
        cancelled = False
        risk_blocked = False
        risk_error = ""
        batch = max(1, int(batch or 20))
        with self._write_guard("remove_tracks"):
            for i in range(0, len(items), batch):
                if cancel_check and cancel_check():
                    cancelled = True
                    for _, r in items[i:]:
                        failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "已停止"})
                    break
                chunk = items[i:i + batch]
                ids = [sid for sid, _ in chunk]
                submitted_count += len(chunk)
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
                except RiskControlError as e:
                    risk_blocked = True
                    risk_error = str(e)
                    for _, r in chunk:
                        failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": f"网易云风控中止：{e}"})
                    for _, r in items[i + len(chunk):]:
                        failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": "网易云风控中止，未执行"})
                    if progress:
                        progress(f"触发网易云风控，已停止移除：已发送 {submitted_count}/{len(items)} 首，成功 {ok_count} 首")
                    break
                except Exception as e:
                    last_err = str(e)
                if ok:
                    ok_count += len(chunk)
                else:
                    for _, r in chunk:
                        failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": f"接口返回失败：{last_err}"})
                if progress:
                    progress(f"已移除 {min(i + len(chunk), len(items))}/{len(items)} 首，成功 {ok_count} 首")
                if i + len(chunk) < len(items) and not risk_blocked:
                    self._jitter_sleep(sleep)
        # 清理曲目缓存
        self._track_index_cache.pop(str(playlist_id), None)
        res = {"submitted": submitted_count, "ok": ok_count, "failed": failed, "cancelled": cancelled}
        if risk_blocked:
            res.update({"risk_blocked": True, "risk_error": risk_error})
        return res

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
        with self._write_guard("rename_playlist"):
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
                    if int(code) not in (200, 0):
                        # 非风控业务失败：不换接口重试，避免叠加请求。
                        last_err = str(data.get("message") or data.get("msg") or f"code={code}")
                        break
                except (RiskControlError, RiskCooldownError):
                    raise
                except Exception as e:
                    last_err = str(e)
                    break
        raise ProviderError(f"网易云音乐重命名歌单失败：{last_err}")

    def _like_operation(self, rows, like: bool, sleep: float, progress=None, cancel_check=None) -> dict:
        rows = list(rows)
        ok_count = 0
        submitted_count = 0
        failed = []
        cancelled = False
        risk_blocked = False
        risk_error = ""
        with self._write_guard("like"):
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
                submitted_count += 1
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
                except RiskControlError as e:
                    risk_blocked = True
                    risk_error = str(e)
                    failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": f"网易云风控中止：{e}"})
                    for rest in rows[idx + 1:]:
                        failed.append({"歌名": rest.get("歌名", ""), "歌手": rest.get("歌手", ""), "原因": "网易云风控中止，未执行"})
                    if progress:
                        progress(f"触发网易云风控，已停止「喜欢」操作：已处理 {submitted_count}/{len(rows)} 首，成功 {ok_count} 首")
                    break
                except Exception as e:
                    last_err = str(e)
                if ok:
                    ok_count += 1
                else:
                    failed.append({"歌名": r.get("歌名", ""), "歌手": r.get("歌手", ""), "原因": last_err})
                if progress and (idx % 5 == 0 or idx == len(rows) - 1):
                    progress(f"已处理 {idx + 1}/{len(rows)} 首，成功 {ok_count} 首")
                if idx + 1 < len(rows) and not risk_blocked:
                    self._jitter_sleep(sleep)
                    if float(sleep or 0) > 0 and (idx + 1) % 20 == 0:
                        time.sleep(5.0)
        res = {"submitted": submitted_count, "ok": ok_count, "failed": failed, "cancelled": cancelled}
        if risk_blocked:
            res.update({"risk_blocked": True, "risk_error": risk_error})
        return res

    def like_tracks(self, rows, batch: int = 50, sleep: float = 2.0, progress=None, cancel_check=None) -> dict:
        return self._like_operation(rows, True, sleep, progress, cancel_check)

    def unlike_tracks(self, rows, batch: int = 50, sleep: float = 2.0, progress=None, cancel_check=None) -> dict:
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

        def _size_of(key: str) -> int:
            obj = song.get(key) if isinstance(song, dict) else None
            if not isinstance(obj, dict):
                return 0
            try:
                return max(0, int(obj.get("size") or 0))
            except (TypeError, ValueError):
                return 0

        def _available_qualities() -> list[dict]:
            from ..quality import make_quality

            size_std = _size_of("l") or _size_of("m")
            size_hq = _size_of("h") or _size_of("m")
            size_sq = _size_of("sq") or _size_of("hr")
            out: list[dict] = []
            if size_std > 0:
                out.append(make_quality("standard", size_std, False))
            if size_hq > 0:
                out.append(make_quality("hq", size_hq, vip))
            if size_sq > 0:
                out.append(make_quality("sq", size_sq, vip))
            return out

        requested = str(quality or "standard").strip().lower()
        if requested == "sq":
            candidates = [
                ("SQ", "lossless", "flac"),
                ("HQ", "exhigh", "mp3"),
                ("标准", "standard", "mp3"),
            ]
        elif requested == "hq":
            candidates = [
                ("HQ", "exhigh", "mp3"),
                ("HQ", "higher", "mp3"),
                ("标准", "standard", "mp3"),
            ]
        else:
            candidates = [("标准", "standard", "mp3")]
        available = _available_qualities()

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
                "requested_quality": requested,
                "encode_type": str(item.get("type") or enc or ""),
                "available_qualities": available,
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

    def lyrics_document(self, row: dict) -> dict:
        """一次取回 LRC 与 YRC 逐字歌词；部分歌曲没有 yrc，由调用方自动回落 LRC。"""
        sid = str(row.get("song_id") or "").strip()
        if not sid.isdigit():
            return {"lrc": "", "word": ""}
        try:
            data = self._weapi(
                "/api/song/lyric",
                {"id": int(sid), "lv": -1, "kv": -1, "tv": -1, "yv": 1, "rv": 1},
            )
            if not isinstance(data, dict) or not data:
                data = self._weapi("/api/song/lyric", {"id": int(sid), "lv": -1, "kv": -1, "tv": -1})
            lrc = data.get("lrc") if isinstance(data, dict) else {}
            yrc = data.get("yrc") if isinstance(data, dict) else {}
            return {
                "lrc": str((lrc or {}).get("lyric") or "") if isinstance(lrc, dict) else "",
                "word": str((yrc or {}).get("lyric") or "") if isinstance(yrc, dict) else "",
            }
        except Exception:
            return {"lrc": "", "word": ""}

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
        if not isinstance(song, dict):
            return {}
        ar = song.get("ar") or song.get("artists") or []
        names = []
        if isinstance(ar, list):
            for a in ar:
                if isinstance(a, dict) and str(a.get("name") or "").strip():
                    names.append(str(a.get("name")).strip())
        al = song.get("al") or song.get("album") or {}
        if not isinstance(al, dict):
            al = {}
        fee = 0
        try:
            fee = int(song.get("fee") or 0)
        except (TypeError, ValueError):
            fee = 0
        duration = 0
        for k in ("dt", "duration"):
            try:
                if int(song.get(k) or 0) > 0:
                    duration = int(song.get(k) or 0)
                    break
            except (TypeError, ValueError):
                pass
        return {
            "song_id": str(song.get("id") or ""),
            "mid": "",
            "song_type": 0,
            "歌名": str(song.get("name") or "未知歌曲"),
            "歌手": " / ".join(names) or "未知歌手",
            "专辑": str(al.get("name") or ""),
            "专辑id": str(al.get("id") or ""),
            "发行时间": format_release_time(song.get("publishTime") or al.get("publishTime") or ""),
            "duration_ms": duration,
            "vip": fee in (1, 4),
            "fee": fee,
            "sourcePlatform": "netease",
            "platformArtistId": str(artist_id or ""),
        }

    def _require_artist_login(self) -> None:
        if not self.has_session():
            raise ProviderError("还没有登录网易云音乐，请先扫码登录")

    def search_artists(self, name: str, limit: int = 5) -> list[dict]:
        q = str(name or "").strip()
        if not q:
            return []
        try:
            self._require_artist_login()
            data = self._weapi("/api/cloudsearch/pc", {
                "s": q, "type": 100, "limit": max(1, min(int(limit or 5), 10)),
                "offset": 0, "total": True,
            })
            result = data.get("result") or {}
            rows = []
            for a in list(result.get("artists") or [])[:limit]:
                if not isinstance(a, dict):
                    continue
                aid = str(a.get("id") or "").strip()
                if not aid:
                    continue
                pic = str(a.get("picUrl") or a.get("img1v1Url") or "").replace("http://", "https://")
                rows.append({
                    "platformArtistId": aid,
                    "platformArtistNumId": aid,
                    "name": str(a.get("name") or "").strip(),
                    "avatar": pic,
                    "area": "",
                    "fans": a.get("fansSize"),
                    "songCount": int(a.get("musicSize") or 0),
                    "albumCount": int(a.get("albumSize") or 0),
                    "aliases": list(a.get("alias") or a.get("alia") or []),
                    "sourcePlatform": "netease",
                })
            return rows
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(f"搜索网易云歌手失败：{e}") from e

    def artist_detail(self, artist_id: str) -> dict:
        aid = str(artist_id or "").strip()
        if not aid.isdigit():
            raise ProviderError("缺少有效的网易云歌手 ID")
        try:
            self._require_artist_login()
            data = self._weapi(f"/api/v1/artist/{aid}", {})
            a = data.get("artist") or {}
            if not isinstance(a, dict) or not a.get("id"):
                raise ProviderError("网易云没有找到这位歌手")
            hot = [self._artist_song_row(x, aid) for x in list(data.get("hotSongs") or []) if isinstance(x, dict)]
            pic = str(a.get("picUrl") or a.get("img1v1Url") or "").replace("http://", "https://")
            return {
                "sourcePlatform": "netease",
                "platformArtistId": aid,
                "platformArtistNumId": aid,
                "name": str(a.get("name") or "未知歌手").strip(),
                "avatar": pic,
                "area": str(a.get("area") or "").strip(),
                "fans": a.get("fansCount", a.get("fansSize")),
                "description": str(a.get("briefDesc") or "").strip(),
                "aliases": list(a.get("alias") or []),
                "foreignName": str(a.get("trans") or "").strip(),
                "tags": [str(x).strip() for x in list(a.get("tags") or []) if str(x).strip()],
                "songCount": int(a.get("musicSize") or 0),
                "albumCount": int(a.get("albumSize") or 0),
                "briefDesc": str(a.get("briefDesc") or "").strip(),
                "hotSongs": hot,
                "capabilities": self.artist_capabilities(),
            }
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(f"加载网易云歌手资料失败：{e}") from e

    def artist_songs(self, artist_id: str, page: int = 1, page_size: int = 30,
                     order: str = "hot") -> dict:
        aid = str(artist_id or "").strip()
        if not aid.isdigit():
            raise ProviderError("缺少有效的网易云歌手 ID")
        page = max(1, int(page or 1))
        size = max(1, min(int(page_size or 30), 60))
        try:
            self._require_artist_login()
            data = self._weapi("/api/v1/artist/songs", {
                "id": int(aid), "offset": (page - 1) * size, "limit": size,
                "order": "hot" if order != "time" else "time",
            })
            items = [self._artist_song_row(x, aid) for x in list(data.get("songs") or []) if isinstance(x, dict)]
            total = int(data.get("total") or 0)
            return {"sourcePlatform": "netease", "platformArtistId": aid, "items": items,
                    "total": total, "page": page, "pageSize": size,
                    "has_more": bool(items) and page * size < total}
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(f"加载网易云歌手歌曲失败：{e}") from e

    def artist_albums(self, artist_id: str, page: int = 1, page_size: int = 30) -> dict:
        aid = str(artist_id or "").strip()
        if not aid.isdigit():
            raise ProviderError("缺少有效的网易云歌手 ID")
        page = max(1, int(page or 1))
        size = max(1, min(int(page_size or 30), 60))
        try:
            self._require_artist_login()
            data = self._weapi(f"/api/artist/albums/{aid}", {
                "id": int(aid), "offset": (page - 1) * size, "limit": size,
            })
            items = []
            for a in list(data.get("hotAlbums") or []):
                if not isinstance(a, dict) or not a.get("id"):
                    continue
                items.append({
                    "platformAlbumId": str(a.get("id") or ""),
                    "name": str(a.get("name") or "未知专辑"),
                    "cover": str(a.get("picUrl") or "").replace("http://", "https://"),
                    "year": format_release_time(a.get("publishTime") or ""),
                    "trackCount": int(a.get("size") or 0),
                    "sourcePlatform": "netease",
                })
            total = int(data.get("artist", {}).get("albumSize") or len(items)) if isinstance(data.get("artist"), dict) else len(items)
            more = bool(data.get("more"))
            return {"sourcePlatform": "netease", "platformArtistId": aid, "items": items,
                    "total": total, "page": page, "pageSize": size,
                    "has_more": more or (bool(items) and page * size < total)}
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(f"加载网易云歌手专辑失败：{e}") from e

    def album_songs(self, album_id: str, page: int = 1, page_size: int = 50) -> dict:
        alid = str(album_id or "").strip()
        if not alid.isdigit():
            raise ProviderError("缺少有效的网易云专辑 ID")
        page = max(1, int(page or 1))
        size = max(1, min(int(page_size or 50), 80))
        try:
            self._require_artist_login()
            data = self._weapi(f"/api/v1/album/{alid}", {})
            songs = [self._artist_song_row(x) for x in list(data.get("songs") or []) if isinstance(x, dict)]
            start = (page - 1) * size
            items = songs[start:start + size]
            a = data.get("album") or {}
            album = {}
            if isinstance(a, dict) and a.get("id"):
                album = {
                    "platformAlbumId": alid,
                    "name": str(a.get("name") or ""),
                    "cover": str(a.get("picUrl") or "").replace("http://", "https://"),
                    "year": format_release_time(a.get("publishTime") or ""),
                    "sourcePlatform": "netease",
                }
            total = len(songs)
            return {"sourcePlatform": "netease", "platformAlbumId": alid, "album": album,
                    "items": items, "total": total, "page": page, "pageSize": size,
                    "has_more": bool(items) and page * size < total}
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(f"加载网易云专辑歌曲失败：{e}") from e
