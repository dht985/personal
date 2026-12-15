"""两类榜单的独立评估规则。"""

from __future__ import annotations

from .catalog import CatalogCompetition
from .evidence import Evidence, now_iso
from .signals import evaluate_signals


def _category_points(category: str) -> int:
    return {"一类": 30, "二类": 25}.get(category, 0)


def _cs_points(cs_fit: str) -> int:
    return {"核心": 25, "相关": 15}.get(cs_fit, 0)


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


def assess_competition(
    item: CatalogCompetition,
    evidences: list[Evidence],
    rules: dict,
) -> dict:
    signals = evaluate_signals(
        evidences,
        rules,
        class_candidate=item.high_quality_candidate,
    )
    high_quality_score: int | None = None
    high_quality_status: str | None = None
    high_quality_reasons: list[str] = []
    high_quality_risks: list[str] = []
    curated_recommended = False

    if item.high_quality_candidate:
        minimum = int(rules.get("high_quality", {}).get("minimum_award_ease", 25))
        category_points = _category_points(item.category)
        cs_points = _cs_points(item.cs_fit)
        award_points = round(signals.award_ease_score / 100 * 35)
        confidence_points = round(signals.confidence / 100 * 10)
        high_quality_score = min(
            100,
            category_points + cs_points + award_points + confidence_points,
        )
        high_quality_reasons.extend(
            [
                f"目录类别：{item.category}（{category_points} 分）",
                f"计算机相关性：{item.cs_fit}（{cs_points} 分，{item.cs_reason}）",
            ]
        )
        high_quality_risks.extend(signals.risks)
        if signals.explicit_ineligible:
            high_quality_status = "资格不符"
            high_quality_risks.append("公开材料显示存在报名资格限制")
        elif (
            signals.award_ease_verified
            and signals.award_ease_score >= minimum
        ):
            high_quality_status = "推荐核验"
            high_quality_reasons.append(
                f"获奖难度证据达到阈值：{signals.award_ease_score}/100"
            )
        elif signals.award_ease_verified:
            high_quality_status = "获奖难度偏高"
            high_quality_risks.append(
                f"已有获奖证据，但相对易获奖分仅 {signals.award_ease_score}/100"
            )
        else:
            high_quality_status = "待核实获奖难度"
            high_quality_risks.append("尚未找到足够可靠的获奖比例或难度评价")

    if item.opportunity_candidate:
        if signals.explicit_ineligible:
            opportunity_status = "资格不符"
        elif item.curated_opportunity:
            curated_recommended = True
            opportunity_status = "人工确认机会候选"
        elif signals.opportunity_recommended:
            opportunity_status = "推荐关注"
        elif not evidences:
            opportunity_status = "待检索"
        elif signals.opportunity_score >= 25 or signals.award_ease_verified:
            opportunity_status = "证据不足"
        else:
            opportunity_status = "暂不突出"
    else:
        opportunity_status = "已规划，不推荐"

    tags: list[str] = []
    if high_quality_status == "推荐核验":
        tags.append("高质量遗漏")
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
        "cs_fit": item.cs_fit,
        "cs_reason": item.cs_reason,
        "planned": item.planned,
        "curated_opportunity": item.curated_opportunity,
        "high_quality_candidate": item.high_quality_candidate,
        "opportunity_candidate": item.opportunity_candidate,
        "tags": tags,
        "high_quality_score": high_quality_score,
        "high_quality_status": high_quality_status,
        "high_quality_reasons": high_quality_reasons,
        "high_quality_risks": high_quality_risks,
        "opportunity_score": signals.opportunity_score,
        "opportunity_status": opportunity_status,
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

