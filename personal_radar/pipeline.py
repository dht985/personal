"""自用版“水赛”运行流水线。"""

from __future__ import annotations

import json

from .assess import assess_opportunity
from .catalog import load_catalog, opportunity_priority_hint
from .config import PersonalConfig, load_personal_config
from .evidence import now_iso
from .ingest import import_display_snapshot
from .search import search_catalog
from .store import PersonalStore


def _write_json(path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def run_personal_pipeline(
    config: PersonalConfig | None = None,
    *,
    offline: bool = False,
    no_search: bool = False,
    force: bool = False,
    search_limit: int | None = None,
) -> dict:
    config = config or load_personal_config()
    config.ensure_dirs()
    started_at = now_iso()
    catalog = load_catalog(config)
    store = PersonalStore(config.db_path)
    try:
        prune_result = store.prune_to_catalog(
            {item.no for item in catalog.entries}
        )
        store.sync_catalog(catalog.entries)
        snapshot = import_display_snapshot(
            config,
            store,
            catalog_numbers={item.no for item in catalog.entries},
        )
        if no_search:
            search = {
                "enabled": False,
                "targets": 0,
                "completed": 0,
                "failed": 0,
                "rows": [],
                "reason": "--no-search",
            }
        else:
            search = search_catalog(
                config,
                store,
                catalog.entries,
                limit=search_limit,
                offline=offline,
                force=force,
            )

        evidence_limit = int(
            config.settings.get("run", {}).get(
                "max_evidence_per_competition", 20
            )
        )
        state = store.competition_state()
        assessments: list[dict] = []
        for item in catalog.entries:
            evidences = store.evidence_for(item.no, limit=evidence_limit)
            result = assess_opportunity(item, evidences, config.rules)
            item_state = state.get(item.no, {})
            result["search_state"] = item_state
            if (
                item.opportunity_candidate
                and result["evidence_count"] == 0
                and item_state.get("last_checked")
            ):
                if item_state.get("last_search_ok"):
                    result["opportunity_status"] = "已检索，暂无有效证据"
                    if "尚未取得资料" in result["tags"]:
                        result["tags"].remove("尚未取得资料")
                        result["tags"].append("检索完成但无有效证据")
                else:
                    result["opportunity_status"] = "检索受限，待重试"
                    if "尚未取得资料" in result["tags"]:
                        result["tags"].remove("尚未取得资料")
                        result["tags"].append("检索未完整完成")
            assessments.append(result)
            store.save_assessment(
                item.no,
                high_quality_score=None,
                high_quality_status=None,
                opportunity_score=result["opportunity_score"],
                opportunity_status=result["opportunity_status"],
                payload=result,
            )

        recommended = sorted(
            [
                row
                for row in assessments
                if row["opportunity_recommended"] and not row["planned"]
            ],
            key=lambda row: (
                0 if row.get("curated_opportunity") else 1,
                -row["opportunity_score"],
                row["catalog_no"],
            ),
        )
        pending = sorted(
            [
                row
                for row in assessments
                if row["opportunity_candidate"]
                and not row["opportunity_recommended"]
                and row["evidence_count"] > 0
                and row["opportunity_status"] != "资格不符"
            ],
            key=lambda row: (
                -row["opportunity_score"],
                -row["confidence"],
                row["catalog_no"],
            ),
        )
        no_evidence = sorted(
            [
                row
                for row in assessments
                if row["opportunity_candidate"]
                and not row["opportunity_recommended"]
                and row["evidence_count"] == 0
            ],
            key=lambda row: (
                -opportunity_priority_hint(row["name"], config.rules),
                row["catalog_no"],
            ),
        )

        counts = {
            "catalog_total": len(catalog.entries),
            "source_catalog_total": catalog.source_count,
            "planned_excluded": sum(1 for row in assessments if row["planned"]),
            "professional_excluded": catalog.professional_excluded_count,
            "opportunity_recommended_total": len(recommended),
            "opportunity_curated": sum(
                1 for row in recommended if row.get("curated_opportunity")
            ),
            "opportunity_pending": len(pending),
            "opportunity_no_evidence": len(no_evidence),
            "evidence_covered": sum(
                1
                for row in assessments
                if row["opportunity_candidate"] and row["evidence_count"] > 0
            ),
            "searched": sum(
                1
                for row in assessments
                if row["opportunity_candidate"]
                and row.get("search_state", {}).get("last_checked")
            ),
        }
        payload = {
            "generated_at": now_iso(),
            "mode": (
                "offline"
                if offline
                else "no-search"
                if no_search
                else "full"
            ),
            "scope": {
                "catalog_only": True,
                "manages": "opportunity_only",
                "checks_comprehensive_score": False,
                "high_quality_managed": False,
                "planned_excluded": config.rules.get("planned", {}).get("names", []),
                "professional_exclusion_rule": (
                    "名称明确要求化学、医学、外语文学、财会审计、实验物理或"
                    "特定工程专业训练的赛事从自用工作目录和数据库永久移除"
                ),
                "opportunity_rule": (
                    "目录内全部类别 + 计科可参加 + 低门槛/低投入 + 较易获奖；"
                    "不要求计算机相关"
                ),
                "curated_opportunities": config.rules.get("opportunity", {}).get(
                    "curated_names", []
                ),
            },
            "catalog": {
                "title": catalog.title,
                "version": catalog.version,
                "source_sha256": catalog.source_sha256,
                "file_sha256": catalog.file_sha256,
                "source_count": catalog.source_count,
                "professional_excluded_count": catalog.professional_excluded_count,
                "working_count": len(catalog.entries),
            },
            "stats": counts,
            "snapshot_import": snapshot,
            "catalog_prune": prune_result,
            "search": search,
            "opportunities": recommended,
            "opportunity_pending": pending[:30],
            "opportunity_no_evidence": no_evidence[:40],
            "all": assessments,
        }
        _write_json(config.latest_json_path, payload)
        store.save_run(started_at=started_at, mode=payload["mode"], stats=counts)

        from .report import write_personal_reports

        write_personal_reports(config, payload)
        return payload
    finally:
        store.close()
