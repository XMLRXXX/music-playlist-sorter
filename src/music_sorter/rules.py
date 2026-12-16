from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

from .config import default_rules_dir, user_rules_dir

CATEGORY_ORDER = [
    "华语流行", "华语独立摇滚", "电子纯音乐", "网络热歌", "日系ACG",
    "phonk", "欧美流行", "古风", "粤语金曲", "K-POP", "喊麦",
]
CATEGORY_DESC = {
    "华语流行": "华语（国语/普通话）流行、抒情、OST、说唱等",
    "华语独立摇滚": "华语独立乐队、摇滚、民谣摇滚、说唱",
    "电子纯音乐": "电子、纯音乐、器乐、OST 纯音乐、remix/slowed 等（phonk 除外）",
    "网络热歌": "抖音/网络热歌、口水歌、网络翻唱",
    "日系ACG": "日语歌、动漫游戏 OST、J-Pop、ACG",
    "phonk": "phonk / drift phonk / 孟菲斯风格",
    "欧美流行": "欧美及其他外语（非日韩）流行、摇滚、电子",
    "古风": "古风、中国风、国风",
    "粤语金曲": "粤语流行、港乐经典",
    "K-POP": "韩语流行、韩国团体/歌手",
    "喊麦": "喊麦、DJ 炸街、硬曲",
}
UNKNOWN = "待定"


def has_kana(s: str) -> bool:
    return bool(re.search(r"[\u3040-\u30ff]", s))


def has_hangul(s: str) -> bool:
    return bool(re.search(r"[\uac00-\ud7af\u1100-\u11ff]", s))


def has_cyrillic(s: str) -> bool:
    return bool(re.search(r"[\u0400-\u04ff]", s))


def strip_paren(s: str) -> str:
    """去掉括号补充说明：'朝倉紀行 (あさくら のりゆき)' -> '朝倉紀行'。"""
    return re.sub(r"\s*[\(（].*?[\)）]\s*", "", s).strip()


