from __future__ import annotations

import json
import os
import re
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any

from .config import load_config
from .labels import (
    SOURCE_LLM, SOURCE_MANUAL, SOURCE_MIGRATED, SOURCE_RULE, apply_manual_to_row,
    is_pending_review, label_counts, normalize_labels, row_labels, set_row_labels,
    split_label_path,
)
from .rules import (
    CATEGORY_DESC, CATEGORY_ORDER, UNKNOWN, Rules, load_v3_rules,
)
from .storage import CLASSIFIED_FIELDS, ensure_song_columns
from .taxonomy import (
    PHONK_BIG, PHONK_SMALL, UNCLASSIFIED_BIG, UNCLASSIFIED_SMALL, apply_taxonomy,
    load_taxonomy, normalize_taxonomy, resolve_row_taxonomy, taxonomy_lookup,
)


def classify_rows(rows: list[dict], rules: Rules, use_llm: bool = False,
                  config: dict[str, Any] | None = None,
                  log=None) -> list[dict]:
    out = ensure_song_columns(rows)
    for r in out:
        r["分类"] = rules.classify(r.get("歌名", ""), r.get("歌手", ""))
    pending = [r for r in out if r.get("分类") == UNKNOWN]
    if use_llm and pending:
        if log:
            log(f"规则未命中 {len(pending)} 首，尝试用 LLM 兜底…")
        llm_classify(pending, config if config is not None else load_config(), log=log)
    return out


def count_categories(rows: list[dict]) -> dict[str, int]:
    c = Counter((r.get("分类") or "").strip() for r in rows)
    out = {cat: c.get(cat, 0) for cat in CATEGORY_ORDER if c.get(cat, 0)}
    if c.get(UNKNOWN):
        out[UNKNOWN] = c[UNKNOWN]
    return out


def _extract_json_array(text: str) -> list:
    text = re.sub(r"```json|```", "", text or "").strip()
    match = re.search(r"\[.*\]", text, re.S)
    if not match:
        return []
    try:
        arr = json.loads(match.group(0))
        return arr if isinstance(arr, list) else []
    except Exception:
        return []


def llm_classify(rows: list[dict], cfg: dict[str, Any], log=None) -> int:
    """给「待定」行用 OpenAI 兼容接口兜底；失败保持待定。"""
    llm = cfg.get("llm") or {}
    base = (llm.get("base_url") or "").rstrip("/")
    key = llm.get("api_key") or os.environ.get("MUSIC_SORTER_API_KEY", "") or os.environ.get("QQPL_API_KEY", "")
    model = llm.get("model") or ""
    if not base or not model:
        if log:
            log("未配置 llm.base_url / llm.model，跳过 LLM。")
        return 0
    url = base + "/chat/completions"
    cats = "、".join(CATEGORY_ORDER)
    desc = "\n".join(f"- {c}：{CATEGORY_DESC.get(c, '')}" for c in CATEGORY_ORDER)
    system = (
        "你是音乐分类助手。请把每首歌按「主风格」归入且只归入一个类别，不要解释。\n"
        f"可选类别：{cats}\n类别说明：\n{desc}\n"
        '只输出 JSON 数组，例如 [{"i":1,"cat":"华语流行"}]。'
    )
    done = 0
    batch = 20
    for start in range(0, len(rows), batch):
        chunk = rows[start:start + batch]
        lines = []
        for j, r in enumerate(chunk, 1):
            lines.append(f'{j}. {r.get("歌名", "")} — {r.get("歌手", "")} — 专辑：{r.get("专辑", "")}')
        payload = {
            "model": model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": "\n".join(lines)},
            ],
        }
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = "Bearer " + key
        try:
            req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers)
            with urllib.request.urlopen(req, timeout=90) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            text = data["choices"][0]["message"]["content"]
            for item in _extract_json_array(text):
                try:
                    idx = int(item.get("i")) - 1
                    cat = str(item.get("cat", "")).strip()
                    if 0 <= idx < len(chunk) and cat in CATEGORY_ORDER:
                        chunk[idx]["分类"] = cat
                        done += 1
                except Exception:
                    continue
        except Exception as e:
            if log:
                log(f"LLM 批处理失败（{start + 1}-{start + len(chunk)}）：{e}")
    return done


