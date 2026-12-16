from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .storage import now_text, read_json, write_json
from .taxonomy import (
    UNCLASSIFIED_BIG, UNCLASSIFIED_SMALL, normalize_taxonomy, resolve_row_taxonomy,
    taxonomy_lookup,
)

TAG_SEP = "；"
MAX_TAGS = 3
SOURCE_RULE = "规则"
SOURCE_LLM = "LLM"
SOURCE_MANUAL = "手动"
SOURCE_MIGRATED = "迁移"


def label_path(big: str, small: str) -> str:
    return f"{big}/{small}"


def normalize_labels(labels, taxonomy: list[dict] | None = None,
                     limit: int = MAX_TAGS) -> list[tuple[str, str]]:
    """校验并去重标签；保持输入顺序（第一项为主分类），最多 limit 项。"""
    tax = normalize_taxonomy(taxonomy) if taxonomy is not None else None
    lookup = taxonomy_lookup(tax) if tax is not None else None
    out: list[tuple[str, str]] = []
    for item in labels or []:
        if isinstance(item, str):
            parsed = split_label_path(item, tax) if tax is not None else None
            if parsed is None:
                continue
            pair = parsed
        elif isinstance(item, (tuple, list)) and len(item) >= 2:
            pair = (str(item[0]).strip(), str(item[1]).strip())
            if lookup is not None:
                if pair[0] not in lookup or pair[1] not in lookup[pair[0]]:
                    continue
        elif isinstance(item, dict):
            pair = (str(item.get("big") or "").strip(), str(item.get("small") or "").strip())
            if lookup is not None and (pair[0] not in lookup or pair[1] not in lookup[pair[0]]):
                continue
        else:
            continue
        if not pair[0] or not pair[1] or pair in out:
            continue
        out.append(pair)
        if limit and len(out) >= limit:
            break
    return out


def split_label_path(text: str, taxonomy: list[dict] | None = None) -> tuple[str, str] | None:
    text = str(text or "").strip()
    if not text:
        return None
    if taxonomy is None:
        taxonomy = normalize_taxonomy(None)
    lookup = taxonomy_lookup(taxonomy)
    # 大类名本身可能含「/」（例如「其他 / 未分类」），按最长大类前缀匹配。
    for big in sorted(lookup.keys(), key=len, reverse=True):
        prefix = big + "/"
        if text.startswith(prefix):
            small = text[len(prefix):].strip()
            if small in lookup[big]:
                return big, small
            return None
    # 兼容带空格写法「大类 / 小类」
    for big in sorted(lookup.keys(), key=len, reverse=True):
        prefix = big + " / "
        if text.startswith(prefix):
            small = text[len(prefix):].strip()
            if small in lookup[big]:
                return big, small
            return None
    return None


def encode_labels(labels: list[tuple[str, str]]) -> str:
    seen: list[str] = []
    for big, small in labels:
        text = label_path(big, small)
        if text and text not in seen:
            seen.append(text)
    return TAG_SEP.join(seen[:MAX_TAGS])


def decode_labels(text: str, taxonomy: list[dict] | None = None) -> list[tuple[str, str]]:
    tax = normalize_taxonomy(taxonomy) if taxonomy is not None else normalize_taxonomy(None)
    out: list[tuple[str, str]] = []
    for part in str(text or "").replace(";", TAG_SEP).split(TAG_SEP):
        part = part.strip()
        if not part:
            continue
        pair = split_label_path(part, tax)
        if pair and pair not in out:
            out.append(pair)
        if len(out) >= MAX_TAGS:
            break
    return out


def row_labels(row: dict, taxonomy: list[dict] | None = None) -> list[tuple[str, str]]:
    """返回该行有效标签列表：第一项恒为主分类（大类/小类），最多 3 项。"""
    tax = normalize_taxonomy(taxonomy) if taxonomy is not None else normalize_taxonomy(None)
    lookup = taxonomy_lookup(tax)
    primary = (
        str(row.get("大类") or "").strip(),
        str(row.get("小类") or "").strip(),
    )
    primary_valid = primary[0] in lookup and primary[1] in lookup[primary[0]]
    parsed = decode_labels(str(row.get("小类标签") or ""), tax)
    if parsed:
        ordered: list[tuple[str, str]] = []
        if primary_valid:
            ordered.append(primary)
        for pair in parsed:
            if pair not in ordered:
                ordered.append(pair)
        if not ordered:
            ordered = parsed
        return ordered[:MAX_TAGS]
    if primary_valid:
        return [primary]
    fallback = resolve_row_taxonomy(row, tax)
    if fallback[0] in lookup and fallback[1] in lookup[fallback[0]]:
        return [fallback]
    return [(UNCLASSIFIED_BIG, UNCLASSIFIED_SMALL)]


