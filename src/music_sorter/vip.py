"""平台会员状态解析（纯函数，可脱离网络做回归测试）。

原则与 Android 端 VipStatusParser 一致：
1. 只解析平台专门的会员接口/明确的会员标志，不把成长等级当作会员；
2. 返回 vip=True / False / None（未知）。未知时调用方保留上一次已知状态，
   网络失败、风控或字段变化都不误判成非会员。
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

_MIN_VALID_MS = 946684800000      # 2000-01-01
_MAX_VALID_MS = 4102444800000     # 2100-01-01
_BEIJING = timezone(timedelta(hours=8))


def empty_vip() -> dict:
    return {"vip": None, "tier": "", "expire_ms": 0}


def vip_payload(vip, tier: str = "", expire_ms: int = 0) -> dict:
    if vip is None:
        return empty_vip()
    return {"vip": bool(vip), "tier": str(tier or "") if vip else "", "expire_ms": int(expire_ms or 0) if vip else 0}


def _norm_key(key) -> str:
    return re.sub(r"[^a-z0-9]", "", str(key or "").lower())


def _norm_obj(obj: Any) -> Any:
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            nk = _norm_key(k)
            if nk and nk not in out:
                out[nk] = _norm_obj(v)
        return out
    if isinstance(obj, (list, tuple)):
        return [_norm_obj(v) for v in obj]
    return obj


def _as_dict(data: Any) -> dict:
    if data is None:
        return {}
    if isinstance(data, dict):
        return data
    for method_name in ("model_dump", "dict"):
        method = getattr(data, method_name, None)
        if callable(method):
            for kwargs in ({"by_alias": True}, {}):
                try:
                    raw = method(**kwargs)
                    if isinstance(raw, dict):
                        return raw
                except Exception:
                    continue
    return {}


def _vip_bool(value) -> bool | None:
    if value is None or isinstance(value, (dict, list, tuple)):
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return float(value) > 0
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("true", "1", "yes", "y"):
            return True
        if text in ("false", "0", "-1", "no", "n"):
            return False
    return None


def _parse_date_text(raw: str, end_of_day: bool) -> int | None:
    text = str(raw or "").strip()
    if not text:
        return None
    if re.fullmatch(r"\d{8}", text):
        try:
            dt = datetime.strptime(text, "%Y%m%d").replace(tzinfo=_BEIJING)
        except ValueError:
            return None
        ms = int(dt.timestamp() * 1000) + (86399999 if end_of_day else 0)
        return ms if _MIN_VALID_MS <= ms <= _MAX_VALID_MS else None
    text = text.replace("T", " ").replace("/", "-").replace(".", "-")
    if text.endswith("Z"):
        text = text[:-1].strip()
    text = re.sub(r"([+-]\d{2}:?\d{2})$", "", text).strip()
    text = re.sub(r"\.\d+$", "", text).strip()
    formats = []
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        formats = [("%Y-%m-%d", True)]
    elif re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", text):
        formats = [("%Y-%m-%d %H:%M:%S", False)]
    elif re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", text):
        formats = [("%Y-%m-%d %H:%M", False)]
    for fmt, add_day in formats:
        try:
            dt = datetime.strptime(text, fmt).replace(tzinfo=_BEIJING)
        except ValueError:
            continue
        ms = int(dt.timestamp() * 1000) + (86399999 if (end_of_day and add_day) else 0)
        return ms if _MIN_VALID_MS <= ms <= _MAX_VALID_MS else None
    return None


def parse_time_ms(raw, end_of_day: bool = True) -> int | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        value = float(raw)
        if value != value or value <= 0 or value in (float("inf"), float("-inf")):
            return None
        ivalue = int(value)
        if 19000101 <= ivalue <= 21001231:
            return _parse_date_text(str(ivalue), end_of_day)
        if ivalue < 100000000000:
            ivalue *= 1000
        return ivalue if _MIN_VALID_MS <= ivalue <= _MAX_VALID_MS else None
    text = str(raw).strip()
    if not text or text.lower() in ("0", "null", "none"):
        return None
    if re.fullmatch(r"\d+(?:\.0+)?", text):
        try:
            return parse_time_ms(int(float(text)), end_of_day)
        except (TypeError, ValueError):
            return None
    return _parse_date_text(text, end_of_day)


# ---------------------------------------------------------------------------
# QQ 音乐：VipLogin.VipLoginInter / vip_login_base 及历史字段
# ---------------------------------------------------------------------------
_QQ_ROOT_FLAGS = {
    "svip": ("svipend", "svipoverdate", "svipendtime"),
    "supervip": ("supervipend", "svipend", "svipendtime"),
    "supervipflag": ("supervipend", "svipend", "svipendtime"),
    "greenvipflag": ("greenvipend", "overdate"),
    "supergreenvipflag": ("supergreenvipend", "overdate"),
    "hugevipflag": ("hugevipend", "overdate"),
    "eightflag": ("eightend",),
    "twelveflag": ("twelveend",),
    "iseightpaypackage": ("eightend",),
    "istwelvepaypackage": ("twelveend",),
    "yeargreenvipflag": ("yearend", "overdate"),
    "yearhugevipflag": ("hugeyearend", "hugevipend", "hugevipendtime"),
    "ystar": ("ystarend", "starend"),
    "star": ("starend",),
}

_QQ_IDENTITY_FLAGS = {
    "vip": ("overdate", "vipend", "vipoverdate", "vipendtime"),
    "svip": ("svipend", "svipoverdate", "overdate"),
    "hugevip": ("hugevipend", "hugevipendtime", "overdate"),
    "hugevipflag": ("hugevipend", "hugevipendtime"),
    "lmflag": ("lmend", "lmflagend"),
    "supervip": ("supervipend", "svipend"),
    "supervipflag": ("supervipend", "svipend"),
    "issupervip": ("svipend",),
    "issvip": ("svipend",),
    "expvip": ("expvipend",),
    "groupvipflag": ("groupvipend",),
    "cploverflag": ("cploverend",),
    "greenvipflag": ("greenvipend", "overdate"),
    "isgreenvip": ("overdate", "vipend"),
    "supergreenvipflag": ("supergreenvipend", "overdate"),
    "issupergreenvip": ("supergreenvipend", "overdate"),
    "yeargreenvipflag": ("yearend", "overdate"),
    "yearhugevipflag": ("hugeyearend", "hugevipend", "hugevipendtime"),
    "yearflag": ("yearend", "overdate"),
    "hugeyearflag": ("hugeyearend", "hugevipend", "hugevipendtime"),
    "iseightpaypackage": ("eightend",),
    "eightflag": ("eightend",),
    "twelveflag": ("twelveend",),
    "istwelvepaypackage": ("twelveend",),
    "vipflag": ("overdate", "vipend"),
    "isvip": ("overdate", "vipend"),
    "viptype": ("overdate", "vipend"),
    "twelve": ("twelveend",),
    "childvip": (),
    "advipflag": (),
}
_QQ_SVIP_KEYS = {
    "svip", "supervip", "supervipflag", "issupervip", "issvip",
    "hugevip", "hugevipflag", "yearhugevipflag", "hugeyearflag",
    "supergreenvipflag", "issupergreenvip", "yeargreenvipflag", "ystar",
}


def _expiry_state(obj: dict, expiry_keys, now_ms: int) -> int:
    """0=没有可判断的到期时间；1=未过期；-1=已过期或日期非法。"""
    for key in expiry_keys or ():
        if key not in obj:
            continue
        raw = obj.get(key)
        if raw is None:
            continue
        text = str(raw).strip()
        if not text or text == "0" or text.lower() == "null":
            continue
        ms = parse_time_ms(raw, True)
        if ms is None:
            return -1
        return 1 if ms > now_ms else -1
    return 0


def _scan_qq_flags(obj: dict, specs: dict, now_ms: int, recognized: list[bool]) -> tuple[bool, str, int]:
    """返回 (是否有有效会员, 档位, 最晚到期毫秒)。"""
    active = False
    tier = ""
    expire_ms = 0
    for key, expiry_keys in specs.items():
        if key not in obj:
            continue
        raw = obj.get(key)
        flag = _vip_bool(raw)
        if flag is None:
            continue
        recognized[0] = True
        if not flag:
            continue
        state = _expiry_state(obj, expiry_keys, now_ms)
        if state < 0:
            continue
        active = True
        if key in _QQ_SVIP_KEYS:
            tier = "SVIP"
        elif not tier:
            tier = "VIP"
        for ek in expiry_keys or ():
            ms = parse_time_ms(obj.get(ek), True) if obj.get(ek) is not None else None
            if ms and ms > expire_ms:
                expire_ms = ms
    return active, tier, expire_ms


def parse_qq_vip_info(data, now_ms: int | None = None) -> dict:
    """解析 QQ 音乐会员信息（vip_login_base 或历史 GetUserInfo）。"""
    raw = _as_dict(data)
    if not raw:
        return empty_vip()
    root = _norm_obj(raw)
    now = int(now_ms or datetime.now(tz=_BEIJING).timestamp() * 1000)
    recognized = [False]
    best_tier = ""
    best_expire = 0

    def absorb(result: tuple[bool, str, int]) -> bool:
        nonlocal best_tier, best_expire
        active, tier, expire_ms = result
        if active:
            if tier == "SVIP" or not best_tier:
                best_tier = tier
            best_expire = max(best_expire, expire_ms)
        return active

    if absorb(_scan_qq_flags(root, _QQ_ROOT_FLAGS, now, recognized)):
        return vip_payload(True, best_tier, best_expire)
    for container in ("identity", "vipinfo", "userinfo", "account"):
        sub = root.get(container)
        if not isinstance(sub, dict):
            continue
        if absorb(_scan_qq_flags(sub, _QQ_ROOT_FLAGS, now, recognized)):
            return vip_payload(True, best_tier, best_expire)
        if absorb(_scan_qq_flags(sub, _QQ_IDENTITY_FLAGS, now, recognized)):
            return vip_payload(True, best_tier, best_expire)
    if absorb(_scan_qq_flags(root, _QQ_IDENTITY_FLAGS, now, recognized)):
        return vip_payload(True, best_tier, best_expire)
    if recognized[0]:
        return vip_payload(False)
    return empty_vip()


# ---------------------------------------------------------------------------
# 网易云音乐：/weapi/music-vip-membership/client/vip/info
# ---------------------------------------------------------------------------
_NETEASE_PRODUCTS = {"redplus": "黑胶SVIP", "associator": "黑胶VIP", "musicpackage": "音乐包"}


def _check_netease_product(product: dict, now_ms: int, recognized: list[bool]) -> tuple[bool, int]:
    exp_raw = None
    for key in ("expiretime", "expireat"):
        if key not in product:
            continue
        raw = product.get(key)
        if raw is None:
            continue
        text = str(raw).strip()
        if not text or text == "0":
            if exp_raw is None:
                exp_raw = raw
            continue
        exp_raw = raw
        break
    vip_code = 0
    for key in ("vipcode", "viptype"):
        if key in product:
            try:
                value = int(product.get(key) or 0)
            except (TypeError, ValueError):
                value = 0
            if value > 0:
                vip_code = value
    has_expire = exp_raw is not None
    has_code = vip_code > 0
    if has_expire or has_code:
        recognized[0] = True
    if exp_raw is not None:
        text = str(exp_raw).strip()
        if text and text != "0":
            ms = parse_time_ms(exp_raw, True)
            if ms is None:
                return False, 0
            return (ms > now_ms), (ms if ms > now_ms else 0)
    return has_code, 0


def parse_netease_vip_info(root_data, now_ms: int | None = None) -> dict:
    """解析网易云会员接口响应；任一产品未过期即会员，全过期即非会员，缺字段返回未知。"""
    raw_root = _as_dict(root_data)
    if not raw_root:
        return empty_vip()
    root = _norm_obj(raw_root)
    if "code" in root:
        try:
            code = int(root.get("code") or 0)
        except (TypeError, ValueError):
            code = -1
        if code not in (0, 200):
            return empty_vip()
    data = root.get("data")
    if not isinstance(data, dict):
        return empty_vip()
    now = int(now_ms or datetime.now(tz=_BEIJING).timestamp() * 1000)
    server_now = parse_time_ms(data.get("now"), False)
    if server_now and _MIN_VALID_MS <= server_now <= _MAX_VALID_MS:
        now = server_now

    recognized = [False]
    active_tier = ""
    active_expire = 0
    active_rank = 99

    def absorb_product(key: str, product: dict) -> bool:
        nonlocal active_tier, active_expire, active_rank
        ok, expire_ms = _check_netease_product(product, now, recognized)
        if not ok:
            return False
        rank = list(_NETEASE_PRODUCTS).index(key)
        if rank < active_rank:
            active_rank = rank
            active_tier = _NETEASE_PRODUCTS[key]
        active_expire = max(active_expire, expire_ms)
        return True

    for product_key in ("redplus", "associator", "musicpackage"):
        raw = data.get(product_key)
        if isinstance(raw, dict) and absorb_product(product_key, raw):
            pass
        elif isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict):
                    absorb_product(product_key, item)
    if active_tier:
        return vip_payload(True, active_tier, active_expire)

    if not recognized[0]:
        for alias in ("vipinfo", "membership"):
            sub = data.get(alias)
            if not isinstance(sub, dict):
                continue
            for product_key in ("redplus", "associator", "musicpackage"):
                obj = sub.get(product_key)
                if isinstance(obj, dict):
                    absorb_product(product_key, obj)
        if active_tier:
            return vip_payload(True, active_tier, active_expire)

    if not recognized[0]:
        for key in ("vip", "isvip", "viptype"):
            if key not in data:
                continue
            flag = _vip_bool(data.get(key))
            if flag is None:
                continue
            recognized[0] = True
            if flag:
                return vip_payload(True, "VIP", 0)

    if recognized[0]:
        return vip_payload(False)
    return empty_vip()