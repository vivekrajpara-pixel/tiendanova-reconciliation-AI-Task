"""SQLite database layer for persisting reconciliation results."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from typing import Optional

from config import DATABASE_PATH
from models.schemas import (
    Discrepancy,
    DiscrepancyType,
    MatchResult,
    ReconciliationSummary,
)


def get_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    """Create a database connection."""
    path = db_path or DATABASE_PATH
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def get_db(db_path: Optional[str] = None):
    """Context manager for database connections."""
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Optional[str] = None):
    """Initialize database tables."""
    with get_db(db_path) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS reconciliation_runs (
                run_id TEXT PRIMARY KEY,
                run_timestamp TEXT NOT NULL,
                date_range_start TEXT NOT NULL,
                date_range_end TEXT NOT NULL,
                total_orders INTEGER NOT NULL,
                total_settlements INTEGER NOT NULL,
                matched_transactions INTEGER NOT NULL,
                match_rate_percent REAL NOT NULL,
                total_discrepancies INTEGER NOT NULL,
                discrepancy_breakdown TEXT NOT NULL,
                total_order_amount REAL NOT NULL,
                total_settlement_amount REAL NOT NULL,
                total_fees REAL NOT NULL,
                unmatched_order_amount REAL NOT NULL,
                unmatched_settlement_amount REAL NOT NULL,
                alerts TEXT NOT NULL DEFAULT '[]'
            );

            CREATE TABLE IF NOT EXISTS matches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                order_id TEXT NOT NULL,
                transaction_id TEXT NOT NULL,
                provider_transaction_id TEXT NOT NULL,
                order_amount REAL NOT NULL,
                settlement_amount REAL NOT NULL,
                settlement_gross_amount REAL NOT NULL,
                fees REAL NOT NULL,
                currency TEXT NOT NULL,
                country TEXT NOT NULL,
                authorization_date TEXT NOT NULL,
                settlement_date TEXT NOT NULL,
                confidence_score INTEGER NOT NULL,
                match_method TEXT NOT NULL,
                amount_variance_percent REAL NOT NULL,
                days_to_settle INTEGER NOT NULL,
                FOREIGN KEY (run_id) REFERENCES reconciliation_runs(run_id)
            );

            CREATE TABLE IF NOT EXISTS discrepancies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                discrepancy_type TEXT NOT NULL,
                order_id TEXT,
                transaction_id TEXT,
                provider_transaction_id TEXT,
                expected_amount REAL,
                actual_amount REAL,
                currency TEXT,
                country TEXT,
                date TEXT,
                details TEXT NOT NULL DEFAULT '',
                amount_variance_percent REAL,
                FOREIGN KEY (run_id) REFERENCES reconciliation_runs(run_id)
            );

            CREATE INDEX IF NOT EXISTS idx_matches_run_id ON matches(run_id);
            CREATE INDEX IF NOT EXISTS idx_discrepancies_run_id ON discrepancies(run_id);
            CREATE INDEX IF NOT EXISTS idx_discrepancies_type ON discrepancies(discrepancy_type);
            CREATE INDEX IF NOT EXISTS idx_matches_country ON matches(country);
            CREATE INDEX IF NOT EXISTS idx_discrepancies_country ON discrepancies(country);
        """)


def save_reconciliation_run(
    conn: sqlite3.Connection,
    summary: ReconciliationSummary,
    matches: list[MatchResult],
    discrepancies: list[Discrepancy],
):
    """Persist a full reconciliation run."""
    conn.execute(
        """INSERT INTO reconciliation_runs
           (run_id, run_timestamp, date_range_start, date_range_end,
            total_orders, total_settlements, matched_transactions,
            match_rate_percent, total_discrepancies, discrepancy_breakdown,
            total_order_amount, total_settlement_amount, total_fees,
            unmatched_order_amount, unmatched_settlement_amount, alerts)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            summary.run_id,
            summary.run_timestamp.isoformat(),
            summary.date_range_start.isoformat(),
            summary.date_range_end.isoformat(),
            summary.total_orders,
            summary.total_settlements,
            summary.matched_transactions,
            summary.match_rate_percent,
            summary.total_discrepancies,
            json.dumps(summary.discrepancy_breakdown),
            summary.total_order_amount,
            summary.total_settlement_amount,
            summary.total_fees,
            summary.unmatched_order_amount,
            summary.unmatched_settlement_amount,
            json.dumps(summary.alerts),
        ),
    )

    for m in matches:
        conn.execute(
            """INSERT INTO matches
               (run_id, order_id, transaction_id, provider_transaction_id,
                order_amount, settlement_amount, settlement_gross_amount, fees,
                currency, country, authorization_date, settlement_date,
                confidence_score, match_method, amount_variance_percent, days_to_settle)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                summary.run_id,
                m.order_id,
                m.transaction_id,
                m.provider_transaction_id,
                m.order_amount,
                m.settlement_amount,
                m.settlement_gross_amount,
                m.fees,
                m.currency.value,
                m.country.value,
                m.authorization_date.isoformat(),
                m.settlement_date.isoformat(),
                m.confidence_score,
                m.match_method,
                m.amount_variance_percent,
                m.days_to_settle,
            ),
        )

    for d in discrepancies:
        conn.execute(
            """INSERT INTO discrepancies
               (run_id, discrepancy_type, order_id, transaction_id,
                provider_transaction_id, expected_amount, actual_amount,
                currency, country, date, details, amount_variance_percent)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                summary.run_id,
                d.discrepancy_type.value,
                d.order_id,
                d.transaction_id,
                d.provider_transaction_id,
                d.expected_amount,
                d.actual_amount,
                d.currency.value if d.currency else None,
                d.country.value if d.country else None,
                d.date.isoformat() if d.date else None,
                d.details,
                d.amount_variance_percent,
            ),
        )


def get_run_summary(conn: sqlite3.Connection, run_id: str) -> Optional[dict]:
    """Retrieve a reconciliation run summary."""
    row = conn.execute(
        "SELECT * FROM reconciliation_runs WHERE run_id = ?", (run_id,)
    ).fetchone()
    if not row:
        return None
    result = dict(row)
    result["discrepancy_breakdown"] = json.loads(result["discrepancy_breakdown"])
    result["alerts"] = json.loads(result["alerts"])
    return result


def get_run_matches(conn: sqlite3.Connection, run_id: str) -> list[dict]:
    """Retrieve matches for a reconciliation run."""
    rows = conn.execute(
        "SELECT * FROM matches WHERE run_id = ?", (run_id,)
    ).fetchall()
    return [dict(r) for r in rows]


def get_run_discrepancies(
    conn: sqlite3.Connection,
    run_id: str,
    discrepancy_type: Optional[str] = None,
    country: Optional[str] = None,
) -> list[dict]:
    """Retrieve discrepancies with optional filters."""
    query = "SELECT * FROM discrepancies WHERE run_id = ?"
    params: list = [run_id]

    if discrepancy_type:
        query += " AND discrepancy_type = ?"
        params.append(discrepancy_type)

    if country:
        query += " AND country = ?"
        params.append(country)

    rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


def list_runs(conn: sqlite3.Connection) -> list[dict]:
    """List all reconciliation runs."""
    rows = conn.execute(
        "SELECT run_id, run_timestamp, date_range_start, date_range_end, "
        "matched_transactions, total_discrepancies, match_rate_percent "
        "FROM reconciliation_runs ORDER BY run_timestamp DESC"
    ).fetchall()
    return [dict(r) for r in rows]