class Rules:
    """共享分类规则。默认规则来自内置 resources，用户覆盖放 data_dir/rules。"""

    def __init__(self, rules_dir: Path | str | None = None, user_dir: Path | str | None = None):
        self.base_dir = Path(rules_dir) if rules_dir else default_rules_dir()
        self.user_dir = Path(user_dir) if user_dir else user_rules_dir()
        self.artist_map: dict[str, str] = {}
        self.overrides: list[tuple[str, str, str]] = []
        # 用户自己的逐曲覆盖优先级最高
        self._load_overrides(self.user_dir / "overrides.txt")
        self._load_overrides(self.base_dir / "overrides.txt")
        for directory in (self.user_dir, self.base_dir):
            for fn in ("artist_map.txt", "artist_map_supplement.txt"):
                self._load_artist_map(directory / fn)
        self.artist_map_norm: dict[str, str] = {}
        for k, v in self.artist_map.items():
            nk = strip_paren(k)
            if nk and nk not in self.artist_map_norm:
                self.artist_map_norm[nk] = v

    def _load_artist_map(self, path: Path) -> None:
        if not path.exists():
            return
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or "|" not in line:
                continue
            cat, names = line.split("|", 1)
            cat = cat.strip()
            for n in names.split(","):
                n = n.strip()
                if n and n not in self.artist_map:
                    self.artist_map[n] = cat  # 先出现者优先

    def _load_overrides(self, path: Path) -> None:
        if not path.exists():
            return
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.split("|")
            if len(parts) >= 3:
                self.overrides.append((parts[0].strip(), parts[1].strip(), parts[2].strip()))

    def _map_lookup(self, name: str | None) -> str | None:
        if not name:
            return None
        if name in self.artist_map:
            return self.artist_map[name]
        n = strip_paren(name)
        if n in self.artist_map:
            return self.artist_map[n]
        if n in self.artist_map_norm:
            return self.artist_map_norm[n]
        return None

    def classify(self, title: str, artist: str) -> str:
        title = (title or "").strip()
        artist = (artist or "").strip()

        # 1) 逐曲覆盖（最高优先级）
        for cat, t, a in self.overrides:
            if t == title and a == artist:
                return cat
        for cat, t, a in self.overrides:
            first = a.split(" / ")[0].strip()
            if t == title and first and first in artist:
                return cat
        for cat, t, a in self.overrides:
            if strip_paren(t) == strip_paren(title) and strip_paren(a) == strip_paren(artist):
                return cat

        # 2) 歌手映射（整串 -> 拆分后的单个歌手 -> 去括号）
        hit = self._map_lookup(artist)
        if hit:
            return hit
        for part in re.split(r"\s*[/、&]\s*", artist):
            hit = self._map_lookup(part.strip())
            if hit:
                return hit

        # 3) 标题关键词 / 文字系统启发式
        if re.search(r"phonk", title, re.I) and not has_hangul(title):
            return "phonk"
        if re.search(r"slowed|sped up|speed up|nightcore|remix|bass boosted|hardstyle|techno", title, re.I) and not has_hangul(title):
            return "电子纯音乐"
        if has_hangul(artist) or has_hangul(title):
            return "K-POP"
        if has_kana(artist) or has_kana(title):
            return "日系ACG"
        if has_cyrillic(artist) or has_cyrillic(title):
            return "电子纯音乐"
        return UNKNOWN

    def add_override(self, category: str, title: str, artist: str) -> None:
        """把人工确认的归属写入用户 overrides，并立即更新内存索引。"""
        category = (category or "").strip()
        title = (title or "").strip()
        artist = (artist or "").strip()
        if category not in CATEGORY_ORDER and category != UNKNOWN:
            raise ValueError(f"未知分类：{category}")
        if not title or not artist:
            raise ValueError("歌名和歌手不能为空")
        self.user_dir.mkdir(parents=True, exist_ok=True)
        path = self.user_dir / "overrides.txt"
        lines = []
        if path.exists():
            lines = [ln for ln in path.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
        # 同一歌名+歌手只保留最新一条
        new_line = f"{category}|{title}|{artist}"
        lines = [ln for ln in lines if not _same_override(ln, title, artist)]
        lines.append(new_line)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.overrides.insert(0, (category, title, artist))

    def counts(self, rows: Iterable[dict]) -> dict[str, int]:
        from collections import Counter
        c = Counter((r.get("分类") or "").strip() for r in rows)
        out = {cat: c.get(cat, 0) for cat in CATEGORY_ORDER if c.get(cat, 0)}
        if c.get(UNKNOWN):
            out[UNKNOWN] = c[UNKNOWN]
        return out


def _same_override(line: str, title: str, artist: str) -> bool:
    parts = line.split("|")
    return len(parts) >= 3 and parts[1].strip() == title and parts[2].strip() == artist


# ---------- v3 多标签规则 ----------
V3_DEFAULT_WEIGHTS = {
    "artist": 5.0,
    "title": 4.0,
    "album": 3.0,
    "weak": 1.5,
    "language_artist": 2.0,
    "language_title": 1.0,
    "year": 1.0,
    "negative": -10.0,
}

_LIST_KEYS = (
    "artists", "titles", "albums", "patterns", "weak",
    "negatives", "artist_script", "title_script",
)


def normalize_v3_rule(raw: dict) -> dict | None:
    if not isinstance(raw, dict):
        return None
    big = str(raw.get("big") or "").strip()
    small = str(raw.get("small") or "").strip()
    if not big or not small:
        return None
    rule = {
        "big": big,
        "small": small,
        "weight": float(raw.get("weight") or 1.0),
        "priority": int(raw.get("priority") or 0),
    }
    for key in _LIST_KEYS:
        vals = raw.get(key)
        if isinstance(vals, str):
            vals = [vals]
        rule[key] = [str(v).strip() for v in (vals or []) if str(v).strip()]
    years = raw.get("years")
    if isinstance(years, (list, tuple)) and len(years) == 2:
        try:
            rule["years"] = [int(years[0]), int(years[1])]
        except (TypeError, ValueError):
            pass
    return rule


def _read_v3_file(path: Path) -> dict:
    import json

    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def load_v3_rules(data_dir: Path | str | None = None) -> dict:
    """内置 v3 规则 + 用户 v3_user.json；用户规则排前、权重可覆盖。"""
    builtin_path = default_rules_dir() / "v3" / "rules.json"
    user_path = user_rules_dir(Path(data_dir) if data_dir else None) / "v3_user.json"
    builtin = _read_v3_file(builtin_path)
    user = _read_v3_file(user_path)
    weights = dict(V3_DEFAULT_WEIGHTS)
    for src in (builtin.get("weights"), user.get("weights")):
        if isinstance(src, dict):
            for k, v in src.items():
                if k in weights:
                    try:
                        weights[k] = float(v)
                    except (TypeError, ValueError):
                        pass
    # 未指定规则优先级时，按文件顺序递减，保证先出现者优先。
    def _parse(src: dict, user_layer: bool) -> list[dict]:
        out = []
        raw_rules = src.get("rules") or []
        if not isinstance(raw_rules, list):
            return out
        for idx, raw in enumerate(raw_rules):
            rule = normalize_v3_rule(raw)
            if rule is None:
                continue
            if not rule.get("priority"):
                rule["priority"] = (10000 if user_layer else 0) - idx
            elif user_layer:
                rule["priority"] += 10000
            out.append(rule)
        return out

    rules = _parse(user, True) + _parse(builtin, False)
    return {"version": 3, "weights": weights, "rules": rules}