"""固定目录候选池：加载目录、排除已规划赛事并判断计算机相关性。"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from radar.textutil import normalize_name

from .config import PersonalConfig


@dataclass(frozen=True)
class CatalogCompetition:
    no: int
    name: str
    category: str
    department: str
    owner: str
    cs_fit: str
    cs_reason: str
    planned: bool
    curated_opportunity: bool
    high_quality_candidate: bool
    opportunity_candidate: bool

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class CatalogSnapshot:
    title: str
    version: str
    source_sha256: str
    file_sha256: str
    entries: list[CatalogCompetition]


def _find_terms(text: str, terms: list[str]) -> list[str]:
    lowered = (text or "").lower()
    return [term for term in terms if term.lower() in lowered]


def _planned(name: str, planned_names: list[str]) -> bool:
    target = normalize_name(name)
    for planned in planned_names:
        alias = normalize_name(planned)
        if alias and (target == alias or alias in target):
            return True
    return False


def _classify(
    name: str, department: str, rules: dict
) -> tuple[str, str]:
    cfg = rules.get("cs_relevance", {})
    core_hits = _find_terms(name, cfg.get("core_terms", []))
    related_hits = _find_terms(name, cfg.get("related_terms", []))
    core_depts = cfg.get("core_departments", [])
    non_cs_hits = _find_terms(name, cfg.get("non_cs_terms", []))

    if core_hits:
        return "核心", "名称命中计算机相关词：" + "、".join(core_hits[:4])
    if department in core_depts:
        return "核心", f"目录承办单位为 {department}"
    if non_cs_hits:
        return "弱", "目录名称明确属于非计算机方向：" + "、".join(non_cs_hits[:4])
    if related_hits:
        return "相关", "可承载计算机项目或交叉能力：" + "、".join(related_hits[:4])
    return "弱", "目录名称与承办单位未体现计算机核心内容"


def opportunity_priority_hint(name: str, rules: dict) -> int:
    """机会候选的轮转优先级；不参与是否计入机会榜的判定。"""
    terms = rules.get("opportunity", {}).get("priority_terms", [])
    return sum(1 for term in terms if term.lower() in (name or "").lower())


def load_catalog(config: PersonalConfig) -> CatalogSnapshot:
    path = config.catalog_path
    raw = path.read_bytes()
    data = json.loads(raw.decode("utf-8"))
    meta = data.get("meta", {})
    rules = config.rules
    hq = rules.get("high_quality", {})
    allowed_categories = set(hq.get("categories", ["一类", "二类"]))
    required_fit = set(hq.get("cs_fit_required", ["核心", "相关"]))
    planned_names = rules.get("planned", {}).get("names", [])
    curated_names = {
        normalize_name(name)
        for name in rules.get("opportunity", {}).get("curated_names", [])
    }

    entries: list[CatalogCompetition] = []
    for item in data.get("entries", []):
        cs_fit, cs_reason = _classify(
            item.get("name", ""), item.get("dept", ""), rules
        )
        planned = _planned(item.get("name", ""), planned_names)
        curated = normalize_name(item.get("name", "")) in curated_names
        quality = (
            not planned
            and item.get("category") in allowed_categories
            and cs_fit in required_fit
        )
        entries.append(
            CatalogCompetition(
                no=int(item["no"]),
                name=item["name"],
                category=item.get("category", ""),
                department=item.get("dept", ""),
                owner=item.get("owner", ""),
                cs_fit=cs_fit,
                cs_reason=cs_reason,
                planned=planned,
                curated_opportunity=curated,
                high_quality_candidate=quality,
                # 除已规划赛事外，目录内赛事都保留为机会榜调查对象。
                # 类别不同、与计算机相关性弱，都不构成资格排除。
                opportunity_candidate=not planned,
            )
        )
    return CatalogSnapshot(
        title=meta.get("title", "学校认定本科生学科竞赛目录"),
        version=meta.get("version", ""),
        source_sha256=meta.get("sha256", ""),
        file_sha256=hashlib.sha256(raw).hexdigest(),
        entries=entries,
    )

