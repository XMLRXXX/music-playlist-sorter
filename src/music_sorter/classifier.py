from __future__ import annotations

import json
import os
import re
import urllib.request
from collections import Counter
from typing import Any

from .config import load_config
from .rules import CATEGORY_DESC, CATEGORY_ORDER, UNKNOWN, Rules
from .storage import CLASSIFIED_FIELDS, ensure_song_columns
from .taxonomy import apply_taxonomy, load_taxonomy, resolve_row_taxonomy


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
    """分类树改名/增删后，把已有行映射到新树（尽量保留仍有效的大类/小类）。"""
    for r in rows:
        big, small = resolve_row_taxonomy(r, taxonomy)
        r["大类"], r["小类"] = big, small
    return rows


def count_taxonomy(rows: list[dict]) -> list[dict]:
    """返回 [{big, total, children:[{small, count}]}]，按数量降序。"""
    big_map: dict[str, dict] = {}
    for r in rows:
        big = (r.get("大类") or "").strip()
        small = (r.get("小类") or "").strip()
        if not big:
            continue
        entry = big_map.setdefault(big, {"big": big, "total": 0, "small": {}})
        entry["total"] += 1
        if small:
            entry["small"][small] = entry["small"].get(small, 0) + 1
    out = []
    for entry in big_map.values():
        children = [{"small": k, "count": v} for k, v in sorted(entry["small"].items(), key=lambda kv: (-kv[1], kv[0]))]
        out.append({"big": entry["big"], "total": entry["total"], "children": children})
    out.sort(key=lambda e: (-e["total"], e["big"]))
    return out
