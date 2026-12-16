from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

from .config import app_data_dir, load_config, save_config

UNCLASSIFIED_BIG = "其他 / 未分类"
UNCLASSIFIED_SMALL = "待定"

TAXONOMY_VERSION = 3
LEGACY_RAP_SMALL = "喊麦"
ALTERNATIVE_RAP_SMALL = "另类 / 地下说唱"
ALTERNATIVE_RAP_BIG = "说唱与 R&B"
PHONK_BIG, PHONK_SMALL = "电子 Electronic", "Phonk 与 Drift"

# v2 默认树快照：仅用于识别老默认数据并自动无损升级到 v3。
LEGACY_DEFAULT_TAXONOMY_V2 = [
    {"name": "流行 Pop", "children": ["华语流行", "欧美流行", "日韩流行", "网络热歌", "独立流行"]},
    {"name": "摇滚 Rock", "children": ["华语摇滚与独立", "欧美摇滚", "金属与朋克"]},
    {"name": "民谣 Folk", "children": ["华语民谣", "欧美民谣", "城市民谣"]},
    {"name": "电子 Electronic", "children": ["电子舞曲", "Phonk 与 Drift", "Remix 与 Slowed", "氛围电子"]},
    {"name": "说唱与 R&B", "children": ["华语说唱", "欧美说唱", "Trap 与旋律说唱", "喊麦", "R&B 与 Soul"]},
    {"name": "纯音乐与古典", "children": ["钢琴与器乐", "影视与游戏 OST", "古典音乐", "轻音乐"]},
    {"name": "国风与民族", "children": ["古风", "国风流行", "民族与传统", "戏曲"]},
    {"name": "爵士与蓝调", "children": ["爵士 Jazz", "蓝调 Blues", "Bossa Nova 与融合"]},
    {"name": UNCLASSIFIED_BIG, "children": ["其他风格", UNCLASSIFIED_SMALL]},
]

DEFAULT_TAXONOMY = [
    {"name": "流行 Pop", "children": ["华语流行", "欧美流行", "日韩流行", "网络热歌", "独立流行"]},
    {"name": "摇滚 Rock", "children": ["华语摇滚与独立", "欧美摇滚", "金属与朋克"]},
    {"name": "民谣 Folk", "children": ["华语民谣", "欧美民谣", "城市民谣"]},
    {"name": "电子 Electronic", "children": ["电子舞曲", "Phonk 与 Drift", "Remix 与 Slowed", "氛围电子"]},
    {"name": "说唱与 R&B", "children": ["华语说唱", "欧美说唱", "Trap 与旋律说唱", "另类 / 地下说唱", "R&B 与 Soul"]},
    {"name": "纯音乐与古典", "children": ["钢琴与器乐", "影视与游戏 OST", "古典音乐", "轻音乐"]},
    {"name": "国风与民族", "children": ["古风", "国风流行", "民族与传统", "戏曲"]},
    {"name": "爵士与蓝调", "children": ["爵士 Jazz", "蓝调 Blues", "Bossa Nova 与融合"]},
    {"name": UNCLASSIFIED_BIG, "children": ["其他风格", UNCLASSIFIED_SMALL]},
]

LEGACY_MAP: dict[str, tuple[str, str]] = {
    "华语流行": ("流行 Pop", "华语流行"),
    "欧美流行": ("流行 Pop", "欧美流行"),
    "日系ACG": ("流行 Pop", "日韩流行"),
    "K-POP": ("流行 Pop", "日韩流行"),
    "网络热歌": ("流行 Pop", "网络热歌"),
    "华语独立摇滚": ("摇滚 Rock", "华语摇滚与独立"),
    "电子纯音乐": ("电子 Electronic", "电子舞曲"),
    "phonk": ("电子 Electronic", "Phonk 与 Drift"),
    "喊麦": ("电子 Electronic", "Phonk 与 Drift"),
    "古风": ("国风与民族", "古风"),
    "粤语金曲": ("流行 Pop", "华语流行"),
    "待定": (UNCLASSIFIED_BIG, UNCLASSIFIED_SMALL),
}

TIME_PERIODS = [
    ("2020s", "2020 至今", 2020, None),
    ("2010s", "2010–2019", 2010, 2019),
    ("2000s", "2000–2009", 2000, 2009),
    ("1990s", "1990–1999", 1990, 1999),
    ("1980s", "1980–1989", 1980, 1989),
    ("earlier", "更早", None, 1989),
    ("unknown", "时间未知", None, None),
]
PERIOD_LABELS = {key: label for key, label, _, _ in TIME_PERIODS}


def default_taxonomy() -> list[dict]:
    return copy.deepcopy(DEFAULT_TAXONOMY)


def taxonomy_path(data_dir: Path | str | None = None) -> Path:
    root = Path(data_dir) if data_dir else app_data_dir()
    root.mkdir(parents=True, exist_ok=True)
    return root / "taxonomy.json"


