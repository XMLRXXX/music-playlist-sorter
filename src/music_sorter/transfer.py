from __future__ import annotations

"""跨平台歌单搬家：官方链接导入后的缺失歌曲核对。

设计原则与 Android 0.5.24+ 保持一致：
- 不通过本软件逐首搜索/写入目标歌单，避免触发平台风控；
- 生成源歌单官方链接与「歌名 - 歌手」文本，由目标 App 官方导入；
- 本模块只读取目标歌单并比对，输出目标平台缺失的歌曲。
"""

import re
import time
import unicodedata
from pathlib import Path

from .storage import read_json, write_json

TRANSFER_PENDING_FILE = "playlist_transfer_pending.json"
TRANSFER_AUDIT_FILE = "playlist_transfer_last_audit.json"


def other_platform(platform: str) -> str:
    return "netease" if platform == "qq" else "qq"


def platform_name(platform: str) -> str:
    return "QQ 音乐" if platform == "qq" else "网易云音乐"


def _as_artist_text(value) -> str:
    if isinstance(value, (list, tuple)):
        return " / ".join(str(x).strip() for x in value if str(x).strip())
    return str(value or "")


def normalize_track(raw) -> dict:
    """统一歌曲行为 {title, artist}；支持「歌名|歌手」字符串和两端字段名。"""
    title = ""
    artist = ""
    if isinstance(raw, str):
        if "|" in raw:
            title, artist = raw.split("|", 1)
        else:
            title = raw
    elif isinstance(raw, dict):
        title = raw.get("title", raw.get("name", raw.get("歌名", "")))
        artist = raw.get("artist", raw.get("artists", raw.get("歌手", "")))
        artist = _as_artist_text(artist)
    title = str(title or "").strip()
    artist = str(artist or "").strip() or "未知歌手"
    return {"title": title, "artist": artist}


def parse_tracks(raw_tracks) -> list[dict]:
    out = []
    for raw in raw_tracks or []:
        t = normalize_track(raw)
        if t["title"]:
            out.append(t)
    return out


def track_text(tracks) -> str:
    return "\n".join(f"{t['title']} - {t['artist']}" for t in parse_tracks(tracks))


def track_key(track: dict) -> str:
    t = normalize_track(track)
    return f"{t['title']}|{t['artist']}"


def is_editable_playlist(playlist: dict) -> bool:
    """可搬家的源自建歌单：排除喜欢、收藏和 QQ 的 201 喜欢歌单。"""
    if not isinstance(playlist, dict):
        return False
    name = str(playlist.get("name") or "").strip()
    if not name:
        return False
    pid = str(playlist.get("id") or "")
    kind = str(playlist.get("kind") or "")
    if kind in ("liked", "subscribed"):
        return False
    if playlist.get("subscribed"):
        return False
    if int(playlist.get("special_type", playlist.get("specialType", 0)) or 0) == 5:
        return False
    if pid == "201":
        return False
    return True


def normalize_playlist(playlist: dict) -> dict:
    p = playlist if isinstance(playlist, dict) else {}
    sid = p.get("songlist_id", p.get("songlistId", ""))
    if sid is None or str(sid).strip() == "":
        sid = p.get("dirid", p.get("id", ""))
    count = p.get("track_count", p.get("count", 0))
    try:
        count = int(count or 0)
    except (TypeError, ValueError):
        count = 0
    return {
        "id": str(p.get("id") or ""),
        "songlist_id": "" if sid is None else str(sid),
        "dirid": "" if p.get("dirid") is None else str(p.get("dirid")),
        "name": str(p.get("name") or "未命名歌单"),
        "count": count,
        "kind": str(p.get("kind") or ""),
        "subscribed": bool(p.get("subscribed")),
        "special_type": int(p.get("special_type", p.get("specialType", 0)) or 0),
    }


def official_link(platform: str, playlist: dict, netease_uid: str = "") -> str:
    """生成官方歌单分享链接；ID 不是纯数字时返回空串，改走歌单文本导入。"""
    p = normalize_playlist(playlist)
    if platform == "qq":
        sid = p["songlist_id"] or p["id"]
        if not re.fullmatch(r"\d+", sid or ""):
            return ""
        return f"https://y.qq.com/n/ryqq/playlist/{sid}"
    if platform == "netease":
        pid = p["id"]
        if not re.fullmatch(r"\d+", pid or ""):
            return ""
        link = f"https://music.163.com/playlist?id={pid}"
        uid = str(netease_uid or "").strip()
        if uid:
            link += f"&userid={uid}"
        return link
    return ""