def prepare_classified_fields(rows: list[dict]) -> list[str]:
    if rows:
        fields = list(rows[0].keys())
        for f in CLASSIFIED_FIELDS:
            if f not in fields:
                fields.append(f)
        return fields
    return list(CLASSIFIED_FIELDS)

def classify_rows_v2(rows: list[dict], rules: Rules, taxonomy: list[dict] | None = None,
                     use_llm: bool = False, config: dict[str, Any] | None = None,
                     log=None) -> list[dict]:
    """2.0 两级分类：保留旧「分类」列，同时输出「大类 / 小类」。"""
    tax = taxonomy if taxonomy is not None else load_taxonomy()
    out = classify_rows(rows, rules, use_llm=use_llm, config=config, log=log)
    apply_taxonomy(out, tax)
    return out


def reapply_taxonomy_rows(rows: list[dict], taxonomy: list[dict]) -> list[dict]:
    """分类树改名/增删后，把已有行映射到新树；多标签只保留仍有效的标签。"""
    tax = normalize_taxonomy(taxonomy)
    lookup = taxonomy_lookup(tax)
    for r in rows:
        old_labels = row_labels(r, tax)
        valid = [p for p in old_labels if p[0] in lookup and p[1] in lookup[p[0]]]
        # 旧版「喊麦」记录优先显式迁移到 Phonk
        if (str(r.get("分类") or "").strip() == "喊麦"
                or str(r.get("小类") or "").strip() == "喊麦"):
            if PHONK_SMALL in lookup.get(PHONK_BIG, []):
                valid = [(PHONK_BIG, PHONK_SMALL)]
                r["标签来源"] = SOURCE_MIGRATED
        if not valid:
            big, small = resolve_row_taxonomy(r, tax)
            valid = [(big, small)] if big in lookup and small in lookup[big] else [(UNCLASSIFIED_BIG, UNCLASSIFIED_SMALL)]
        primary = valid[0]
        primary_from_old = (
            str(r.get("大类") or "").strip(),
            str(r.get("小类") or "").strip(),
        )
        # 分类树只是改名/删除不存在的标签时，不贸然重写来源和置信度
        source = str(r.get("标签来源") or "").strip() or SOURCE_MIGRATED
        confidence = str(r.get("标签置信度") or "").strip()
        review = is_pending_review(r)
        keep_clean = (
            [primary_from_old] + [p for p in old_labels if p != primary_from_old]
        )[:3]
        if not r.get("小类标签"):
            set_row_labels(r, old_labels, tax, source=source, confidence=confidence, review=review)
        else:
            set_row_labels(r, valid, tax, source=source, confidence=confidence, review=review)
    return rows


def count_taxonomy(rows: list[dict]) -> list[dict]:
    """返回 [{big, total, children:[{small, count, primary, review}]}]；total 为含附加标签命中数。"""
    counts = label_counts(rows)
    out = []
    for entry in counts:
        out.append({
            "big": entry["big"],
            "total": int(entry.get("total", 0) or 0),
            "children": [
                {
                    "small": c["small"],
                    "count": c["count"],
                    "primary": c.get("primary", 0),
                    "review": c.get("review", 0),
                }
                for c in entry["children"]
            ],
        })
    # 保持旧版可读排序：按 primary 总数降序；空分组仍保留在末尾
    out.sort(key=lambda e: (-sum(c.get("primary", c["count"]) for c in e["children"]), e["big"]))
    return out


