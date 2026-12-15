"""自用版“水赛”周报与静态网页。"""

from __future__ import annotations

import html

from .config import PersonalConfig


def _link_list(sources: list[dict], limit: int = 4) -> list[str]:
    rows: list[str] = []
    seen: set[str] = set()
    for source in sources:
        url = source.get("url") or ""
        if not url or url in seen:
            continue
        seen.add(url)
        rows.append(f"[{source.get('title') or url}]({url})")
        if len(rows) >= limit:
            break
    return rows


def _opportunity_markdown(row: dict) -> list[str]:
    breakdown = row["signal_breakdown"]
    score_text = (
        "人工确认（外部量化证据尚不完整；机器证据分 0/100）"
        if row.get("curated_opportunity")
        else f"{row['opportunity_score']}/100"
    )
    lines = [
        f"### {row['name']}",
        "",
        f"- 状态：**{row['opportunity_status']}**",
        f"- 机会分：{score_text}"
        + (
            ""
            if row.get("curated_opportunity")
            else (
                f"（资格 {breakdown['eligibility']} / 低投入 {breakdown['effort']}"
                f" / 获奖 {breakdown['award']} / 交叉证据 {breakdown['evidence']}）"
            )
        ),
        f"- 目录：{row['category']}；不要求与计算机专业相关",
    ]
    if row.get("curated_opportunity"):
        lines.append(
            "- 人工确认：本人已指定为值得尝试的机会型赛事；"
            "外部获奖比例和投入证据仍以实际检索结果为准"
        )
    if row["reasons"]:
        lines.append(f"- 推荐依据：{'；'.join(row['reasons'][:5])}")
    if row["risks"]:
        lines.append(f"- 风险/缺口：{'；'.join(row['risks'][:4])}")
    if row["tags"]:
        lines.append("- 标签：" + "、".join(row["tags"]))
    links = _link_list(row.get("sources") or [])
    if links:
        lines.append("- 来源：" + "；".join(links))
    lines.append("")
    return lines


def render_markdown(payload: dict) -> str:
    stats = payload["stats"]
    search = payload.get("search") or {}
    if search.get("enabled"):
        search_line = (
            f"本轮定向检索：目标 {search.get('targets', 0)} 项，"
            f"成功 {search.get('completed', 0)} 项，"
            f"失败 {search.get('failed', 0)} 项"
        )
    else:
        search_line = f"本轮定向检索：未联网（{search.get('reason') or payload['mode']}）"
    lines = [
        "# 自用版竞赛机会“水赛”雷达",
        "",
        f"- 生成时间：{payload['generated_at']}",
        f"- 源目录：{payload['catalog']['title']}（{stats['source_catalog_total']} 项）",
        f"- 自用工作目录：{stats['catalog_total']} 项；"
        f"明显非计科专业赛已永久移除 {stats.get('professional_excluded', 0)} 项",
        "- 职责：只筛选机会型“水赛”；不管理高质量竞赛、不判断综测赋分",
        f"- 已排除的本人计划赛事："
        + "、".join(payload["scope"].get("planned_excluded") or ["无"]),
        f"- 搜寻覆盖：已有证据 {stats['evidence_covered']} 项；"
        f"累计定向检索 {stats['searched']} 项",
        f"- {search_line}",
        "",
        "## 机会型“水赛”榜",
        "",
        f"不限目录类别，也不要求与计算机相关。达到推荐条件共 "
        f"{stats['opportunity_recommended_total']} 项，"
        f"其中本人人工确认 {stats.get('opportunity_curated', 0)} 项。",
        "",
    ]
    if not payload["opportunities"]:
        lines.extend(
            [
                "目前没有项目同时满足“可参加、低门槛/低投入、获奖机会”证据。",
                "",
            ]
        )
    else:
        for row in payload["opportunities"]:
            lines.extend(_opportunity_markdown(row))

    pending = payload.get("opportunity_pending") or []
    if pending:
        lines.extend(
            [
                "## 机会候选：证据尚不完整",
                "",
                "以下项目已经查到一些材料，但还不能可靠判定为“值得一试的水赛”：",
                "",
            ]
        )
        for row in pending[:15]:
            lines.append(
                f"- {row['name']}（{row['category']}）："
                f"{row['opportunity_score']}/100，{row['opportunity_status']}；"
                f"已取得 {row['evidence_count']} 条证据"
            )
        lines.append("")

    no_evidence = payload.get("opportunity_no_evidence") or []
    if no_evidence:
        lines.extend(
            [
                "## 机会候选：暂无有效证据",
                "",
                f"目录内有 **{stats.get('opportunity_no_evidence', len(no_evidence))} 项**"
                "已经完成检索但没有取得有效资料。以下不代表已经推荐，"
                "后续由每周任务继续复查：",
                "",
            ]
        )
        for row in no_evidence[:20]:
            lines.append(
                f"- {row['name']}（{row['category']}，{row['department']}）"
            )
        lines.append("")

    lines.extend(
        [
            "## 判定说明",
            "",
            "- 候选池固定为学校认定目录，不搜索目录外赛事。",
            "- 机会型赛事不限目录类别和专业相关性，但要求符合计科本科生参赛条件。",
            "- “没有搜到”不等于“水”；缺少证据不会虚构获奖比例。",
            "- 社区“水赛”评价只作辅助证据，最终仍需以官方规则为准。",
            f"- 完整 {stats['catalog_total']} 项自用工作目录与逐项状态见同目录的 `dashboard.html`。",
            "",
        ]
    )
    return "\n".join(lines)


