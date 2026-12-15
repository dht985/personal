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


def _planned(name: str, planned_names: list[str]) -> bool:
    target = normalize_name(name)
    for planned in planned_names:
        alias = normalize_name(planned)
        if alias and (target == alias or alias in target):
            return True
    return False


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
    for item in data.get("entries", []):
        planned = _planned(item.get("name", ""), planned_names)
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
                curated_opportunity=curated,
                high_quality_candidate=False,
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

