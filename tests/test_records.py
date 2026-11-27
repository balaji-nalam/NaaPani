import csv
import io
import json
import re
import sqlite3
import uuid

import pytest

from naapani import create_app
from naapani.database import initialize_database


DETAILS = {
    "employer": "Ravi",
    "worksite": None,
    "work_date": "2026-11-27",
    "daily_wage": 700,
    "days_worked": "2",
    "overtime_hours": None,
    "amount_received": 500,
}


@pytest.fixture()
def app(tmp_path):
    return create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": str(tmp_path / "records.sqlite3"),
            "SARVAM_API_KEY": "",
            "SECRET_KEY": "records-test-secret",
        }
    )


@pytest.fixture()
def client(app):
    return app.test_client()


def csrf_token(client):
    page = client.get("/").data
    match = re.search(rb'id="csrf-token" type="hidden" value="([^"]+)"', page)
    assert match
    return match.group(1).decode()


def record_payload(
    client,
    *,
    details=None,
    transcript="I worked for Ravi.",
    request_id=None,
    confirmed=True,
):
    return {
        "csrf_token": csrf_token(client),
        "confirmed": confirmed,
        "request_id": request_id or str(uuid.uuid4()),
        "transcript": transcript,
        "details": dict(DETAILS if details is None else details),
    }


def save_record(client, **kwargs):
    return client.post("/api/work-records", json=record_payload(client, **kwargs))


def test_create_calculates_exact_earned_and_pending_values(client):
    response = save_record(client)

    assert response.status_code == 201
    record = response.get_json()
    assert record["total_earned"] == "1400.00"
    assert record["pending_balance"] == "900.00"
    assert record["days_worked"] == "2.00"
    assert record["overtime_hours"] is None
    assert record["amount_received"] == 500
    assert record["duplicate"] is False
    assert record["created_at"]
    assert record["updated_at"]


def test_explicit_zero_payment_is_saved_without_assuming_missing_payment(client):
    details = dict(DETAILS, amount_received=0)
    response = save_record(client, details=details)

    assert response.status_code == 201
    assert response.get_json()["amount_received"] == 0
    assert response.get_json()["pending_balance"] == "1400.00"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("employer", None),
        ("employer", "   "),
        ("work_date", None),
        ("work_date", ""),
        ("days_worked", None),
        ("amount_received", None),
    ],
)
def test_create_rejects_missing_required_record_values(client, field, value):
    details = dict(DETAILS)
    details[field] = value
    response = save_record(client, details=details)

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_work_record"
    assert client.get("/api/work-records").get_json()["count"] == 0


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("daily_wage", -1),
        ("days_worked", -1),
        ("days_worked", 0),
        ("amount_received", -1),
        ("overtime_hours", -1),
    ],
)
def test_create_rejects_negative_or_zero_required_numeric_values(client, field, value):
    details = dict(DETAILS)
    details[field] = value
    response = save_record(client, details=details)

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_work_record"


def test_create_rejects_fractional_rupee_and_more_than_two_day_decimals(client):
    fractional_wage = dict(DETAILS, daily_wage="700.50")
    too_precise_days = dict(DETAILS, days_worked="1.001")

    assert save_record(client, details=fractional_wage).status_code == 400
    assert save_record(client, details=too_precise_days).status_code == 400


def test_overpayment_is_reported_as_negative_balance(client):
    details = dict(DETAILS, daily_wage=700, days_worked=1, amount_received=900)
    response = save_record(client, details=details)

    assert response.status_code == 201
    assert response.get_json()["total_earned"] == "700.00"
    assert response.get_json()["pending_balance"] == "-200.00"


def test_duplicate_submission_with_same_request_id_is_idempotent(client):
    payload = record_payload(client)
    first = client.post("/api/work-records", json=payload)
    second = client.post("/api/work-records", json=payload)

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.get_json()["id"] == first.get_json()["id"]
    assert second.get_json()["duplicate"] is True
    assert client.get("/api/work-records").get_json()["count"] == 1


def test_reused_request_id_with_different_values_is_rejected(client):
    payload = record_payload(client)
    assert client.post("/api/work-records", json=payload).status_code == 201
    changed_payload = dict(payload)
    changed_payload["details"] = dict(DETAILS, amount_received=0)

    response = client.post("/api/work-records", json=changed_payload)

    assert response.status_code == 409
    assert response.get_json()["error"]["code"] == "duplicate_request_conflict"


def test_create_requires_explicit_confirmation_and_csrf(client):
    payload = record_payload(client, confirmed=False)
    response = client.post("/api/work-records", json=payload)
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "confirmation_required"

    payload = record_payload(client)
    payload.pop("csrf_token")
    response = client.post("/api/work-records", json=payload)
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "csrf_failed"