def _html_sources(sources: list[dict]) -> str:
    seen: set[str] = set()
    links: list[str] = []
    for source in sources:
        url = source.get("url") or ""
        if not url or url in seen:
            continue
        seen.add(url)
        title = html.escape(source.get("title") or url)
        links.append(
            f'<a href="{html.escape(url, quote=True)}" target="_blank" '
            f'rel="noopener">{title}</a>'
        )
        if len(links) >= 4:
            break
    return " · ".join(links)


def _html_card(row: dict) -> str:
    if row.get("curated_opportunity"):
        score_html = '<div class="score">人工<small>确认</small></div>'
    else:
        score_html = (
            f'<div class="score">{row["opportunity_score"]}<small>/100</small></div>'
        )
    tags = "".join(
        f'<span class="tag">{html.escape(tag)}</span>' for tag in row.get("tags") or []
    )
    reasons_html = "".join(
        f"<li>{html.escape(item)}</li>" for item in (row.get("reasons") or [])[:5]
    )
    risks_html = "".join(
        f"<li>{html.escape(item)}</li>" for item in (row.get("risks") or [])[:4]
    )
    breakdown = row["signal_breakdown"]
    extra = (
        '<p class="muted">资格 '
        f"{breakdown['eligibility']} · 低投入 {breakdown['effort']} · "
        f"获奖 {breakdown['award']} · 交叉证据 {breakdown['evidence']}</p>"
    )
    return f"""
    <article class="card">
      <div class="card-head">
        <div><h3>{html.escape(row['name'])}</h3>{tags}</div>
        {score_html}
      </div>
      <p class="meta">{html.escape(row['category'])} · {html.escape(row['department'])}
         · {html.escape(row['opportunity_status'])}
         · 证据置信度 {html.escape(str(row.get('confidence', 0)))}/100</p>
      {extra}
      {f'<div><strong>判断依据</strong><ul>{reasons_html}</ul></div>' if reasons_html else ''}
      {f'<div><strong>风险与缺口</strong><ul>{risks_html}</ul></div>' if risks_html else ''}
      <div class="sources">{_html_sources(row.get('sources') or [])}</div>
    </article>
    """


