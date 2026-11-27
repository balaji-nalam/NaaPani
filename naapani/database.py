import sqlite3
from decimal import Decimal, localcontext
from pathlib import Path

from .records import (
    format_decimal_quantity,
    format_money,
    record_fingerprint,
    work_record_dict,
)


WORK_RECORDS_SCHEMA = """
CREATE TABLE work_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employer TEXT NOT NULL
        CHECK (length(trim(employer)) BETWEEN 1 AND 120),
    worksite TEXT
        CHECK (worksite IS NULL OR length(worksite) <= 120),
    work_date TEXT NOT NULL
        CHECK (
            length(work_date) = 10
            AND work_date GLOB '????-??-??'
            AND date(work_date) = work_date
        ),
    daily_wage INTEGER NOT NULL
        CHECK (typeof(daily_wage) = 'integer' AND daily_wage >= 0),
    days_worked TEXT NOT NULL
        CHECK (
            typeof(days_worked) = 'text'
            AND length(days_worked) <= 32
            AND CAST(days_worked AS NUMERIC) > 0
        ),
    overtime_hours TEXT
        CHECK (
            overtime_hours IS NULL
            OR (
                typeof(overtime_hours) = 'text'
                AND length(overtime_hours) <= 32
                AND CAST(overtime_hours AS NUMERIC) >= 0
            )
        ),
    amount_received INTEGER NOT NULL
        CHECK (typeof(amount_received) = 'integer' AND amount_received >= 0),
    transcript TEXT NOT NULL
        CHECK (length(transcript) BETWEEN 1 AND 5000),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    request_id TEXT UNIQUE,
    request_hash TEXT
);
"""

_RECORD_COLUMNS = """
id, employer, worksite, work_date, daily_wage, days_worked, overtime_hours,
amount_received, transcript, created_at, updated_at
"""


def _legacy_decimal(value):
    return format(Decimal(str(value)), "f")


def _migrate_work_records(connection):
    tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }
    if "work_records" not in tables:
        connection.execute(WORK_RECORDS_SCHEMA)
        return

    columns = {
        row[1] for row in connection.execute("PRAGMA table_info(work_records)")
    }
    if "request_id" in columns:
        return

    legacy_rows = connection.execute(
        """
        SELECT id, employer, worksite, work_date, daily_wage, days_worked,
               overtime_hours, amount_received, transcript, created_at, updated_at
        FROM work_records ORDER BY id
        """
    ).fetchall()
    connection.execute("ALTER TABLE work_records RENAME TO work_records_legacy")
    connection.execute(WORK_RECORDS_SCHEMA)
    for row in legacy_rows:
        values = list(row)
        values[2] = values[2] or None
        values[5] = _legacy_decimal(values[5])
        values[6] = _legacy_decimal(values[6]) if values[6] is not None else None
        connection.execute(
            """
            INSERT INTO work_records (
                id, employer, worksite, work_date, daily_wage, days_worked,
                overtime_hours, amount_received, transcript, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            values,
        )
    connection.execute("DROP TABLE work_records_legacy")


def initialize_database(database_path):
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=5)
    try:
        connection.execute("BEGIN IMMEDIATE")
        _migrate_work_records(connection)
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS work_records_employer_date
            ON work_records (employer COLLATE NOCASE, work_date DESC, id DESC)
            """
        )
        connection.execute("PRAGMA user_version = 2")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _connect(database_path):
    connection = sqlite3.connect(database_path, timeout=5)
    connection.row_factory = sqlite3.Row
    return connection


def check_database(database_path):
    connection = _connect(database_path)
    try:
        connection.execute("SELECT 1 FROM work_records LIMIT 0")
    finally:
        connection.close()


def _filters(where, params, *, employer=None, date_from=None, date_to=None):
    if employer:
        where.append("employer LIKE ? ESCAPE '\\' COLLATE NOCASE")
        escaped = employer.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params.append(f"%{escaped}%")
    if date_from:
        where.append("work_date >= ?")
        params.append(date_from)
    if date_to:
        where.append("work_date <= ?")
        params.append(date_to)


def get_work_records(database_path, *, employer=None, date_from=None, date_to=None):
    connection = _connect(database_path)
    try:
        where = ["1 = 1"]
        params = []
        _filters(
            where,
            params,
            employer=employer,
            date_from=date_from,
            date_to=date_to,
        )
        rows = connection.execute(
            f"""
            SELECT {_RECORD_COLUMNS}
            FROM work_records
            WHERE {" AND ".join(where)}
            ORDER BY work_date DESC, id DESC
            """,
            params,
        ).fetchall()
        return [work_record_dict(row) for row in rows]
    finally:
        connection.close()