def test_extraction_preserves_missing_fields_without_defaulting_days_or_payment(
    app, client, monkeypatch
):
    app.config["SARVAM_API_KEY"] = "server-only-test-key"
    extracted = {
        "employer": "Ravi",
        "worksite": None,
        "work_date": None,
        "daily_wage": 700,
        "days_worked": None,
        "overtime_hours": None,
        "amount_received": None,
    }
    monkeypatch.setattr("naapani.extract_work_details", lambda *args: extracted)
    token = csrf_token(client)

    response = client.post(
        "/api/extract",
        json={
            "csrf_token": token,
            "transcript": "I worked for Ravi.",
            "language_code": "en-IN",
        },
    )

    assert response.status_code == 200
    result = response.get_json()
    assert result["days_worked"] is None
    assert result["amount_received"] is None
    assert client.get("/api/work-records").get_json()["count"] == 0


def test_extraction_uses_backend_sdk_and_structured_response_without_live_call(
    app, client, monkeypatch
):
    from types import SimpleNamespace

    app.config["SARVAM_API_KEY"] = "server-only-test-key"
    captured = {}
    extracted = {
        "employer": "Ravi",
        "worksite": None,
        "work_date": None,
        "daily_wage": 700,
        "days_worked": 2,
        "overtime_hours": None,
        "amount_received": 500,
    }

    class FakeClient:
        def __init__(self, **kwargs):
            captured["client"] = kwargs
            self.chat = SimpleNamespace(completions=self.complete)

        def complete(self, **kwargs):
            captured["call"] = kwargs
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content=json.dumps(extracted)
                        )
                    )
                ]
            )

    monkeypatch.setattr("naapani.extraction.SarvamAI", FakeClient)
    token = csrf_token(client)
    response = client.post(
        "/api/extract",
        json={
            "csrf_token": token,
            "transcript": "నేను రవి దగ్గర పని చేశాను",
            "language_code": "te-IN",
        },
    )

    assert response.status_code == 200
    assert response.get_json()["days_worked"] == "2.00"
    assert captured["client"]["api_subscription_key"] == "server-only-test-key"
    assert captured["call"]["model"] == "sarvam-105b"
    assert captured["call"]["response_format"]["type"] == "json_schema"
    assert captured["call"]["messages"][1]["content"] == "నేను రవి దగ్గర పని చేశాను"
    assert client.get("/api/work-records").get_json()["count"] == 0

def test_list_detail_and_filters_support_multiple_employers_and_dates(client):
    assert save_record(client).status_code == 201
    assert save_record(
        client,
        details=dict(
            DETAILS,
            employer="Sita",
            work_date="2026-11-28",
            daily_wage=800,
            days_worked="1.5",
            amount_received=0,
            overtime_hours="2.25",
        ),
    ).status_code == 201
    assert save_record(
        client,
        details=dict(DETAILS, employer="Ravi", work_date="2026-11-20"),
    ).status_code == 201

    records = client.get("/api/work-records").get_json()["records"]
    assert len(records) == 3
    assert records[0]["work_date"] == "2026-11-28"
    record_id = records[0]["id"]
    assert client.get(f"/api/work-records/{record_id}").get_json()["id"] == record_id

    filtered = client.get(
        "/api/work-records?employer=rav&date_from=2026-11-25&date_to=2026-11-30"
    ).get_json()
    assert filtered["count"] == 1
    assert filtered["records"][0]["employer"] == "Ravi"

    assert client.get("/api/work-records?date_from=bad").status_code == 400
    assert client.get(
        "/api/work-records?date_from=2026-11-30&date_to=2026-11-01"
    ).status_code == 400
    assert client.get("/api/work-records/999").status_code == 404


def test_employer_summaries_do_not_combine_employers(client):
    save_record(client)
    save_record(
        client,
        details=dict(
            DETAILS,
            employer="Ravi",
            work_date="2026-11-28",
            daily_wage=800,
            days_worked="1",
            amount_received=800,
            overtime_hours="1.5",
        ),
    )
    save_record(
        client,
        details=dict(
            DETAILS,
            employer="Sita",
            daily_wage=500,
            days_worked="2",
            amount_received=0,
            overtime_hours="3",
        ),
    )

    summaries = client.get("/api/employers/summary").get_json()["summaries"]

    assert summaries == [
        {
            "employer": "Ravi",
            "total_earned": "2200.00",
            "total_received": 1300,
            "pending_balance": "900.00",
            "record_count": 2,
            "overtime_hours": "1.50",
        },
        {
            "employer": "Sita",
            "total_earned": "1000.00",
            "total_received": 0,
            "pending_balance": "1000.00",
            "record_count": 1,
            "overtime_hours": "3.00",
        },
    ]


def test_summary_does_not_assume_unreported_overtime_is_zero(client):
    save_record(client)

    summary = client.get("/api/employers/summary").get_json()["summaries"][0]

    assert summary["overtime_hours"] is None


