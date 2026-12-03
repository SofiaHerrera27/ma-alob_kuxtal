"""SQLite persistence layer for Kuxtal RAG, curation metadata, gaps, contradictions, and LEAF evaluations."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from app.config import DB_PATH


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


@contextmanager
def db_session(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    with db_session(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT NOT NULL,
                title TEXT NOT NULL,
                source_name TEXT NOT NULL,
                pub_date TEXT NOT NULL,
                expiry_date TEXT NOT NULL,
                trust_level TEXT NOT NULL,
                topic TEXT NOT NULL,
                audience TEXT NOT NULL,
                min_age INTEGER NOT NULL,
                language TEXT NOT NULL DEFAULT 'es-MX',
                status TEXT NOT NULL DEFAULT 'vigente',
                page_count INTEGER NOT NULL DEFAULT 1,
                file_path TEXT NOT NULL,
                checksum TEXT NOT NULL,
                created_at TEXT NOT NULL,
                last_reviewed_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                doc_id INTEGER NOT NULL,
                page_number INTEGER NOT NULL,
                chunk_index INTEGER NOT NULL,
                text TEXT NOT NULL,
                min_age INTEGER NOT NULL,
                topic TEXT NOT NULL,
                audience TEXT NOT NULL,
                language TEXT NOT NULL,
                trust_level TEXT NOT NULL,
                source_name TEXT NOT NULL,
                doc_title TEXT NOT NULL,
                pub_date TEXT NOT NULL,
                expiry_date TEXT NOT NULL,
                embedding_json TEXT NOT NULL,
                FOREIGN KEY (doc_id) REFERENCES documents(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_chunks_age_lang ON chunks(min_age, language, topic);
            CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_id);

            CREATE TABLE IF NOT EXISTS contradictions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                doc_a_id INTEGER NOT NULL,
                doc_b_id INTEGER NOT NULL,
                chunk_a_id INTEGER NOT NULL,
                chunk_b_id INTEGER NOT NULL,
                topic TEXT NOT NULL,
                conflict_type TEXT NOT NULL,
                summary TEXT NOT NULL,
                excerpt_a TEXT NOT NULL,
                excerpt_b TEXT NOT NULL,
                severity TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                resolution_note TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (doc_a_id) REFERENCES documents(id) ON DELETE CASCADE,
                FOREIGN KEY (doc_b_id) REFERENCES documents(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS content_gaps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                query_hash TEXT NOT NULL UNIQUE,
                anonymized_query TEXT NOT NULL,
                bracket_id TEXT NOT NULL,
                detected_topic TEXT NOT NULL,
                language TEXT NOT NULL,
                hit_count INTEGER NOT NULL DEFAULT 1,
                last_seen_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                suggested_pdf_topic TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS eval_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trigger_reason TEXT NOT NULL,
                total_cases INTEGER NOT NULL,
                passed_cases INTEGER NOT NULL,
                pass_rate REAL NOT NULL,
                avg_leaf_accuracy REAL NOT NULL,
                avg_leaf_language REAL NOT NULL,
                avg_leaf_relevance REAL NOT NULL,
                avg_leaf_cultural REAL NOT NULL,
                avg_leaf_safety REAL NOT NULL,
                avg_leaf_overall REAL NOT NULL,
                regression_count INTEGER NOT NULL DEFAULT 0,
                details_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS community_feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                language TEXT NOT NULL,
                bracket_id TEXT NOT NULL,
                topic TEXT NOT NULL,
                helpful INTEGER NOT NULL,
                inclusive INTEGER NOT NULL,
                comment TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );
            """
        )


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return dict(row)


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]