# ---------- v3 多标签分类 ----------
def _script_of(text: str) -> str:
    s = text or ""
    if re.search(r"[\u3040-\u30ff]", s):
        return "kana"
    if re.search(r"[\uac00-\ud7af\u1100-\u11ff]", s):
        return "hangul"
    if re.search(r"[\u0400-\u04ff]", s):
        return "cyrillic"
    if re.search(r"[\u4e00-\u9fff]", s):
        return "cjk"
    if re.search(r"[A-Za-z]", s):
        return "latin"
    return "other"


def _artist_names(artist: str) -> list[str]:
    """用于歌手精确匹配的名字集合：整串、去括号、按常见分隔符拆出的各歌手。"""
    import re as _re

    text = (artist or "").strip()
    if not text:
        return []
    raw: list[str] = [text]

    def _strip(s: str) -> str:
        return _re.sub(r"\s*[\(（].*?[\)）]\s*", "", s).strip()

    for part in _re.split(r"\s*[/、&,，;；]\s*", text):
        part = part.strip()
        if not part:
            continue
        raw.append(part)
        stripped = _strip(part)
        if stripped and stripped != part:
            raw.append(stripped)
    stripped = _strip(text)
    if stripped and stripped != text:
        raw.append(stripped)
    # 去重并转小写
    out: list[str] = []
    seen = set()
    for n in raw:
        key = n.casefold()
        if key and key not in seen:
            seen.add(key)
            out.append(key)
    return out


def _year_of(row: dict) -> int | None:
    m = re.search(r"(19|20)\d{2}", str(row.get("发行时间") or ""))
    if not m:
        return None
    y = int(m.group(0))
    return y if 1900 <= y <= 2100 else None


def _compile(pattern: str):
    try:
        return re.compile(pattern, re.I)
    except Exception:
        return None


