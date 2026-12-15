"""只读导入展示版已有证据，避免每周把相同页面重复抓取。"""

from __future__ import annotations

import json

from .config import PersonalConfig
from .evidence import Evidence, classify_source_type, now_iso
from .store import PersonalStore


def _primary_url(record: dict) -> str:
    for notice in record.get("notices") or []:
        url = notice.get("url") or ""
        if url:
            return url
    for link in record.get("official_links") or []:
        if isinstance(link, str):
            return link
        if isinstance(link, dict) and link.get("url"):
            return link["url"]
    return ""


def import_display_snapshot(
    config: PersonalConfig,
    store: PersonalStore,
    *,
    catalog_numbers: set[int],
) -> dict:
    """读取 data/candidates.json 中与目录条目匹配的证据，保持原文件不变。"""
    if not config.settings.get("run", {}).get("include_display_snapshot", True):
        return {"available": False, "records": 0, "imported": 0}
    path = config.display_candidates_path
    if not path.exists():
        return {"available": False, "records": 0, "imported": 0}

    data = json.loads(path.read_text(encoding="utf-8"))
    records = data.get("records", [])
    imported = 0
    matched_records = 0
    default_time = data.get("generated_at") or now_iso()

    for record in records:
        try:
            no = int(record.get("catalog_no"))
        except (TypeError, ValueError):
            continue
        if no not in catalog_numbers:
            continue
        matched_records += 1
        url = _primary_url(record)
        published = record.get("published_latest")
        fetched = record.get("last_verified") or default_time

        # 展示版已经抽取的字段只作为本地快照证据，不在自用版中改写成官方事实。
        fields = [
            ("award_ratio", record.get("award_ratio_evidence") or []),
            ("eligibility", record.get("eligibility_evidence") or []),
            ("team", record.get("team_evidence") or []),
            ("registration", record.get("registration_evidence") or []),
            ("contest_time", record.get("contest_time_evidence") or []),
        ]
        for kind, items in fields:
            for item in items:
                if not isinstance(item, dict):
                    continue
                snippet = str(
                    item.get("evidence")
                    or item.get("text")
                    or item.get("value")
                    or ""
                ).strip()
                if not snippet:
                    continue
                item_url = item.get("source_url") or url
                source_type = classify_source_type(
                    item_url,
                    fallback="display_snapshot",
                )
                added = store.add_evidence(
                    Evidence(
                        competition_no=no,
                        kind=kind,
                        title="展示版已核验证据",
                        url=item_url,
                        snippet=snippet,
                        source_type=source_type,
                        published_at=published,
                        fetched_at=fetched,
                        query="display-snapshot",
                        strength=3,
                    )
                )
                imported += int(added)

        # 展示版 notice 的正文摘录通常比普通搜索摘要更接近原始规则。
        notices = sorted(
            record.get("notices") or [],
            key=lambda item: {
                "official": 4,
                "org": 3,
                "other-official": 2,
            }.get(item.get("authority", ""), 1),
            reverse=True,
        )
        for notice in notices[:8]:
            snippet = (notice.get("body_excerpt") or "").strip()
            notice_url = notice.get("url") or ""
            if not snippet or not notice_url:
                continue
            source_type = classify_source_type(
                notice_url,
                fallback="display_snapshot",
            )
            added = store.add_evidence(
                Evidence(
                    competition_no=no,
                    kind="notice",
                    title=notice.get("title") or "展示版通知原文",
                    url=notice_url,
                    snippet=snippet,
                    source_type=source_type,
                    published_at=notice.get("published_at")
                    or notice.get("list_date"),
                    fetched_at=notice.get("fetched_at") or fetched,
                    query="display-snapshot",
                    strength=3,
                )
            )
            imported += int(added)

        for review in record.get("student_reviews") or []:
            if not isinstance(review, dict):
                continue
            review_url = review.get("url") or url
            snippet = str(
                review.get("quote")
                or review.get("text")
                or review.get("comment")
                or ""
            ).strip()
            if not snippet:
                continue
            added = store.add_evidence(
                Evidence(
                    competition_no=no,
                    kind="student_review",
                    title=review.get("title") or "公开学生评价",
                    url=review_url,
                    snippet=snippet,
                    source_type="community",
                    published_at=review.get("published_at")
                    or review.get("published_time"),
                    fetched_at=fetched,
                    query="display-snapshot",
                    strength=2,
                )
            )
            imported += int(added)

    store.commit()
    return {
        "available": True,
        "records": matched_records,
        "imported": imported,
        "source": str(path),
    }

