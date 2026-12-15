"""自用版 SQLite 持久化。

自用版使用独立数据库，不修改展示版 radar.db。
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .catalog import CatalogCompetition
from .evidence import Evidence, now_iso


class PersonalStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self._migrate()

    def close(self) -> None:
        self.conn.close()

    def _migrate(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS competitions (
                catalog_no INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                department TEXT NOT NULL,
                owner TEXT NOT NULL,
                cs_fit TEXT NOT NULL,
                cs_reason TEXT NOT NULL,
                planned INTEGER NOT NULL,
                high_quality_candidate INTEGER NOT NULL,
                opportunity_candidate INTEGER NOT NULL,
                last_checked TEXT,
                last_search_ok INTEGER,
                last_search_note TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS evidence (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                competition_no INTEGER NOT NULL,
                kind TEXT NOT NULL,
                title TEXT NOT NULL,
                url TEXT NOT NULL,
                snippet TEXT NOT NULL,
                source_type TEXT NOT NULL,
                published_at TEXT,
                fetched_at TEXT NOT NULL,
                query TEXT NOT NULL DEFAULT '',
                strength INTEGER NOT NULL DEFAULT 1,
                fingerprint TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_evidence_comp
                ON evidence(competition_no, strength DESC, fetched_at DESC);

            CREATE TABLE IF NOT EXISTS assessments (
                catalog_no INTEGER PRIMARY KEY,
                high_quality_score INTEGER,
                high_quality_status TEXT,
                opportunity_score INTEGER,
                opportunity_status TEXT,
                assessment_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                started_at TEXT NOT NULL,
                finished_at TEXT NOT NULL,
                mode TEXT NOT NULL,
                stats_json TEXT NOT NULL
            );
            """
        )
        self.conn.commit()

    def upsert_competition(self, item: CatalogCompetition) -> None:
        self.conn.execute(
            """
            INSERT INTO competitions (
                catalog_no, name, category, department, owner, cs_fit, cs_reason,
                planned, high_quality_candidate, opportunity_candidate, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(catalog_no) DO UPDATE SET
                name=excluded.name,
                category=excluded.category,
                department=excluded.department,
                owner=excluded.owner,
                cs_fit=excluded.cs_fit,
                cs_reason=excluded.cs_reason,
                planned=excluded.planned,
                high_quality_candidate=excluded.high_quality_candidate,
                opportunity_candidate=excluded.opportunity_candidate,
                updated_at=excluded.updated_at
            """,
            (
                item.no,
                item.name,
                item.category,
                item.department,
                item.owner,
                item.cs_fit,
                item.cs_reason,
                int(item.planned),
                int(item.high_quality_candidate),
                int(item.opportunity_candidate),
                now_iso(),
            ),
        )

    def sync_catalog(self, items: list[CatalogCompetition]) -> None:
        for item in items:
            self.upsert_competition(item)
        self.conn.commit()

    def prune_to_catalog(self, catalog_numbers: set[int]) -> dict:
        """从自用库删除已从工作目录移除的赛事及其历史证据。"""
        numbers = sorted(catalog_numbers)
        if not numbers:
            return {"competitions": 0, "evidence": 0, "assessments": 0}
        placeholders = ",".join("?" for _ in numbers)
        evidence = self.conn.execute(
            f"DELETE FROM evidence WHERE competition_no NOT IN ({placeholders})",
            numbers,
        ).rowcount
        assessments = self.conn.execute(
            f"DELETE FROM assessments WHERE catalog_no NOT IN ({placeholders})",
            numbers,
        ).rowcount
        competitions = self.conn.execute(
            f"DELETE FROM competitions WHERE catalog_no NOT IN ({placeholders})",
            numbers,
        ).rowcount
        self.conn.commit()
        return {
            "competitions": competitions,
            "evidence": evidence,
            "assessments": assessments,
        }

    def add_evidence(self, item: Evidence) -> bool:
        cur = self.conn.execute(
            """
            INSERT INTO evidence (
                competition_no, kind, title, url, snippet, source_type,
                published_at, fetched_at, query, strength, fingerprint, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(fingerprint) DO UPDATE SET
                source_type=excluded.source_type,
                strength=excluded.strength,
                fetched_at=excluded.fetched_at,
                snippet=CASE
                    WHEN length(excluded.snippet) > length(evidence.snippet)
                    THEN excluded.snippet ELSE evidence.snippet END
            """,
            (
                item.competition_no,
                item.kind,
                item.title[:500],
                item.url[:2000],
                item.snippet[:30000],
                item.source_type,
                item.published_at,
                item.fetched_at,
                item.query[:500],
                item.strength,
                item.fingerprint,
                now_iso(),
            ),
        )
        return cur.rowcount > 0

    def commit(self) -> None:
        self.conn.commit()

    def evidence_for(
        self, competition_no: int, *, limit: int = 30
    ) -> list[Evidence]:
        rows = self.conn.execute(
            """
            SELECT * FROM evidence
            WHERE competition_no = ?
            ORDER BY strength DESC, fetched_at DESC, id DESC
            LIMIT ?
            """,
            (competition_no, limit),
        ).fetchall()
        return [
            Evidence(
                competition_no=int(row["competition_no"]),
                kind=row["kind"],
                title=row["title"],
                url=row["url"],
                snippet=row["snippet"],
                source_type=row["source_type"],
                published_at=row["published_at"],
                fetched_at=row["fetched_at"],
                query=row["query"],
                strength=int(row["strength"]),
            )
            for row in rows
        ]

    def mark_search(
        self,
        competition_no: int,
        *,
        checked_at: str,
        ok: bool,
        note: str,
    ) -> None:
        self.conn.execute(
            """
            UPDATE competitions
            SET last_checked=?, last_search_ok=?, last_search_note=?
            WHERE catalog_no=?
            """,
            (checked_at, int(ok), note[:1000], competition_no),
        )

    def competition_state(self) -> dict[int, dict]:
        rows = self.conn.execute(
            "SELECT catalog_no, last_checked, last_search_ok, last_search_note "
            "FROM competitions"
        ).fetchall()
        return {
            int(row["catalog_no"]): {
                "last_checked": row["last_checked"],
                "last_search_ok": (
                    None if row["last_search_ok"] is None else bool(row["last_search_ok"])
                ),
                "last_search_note": row["last_search_note"],
            }
            for row in rows
        }

    def save_assessment(
        self,
        competition_no: int,
        *,
        high_quality_score: int | None,
        high_quality_status: str | None,
        opportunity_score: int | None,
        opportunity_status: str | None,
        payload: dict,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO assessments (
                catalog_no, high_quality_score, high_quality_status,
                opportunity_score, opportunity_status, assessment_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(catalog_no) DO UPDATE SET
                high_quality_score=excluded.high_quality_score,
                high_quality_status=excluded.high_quality_status,
                opportunity_score=excluded.opportunity_score,
                opportunity_status=excluded.opportunity_status,
                assessment_json=excluded.assessment_json,
                updated_at=excluded.updated_at
            """,
            (
                competition_no,
                high_quality_score,
                high_quality_status,
                opportunity_score,
                opportunity_status,
                json.dumps(payload, ensure_ascii=False),
                now_iso(),
            ),
        )

    def save_run(self, *, started_at: str, mode: str, stats: dict) -> None:
        self.conn.execute(
            """
            INSERT INTO runs(started_at, finished_at, mode, stats_json)
            VALUES (?, ?, ?, ?)
            """,
            (
                started_at,
                now_iso(),
                mode,
                json.dumps(stats, ensure_ascii=False),
            ),
        )
        self.conn.commit()

    def summary(self) -> dict:
        competitions = self.conn.execute(
            "SELECT COUNT(*) FROM competitions"
        ).fetchone()[0]
        evidence = self.conn.execute(
            "SELECT COUNT(*) FROM evidence"
        ).fetchone()[0]
        checked = self.conn.execute(
            "SELECT COUNT(*) FROM competitions "
            "WHERE last_checked IS NOT NULL AND opportunity_candidate = 1"
        ).fetchone()[0]
        runs = self.conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        return {
            "competitions": competitions,
            "evidence": evidence,
            "checked": checked,
            "runs": runs,
        }