class V3Scorer:
    """按线索打分：歌手 +5、歌名/正则 +4、专辑 +3、弱线索 +1~2、否定词 -10。"""

    def __init__(self, rules_data: dict | None = None, taxonomy: list[dict] | None = None,
                 data_dir=None):
        self.data = rules_data if rules_data is not None else load_v3_rules(data_dir)
        self.weights = self.data.get("weights") or {}
        self.rules = self.data.get("rules") or []
        self.tax = normalize_taxonomy(taxonomy) if taxonomy is not None else normalize_taxonomy(None)
        self.order: dict[tuple[str, str], int] = {}
        idx = 0
        for b in self.tax:
            for s in b["children"]:
                self.order[(b["name"], s)] = idx
                idx += 1
        # 预编译正则与索引
        self.prio_by_key: dict[tuple[str, str], int] = {}
        self._indexed = []
        for rule in self.rules:
            key = (str(rule.get("big") or ""), str(rule.get("small") or ""))
            if key not in self.order:
                continue
            try:
                prio = int(rule.get("priority") or 0)
            except (TypeError, ValueError):
                prio = 0
            self.prio_by_key[key] = max(self.prio_by_key.get(key, -10**9), prio)
            self._indexed.append({
                "rule": rule,
                "key": key,
                "artists": [a.casefold() for a in (rule.get("artists") or []) if a],
                "titles": [t.casefold() for t in (rule.get("titles") or []) if t],
                "albums": [a.casefold() for a in (rule.get("albums") or []) if a],
                "patterns": [p for p in (_compile(x) for x in (rule.get("patterns") or [])) if p],
                "weak": [w.casefold() for w in (rule.get("weak") or []) if w],
                "negatives": [n.casefold() for n in (rule.get("negatives") or []) if n],
            })

    def _w(self, key: str, default: float) -> float:
        try:
            return float(self.weights.get(key, default))
        except (TypeError, ValueError):
            return default

    def score_row(self, row: dict) -> dict:
        title = str(row.get("歌名") or "").strip()
        artist = str(row.get("歌手") or "").strip()
        album = str(row.get("专辑") or "").strip()
        year = _year_of(row)
        t_cf, a_cf, al_cf = title.casefold(), artist.casefold(), album.casefold()
        names = set(_artist_names(artist))
        artist_script = _script_of(artist)
        title_script = _script_of(title)
        scores: dict[tuple[str, str], float] = {}
        for item in self._indexed:
            rule = item["rule"]
            key = item["key"]
            score = 0.0

            # 歌手精确匹配
            if item["artists"] and any(name in names for name in item["artists"]):
                score += self._w("artist", 5.0)
            # 歌名关键词 / 强正则（同一字段只计一次）
            title_hit = any(t in t_cf for t in item["titles"]) if item["titles"] else False
            if not title_hit and item["patterns"]:
                title_hit = any(p.search(title) for p in item["patterns"])
            if title_hit:
                score += self._w("title", 4.0)
            # 专辑关键词 / 正则
            album_hit = any(a in al_cf for a in item["albums"]) if item["albums"] else False
            if not album_hit and item["patterns"] and album:
                album_hit = any(p.search(album) for p in item["patterns"])
            if album_hit:
                score += self._w("album", 3.0)
            # 弱线索
            weak_hit = False
            if item["weak"]:
                hay = f"{t_cf} {al_cf}"
                weak_hit = any(w in hay for w in item["weak"])
                if weak_hit:
                    score += self._w("weak", 1.5)
            # 语言脚本弱线索
            if rule.get("artist_script") and artist_script in (rule.get("artist_script") or []):
                score += self._w("language_artist", 2.0)
            if rule.get("title_script") and title_script in (rule.get("title_script") or []):
                score += self._w("language_title", 1.0)
            # 年份范围
            years = rule.get("years")
            if year is not None and isinstance(years, (list, tuple)) and len(years) == 2:
                try:
                    if int(years[0]) <= year <= int(years[1]):
                        score += self._w("year", 1.0)
                except (TypeError, ValueError):
                    pass
            # 标签级否定词：该条规则一旦命中否定词，直接扣 10
            if item["negatives"]:
                neg_hay = f"{t_cf} {al_cf}"
                if any(n in neg_hay for n in item["negatives"]):
                    score += self._w("negative", -10.0)
            if score > 0 and score < 2.5:
                # 仍保留低分命中，用于置信度/附加标签判断；最终阈值在 choose 中统一处理
                pass
            try:
                score *= float(rule.get("weight") or 1.0)
            except (TypeError, ValueError):
                pass
            if score:
                scores[key] = scores.get(key, 0.0) + score
        # 过滤掉被否定词压到 0 以下的标签
        clean = {k: v for k, v in scores.items() if v > 0}
        ranked = sorted(clean.items(), key=lambda kv: (-kv[1], -self.prio_by_key.get(kv[0], 0),
                                                       self.order.get(kv[0], 9999)))
        return {"ranked": ranked, "scores": clean}

    def classify(self, row: dict) -> dict:
        scored = self.score_row(row)
        ranked = [(key, score) for key, score in scored["ranked"] if score >= 2.5]
        top_score = ranked[0][1] if ranked else 0.0
        second_score = ranked[1][1] if len(ranked) > 1 else 0.0
        if ranked:
            labels = [key for key, _ in ranked[:3]]
            # 若最高分标签因某种原因不存在，退回待定
            confidence = max(0.0, min(1.0, top_score / 8.0))
            if len(ranked) > 1 and (top_score - second_score) < 1.5:
                confidence = max(0.0, confidence - 0.15)
            review = confidence < 0.55
            return {
                "labels": labels,
                "scores": [s for _, s in ranked[:3]],
                "confidence": confidence,
                "review": review,
                "pending": False,
            }
        # 规则未命中：尝试语言弱兜底（日韩），否则待定
        title = str(row.get("歌名") or "")
        artist = str(row.get("歌手") or "")
        ts, as_ = _script_of(title), _script_of(artist)
        if (as_ in ("kana", "hangul") or ts in ("kana", "hangul")):
            key = ("流行 Pop", "日韩流行")
            if key in self.order:
                return {
                    "labels": [key], "scores": [2.0], "confidence": 0.30,
                    "review": True, "pending": False,
                }
        return {
            "labels": [(UNCLASSIFIED_BIG, UNCLASSIFIED_SMALL)],
            "scores": [0.0], "confidence": 0.0, "review": True, "pending": True,
        }


