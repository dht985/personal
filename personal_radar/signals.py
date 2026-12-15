"""从证据原文中提取可解释的低门槛、低投入和获奖机会信号。

这里不对关键词结果作绝对化解释：
- 缺失证据计 0；
- 明确“不面向本科生”才作为资格阻断；
- 社区“水赛”评价只作机会证据，不能代替官方规则；
- 获奖比例必须能在原文片段中复核。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .evidence import Evidence, is_community_url


PERCENT_RE = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s*%")
CLAUSE_SPLIT_RE = re.compile(r"[。；;\n]")
AWARD_TERM_RE = re.compile(r"获奖|奖项|一等奖|二等奖|三等奖|金奖|银奖|铜奖|优胜奖")
AWARD_LEVEL_RE = re.compile(r"一等奖|二等奖|三等奖|金奖|银奖|铜奖|优胜奖")

BROAD_ELIGIBILITY_RE = re.compile(
    r"(?:面向|参赛对象|参赛范围)[^。；;\n]{0,20}"
    r"(?:全日制)?(?:在校)?本科生|本科生(?:均可|都可以|可报名|可参赛)|不限专业|专业不限"
)
PERSONAL_RE = re.compile(r"个人赛|单人参赛|个人参赛|以个人名义")
FREE_RE = re.compile(r"不收取(?:报名费|参赛费)|免收(?:报名费|参赛费)|免费报名|免费参赛")
ONLINE_RE = re.compile(r"线上|在线|网络提交|远程提交")
SIMPLE_MATERIAL_RE = re.compile(
    r"只需提交|仅需提交|提交一篇|提交一份|无需(?:现场|答辩|实物)|不设答辩"
)
APOLOGY_AWARD_RE = re.compile(
    r"(?:一等奖|二等奖|三等奖|金奖|银奖|铜奖|优胜奖)[^。；;\n]{0,12}(?:若干|若干名|若干项)"
)
COMMUNITY_EASY_RE = re.compile(
    r"水赛|很水|比较水|获奖(?:很|较|比较)?容易|容易拿奖|难度(?:不高|较低|低|不大)"
    r"|门槛(?:不高|较低|低)|适合(?:新手|保底)|性价比(?:高|不错)|裸考.{0,6}奖"
)
COMMUNITY_LOW_EFFORT_RE = re.compile(
    r"(?:不用|不需要|无需|几乎不用)怎么准备|准备(?:很|比较)?轻松|时间投入(?:很少|少)"
    r"|线上.{0,8}(?:简单|轻松)|适合(?:新手|保底)"
)
INELIGIBLE_RE = re.compile(
    r"仅限研究生|只面向研究生|仅面向研究生|不接受本科生|不面向本科生|仅限.{0,8}专业"
)
RESEARCH_ONLY_RE = re.compile(r"必须以.{0,10}论文|须为.{0,10}(?:SCI|核心期刊)|研究(?:门槛|难度)(?:很高|高)")
HARDWARE_RE = re.compile(r"实物作品|硬件制作|现场制作|机器人本体|嵌入式开发板|自备设备")
ONSITE_RE = re.compile(r"现场答辩|现场比赛|集中比赛|统一前往|差旅费自理|异地参赛")
HIGH_EFFORT_RE = re.compile(
    r"集中集训|长期训练|连续.{0,4}小时|多轮淘汰|高难度|综合开发|完整系统开发"
    r"|设计并实现.{0,12}(?:系统|平台|软件)|开发.{0,10}(?:完整)?(?:系统|平台|软件)"
    r"|实现.{0,10}(?:原型|编译器|操作系统|处理器|芯片)"
)
FEE_RE = re.compile(
    r"(?:报名费|参赛费|注册费|评审费)[^。；;\n]{0,12}?(\d{1,6})\s*元"
)


@dataclass
class Signal:
    kind: str
    polarity: str
    points: int
    value: str
    evidence: Evidence
    reason: str

    def as_dict(self) -> dict:
        return {
            "kind": self.kind,
            "polarity": self.polarity,
            "points": self.points,
            "value": self.value,
            "reason": self.reason,
            "title": self.evidence.title,
            "url": self.evidence.url,
            "source_type": self.evidence.source_type,
            "published_at": self.evidence.published_at,
            "fetched_at": self.evidence.fetched_at,
            "snippet": self.evidence.snippet[:320],
        }


@dataclass
class SignalSummary:
    signals: list[Signal] = field(default_factory=list)
    opportunity_score: int = 0
    award_ease_score: int = 0
    eligibility_points: int = 0
    effort_points: int = 0
    award_points: int = 0
    evidence_points: int = 0
    positive_groups: int = 0
    explicit_ineligible: bool = False
    reasons: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    opportunity_recommended: bool = False
    award_ease_verified: bool = False
    confidence: int = 0

    def as_dict(self) -> dict:
        return {
            "opportunity_score": self.opportunity_score,
            "award_ease_score": self.award_ease_score,
            "eligibility_points": self.eligibility_points,
            "effort_points": self.effort_points,
            "award_points": self.award_points,
            "evidence_points": self.evidence_points,
            "positive_groups": self.positive_groups,
            "explicit_ineligible": self.explicit_ineligible,
            "reasons": self.reasons,
            "risks": self.risks,
            "opportunity_recommended": self.opportunity_recommended,
            "award_ease_verified": self.award_ease_verified,
            "confidence": self.confidence,
            "signals": [item.as_dict() for item in self.signals],
        }


def _clause(text: str, start: int, end: int, pad: int = 35) -> str:
    return text[max(0, start - pad): min(len(text), end + pad)].strip()


def _award_ratios(text: str) -> list[tuple[float, str]]:
    """抽取能在原文中复核的获奖比例；只看到“晋级比例”时不冒充奖项比例。"""
    found: list[tuple[float, str]] = []
    for clause in CLAUSE_SPLIT_RE.split(text or ""):
        clause = clause.strip()
        if not clause or not AWARD_TERM_RE.search(clause):
            continue
        percents = [float(value) for value in PERCENT_RE.findall(clause)]
        if not percents:
            continue

        explicit = re.search(
            r"(?:(?:总)?获奖(?:比例|率|名额比例)|总计|合计|共约)"
            r"[^。；;\n]{0,18}?"
            r"(\d{1,3}(?:\.\d+)?)\s*%",
            clause,
        )
        if explicit:
            ratio = min(100.0, float(explicit.group(1)))
            found.append((ratio, clause[:260]))
            continue

        if AWARD_LEVEL_RE.search(clause):
            # “前 10%—25%”是累计名次门槛，取下界更保守。
            if "前" in clause or "不超过" in clause:
                ratio = min(100.0, max(percents))
            elif "晋级" in clause or "入围" in clause:
                # 晋级门槛能证明至少有一批获奖者，但不能推出总获奖率。
                ratio = min(100.0, max(percents))
            else:
                ratio = min(100.0, sum(percents))
            found.append((ratio, clause[:260]))
    return found


def _best_ratio(text: str) -> tuple[float, str] | None:
    values = _award_ratios(text)
    return max(values, key=lambda item: item[0]) if values else None


def _ratio_points(ratio: float, cfg: dict) -> int:
    if ratio >= 50:
        return int(cfg.get("ratio_50plus", 35))
    if ratio >= 30:
        return int(cfg.get("ratio_30_49", 30))
    if ratio >= 20:
        return int(cfg.get("ratio_20_29", 23))
    if ratio >= 10:
        return int(cfg.get("ratio_10_19", 14))
    return 0


def _add_once(
    output: list[Signal],
    seen: set[str],
    kind: str,
    points: int,
    value: str,
    evidence: Evidence,
    reason: str,
    polarity: str = "positive",
) -> None:
    if kind in seen or points == 0:
        return
    seen.add(kind)
    output.append(
        Signal(
            kind=kind,
            polarity=polarity,
            points=points,
            value=value,
            evidence=evidence,
            reason=reason,
        )
    )


def evaluate_signals(
    evidences: list[Evidence],
    rules: dict,
    *,
    class_candidate: bool = False,
) -> SignalSummary:
    cfg = rules.get("signals", {})
    summary = SignalSummary()
    seen: set[str] = set()
    ratio_options: list[tuple[float, Evidence]] = []
    fee_amount = 0

    # 列表顺序按来源强度排列，官方正文优先决定同一类信号。
    ordered = sorted(
        evidences,
        key=lambda item: (item.strength, item.fetched_at),
        reverse=True,
    )
    for evidence in ordered:
        text = (evidence.title or "") + "\n" + (evidence.snippet or "")
        community = evidence.source_type == "community" or is_community_url(evidence.url)
        authoritative = evidence.authoritative

        if authoritative:
            for ratio, clause in _award_ratios(text):
                ratio_options.append((ratio, evidence))

        if community:
            if COMMUNITY_EASY_RE.search(text):
                match = COMMUNITY_EASY_RE.search(text)
                _add_once(
                    summary.signals,
                    seen,
                    "community_easy_award",
                    int(cfg.get("community_easy_award", 26)),
                    match.group(0) if match else "社区评价",
                    evidence,
                    "公开讨论中明确出现容易获奖或“水赛”评价",
                )
            if COMMUNITY_LOW_EFFORT_RE.search(text):
                match = COMMUNITY_LOW_EFFORT_RE.search(text)
                _add_once(
                    summary.signals,
                    seen,
                    "community_low_effort",
                    int(cfg.get("community_low_effort", 15)),
                    match.group(0) if match else "社区评价",
                    evidence,
                    "公开讨论称准备投入较少",
                )

        if authoritative and BROAD_ELIGIBILITY_RE.search(text):
            match = BROAD_ELIGIBILITY_RE.search(text)
            _add_once(
                summary.signals,
                seen,
                "broad_eligibility",
                int(cfg.get("broad_eligibility", 12)),
                match.group(0) if match else "本科生可参加",
                evidence,
                "规则或公开材料显示面向本科生、不限专业",
            )
        if authoritative and PERSONAL_RE.search(text):
            match = PERSONAL_RE.search(text)
            _add_once(
                summary.signals,
                seen,
                "individual_or_online",
                int(cfg.get("individual_or_online", 10)),
                match.group(0) if match else "个人/线上",
                evidence,
                "支持个人参加",
            )
        if authoritative and FREE_RE.search(text):
            match = FREE_RE.search(text)
            _add_once(
                summary.signals,
                seen,
                "free_entry",
                int(cfg.get("free_entry", 8)),
                match.group(0) if match else "免费参加",
                evidence,
                "明确免费报名或参赛",
            )
        if authoritative and ONLINE_RE.search(text):
            match = ONLINE_RE.search(text)
            _add_once(
                summary.signals,
                seen,
                "online_entry",
                int(cfg.get("online_entry", 7)),
                match.group(0) if match else "线上参加",
                evidence,
                "可在线上完成报名或提交",
            )
        if authoritative and SIMPLE_MATERIAL_RE.search(text):
            match = SIMPLE_MATERIAL_RE.search(text)
            _add_once(
                summary.signals,
                seen,
                "simple_material",
                int(cfg.get("simple_material", 8)),
                match.group(0) if match else "提交材料较少",
                evidence,
                "材料要求相对少，无需现场或实物",
            )
        if authoritative and APOLOGY_AWARD_RE.search(text):
            match = APOLOGY_AWARD_RE.search(text)
            _add_once(
                summary.signals,
                seen,
                "official_award_range",
                int(cfg.get("official_apology_award", 6)),
                match.group(0) if match else "设置若干奖项",
                evidence,
                "官方规则设有三等奖等奖项，但未给出比例",
            )

        fee_match = FEE_RE.search(text) if authoritative else None
        if fee_match:
            fee_amount = max(fee_amount, int(fee_match.group(1)))

        if authoritative and INELIGIBLE_RE.search(text):
            match = INELIGIBLE_RE.search(text)
            summary.explicit_ineligible = True
            _add_once(
                summary.signals,
                seen,
                "explicit_ineligible",
                int(cfg.get("explicit_ineligible_penalty", -40)),
                match.group(0),
                evidence,
                "明确限制专业、学历或明确不接收本科生",
                polarity="negative",
            )
        if authoritative and RESEARCH_ONLY_RE.search(text):
            match = RESEARCH_ONLY_RE.search(text)
            _add_once(
                summary.signals,
                seen,
                "research_only",
                int(cfg.get("research_only_penalty", -22)),
                match.group(0),
                evidence,
                "成果要求明显偏科研论文",
                polarity="negative",
            )
        if authoritative and HARDWARE_RE.search(text):
            match = HARDWARE_RE.search(text)
            _add_once(
                summary.signals,
                seen,
                "hardware",
                int(cfg.get("hardware_penalty", -18)),
                match.group(0),
                evidence,
                "需要实物、硬件或现场制作",
                polarity="negative",
            )
        if authoritative and ONSITE_RE.search(text):
            match = ONSITE_RE.search(text)
            _add_once(
                summary.signals,
                seen,
                "onsite_travel",
                int(cfg.get("onsite_travel_penalty", -10)),
                match.group(0),
                evidence,
                "存在现场集中、差旅或异地参赛成本",
                polarity="negative",
            )
        if authoritative and HIGH_EFFORT_RE.search(text):
            match = HIGH_EFFORT_RE.search(text)
            _add_once(
                summary.signals,
                seen,
                "high_effort",
                int(cfg.get("high_effort_penalty", -18)),
                match.group(0),
                evidence,
                "规则显示集训、多轮淘汰或完整系统开发等高投入",
                polarity="negative",
            )

    best_ratio = max(ratio_options, key=lambda item: item[0]) if ratio_options else None
    if best_ratio:
        ratio, evidence = best_ratio
        points = _ratio_points(ratio, cfg)
        if points:
            _add_once(
                summary.signals,
                seen,
                "award_ratio",
                points,
                f"{ratio:g}%",
                evidence,
                f"原文可复核获奖相关比例为 {ratio:g}%",
            )

    if fee_amount >= 500:
        evidence = next(
            (e for e in ordered if FEE_RE.search((e.title or "") + (e.snippet or ""))),
            ordered[0],
        )
        _add_once(
            summary.signals,
            seen,
            "high_fee",
            int(cfg.get("high_fee_500_penalty", -28)),
            f"{fee_amount} 元",
            evidence,
            "报名费或参赛费达到 500 元以上",
            polarity="negative",
        )
    elif fee_amount >= 200:
        evidence = next(
            (e for e in ordered if FEE_RE.search((e.title or "") + (e.snippet or ""))),
            ordered[0],
        )
        _add_once(
            summary.signals,
            seen,
            "high_fee",
            int(cfg.get("high_fee_200_penalty", -12)),
            f"{fee_amount} 元",
            evidence,
            "报名费或参赛费达到 200 元以上",
            polarity="negative",
        )

    # 目录内赛事给一个资格基线；明确不面向本科生时仍会整体扣分并阻断推荐。
    if any(item.authoritative for item in evidences):
        summary.eligibility_points += int(cfg.get("eligible_base", 8))

    points_by_kind = {signal.kind: signal.points for signal in summary.signals}
    summary.eligibility_points += sum(
        points_by_kind.get(key, 0)
        for key in ("broad_eligibility", "individual_or_online")
    )
    summary.effort_points += sum(
        points_by_kind.get(key, 0)
        for key in (
            "individual_or_online",
            "free_entry",
            "online_entry",
            "simple_material",
            "community_low_effort",
        )
    )
    summary.award_points += sum(
        points_by_kind.get(key, 0)
        for key in ("award_ratio", "community_easy_award", "official_award_range")
    )

    summary.eligibility_points = max(0, min(30, summary.eligibility_points))
    summary.effort_points = max(0, min(30, summary.effort_points))
    summary.award_points = max(0, min(35, summary.award_points))

    summary.positive_groups = sum(
        [
            summary.eligibility_points >=
            int(cfg.get("broad_eligibility", 12)),
            summary.effort_points > 0,
            summary.award_points >= int(cfg.get("official_award_range", 6)),
        ]
    )
    summary.evidence_points = (
        int(cfg.get("evidence_group_bonus", 4))
        if summary.positive_groups >= 2 and evidences
        else 0
    )
    penalties = sum(
        signal.points for signal in summary.signals if signal.polarity == "negative"
    )
    summary.opportunity_score = max(
        0,
        min(
            100,
            summary.eligibility_points
            + summary.effort_points
            + summary.award_points
            + summary.evidence_points
            + penalties,
        ),
    )
    summary.award_ease_score = max(
        0,
        min(
            100,
            round(summary.award_points / 35 * 100)
            + max(-40, penalties),
        ),
    )
    summary.award_ease_verified = summary.award_points > 0

    opportunity_cfg = rules.get("opportunity", {})
    summary.opportunity_recommended = (
        not summary.explicit_ineligible
        and summary.opportunity_score >= int(opportunity_cfg.get("minimum_score", 50))
        and summary.award_points >= int(opportunity_cfg.get("minimum_award_points", 15))
        and summary.effort_points
        >= int(opportunity_cfg.get("minimum_effort_points", 15))
        and summary.positive_groups
        >= int(opportunity_cfg.get("minimum_positive_signal_groups", 2))
    )

    # 置信度反映证据来源与交叉验证，不等于得分。
    source_strength = max((item.strength for item in evidences), default=0)
    source_types = {item.source_type for item in evidences}
    confidence = (
        source_strength * 10
        + summary.positive_groups * 10
        + min(25, len(evidences) * 3)
        + (10 if len(source_types) >= 2 else 0)
    )
    summary.confidence = max(0, min(100, confidence))

    for signal in summary.signals:
        target = summary.risks if signal.polarity == "negative" else summary.reasons
        target.append(f"{signal.reason}（{signal.value}）")
    if not summary.award_ease_verified:
        summary.risks.append("未找到可复核的获奖比例或难度评价")
    return summary