def get_work_record(database_path, record_id):
    connection = _connect(database_path)
    try:
        row = connection.execute(
            f"SELECT {_RECORD_COLUMNS} FROM work_records WHERE id = ?",
            (record_id,),
        ).fetchone()
        return work_record_dict(row) if row is not None else None
    finally:
        connection.close()


def create_work_record(database_path, details, transcript, request_id):
    fingerprint = record_fingerprint(details, transcript)
    connection = _connect(database_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            f"SELECT {_RECORD_COLUMNS}, request_hash FROM work_records WHERE request_id = ?",
            (request_id,),
        ).fetchone()
        if existing is not None:
            if existing["request_hash"] != fingerprint:
                connection.rollback()
                return None, False
            connection.commit()
            return work_record_dict(existing), True

        cursor = connection.execute(
            """
            INSERT INTO work_records (
                employer, worksite, work_date, daily_wage, days_worked,
                overtime_hours, amount_received, transcript, request_id, request_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                details["employer"],
                details["worksite"],
                details["work_date"],
                details["daily_wage"],
                details["days_worked"],
                details["overtime_hours"],
                details["amount_received"],
                transcript,
                request_id,
                fingerprint,
            ),
        )
        record_id = cursor.lastrowid
        connection.commit()
        return get_work_record(database_path, record_id), False
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def update_work_record(database_path, record_id, details, transcript):
    connection = _connect(database_path)
    try:
        cursor = connection.execute(
            """
            UPDATE work_records
            SET employer = ?, worksite = ?, work_date = ?, daily_wage = ?,
                days_worked = ?, overtime_hours = ?, amount_received = ?,
                transcript = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                details["employer"],
                details["worksite"],
                details["work_date"],
                details["daily_wage"],
                details["days_worked"],
                details["overtime_hours"],
                details["amount_received"],
                transcript,
                record_id,
            ),
        )
        connection.commit()
        return get_work_record(database_path, record_id) if cursor.rowcount else None
    finally:
        connection.close()


def delete_work_record(database_path, record_id):
    connection = _connect(database_path)
    try:
        cursor = connection.execute("DELETE FROM work_records WHERE id = ?", (record_id,))
        connection.commit()
        return cursor.rowcount == 1
    finally:
        connection.close()


def get_employer_summaries(
    database_path, *, employer=None, date_from=None, date_to=None
):
    records = get_work_records(
        database_path,
        employer=employer,
        date_from=date_from,
        date_to=date_to,
    )
    summaries = {}
    with localcontext() as context:
        context.prec = 100
        for record in records:
            key = record["employer"].casefold()
            summary = summaries.setdefault(
                key,
                {
                    "employer": record["employer"],
                    "total_earned": Decimal("0"),
                    "total_received": 0,
                    "pending_balance": Decimal("0"),
                    "record_count": 0,
                    "overtime_hours": Decimal("0"),
                    "overtime_report_count": 0,
                },
            )
            summary["total_earned"] += Decimal(record["total_earned"])
            summary["total_received"] += record["amount_received"]
            summary["pending_balance"] += Decimal(record["pending_balance"])
            summary["record_count"] += 1
            if record["overtime_hours"] is not None:
                summary["overtime_hours"] += Decimal(record["overtime_hours"])
                summary["overtime_report_count"] += 1

        return [
            {
                "employer": summary["employer"],
                "total_earned": format_money(summary["total_earned"]),
                "total_received": summary["total_received"],
                "pending_balance": format_money(summary["pending_balance"]),
                "record_count": summary["record_count"],
                "overtime_hours": (
                    format_decimal_quantity(summary["overtime_hours"])
                    if summary["overtime_report_count"]
                    else None
                ),
            }
            for summary in sorted(
                summaries.values(), key=lambda item: item["employer"].casefold()
            )
        ]


def get_employer_balance(database_path, employer):
    connection = _connect(database_path)
    try:
        rows = connection.execute(
            f"""
            SELECT {_RECORD_COLUMNS}
            FROM work_records
            WHERE employer = ? COLLATE NOCASE
            ORDER BY work_date DESC, id DESC
            """,
            (employer,),
        ).fetchall()
        if not rows:
            return {"found": False, "employer": employer, "record_count": 0}

        records = [work_record_dict(row) for row in rows]
        with localcontext() as context:
            context.prec = 100
            total_earned = sum(
                (Decimal(row["total_earned"]) for row in records), Decimal("0")
            )
            pending_balance = sum(
                (Decimal(row["pending_balance"]) for row in records),
                Decimal("0"),
            )
            return {
                "found": True,
                "employer": records[0]["employer"],
                "total_earned": format_money(total_earned),
                "total_received": sum(row["amount_received"] for row in records),
                "pending_balance": format_money(pending_balance),
                "record_count": len(records),
            }
    finally:
        connection.close()