def set_row_labels(row: dict, labels, taxonomy: list[dict] | None = None,
                   source: str = SOURCE_RULE, confidence: float | str | None = None,
                   review: bool = False, primary: tuple[str, str] | None = None,
                   legacy_category: str | None = None) -> dict:
    """按契约写入主分类、全部标签及元数据（第一项永远是主分类）。"""
    tax = normalize_taxonomy(taxonomy) if taxonomy is not None else normalize_taxonomy(None)
    lookup = taxonomy_lookup(tax)
    clean = normalize_labels(labels, tax)
    if primary is not None:
        p = (str(primary[0]).strip(), str(primary[1]).strip())
        if p in clean:
            clean = [p] + [x for x in clean if x != p]
    if not clean:
        clean = [(UNCLASSIFIED_BIG, UNCLASSIFIED_SMALL)]
    # 保证主分类是合法标签
    if clean[0][0] not in lookup or clean[0][1] not in lookup[clean[0][0]]:
        clean = normalize_labels([x for x in clean if x[0] in lookup and x[1] in lookup[x[0]]], tax)
        if not clean:
            clean = [(UNCLASSIFIED_BIG, UNCLASSIFIED_SMALL)]
    row["大类"], row["小类"] = clean[0]
    row["小类标签"] = encode_labels(clean)
    row["标签来源"] = source or SOURCE_RULE
    if confidence is None:
        row["标签置信度"] = ""
    elif isinstance(confidence, str):
        row["标签置信度"] = confidence.strip()
    else:
        try:
            row["标签置信度"] = f"{max(0.0, min(1.0, float(confidence))):.2f}"
        except (TypeError, ValueError):
            row["标签置信度"] = ""
    is_pending = clean[0] == (UNCLASSIFIED_BIG, UNCLASSIFIED_SMALL)
    row["待复核"] = "是" if (review or is_pending) else ""
    if legacy_category is not None:
        row["分类"] = legacy_category
    return row


def is_pending_review(row: dict) -> bool:
    if str(row.get("待复核") or "").strip() == "是":
        return True
    return str(row.get("小类") or "").strip() == UNCLASSIFIED_SMALL


def is_unclassified(row: dict, taxonomy: list[dict] | None = None) -> bool:
    """未分类：主分类在「其他 / 未分类」下，且没有其他有效分类标签。"""
    labels = row_labels(row, taxonomy)
    if not labels:
        return True
    if labels[0][0] != UNCLASSIFIED_BIG:
        return False
    return all(big == UNCLASSIFIED_BIG for big, _small in labels)


def label_counts(rows: list[dict], taxonomy: list[dict] | None = None) -> list[dict]:
    """按小类统计：总命中（含附加标签）与主分类数量、待复核数。"""
    tax = normalize_taxonomy(taxonomy) if taxonomy is not None else normalize_taxonomy(None)
    counts: dict[tuple[str, str], dict[str, int]] = {}
    for b in tax:
        for s in b["children"]:
            counts[(b["name"], s)] = {"total": 0, "primary": 0, "review": 0}
    for r in rows:
        pending = is_pending_review(r)
        labels = row_labels(r, tax)
        for pair in labels:
            if pair in counts:
                counts[pair]["total"] += 1
                if pending:
                    counts[pair]["review"] += 1
        if labels and labels[0] in counts:
            counts[labels[0]]["primary"] += 1
    out = []
    for b in tax:
        children = []
        for s in b["children"]:
            c = counts.get((b["name"], s), {"total": 0, "primary": 0, "review": 0})
            children.append({"small": s, "count": c["total"], "primary": c["primary"], "review": c["review"]})
        out.append({"big": b["name"], "total": sum(x["count"] for x in children), "children": children})
    return out


# ---------- 手动纠错持久化 ----------
def manual_key(platform: str, row: dict) -> str:
    sid = str(row.get("song_id") or "").strip()
    if sid:
        return f"{platform}:{sid}"
    mid = str(row.get("mid") or "").strip()
    if mid:
        return f"{platform}:{mid}"
    return f"{platform}:{(row.get('歌名') or '').strip()}|{(row.get('歌手') or '').strip()}"


def manual_labels_path(data_dir: Path | str) -> Path:
    root = Path(data_dir)
    return root / "rules" / "manual_labels.json"


def load_manual_labels(data_dir: Path | str) -> dict[str, dict]:
    path = manual_labels_path(data_dir)
    data = read_json(path, {}) or {}
    items = data.get("items") if isinstance(data, dict) else {}
    return items if isinstance(items, dict) else {}


def _save_manual_store(data_dir: Path | str, items: dict[str, dict]) -> None:
    path = manual_labels_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, {"version": 1, "items": items})


def save_manual_label(data_dir: Path | str, platform: str, row: dict,
                      labels, taxonomy: list[dict] | None = None,
                      primary: tuple[str, str] | None = None) -> dict:
    tax = normalize_taxonomy(taxonomy) if taxonomy is not None else normalize_taxonomy(None)
    clean = normalize_labels(labels, tax)
    if primary is not None:
        p = (str(primary[0]).strip(), str(primary[1]).strip())
        if p in clean:
            clean = [p] + [x for x in clean if x != p]
    if not clean:
        raise ValueError("请至少选择一个分类标签")
    items = load_manual_labels(data_dir)
    entry = {
        "labels": [label_path(b, s) for b, s in clean],
        "primary": label_path(*clean[0]),
        "updated_at": now_text(),
    }
    items[manual_key(platform, row)] = entry
    _save_manual_store(data_dir, items)
    return entry


def delete_manual_label(data_dir: Path | str, platform: str, row: dict) -> bool:
    items = load_manual_labels(data_dir)
    key = manual_key(platform, row)
    if key not in items:
        return False
    items.pop(key, None)
    _save_manual_store(data_dir, items)
    return True


def apply_manual_to_row(row: dict, data_dir: Path | str, platform: str,
                        taxonomy: list[dict] | None = None) -> bool:
    """若存在手动记录，整行替换为手动标签并返回 True。"""
    items = load_manual_labels(data_dir)
    entry = items.get(manual_key(platform, row))
    if not isinstance(entry, dict):
        return False
    tax = normalize_taxonomy(taxonomy) if taxonomy is not None else normalize_taxonomy(None)
    labels = normalize_labels(entry.get("labels") or [], tax)
    if not labels:
        return False
    primary = split_label_path(str(entry.get("primary") or ""), tax)
    if primary not in labels:
        primary = labels[0]
    set_row_labels(row, labels, tax, source=SOURCE_MANUAL, confidence="1.00",
                   review=False, primary=primary)
    return True