def normalize_taxonomy(taxonomy: list[dict] | None) -> list[dict]:
    out: list[dict] = []
    seen_big: set[str] = set()
    if not isinstance(taxonomy, list):
        return default_taxonomy()
    for raw in taxonomy:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip()
        if not name or name in seen_big:
            continue
        seen_big.add(name)
        children: list[str] = []
        for c in raw.get("children") or []:
            cname = str(c or "").strip()
            if cname and cname not in children:
                children.append(cname)
        out.append({"name": name, "children": children})
    # 确保「未分类/待定」兜底分组始终存在
    other = next((b for b in out if b["name"] == UNCLASSIFIED_BIG), None)
    if other is None:
        other = {"name": UNCLASSIFIED_BIG, "children": ["其他风格", UNCLASSIFIED_SMALL]}
        out.append(other)
    if UNCLASSIFIED_SMALL not in other["children"]:
        other["children"].append(UNCLASSIFIED_SMALL)
    return out or default_taxonomy()


def _mark_version(data_dir: Path | str | None) -> None:
    try:
        root = Path(data_dir) if data_dir else app_data_dir()
        cfg = load_config(root)
        if cfg.get("taxonomy_version") != TAXONOMY_VERSION:
            cfg["taxonomy_version"] = TAXONOMY_VERSION
            save_config(cfg, root)
    except Exception:
        pass


def _backup_taxonomy(path: Path) -> None:
    backup = path.with_name("taxonomy.v2.backup.json")
    if path.exists() and not backup.exists():
        try:
            shutil.copy2(path, backup)
        except Exception:
            pass


def taxonomy_needs_v3_sync(taxonomy: list[dict] | None = None, data_dir: Path | str | None = None) -> bool:
    """自定义树里仍存在已下线的「喊麦」小类时返回 True。"""
    tax = normalize_taxonomy(taxonomy) if taxonomy is not None else load_taxonomy(data_dir)
    return any(LEGACY_RAP_SMALL in b.get("children", []) for b in tax)


def sync_taxonomy_v3(taxonomy: list[dict] | None = None) -> list[dict]:
    """把任意旧树升级到 v3：删除喊麦、在说唱与 R&B 补入另类/地下说唱。"""
    tax = normalize_taxonomy(copy.deepcopy(taxonomy) if taxonomy is not None else default_taxonomy())
    for b in tax:
        if LEGACY_RAP_SMALL in b["children"]:
            b["children"].remove(LEGACY_RAP_SMALL)
    target = next((b for b in tax if b["name"] == ALTERNATIVE_RAP_BIG), None)
    if target is None:
        target = next((b for b in tax if "说唱" in b["name"]), None)
    if target is None:
        target = {"name": ALTERNATIVE_RAP_BIG, "children": [ALTERNATIVE_RAP_SMALL]}
        tax.append(target)
    elif ALTERNATIVE_RAP_SMALL not in target["children"]:
        target["children"].append(ALTERNATIVE_RAP_SMALL)
    return normalize_taxonomy(tax)


def load_taxonomy(data_dir: Path | str | None = None) -> list[dict]:
    path = taxonomy_path(data_dir)
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            clean = normalize_taxonomy(raw)
            # 老 v2 默认树：自动备份并升级，用户无感。
            if clean == normalize_taxonomy(LEGACY_DEFAULT_TAXONOMY_V2):
                _backup_taxonomy(path)
                upgraded = default_taxonomy()
                path.write_text(json.dumps(upgraded, ensure_ascii=False, indent=2), encoding="utf-8")
                _mark_version(data_dir)
                return upgraded
            return clean
        except Exception:
            pass
    _mark_version(data_dir)
    return default_taxonomy()


def save_taxonomy(taxonomy: list[dict], data_dir: Path | str | None = None) -> list[dict]:
    clean = normalize_taxonomy(taxonomy)
    path = taxonomy_path(data_dir)
    path.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    _mark_version(data_dir)
    return clean


def save_synced_taxonomy_v3(taxonomy: list[dict] | None, data_dir: Path | str | None = None) -> list[dict]:
    path = taxonomy_path(data_dir)
    _backup_taxonomy(path)
    base = taxonomy if taxonomy is not None else load_taxonomy(data_dir)
    # 若仍是旧默认树，直接采用最新默认树（含顺序与命名）
    if normalize_taxonomy(base) == normalize_taxonomy(LEGACY_DEFAULT_TAXONOMY_V2):
        clean = default_taxonomy()
    else:
        clean = sync_taxonomy_v3(base)
    return save_taxonomy(clean, data_dir)


def taxonomy_lookup(taxonomy: list[dict] | None = None) -> dict[str, list[str]]:
    tax = normalize_taxonomy(taxonomy) if taxonomy is not None else default_taxonomy()
    return {b["name"]: list(b.get("children") or []) for b in tax}


