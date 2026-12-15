"""目录内赛事定向检索与正文抓取。

检索查询始终带完整赛事名，结果只作为现有目录条目的证据，
绝不会据此新增目录外赛事实体。
"""

from __future__ import annotations

from datetime import datetime, timedelta
from urllib.parse import urlsplit

from lxml import html as lxml_html

from radar.attachments import extract_attachment
from radar.net import Fetcher
from radar.sources import (
    reset_api_budget,
    resolve_redirect,
    resolve_sogou,
    search_web,
)
from radar.textutil import clean_text, normalize_name

from .catalog import CatalogCompetition
from .config import PersonalConfig
from .evidence import (
    Evidence,
    classify_source_type,
    is_community_url,
    now_iso,
)
from .store import PersonalStore


def _officialish(url: str) -> bool:
    host = urlsplit(url or "").netloc.lower()
    return host.endswith((".edu.cn", ".gov.cn", ".org.cn"))


def _result_is_relevant(name: str, title: str) -> bool:
    """搜索结果标题必须包含赛事名主体，不能拿泛化的程序设计赛冒充目录赛事。"""
    target = normalize_name(name)
    result = normalize_name(title or "")
    if not target or not result:
        return False
    if target in result:
        return True
    # 去掉“国际大学生”等通用修饰，保留足以区分赛事的核心名称。
    core = target.replace("国际大学生", "")
    return len(core) >= 6 and core in result


def _accessible_hint(item: CatalogCompetition) -> int:
    terms = (
        "能力", "素养", "应用", "挑战赛", "创新", "创意", "模拟", "电子商务",
        "设计", "数字", "信息", "职业规划", "人力资源管理",
    )
    return sum(1 for term in terms if term in item.name)


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=datetime.now().astimezone().tzinfo)
        return parsed
    except ValueError:
        return None


def select_search_targets(
    config: PersonalConfig,
    store: PersonalStore,
    catalog: list[CatalogCompetition],
    *,
    limit: int | None = None,
    force: bool = False,
) -> list[CatalogCompetition]:
    """优先查高质量候选，再按低门槛线索轮转机会榜候选。"""
    limit = limit or int(
        config.settings.get("search", {}).get("max_competitions_per_run", 16)
    )
    refresh_days = int(config.settings.get("search", {}).get("refresh_days", 14))
    cutoff = datetime.now().astimezone() - timedelta(days=refresh_days)
    state = store.competition_state()
    candidates = [item for item in catalog if not item.planned]

    def due(item: CatalogCompetition) -> bool:
        checked = _parse_time(state.get(item.no, {}).get("last_checked"))
        return force or checked is None or checked < cutoff

    eligible = [item for item in candidates if due(item)]
    category_rank = {"四类": 0, "三类": 1, "二类": 2, "一类": 3}

    def priority(item: CatalogCompetition):
        checked = _parse_time(state.get(item.no, {}).get("last_checked"))
        # 高质量候选必须覆盖；其后优先探索类别较低、入口型特征较多的机会赛事。
        # 这只是轮转顺序，不会排除任何目录条目。
        return (
            0 if item.high_quality_candidate else 1,
            category_rank.get(item.category, 4),
            -_accessible_hint(item),
            checked or datetime.min.replace(tzinfo=datetime.now().astimezone().tzinfo),
            item.no,
        )

    return sorted(eligible, key=priority)[:limit]


def _extract_page_text(
    config: PersonalConfig, fetcher: Fetcher, url: str, title: str
) -> tuple[str, str, str | None]:
    res = fetcher.fetch(url)
    if not res.ok:
        return "", "detail_page", res.error or f"HTTP {res.status}"
    if "application/pdf" in (res.content_type or "").lower():
        document = extract_attachment(fetcher, res.final_url or url, title)
        text = clean_text(document.get("text") or "")
        return text, "detail_page", document.get("error") or None
    if not res.text:
        return "", "detail_page", "详情页正文为空"
    doc = lxml_html.fromstring(res.text)
    for bad in doc.xpath("//script|//style|//noscript"):
        bad.getparent().remove(bad)
    text = clean_text(doc.text_content() or "")
    return text, "detail_page", None