# ---------------- 匹配算法（与 Android app.js 保持一致） ----------------
_STRIP_PUNCT_RE = re.compile(r"[\s\u00a0·•・._\-—–'\"“”‘’!?！？,，。、/\\&＆:：~～+＋]+")
_TITLE_VERSION_RE = re.compile(
    r"(?:\s*[-—–]\s*|\s+)(live版?|现场版?|伴奏版?|纯音乐版?|remix|dj版?|重制版|完整版|版|ver\.?|version|feat\..*)$",
    re.IGNORECASE,
)
_ARTIST_SPLIT_RE = re.compile(r"[/、,&，；;]|\bfeat\.?(?=\s)", re.IGNORECASE)
_BRACKET_RE = re.compile(r"[（(【\[].*?[）)】\]]")
_BRACKET_INNER_RE = re.compile(r"[（(【\[]([^）)】\]]+)[）)】\]]")


def _nfkc(value) -> str:
    return unicodedata.normalize("NFKC", str(value if value is not None else ""))


def _strip_punct(value) -> str:
    return _STRIP_PUNCT_RE.sub("", str(value if value is not None else "").lower())


def title_norm(value) -> dict:
    raw = _nfkc(value)
    core_raw = _TITLE_VERSION_RE.sub(" ", _BRACKET_RE.sub(" ", raw))
    return {"full": _strip_punct(raw), "core": _strip_punct(core_raw)}


def artist_norm(value) -> dict:
    raw = _nfkc(value).lower()
    tokens: list[str] = []

    def add_tokens(text: str) -> None:
        for part in _ARTIST_SPLIT_RE.split(str(text or "")):
            n = _strip_punct(part)
            if n and n not in tokens:
                tokens.append(n)

    add_tokens(raw)
    add_tokens(_BRACKET_RE.sub(" ", raw))
    for inner in _BRACKET_INNER_RE.findall(raw):
        add_tokens(inner)
    return {"full": _strip_punct(raw), "tokens": tokens}