def map_legacy_to_taxonomy(legacy: str, taxonomy: list[dict] | None = None) -> tuple[str, str]:
    tax = normalize_taxonomy(taxonomy) if taxonomy is not None else default_taxonomy()
    lookup = {b["name"]: list(b.get("children") or []) for b in tax}
    legacy = (legacy or "").strip()
    big, small = LEGACY_MAP.get(legacy, (UNCLASSIFIED_BIG, UNCLASSIFIED_SMALL))
    if big in lookup and small in lookup[big]:
        return big, small
    if big in lookup and lookup[big]:
        return big, lookup[big][0]
    first_big = tax[0]["name"]
    children = lookup.get(first_big) or [UNCLASSIFIED_SMALL]
    return first_big, children[0]


def resolve_row_taxonomy(row: dict, taxonomy: list[dict] | None = None) -> tuple[str, str]:
    """返回某行在给定分类树中的 (大类, 小类)，保留仍有效的已有归类。"""
    tax = normalize_taxonomy(taxonomy) if taxonomy is not None else default_taxonomy()
    lookup = {b["name"]: list(b.get("children") or []) for b in tax}
    big = str(row.get("大类") or "").strip()
    small = str(row.get("小类") or "").strip()
    if big in lookup:
        if small in lookup[big]:
            return big, small
        if small == "" and lookup[big]:
            return big, lookup[big][0]
    if small:
        for b, children in lookup.items():
            if small in children:
                return b, small
    return map_legacy_to_taxonomy(str(row.get("分类") or ""), tax)


def apply_taxonomy(rows: list[dict], taxonomy: list[dict] | None = None) -> list[dict]:
    for r in rows:
        big, small = resolve_row_taxonomy(r, taxonomy)
        r["大类"], r["小类"] = big, small
    return rows


def add_big(taxonomy: list[dict], name: str) -> list[dict]:
    name = (name or "").strip()
    if not name:
        raise ValueError("大类名称不能为空")
    tax = normalize_taxonomy(taxonomy)
    if any(b["name"] == name for b in tax):
        raise ValueError("已存在同名大类")
    # 插到「其他 / 未分类」之前
    idx = next((i for i, b in enumerate(tax) if b["name"] == UNCLASSIFIED_BIG), len(tax))
    tax.insert(idx, {"name": name, "children": []})
    return normalize_taxonomy(tax)


def add_small(taxonomy: list[dict], big: str, name: str) -> list[dict]:
    name = (name or "").strip()
    if not name:
        raise ValueError("小类名称不能为空")
    tax = normalize_taxonomy(taxonomy)
    target = next((b for b in tax if b["name"] == big), None)
    if target is None:
        raise ValueError("找不到所属大类")
    if any(name in b["children"] for b in tax):
        raise ValueError("已存在同名小类")
    children = target["children"]
    if UNCLASSIFIED_SMALL in children:
        children.insert(children.index(UNCLASSIFIED_SMALL), name)
    else:
        children.append(name)
    return normalize_taxonomy(tax)


def rename_big(taxonomy: list[dict], old: str, new: str) -> list[dict]:
    new = (new or "").strip()
    if not new:
        raise ValueError("名称不能为空")
    if old == UNCLASSIFIED_BIG:
        raise ValueError("「其他 / 未分类」是兜底分组，不能改名")
    tax = normalize_taxonomy(taxonomy)
    if any(b["name"] == new and b["name"] != old for b in tax):
        raise ValueError("已存在同名大类")
    for b in tax:
        if b["name"] == old:
            b["name"] = new
            return tax
    raise ValueError("找不到该大类")


def rename_small(taxonomy: list[dict], big: str, old: str, new: str) -> list[dict]:
    new = (new or "").strip()
    if not new:
        raise ValueError("名称不能为空")
    if old == UNCLASSIFIED_SMALL:
        raise ValueError("「待定」是兜底小类，不能改名")
    tax = normalize_taxonomy(taxonomy)
    if any(new in b["children"] and not (b["name"] == big and old in b["children"]) for b in tax):
        raise ValueError("已存在同名小类")
    for b in tax:
        if b["name"] == big and old in b["children"]:
            b["children"][b["children"].index(old)] = new
            return normalize_taxonomy(tax)
    raise ValueError("找不到该小类")


def delete_big(taxonomy: list[dict], big: str) -> list[dict]:
    if big == UNCLASSIFIED_BIG:
        raise ValueError("「其他 / 未分类」是兜底分组，不能删除")
    tax = normalize_taxonomy(taxonomy)
    out = [b for b in tax if b["name"] != big]
    if len(out) == len(tax):
        raise ValueError("找不到该大类")
    return normalize_taxonomy(out)


def delete_small(taxonomy: list[dict], big: str, small: str) -> list[dict]:
    if small == UNCLASSIFIED_SMALL:
        raise ValueError("「待定」是兜底小类，不能删除")
    tax = normalize_taxonomy(taxonomy)
    for b in tax:
        if b["name"] == big and small in b["children"]:
            b["children"].remove(small)
            if not b["children"] and b["name"] == UNCLASSIFIED_BIG:
                b["children"].append(UNCLASSIFIED_SMALL)
            return normalize_taxonomy(tax)
    raise ValueError("找不到该小类")
