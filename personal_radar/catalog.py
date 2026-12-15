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
    excluded_professional: bool
    exclusion_reason: str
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
    source_count: int
    professional_excluded_count: int
    entries: list[CatalogCompetition]


def _planned(name: str, planned_names: list[str]) -> bool:
    target = normalize_name(name)
    for planned in planned_names:
        alias = normalize_name(planned)
        if alias and (target == alias or alias in target):
            return True
    return False


def _professional_exclusion(
    name: str,
    department: str,
    rules: dict,
) -> tuple[bool, str]:
    terms = rules.get("eligibility", {}).get("excluded_professional_terms", [])
    hits = [term for term in terms if term.lower() in (name or "").lower()]
    if not hits:
        return False, ""
    return (
        True,
        f"名称明确要求非计科专业能力：{'、'.join(hits[:3])}（{department or '未标注承办单位'}）",
    )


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
    planned_names = rules.get("planned", {}).get("names", [])
    curated_names = {
        normalize_name(name)
        for name in rules.get("opportunity", {}).get("curated_names", [])
    }

    entries: list[CatalogCompetition] = []
    professional_excluded_count = 0
    for item in data.get("entries", []):
        planned = _planned(item.get("name", ""), planned_names)
        excluded_professional, exclusion_reason = _professional_exclusion(
            item.get("name", ""),
            item.get("dept", ""),
            rules,
        )
        if excluded_professional:
            # 自用工作目录中彻底移除明显非计科专业赛；原始官方目录保持不变。
            professional_excluded_count += 1
            continue
        curated = normalize_name(item.get("name", "")) in curated_names
        entries.append(
            CatalogCompetition(
                no=int(item["no"]),
                name=item["name"],
                category=item.get("category", ""),
                department=item.get("dept", ""),
                owner=item.get("owner", ""),
                # 兼容旧数据库列；自用版已不再评价计算机相关性或高质量赛事。
                cs_fit="不参与",
                cs_reason="自用版只筛选机会型赛事",
                planned=planned,
                excluded_professional=False,
                exclusion_reason="",
                curated_opportunity=curated,
                high_quality_candidate=False,
                # 除已规划赛事外，目录内赛事都保留为机会榜调查对象。
                # 类别不同不排除；但明显要求其他专业训练的赛事直接跳过。
                opportunity_candidate=not planned,
            )
        )
    return CatalogSnapshot(
        title=meta.get("title", "学校认定本科生学科竞赛目录"),
        version=meta.get("version", ""),
        source_sha256=meta.get("sha256", ""),
        file_sha256=hashlib.sha256(raw).hexdigest(),
        source_count=len(data.get("entries", [])),
        professional_excluded_count=professional_excluded_count,
        entries=entries,
    )