def lev_sim(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    n, m = len(a), len(b)
    prev = list(range(m + 1))
    cur = [0] * (m + 1)
    for i in range(1, n + 1):
        cur[0] = i
        ca = a[i - 1]
        for j in range(1, m + 1):
            cost = 0 if ca == b[j - 1] else 1
            cur[j] = min(cur[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost)
        prev, cur = cur, prev
    return 1.0 - prev[m] / max(n, m)


def _artist_matches(src_a: dict, tgt_a: dict) -> bool:
    wildcard = lambda x: not x or x in ("未知歌手", "未知艺人")  # noqa: E731
    if wildcard(src_a["full"]) or wildcard(tgt_a["full"]):
        return True
    if src_a["full"] in tgt_a["full"] or tgt_a["full"] in src_a["full"]:
        return True
    if lev_sim(src_a["full"], tgt_a["full"]) >= 0.62:
        return True
    for x in src_a["tokens"]:
        if len(x) < 2:
            continue
        for y in tgt_a["tokens"]:
            if len(y) < 2:
                continue
            if x in y or y in x or lev_sim(x, y) >= 0.75:
                return True
    return False


def _title_score(a: dict, b: dict) -> float:
    if a["full"] and a["full"] == b["full"]:
        return 1.0
    if a["core"] and a["core"] == b["core"]:
        return 0.98
    return max(lev_sim(a["full"], b["full"]), lev_sim(a["core"], b["core"]))


def diff_tracks(source_tracks, target_tracks) -> dict:
    """比对源歌单与目标歌单，返回 matched / missing / extraCount。"""
    src_rows = parse_tracks(source_tracks)
    tgt_rows = []
    for t in parse_tracks(target_tracks):
        tgt_rows.append({
            "title_raw": t["title"],
            "artist_raw": t["artist"],
            "title": title_norm(t["title"]),
            "artist": artist_norm(t["artist"]),
            "used": False,
        })
    missing: list[dict] = []
    matched = 0
    for src in src_rows:
        s_title = title_norm(src["title"])
        s_artist = artist_norm(src["artist"])
        best_idx = -1
        best_score = 0.0
        for i, tr in enumerate(tgt_rows):
            if tr["used"]:
                continue
            t_score = _title_score(s_title, tr["title"])
            if t_score < 0.82:
                continue
            if not _artist_matches(s_artist, tr["artist"]):
                continue
            score = t_score * 100.0
            if s_title["full"] == tr["title"]["full"]:
                score += 10
            if s_artist["full"] == tr["artist"]["full"]:
                score += 5
            if score > best_score:
                best_score = score
                best_idx = i
        if best_idx >= 0:
            tgt_rows[best_idx]["used"] = True
            matched += 1
        else:
            missing.append({"title": src["title"], "artist": src["artist"]})
    return {
        "sourceTotal": len(src_rows),
        "targetTotal": len(tgt_rows),
        "matched": matched,
        "missing": missing,
        "extraCount": sum(1 for t in tgt_rows if not t["used"]),
    }


# ---------------- 任务与核对结果持久化 ----------------
def normalize_task(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    src = str(raw.get("from") or "")
    if src not in ("qq", "netease"):
        return None
    to = str(raw.get("to") or "")
    if to not in ("qq", "netease"):
        to = other_platform(src)
    if to == src:
        return None
    tracks = parse_tracks(raw.get("tracks") or [])[:5000]
    if not tracks:
        return None
    try:
        created = int(raw.get("createdAt") or 0) or int(time.time() * 1000)
    except (TypeError, ValueError):
        created = int(time.time() * 1000)
    return {
        "version": 1,
        "id": str(raw.get("id") or f"tl_{created}"),
        "from": src,
        "to": to,
        "sourceId": str(raw.get("sourceId") or ""),
        "sourceSonglistId": str(raw.get("sourceSonglistId") or ""),
        "sourceName": str(raw.get("sourceName") or "未命名歌单"),
        "expectedCount": int(raw.get("expectedCount") or len(tracks)),
        "tracks": tracks,
        "link": str(raw.get("link") or ""),
        "baselineIds": [str(x) for x in (raw.get("baselineIds") or [])],
        "createdAt": created,
    }


def normalize_audit(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    src = str(raw.get("from") or "")
    if src not in ("qq", "netease"):
        return None
    to = str(raw.get("to") or "")
    if to not in ("qq", "netease"):
        to = other_platform(src)
    missing = parse_tracks(raw.get("missing") or [])[:5000]
    try:
        matched = int(raw.get("matched") or 0)
    except (TypeError, ValueError):
        matched = 0
    try:
        at = int(raw.get("at") or 0) or int(time.time() * 1000)
    except (TypeError, ValueError):
        at = int(time.time() * 1000)
    return {
        "version": 1,
        "from": src,
        "to": to,
        "sourceId": str(raw.get("sourceId") or ""),
        "sourceName": str(raw.get("sourceName") or "未命名歌单"),
        "targetId": str(raw.get("targetId") or ""),
        "targetName": str(raw.get("targetName") or "目标歌单"),
        "sourceTotal": int(raw.get("sourceTotal") or (len(missing) + matched)),
        "targetTotal": int(raw.get("targetTotal") or 0),
        "matched": matched,
        "missing": missing,
        "extraCount": int(raw.get("extraCount") or 0),
        "at": at,
    }


def make_task(source_platform: str, source_playlist: dict, source_tracks,
              target_platform: str | None = None, baseline_playlists=None,
              netease_uid: str = "") -> dict:
    """构造待核对任务；source_tracks 为源歌单完整曲目或空（需至少一首）。"""
    src = "qq" if source_platform == "qq" else "netease"
    to = target_platform if target_platform in ("qq", "netease") and target_platform != src else other_platform(src)
    pl = normalize_playlist(source_playlist)
    tracks = parse_tracks(source_tracks)
    baseline = []
    for p in baseline_playlists or []:
        np = normalize_playlist(p)
        if np["id"]:
            baseline.append(np["id"])
    created = int(time.time() * 1000)
    return normalize_task({
        "version": 1,
        "id": f"tl_{created}",
        "from": src,
        "to": to,
        "sourceId": pl["id"],
        "sourceSonglistId": pl["songlist_id"],
        "sourceName": pl["name"],
        "expectedCount": len(tracks) or pl["count"],
        "tracks": tracks,
        "link": official_link(src, pl, netease_uid=netease_uid if src == "netease" else ""),
        "baselineIds": baseline,
        "createdAt": created,
    })


def audit_transfer(task: dict, target_playlist: dict, target_tracks) -> dict:
    t = normalize_task(task)
    if not t:
        raise ValueError("待核对任务无效")
    target = normalize_playlist(target_playlist)
    diff = diff_tracks(t["tracks"], target_tracks)
    return normalize_audit({
        "version": 1,
        "from": t["from"],
        "to": t["to"],
        "sourceId": t["sourceId"],
        "sourceName": t["sourceName"],
        "targetId": target["id"],
        "targetName": target["name"],
        "sourceTotal": diff["sourceTotal"],
        "targetTotal": diff["targetTotal"],
        "matched": diff["matched"],
        "missing": diff["missing"],
        "extraCount": diff["extraCount"],
        "at": int(time.time() * 1000),
    })


def load_pending_task(data_dir: Path) -> dict | None:
    return normalize_task(read_json(Path(data_dir) / TRANSFER_PENDING_FILE, None))


def save_pending_task(data_dir: Path, task: dict) -> None:
    t = normalize_task(task)
    if not t:
        return
    write_json(Path(data_dir) / TRANSFER_PENDING_FILE, t)


def clear_pending_task(data_dir: Path) -> None:
    path = Path(data_dir) / TRANSFER_PENDING_FILE
    try:
        if path.exists():
            path.unlink()
    except OSError:
        pass


def load_last_audit(data_dir: Path) -> dict | None:
    return normalize_audit(read_json(Path(data_dir) / TRANSFER_AUDIT_FILE, None))


def save_last_audit(data_dir: Path, audit: dict) -> None:
    a = normalize_audit(audit)
    if a:
        write_json(Path(data_dir) / TRANSFER_AUDIT_FILE, a)