def render_dashboard(payload: dict) -> str:
    stats = payload["stats"]
    search = payload.get("search") or {}
    search_summary = (
        f"{search.get('completed', 0)}/{search.get('targets', 0)}"
        if search.get("enabled")
        else "离线"
    )
    opportunity = "".join(
        _html_card(row) for row in payload["opportunities"]
    ) or "<p>目前没有足够的交叉证据将某个项目列入机会榜。</p>"
    pending_rows = payload.get("opportunity_pending", [])[:10]
    pending = "".join(
        f"<li>{html.escape(row['name'])}（{html.escape(row['category'])}，"
        f"{row['opportunity_score']}/100，{row['evidence_count']} 条证据）</li>"
        for row in pending_rows
    )
    no_evidence_rows = payload.get("opportunity_no_evidence", [])[:20]
    no_evidence = "".join(
        f"<li>{html.escape(row['name'])}（{html.escape(row['category'])}，"
        f"{html.escape(row['department'])}）</li>"
        for row in no_evidence_rows
    )
    coverage_rows = []
    for row in payload.get("all", []):
        search_state = row.get("search_state") or {}
        if row.get("planned"):
            status = "已规划，排除"
        elif row.get("excluded_professional"):
            status = "明显专业不符，跳过"
        else:
            status = row.get("opportunity_status") or "未评估"
        if row.get("planned") or row.get("excluded_professional"):
            searched = "跳过"
        else:
            searched = "已检索" if search_state.get("last_checked") else "未检索"
        coverage_rows.append(
            "<tr>"
            f"<td>{row['catalog_no']}</td>"
            f"<td>{html.escape(row['category'])}</td>"
            f"<td>{html.escape(row['name'])}</td>"
            f"<td>{searched}</td>"
            f"<td>{row['evidence_count']}</td>"
            f"<td>{html.escape(status)}</td>"
            "</tr>"
        )
    coverage_table = "".join(coverage_rows)
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>自用版竞赛机会雷达</title>
  <style>
    :root{{--ink:#172033;--muted:#647084;--line:#dbe2ec;--blue:#165dff;--bg:#f4f7fb}}
    *{{box-sizing:border-box}} body{{margin:0;background:var(--bg);color:var(--ink);
      font:15px/1.65 system-ui,-apple-system,"Microsoft YaHei",sans-serif}}
    header{{background:#102447;color:white;padding:32px max(24px,calc((100vw - 1180px)/2))}}
    header h1{{margin:0 0 8px}} header p{{margin:4px 0;color:#d6e3ff}}
    main{{max-width:1180px;margin:0 auto;padding:24px}}
    .stats{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}}
    .stat,.card{{background:white;border:1px solid var(--line);border-radius:12px}}
    .stat{{padding:16px}} .stat b{{font-size:26px;display:block}}
    section{{margin-top:30px}} h2{{margin-bottom:5px}}
    .lead{{color:var(--muted);margin-top:0}} .cards{{display:grid;gap:14px}}
    .card{{padding:18px}} .card-head{{display:flex;justify-content:space-between;gap:18px}}
    .card h3{{margin:0 0 7px;font-size:18px}} .score{{font-size:30px;font-weight:700;color:var(--blue)}}
    .score small{{font-size:13px;color:var(--muted)}} .meta,.muted{{color:var(--muted);font-size:13px}}
    .tag{{display:inline-block;padding:2px 8px;border-radius:999px;background:#eaf1ff;
      color:#1647a8;margin:0 6px 4px 0;font-size:12px}}
    .sources{{border-top:1px solid var(--line);margin-top:12px;padding-top:10px;font-size:13px}}
    a{{color:#165dff}} footer{{color:var(--muted);margin:30px 0 50px;font-size:13px}}
    details{{margin-top:12px;background:white;border:1px solid var(--line);border-radius:12px;padding:14px}}
    summary{{cursor:pointer;font-weight:700}} .table-wrap{{overflow:auto;margin-top:12px}}
    table{{width:100%;border-collapse:collapse;font-size:13px}} th,td{{border-bottom:1px solid var(--line);
      padding:7px 8px;text-align:left;vertical-align:top}} th{{position:sticky;top:0;background:#eef3fb}}
  </style>
</head>
<body>
<header>
  <h1>自用版竞赛机会“水赛”雷达</h1>
  <p>自用工作目录已永久移除明显非计科专业赛，只筛选剩余机会型赛事；不管理高质量竞赛，不判断综测赋分。</p>
  <p>生成时间：{html.escape(payload['generated_at'])}</p>
</header>
<main>
  <div class="stats">
    <div class="stat"><b>{stats['catalog_total']}</b>自用工作目录</div>
    <div class="stat"><b>{stats.get('professional_excluded', 0)}</b>专业赛已移除</div>
    <div class="stat"><b>{stats['searched']}</b>已定向检索</div>
    <div class="stat"><b>{search_summary}</b>本轮检索成功</div>
    <div class="stat"><b>{stats['opportunity_recommended_total']}</b>机会型候选</div>
    <div class="stat"><b>{stats.get('opportunity_curated', 0)}</b>本人确认</div>
  </div>
  <section>
    <h2>机会型“水赛”榜</h2>
    <p class="lead">不限目录类别，也不要求与计算机相关；必须满足可参加、低门槛/低投入和获奖机会三组条件。</p>
    <div class="cards">{opportunity}</div>
  </section>
  <section>
    <h2>机会候选：证据尚不完整</h2>
    <p class="lead">下面的项目还不能可靠判定为“值得一试的水赛”。</p>
    <ul>{pending or '<li>暂无</li>'}</ul>
  </section>
  <section>
    <h2>机会候选：暂无有效证据</h2>
    <p class="lead">目录内有 {stats.get('opportunity_no_evidence', 0)} 项已经完成检索但没有取得有效资料；下面不代表推荐。</p>
    <ul>{no_evidence or '<li>暂无</li>'}</ul>
  </section>
  <section>
    <h2>完整目录覆盖</h2>
    <p class="lead">完整 {stats['catalog_total']} 项自用工作目录保留在这里，未推荐项目也能查到当前状态；已移除的专业赛不在表中。</p>
    <details>
      <summary>展开完整 {stats['catalog_total']} 项目录覆盖表</summary>
      <div class="table-wrap">
        <table>
          <thead><tr><th>序号</th><th>类别</th><th>赛事</th>
          <th>检索</th><th>证据数</th><th>当前状态</th></tr></thead>
          <tbody>{coverage_table}</tbody>
        </table>
      </div>
    </details>
  </section>
  <footer>
    社区“水赛”评价只作辅助证据；“没有搜到”不等于“水”，最终以官方规则为准。
  </footer>
</main>
</body>
</html>
"""


def write_personal_reports(config: PersonalConfig, payload: dict) -> None:
    config.digest_path.parent.mkdir(parents=True, exist_ok=True)
    config.digest_path.write_text(render_markdown(payload), encoding="utf-8")
    config.dashboard_path.write_text(render_dashboard(payload), encoding="utf-8")