def search_competition(
    config: PersonalConfig,
    store: PersonalStore,
    fetcher: Fetcher,
    item: CatalogCompetition,
) -> dict:
    search_cfg = config.settings.get("search", {})
    templates = config.rules.get("queries", {}).get("templates", [])
    if not templates:
        templates = ['"{name}" 获奖比例 奖项设置']
    max_results = int(search_cfg.get("max_results_per_query", 5))
    pages = int(search_cfg.get("query_pages", 1))
    queries_ok = 0
    result_rows: list[dict] = []
    seen_urls: set[str] = set()

    for template in templates:
        query = template.format(name=item.name)
        try:
            results, engine, ok = search_web(fetcher, query, pages=pages)
        except Exception:  # noqa: BLE001
            results, engine, ok = [], "error", False
        if ok:
            queries_ok += 1
        for result in results[:max_results]:
            url = result.get("url") or ""
            title = result.get("title") or ""
            if not url:
                continue
            if not _result_is_relevant(item.name, title):
                continue
            if "so.com/link" in url:
                url = resolve_redirect(fetcher, url)
            elif "sogou.com/link" in url:
                url = resolve_sogou(fetcher, url)
            if url in seen_urls:
                continue
            seen_urls.add(url)
            row = dict(result)
            row["url"] = url
            row["engine"] = engine
            row["query"] = query
            result_rows.append(row)

            snippet = clean_text(result.get("snippet") or "")
            if snippet:
                source_type = classify_source_type(
                    url,
                    fallback="organizer_official",
                )
                store.add_evidence(
                    Evidence(
                        competition_no=item.no,
                        kind="search_result",
                        title=title or "公开搜索结果",
                        url=url,
                        snippet=snippet,
                        source_type=source_type,
                        published_at=None,
                        fetched_at=now_iso(),
                        query=query,
                        strength=2,
                    )
                )

    max_details = int(
        search_cfg.get("max_detail_pages_per_competition", 2)
    )
    # 官方/组织页面优先；同时保留一条社区页面，用于识别“水赛”评价。
    detail_rows = sorted(
        result_rows,
        key=lambda row: (
            2 if _officialish(row["url"]) else 0,
            1 if is_community_url(row["url"]) else 0,
        ),
        reverse=True,
    )
    detail_ok = 0
    detail_errors: list[str] = []
    for row in detail_rows[:max_details]:
        text, page_type, error = _extract_page_text(
            config, fetcher, row["url"], row.get("title") or item.name
        )
        if error:
            detail_errors.append(error)
            continue
        if not text:
            continue
        detail_ok += 1
        source_type = classify_source_type(
            row["url"],
            fallback="organizer_official",
        )
        store.add_evidence(
            Evidence(
                competition_no=item.no,
                kind="detail_page",
                title=row.get("title") or "赛事公开页面",
                url=row["url"],
                snippet=text,
                source_type=source_type,
                published_at=None,
                fetched_at=now_iso(),
                query=row.get("query") or "",
                strength=2 if source_type == "community" else 4,
            )
        )

    expected = len(templates)
    ok = queries_ok == expected
    note_parts = [f"查询完成 {queries_ok}/{expected}"]
    if result_rows:
        note_parts.append(f"检索结果 {len(result_rows)} 条")
    if detail_ok:
        note_parts.append(f"正文 {detail_ok} 页")
    if detail_errors:
        note_parts.append(f"正文抓取失败 {len(detail_errors)} 项")
    note = "；".join(note_parts)
    store.mark_search(
        item.no,
        checked_at=now_iso(),
        ok=ok,
        note=note,
    )
    return {
        "catalog_no": item.no,
        "name": item.name,
        "queries_ok": queries_ok,
        "queries_expected": expected,
        "results": len(result_rows),
        "details": detail_ok,
        "ok": ok,
        "note": note,
    }


def search_catalog(
    config: PersonalConfig,
    store: PersonalStore,
    catalog: list[CatalogCompetition],
    *,
    limit: int | None = None,
    offline: bool = False,
    force: bool = False,
) -> dict:
    if offline:
        return {
            "enabled": False,
            "targets": 0,
            "completed": 0,
            "failed": 0,
            "rows": [],
            "reason": "offline mode",
        }
    reset_api_budget()
    targets = select_search_targets(
        config, store, catalog, limit=limit, force=force
    )
    fetcher = Fetcher(config.fetcher_config())
    rows: list[dict] = []
    for item in targets:
        rows.append(search_competition(config, store, fetcher, item))
        store.commit()
    return {
        "enabled": True,
        "targets": len(targets),
        "completed": sum(1 for row in rows if row["ok"]),
        "failed": sum(1 for row in rows if not row["ok"]),
        "rows": rows,
        "fetch_stats": fetcher.stats,
    }

