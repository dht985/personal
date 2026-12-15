"""自用版命令行入口。"""

from __future__ import annotations

import argparse
import json
import sys
import webbrowser

from .config import load_personal_config
from .pipeline import run_personal_pipeline
from .report import write_personal_reports
from .store import PersonalStore


def _utf8() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass


def _print_summary(payload: dict) -> None:
    stats = payload["stats"]
    print(
        f"目录 {stats['catalog_total']} 项；"
        f"高质量推荐核验 {stats['high_quality_recommended']} 项；"
        f"高质量待核实 {stats['high_quality_pending']} 项；"
        f"机会型候选 {stats['opportunity_recommended_total']} 项"
        f"（其中双标签合并 {stats['opportunity_dual_tagged']} 项）；"
        f"已有证据 {stats['evidence_covered']} 项。"
    )


def cmd_run(args) -> int:
    config = load_personal_config()
    payload = run_personal_pipeline(
        config,
        offline=args.offline,
        no_search=args.no_search,
        force=args.force,
        search_limit=args.limit,
    )
    print("完成：")
    _print_summary(payload)
    print(f"周报：{config.digest_path}")
    print(f"网页：{config.dashboard_path}")
    print(f"数据：{config.latest_json_path}")
    if args.open:
        webbrowser.open(config.dashboard_path.as_uri())
        print("已在默认浏览器中打开网页")
    return 0


def cmd_status(args) -> int:
    config = load_personal_config()
    if not config.latest_json_path.exists():
        print("尚未运行，请先执行：python -m personal_radar run")
        return 1
    payload = json.loads(config.latest_json_path.read_text(encoding="utf-8"))
    print(f"最近生成：{payload['generated_at']}")
    print(f"运行模式：{payload['mode']}")
    _print_summary(payload)
    if config.db_path.exists():
        store = PersonalStore(config.db_path)
        try:
            summary = store.summary()
            print(
                f"数据库：赛事 {summary['competitions']}；"
                f"证据 {summary['evidence']}；"
                f"已检索 {summary['checked']}；运行 {summary['runs']} 次"
            )
        finally:
            store.close()
    return 0


def cmd_report(args) -> int:
    config = load_personal_config()
    if not config.latest_json_path.exists():
        print("还没有结果数据，请先执行：python -m personal_radar run")
        return 1
    payload = json.loads(config.latest_json_path.read_text(encoding="utf-8"))
    write_personal_reports(config, payload)
    print(f"周报：{config.digest_path}")
    print(f"网页：{config.dashboard_path}")
    if args.open:
        webbrowser.open(config.dashboard_path.as_uri())
        print("已在默认浏览器中打开网页")
    return 0


def cmd_coverage(args) -> int:
    config = load_personal_config()
    if not config.latest_json_path.exists():
        print("还没有结果数据，请先执行：python -m personal_radar run")
        return 1
    payload = json.loads(config.latest_json_path.read_text(encoding="utf-8"))
    rows = payload["high_quality"] if args.quality else payload["all"]
    print(f"共 {len(rows)} 项：")
    for row in rows:
        category = row["category"]
        no = row["catalog_no"]
        if args.quality:
            status = row.get("high_quality_status") or "未评估"
            score = row.get("high_quality_score")
            evidence = row.get("evidence_count", 0)
        else:
            status = row.get("opportunity_status") or "未评估"
            score = row.get("opportunity_score")
            evidence = row.get("evidence_count", 0)
        print(
            f"{no:>3} {category} {row['name']} | {status} | "
            f"{score if score is not None else '-'} 分 | 证据 {evidence}"
        )
    return 0


def cmd_doctor(args) -> int:
    config = load_personal_config()
    problems: list[str] = []
    notes: list[str] = []
    if not config.catalog_path.exists():
        problems.append(f"目录文件不存在：{config.catalog_path}")
    if not config.display_candidates_path.exists():
        notes.append("展示版快照不存在；首轮会只使用自用版检索")
    config.ensure_dirs()
    try:
        store = PersonalStore(config.db_path)
        store.close()
    except Exception as exc:  # noqa: BLE001
        problems.append(f"数据库不可用：{exc}")
    print(f"自用版配置：{config.root}")
    print("依赖与目录：正常" if not problems else "发现问题：")
    for item in problems:
        print(f"  - {item}")
    for item in notes:
        print(f"  注意：{item}")
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    _utf8()
    parser = argparse.ArgumentParser(
        prog="personal_radar",
        description="目录专用的自用版计算机竞赛雷达",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="检索目录内赛事并生成双榜")
    run.add_argument("--offline", action="store_true", help="不联网，只用已有证据")
    run.add_argument(
        "--no-search", action="store_true", help="不执行新检索，只重新评估"
    )
    run.add_argument("--force", action="store_true", help="忽略刷新间隔重新检索")
    run.add_argument(
        "--limit", type=int, default=None, help="本轮最多定向检索多少个赛事"
    )
    run.add_argument("--open", action="store_true", help="生成后打开网页")
    run.set_defaults(func=cmd_run)

    report = sub.add_parser("report", help="用上次结果重新生成报告和网页")
    report.add_argument("--open", action="store_true", help="生成后打开网页")
    report.set_defaults(func=cmd_report)

    status = sub.add_parser("status", help="查看最近一次结果与数据库状态")
    status.set_defaults(func=cmd_status)

    coverage = sub.add_parser("coverage", help="查看目录覆盖与当前状态")
    coverage.add_argument(
        "--quality", action="store_true", help="只列出高质量榜候选"
    )
    coverage.set_defaults(func=cmd_coverage)

    doctor = sub.add_parser("doctor", help="检查目录、目录结构和数据库")
    doctor.set_defaults(func=cmd_doctor)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