def _legacy_category_for_row(row: dict, rules: Rules) -> str:
    old = str(row.get("分类") or "").strip()
    if old:
        return old
    return rules.classify(row.get("歌名", ""), row.get("歌手", ""))


def classify_rows_v3(rows: list[dict], taxonomy: list[dict] | None = None,
                     rules: Rules | None = None, data_dir=None, platform: str = "qq",
                     use_llm: bool = False, config: dict[str, Any] | None = None,
                     log=None, rules_data: dict | None = None) -> list[dict]:
    """v3 规则分类：多标签、置信度、手动优先、可选 LLM 低置信度兜底。"""
    tax = normalize_taxonomy(taxonomy) if taxonomy is not None else load_taxonomy(data_dir)
    legacy_rules = rules or Rules(user_dir=(Path(data_dir) / "rules") if data_dir else None)
    scorer = V3Scorer(rules_data=rules_data, taxonomy=tax, data_dir=data_dir)
    out = ensure_song_columns(rows)
    for r in out:
        r["分类"] = _legacy_category_for_row(r, legacy_rules)
        # 手动标签最高优先级：整行替换
        if data_dir is not None and apply_manual_to_row(r, data_dir, platform, tax):
            continue
        result = scorer.classify(r)
        labels = result["labels"]
        labels = normalize_labels(labels, tax) or [(UNCLASSIFIED_BIG, UNCLASSIFIED_SMALL)]
        set_row_labels(
            r, labels, tax, source=SOURCE_RULE,
            confidence=result["confidence"], review=result["review"],
        )
    if use_llm:
        pending_rows = [r for r in out
                        if str(r.get("标签来源") or "") == SOURCE_RULE
                        and (is_pending_review(r) or _conf_value(r) < 0.55)]
        if pending_rows:
            cfg = config if config is not None else load_config(data_dir)
            llm_classify_v3(pending_rows, tax, cfg, log=log)
    return out


def _conf_value(row: dict) -> float:
    try:
        return float(str(row.get("标签置信度") or "0").strip() or 0)
    except (TypeError, ValueError):
        return 0.0


def _extract_json_array_v3(text: str) -> list:
    text = re.sub(r"```json|```", "", text or "").strip()
    match = re.search(r"\[.*\]", text, re.S)
    if not match:
        return []
    try:
        arr = json.loads(match.group(0))
        return arr if isinstance(arr, list) else []
    except Exception:
        return []


