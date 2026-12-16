"""音质档位与文件大小展示的统一工具。"""
from __future__ import annotations

QUALITY_LABELS = {"standard": "标准", "hq": "HQ", "sq": "SQ"}
QUALITY_DESCS = {"standard": "标准品质", "hq": "高品质", "sq": "无损品质"}
QUALITY_RANK = {"standard": 0, "hq": 1, "sq": 2}


def normalize_quality(mode) -> str:
    """把配置/接口传入的音质统一成 standard / hq / sq。"""
    text = str(mode or "").strip().lower()
    if text in ("sq", "lossless", "flac", "hires"):
        return "sq"
    if text in ("hq", "high", "exhigh", "higher", "320", "320k"):
        return "hq"
    return "standard"


def make_quality(mode: str, size_bytes=0, vip: bool = False) -> dict:
    mode = normalize_quality(mode)
    try:
        size = max(0, int(size_bytes or 0))
    except (TypeError, ValueError):
        size = 0
    return {
        "mode": mode,
        "label": QUALITY_LABELS[mode],
        "desc": QUALITY_DESCS[mode],
        "size_bytes": size,
        "vip": bool(vip),
    }


def normalize_available_qualities(raw) -> list[dict]:
    """清洗 provider 返回的档位列表：去重、按 标准/HQ/SQ 排序、补全展示字段。"""
    out: dict[str, dict] = {}
    for item in raw or []:
        if not isinstance(item, dict):
            continue
        mode = normalize_quality(item.get("mode") or item.get("quality_level") or item.get("label"))
        size = item.get("size_bytes") or item.get("size") or 0
        try:
            size = max(0, int(size))
        except (TypeError, ValueError):
            size = 0
        merged = make_quality(mode, size, bool(item.get("vip")))
        if item.get("label"):
            merged["label"] = str(item.get("label"))
        if item.get("desc"):
            merged["desc"] = str(item.get("desc"))
        prev = out.get(mode)
        if prev is None or merged["size_bytes"] > prev.get("size_bytes", 0):
            out[mode] = merged
    return [out[k] for k in sorted(out, key=lambda m: QUALITY_RANK.get(m, 0))]


def format_quality_size(size_bytes) -> str:
    try:
        size = int(size_bytes or 0)
    except (TypeError, ValueError):
        size = 0
    if size <= 0:
        return ""
    mb = size / (1024.0 * 1024.0)
    if mb >= 1:
        return f"{mb:.1f}M"
    kb = size / 1024.0
    return f"{max(1, int(round(kb)))} KB"
