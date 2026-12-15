"""自用版“水赛”机会评估。"""

from __future__ import annotations

from .catalog import CatalogCompetition
from .evidence import Evidence, now_iso
from .signals import evaluate_signals


def _source_links(evidences: list[Evidence], limit: int = 6) -> list[dict]:
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for evidence in sorted(
        evidences, key=lambda item: (item.strength, item.fetched_at), reverse=True
    ):
        key = (evidence.url, evidence.title)
        if key in seen or not evidence.url:
            continue
        seen.add(key)
        out.append(
            {
                "title": evidence.title,
                "url": evidence.url,
                "source_type": evidence.source_type,
                "published_at": evidence.published_at,
                "fetched_at": evidence.fetched_at,
                "snippet": evidence.snippet[:260],
            }
        )
        if len(out) >= limit:
            break
    return out


def assess_opportunity(
    item: CatalogCompetition,
    evidences: list[Evidence],
    rules: dict,
) -> dict:
    signals = evaluate_signals(evidences, rules)
    curated_recommended = False

    if item.opportunity_candidate:
        if signals.explicit_ineligible:
            status = "资格不符"
        elif item.curated_opportunity:
            curated_recommended = True
            status = "人工确认机会候选"
        elif signals.opportunity_recommended:
            status = "推荐关注"
        elif not evidences:
            status = "待检索"
        elif signals.opportunity_score >= 25 or signals.award_ease_verified:
            status = "证据不足"
        else:
            status = "暂不突出"
    else:
        if item.excluded_professional:
            status = "明显专业不符，跳过"
        else:
            status = "已规划，不推荐"

    tags: list[str] = []
    if signals.opportunity_recommended or curated_recommended:
        tags.append("机会型水赛候选")
    if curated_recommended:
        tags.append("本人已确认值得尝试")
        signals.reasons.insert(
            0,
            "本人已明确确认：该项目属于值得尝试的低投入机会型赛事",
        )
        signals.risks.insert(
            0,
            "该项当前包含本人判断，官方获奖比例或公开低投入证据仍待补充",
        )
    if signals.signals and any(
        signal.kind == "community_easy_award" for signal in signals.signals
    ):
        tags.append("社区有“水赛”评价")
    if not evidences:
        tags.append("尚未取得资料")

    return {
        "catalog_no": item.no,
        "name": item.name,
        "category": item.category,
        "department": item.department,
        "owner": item.owner,
        "planned": item.planned,
        "excluded_professional": item.excluded_professional,
        "exclusion_reason": item.exclusion_reason,
        "curated_opportunity": item.curated_opportunity,
        "opportunity_candidate": item.opportunity_candidate,
        "tags": tags,
        "opportunity_score": signals.opportunity_score,
        "opportunity_status": status,
        "opportunity_recommended": (
            signals.opportunity_recommended or curated_recommended
        ),
        "award_ease_score": signals.award_ease_score,
        "award_ease_verified": signals.award_ease_verified,
        "confidence": signals.confidence,
        "reasons": signals.reasons,
        "risks": signals.risks,
        "signal_breakdown": {
            "eligibility": signals.eligibility_points,
            "effort": signals.effort_points,
            "award": signals.award_points,
            "evidence": signals.evidence_points,
        },
        "signals": [signal.as_dict() for signal in signals.signals],
        "evidence_count": len(evidences),
        "sources": _source_links(evidences),
        "next_action": (
            "查阅当年官方通知，核对报名资格、费用、提交要求和赛程后再决定"
            if item.opportunity_candidate
            else ""
        ),
        "assessed_at": now_iso(),
    }