def llm_classify_v3(rows: list[dict], taxonomy: list[dict], cfg: dict[str, Any], log=None) -> int:
    """对规则低置信度行调用 OpenAI 兼容接口；返回严格 JSON 的 labels/primary/confidence。"""
    llm = (cfg or {}).get("llm") or {}
    base = (llm.get("base_url") or "").rstrip("/")
    key = llm.get("api_key") or os.environ.get("MUSIC_SORTER_API_KEY", "") or os.environ.get("QQPL_API_KEY", "")
    model = llm.get("model") or ""
    if not base or not model or not rows:
        if log:
            log("未配置 llm.base_url / llm.model，跳过 LLM v3 兜底。")
        return 0
    tax = normalize_taxonomy(taxonomy)
    lookup = taxonomy_lookup(tax)
    all_paths = [f"{b}/{s}" for b, children in lookup.items() for s in children if s != UNCLASSIFIED_SMALL]
    system = (
        "你是音乐分类助手。根据歌名、歌手、专辑、发行时间给出 1-3 个风格标签。\n"
        "只能从以下标签中选择，不要编造：\n" + "、".join(all_paths) + "\n"
        '只输出 JSON 数组：[{"i":1,"labels":["大类/小类"],"primary":"大类/小类","confidence":0.8}]。'
    )
    done = 0
    batch = 20
    for start in range(0, len(rows), batch):
        chunk = rows[start:start + batch]
        lines = [
            f'{j}. {r.get("歌名", "")} — {r.get("歌手", "")} — 专辑：{r.get("专辑", "")} — 发行：{r.get("发行时间", "")}'
            for j, r in enumerate(chunk, 1)
        ]
        payload = {
            "model": model, "temperature": 0,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": "\n".join(lines)}],
        }
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = "Bearer " + key
        try:
            req = urllib.request.Request(url=base + "/chat/completions",
                                         data=json.dumps(payload).encode("utf-8"), headers=headers)
            with urllib.request.urlopen(req, timeout=90) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            text = data["choices"][0]["message"]["content"]
            for item in _extract_json_array_v3(text):
                try:
                    idx = int(item.get("i")) - 1
                    if not (0 <= idx < len(chunk)):
                        continue
                    row = chunk[idx]
                    if str(row.get("标签来源") or "") == SOURCE_MANUAL:
                        continue
                    labels = normalize_labels(item.get("labels") or [], tax)
                    if not labels:
                        continue
                    primary = split_label_path(str(item.get("primary") or ""), tax)
                    if primary not in labels:
                        primary = labels[0]
                    try:
                        conf = float(item.get("confidence", 0.7))
                    except (TypeError, ValueError):
                        conf = 0.7
                    conf = max(0.0, min(1.0, conf))
                    set_row_labels(row, labels, tax, source=SOURCE_LLM, confidence=conf,
                                   review=conf < 0.55, primary=primary)
                    done += 1
                except Exception:
                    continue
        except Exception as e:
            if log:
                log(f"LLM v3 批处理失败（{start + 1}-{start + len(chunk)}）：{e}")
    return done


def migrate_rows_to_v3(rows: list[dict], taxonomy: list[dict] | None = None,
                       data_dir=None, platform: str = "qq") -> tuple[list[dict], int]:
    """旧 CSV 补列：喊麦迁移到 Phonk；保留旧「分类」列；幂等。返回 (rows, migrated_count)。"""
    tax = normalize_taxonomy(taxonomy) if taxonomy is not None else load_taxonomy(data_dir)
    lookup = taxonomy_lookup(tax)
    out = ensure_song_columns(rows)
    migrated = 0
    for r in out:
        tags_text = str(r.get("小类标签") or "").strip()
        legacy = str(r.get("分类") or "").strip()
        small = str(r.get("小类") or "").strip()
        needs_hanmai = (small == "喊麦") or (legacy == "喊麦" and not tags_text)
        if needs_hanmai and PHONK_SMALL in lookup.get(PHONK_BIG, []):
            set_row_labels(r, [(PHONK_BIG, PHONK_SMALL)], tax, source=SOURCE_MIGRATED,
                           confidence="0.80", review=False)
            migrated += 1
            continue
        if data_dir is not None and apply_manual_to_row(r, data_dir, platform, tax):
            continue
        if tags_text:
            # 补来源/置信度（不覆盖已有值）
            if not str(r.get("标签来源") or "").strip():
                r["标签来源"] = SOURCE_MIGRATED
            if not str(r.get("待复核") or "").strip() and is_pending_review(r):
                r["待复核"] = "是"
            continue
        labels = row_labels(r, tax)
        if not labels:
            labels = [(UNCLASSIFIED_BIG, UNCLASSIFIED_SMALL)]
        review = is_pending_review(r) or labels[0] == (UNCLASSIFIED_BIG, UNCLASSIFIED_SMALL)
        set_row_labels(r, labels, tax, source=SOURCE_MIGRATED, confidence="",
                       review=review)
    return out, migrated