def test_pending_balance_lookup_uses_saved_records_and_handles_no_match(client):
    save_record(client)
    response = client.get("/api/pending-balance?question=How%20much%20does%20Ravi%20still%20owe%20me%3F")

    assert response.get_json() == {
        "found": True,
        "employer": "Ravi",
        "total_earned": "1400.00",
        "total_received": 500,
        "pending_balance": "900.00",
        "record_count": 1,
    }
    missing = client.get("/api/pending-balance?employer=Unknown")
    assert missing.get_json() == {
        "found": False,
        "employer": "Unknown",
        "record_count": 0,
    }
    assert client.get("/api/pending-balance").status_code == 400


def test_patch_update_changes_values_and_recalculates_wages(client):
    created = save_record(client).get_json()
    token = csrf_token(client)
    response = client.patch(
        f"/api/work-records/{created['id']}",
        json={
            "csrf_token": token,
            "confirmed": True,
            "details": {"amount_received": 1400, "days_worked": "3"},
        },
    )

    assert response.status_code == 200
    updated = response.get_json()
    assert updated["amount_received"] == 1400
    assert updated["days_worked"] == "3.00"
    assert updated["total_earned"] == "2100.00"
    assert updated["pending_balance"] == "700.00"
    assert updated["updated_at"] >= updated["created_at"]
    assert client.put(
        f"/api/work-records/{created['id']}",
        json={
            "csrf_token": token,
            "confirmed": True,
            "details": {"amount_received": 0},
        },
    ).status_code == 400


def test_put_replaces_a_complete_record(client):
    created = save_record(client).get_json()
    replacement = dict(
        DETAILS,
        employer="Sita",
        work_date="2026-11-28",
        daily_wage=800,
        days_worked="1.5",
        overtime_hours="0.5",
        amount_received=0,
    )
    response = client.put(
        f"/api/work-records/{created['id']}",
        json={
            "csrf_token": csrf_token(client),
            "confirmed": True,
            "details": replacement,
            "transcript": "I worked for Sita.",
        },
    )

    assert response.status_code == 200
    result = response.get_json()
    assert result["employer"] == "Sita"
    assert result["days_worked"] == "1.50"
    assert result["total_earned"] == "1200.00"
    assert result["pending_balance"] == "1200.00"
    assert result["transcript"] == "I worked for Sita."


def test_delete_requires_confirmation_and_removes_record(client):
    created = save_record(client).get_json()
    token = csrf_token(client)
    path = f"/api/work-records/{created['id']}"

    response = client.delete(
        path,
        json={"csrf_token": token, "confirmed": False},
    )
    assert response.status_code == 400
    assert client.get(path).status_code == 200

    response = client.delete(
        path,
        json={"csrf_token": token, "confirmed": True},
    )
    assert response.status_code == 200
    assert client.get(path).status_code == 404
    assert client.get("/api/work-records").get_json()["count"] == 0


def test_csv_export_applies_filters_and_escapes_spreadsheet_formulas(client):
    details = dict(DETAILS, employer="=SUM(1,1)")
    save_record(client, details=details, transcript="=2+2")
    response = client.get("/api/work-records.csv?date_from=2026-11-27")

    assert response.status_code == 200
    assert response.mimetype == "text/csv"
    rows = list(csv.reader(io.StringIO(response.get_data(as_text=True))))
    assert rows[1][0] == "'=SUM(1,1)"
    assert rows[1][9] == "'=2+2"
    assert len(rows) == 2
    assert "attachment" in response.headers["Content-Disposition"]


def test_database_constraints_reject_invalid_values(app):
    connection = sqlite3.connect(app.config["DATABASE_PATH"])
    try:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """
                INSERT INTO work_records (
                    employer, worksite, work_date, daily_wage, days_worked,
                    overtime_hours, amount_received, transcript
                ) VALUES ('', NULL, '2026-11-27', 700, '1.00', NULL, 0, 'note')
                """
            )
        connection.rollback()
    finally:
        connection.close()


def test_legacy_schema_migrates_existing_rows_without_losing_record(tmp_path):
    database_path = tmp_path / "legacy.sqlite3"
    connection = sqlite3.connect(database_path)
    connection.execute(
        """
        CREATE TABLE work_records (
            id INTEGER PRIMARY KEY,
            employer TEXT NOT NULL,
            worksite TEXT NOT NULL DEFAULT '',
            work_date TEXT NOT NULL,
            daily_wage INTEGER NOT NULL,
            days_worked REAL NOT NULL,
            overtime_hours REAL NOT NULL DEFAULT 0,
            amount_received INTEGER NOT NULL DEFAULT 0,
            transcript TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    connection.execute(
        """
        INSERT INTO work_records (
            id, employer, worksite, work_date, daily_wage, days_worked,
            overtime_hours, amount_received, transcript
        ) VALUES (9, 'Ravi', '', '2026-11-27', 700, 1.2345, 0, 500, 'note')
        """
    )
    connection.commit()
    connection.close()

    initialize_database(database_path)
    app = create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": str(database_path),
            "SECRET_KEY": "migration-test",
        }
    )
    record = app.test_client().get("/api/work-records/9").get_json()

    assert record["id"] == 9
    assert record["days_worked"] == "1.2345"
    assert record["worksite"] is None
    assert record["total_earned"] == "864.15"
