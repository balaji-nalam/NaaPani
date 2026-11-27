import io
import re
import sqlite3

import pytest
import requests

from naapani import create_app
from naapani.speech import REQUEST_TIMEOUT, SARVAM_ENDPOINT


@pytest.fixture()
def app(tmp_path, monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    return create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": str(tmp_path / "naapani-test.sqlite3"),
            "MAX_AUDIO_BYTES": 1024,
            "SARVAM_API_KEY": "",
            "SECRET_KEY": "test-session-secret",
        }
    )


@pytest.fixture()
def client(app):
    return app.test_client()


class FakeResponse:
    def __init__(self, status_code=200, payload=None, json_error=None):
        self.status_code = status_code
        self.payload = payload
        self.json_error = json_error

    def json(self):
        if self.json_error:
            raise self.json_error
        return self.payload


def post_audio(
    client,
    audio=b"sample audio",
    mime_type="audio/webm",
    language_code="en-IN",
    consent=True,
    include_file=True,
    include_csrf=True,
):
    data = {
        "language_code": language_code,
        "consent": "true" if consent else "false",
    }
    if include_csrf:
        data["csrf_token"] = csrf_token(client)
    if include_file:
        data["file"] = (io.BytesIO(audio), "recording.webm", mime_type)

    return client.post(
        "/api/transcribe",
        data=data,
        content_type="multipart/form-data",
    )


def csrf_token(client):
    page = client.get("/")
    match = re.search(rb'id="csrf-token" type="hidden" value="([^"]+)"', page.data)
    assert match
    return match.group(1).decode()


def test_home_page_loads_without_api_key_and_keeps_text_entry_available(client):
    response = client.get("/")
    page = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "NaaPani" in page
    assert "no Sarvam API key configured" in page
    assert 'id="work-notes"' in page
    assert 'id="transcription-consent"' in page


def test_health_endpoint_reports_database_connection(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok", "database": "connected"}


def test_security_headers_and_session_cookie_defaults(client):
    response = client.get("/")

    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "same-origin"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    cookie = response.headers["Set-Cookie"]
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie


def test_database_initialization_creates_work_record_schema(app):
    connection = sqlite3.connect(app.config["DATABASE_PATH"])
    try:
        columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(work_records)")
        }
    finally:
        connection.close()

    assert {
        "id",
        "employer",
        "worksite",
        "work_date",
        "daily_wage",
        "days_worked",
        "overtime_hours",
        "amount_received",
        "transcript",
        "created_at",
        "updated_at",
    } <= columns


def test_successful_transcription_forwards_sarvam_contract(app, client, monkeypatch):
    app.config["SARVAM_API_KEY"] = "server-only-test-key"
    captured = {}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return FakeResponse(
            payload={"transcript": "I worked for Ravi.", "language_code": "en-IN"}
        )

    monkeypatch.setattr("naapani.speech.requests.post", fake_post)
    response = post_audio(client)

    assert response.status_code == 200
    assert response.get_json() == {
        "transcript": "I worked for Ravi.",
        "language_code": "en-IN",
    }
    assert captured["url"] == SARVAM_ENDPOINT
    assert captured["headers"] == {"api-subscription-key": "server-only-test-key"}
    assert captured["data"] == {
        "model": "saaras:v4",
        "mode": "transcribe",
        "language_code": "en-IN",
    }
    assert set(captured["files"]) == {"file"}
    filename, file_content, content_type = captured["files"]["file"]
    assert filename == "recording.webm"
    assert file_content.read() == b"sample audio"
    assert content_type == "audio/webm"
    assert captured["timeout"] == REQUEST_TIMEOUT
    assert captured["allow_redirects"] is False


def test_project_dotenv_key_reaches_speech_backend_without_being_exposed(
    tmp_path, monkeypatch
):
    project_root = tmp_path / "project"
    project_root.mkdir()
    (project_root / ".env").write_text(
        "SARVAM_API_KEY=dotenv-test-key\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("naapani.PROJECT_ROOT", project_root)
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    app = create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": str(tmp_path / "dotenv-test.sqlite3"),
            "SECRET_KEY": "dotenv-test-session-secret",
        }
    )
    captured = {}

    def fake_post(url, **kwargs):
        captured.update(kwargs)
        return FakeResponse(
            payload={"transcript": "I worked for Ravi.", "language_code": "en-IN"}
        )

    monkeypatch.setattr("naapani.speech.requests.post", fake_post)
    client = app.test_client()

    assert b"dotenv-test-key" not in client.get("/").data
    response = post_audio(client)

    assert response.status_code == 200
    assert captured["headers"] == {"api-subscription-key": "dotenv-test-key"}


def test_adjacent_project_env_file_is_loaded_without_exposing_key(
    tmp_path, monkeypatch
):
    project_root = tmp_path / "NaaPani-V2"
    project_root.mkdir()
    (tmp_path / "NaaPani-V2.env").write_text(
        "SARVAM_API_KEY=sibling-test-key\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("naapani.PROJECT_ROOT", project_root)
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)

    app = create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": str(tmp_path / "sibling-env-test.sqlite3"),
            "SECRET_KEY": "sibling-env-test-session",
        }
    )

    assert app.config["SARVAM_API_KEY"] == "sibling-test-key"
    assert b"sibling-test-key" not in app.test_client().get("/").data


def test_process_api_key_takes_precedence_over_project_dotenv(tmp_path, monkeypatch):
    project_root = tmp_path / "project"
    project_root.mkdir()
    (project_root / ".env").write_text(
        "SARVAM_API_KEY=dotenv-test-key\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("naapani.PROJECT_ROOT", project_root)
    monkeypatch.setenv("SARVAM_API_KEY", "process-test-key")

    app = create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": str(tmp_path / "precedence-test.sqlite3"),
            "SECRET_KEY": "dotenv-precedence-test",
        }
    )

    assert app.config["SARVAM_API_KEY"] == "process-test-key"


@pytest.mark.parametrize("language_code", ["te-IN", "hi-IN", "en-IN", "ta-IN", "kn-IN"])
def test_supported_language_is_forwarded_unchanged(
    app, client, monkeypatch, language_code
):
    app.config["SARVAM_API_KEY"] = "server-only-test-key"
    captured = {}

    def fake_post(url, **kwargs):
        captured.update(kwargs)
        return FakeResponse(payload={"transcript": "recognized words", "language_code": None})

    monkeypatch.setattr("naapani.speech.requests.post", fake_post)
    response = post_audio(client, language_code=language_code)

    assert response.status_code == 200
    assert captured["data"]["language_code"] == language_code
    assert response.get_json()["language_code"] == language_code


def test_missing_api_key_returns_configuration_error_without_calling_provider(
    client, monkeypatch
):
    def unexpected_request(*args, **kwargs):
        pytest.fail("The provider must not be called without an API key.")

    monkeypatch.setattr("naapani.speech.requests.post", unexpected_request)
    response = post_audio(client)

    assert response.status_code == 503
    assert response.get_json()["error"]["code"] == "transcription_not_configured"
    assert "not configured" in response.get_json()["error"]["message"]


def test_transcription_endpoint_enforces_app_rate_limit(tmp_path, monkeypatch):
    app = create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": str(tmp_path / "limited-transcription.sqlite3"),
            "SARVAM_API_KEY": "server-only-test-key",
            "SARVAM_RATE_LIMITS": ("1 per minute", "100 per hour"),
            "SECRET_KEY": "rate-limit-test-secret",
        }
    )
    client = app.test_client()
    calls = []

    def fake_post(*args, **kwargs):
        calls.append(True)
        return FakeResponse(
            payload={"transcript": "Test transcript", "language_code": "en-IN"}
        )

    monkeypatch.setattr("naapani.speech.requests.post", fake_post)
    first = post_audio(client)
    second = post_audio(client)

    assert first.status_code == 200
    assert second.status_code == 429
    assert second.get_json()["error"]["code"] == "rate_limited"
    assert calls == [True]


def test_extraction_endpoint_enforces_app_rate_limit(tmp_path, monkeypatch):
    app = create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": str(tmp_path / "limited-extraction.sqlite3"),
            "SARVAM_API_KEY": "server-only-test-key",
            "SARVAM_RATE_LIMITS": ("1 per minute", "100 per hour"),
            "SECRET_KEY": "extraction-rate-limit-test-secret",
        }
    )
    client = app.test_client()
    calls = []
    details = {
        "employer": "Ravi",
        "worksite": None,
        "work_date": "2026-11-28",
        "daily_wage": 700,
        "days_worked": 1,
        "overtime_hours": None,
        "amount_received": 0,
    }

    def fake_extract(*args):
        calls.append(True)
        return details

    monkeypatch.setattr("naapani.extract_work_details", fake_extract)
    token = csrf_token(client)
    payload = {
        "csrf_token": token,
        "transcript": "I worked for Ravi.",
        "language_code": "en-IN",
    }
    first = client.post("/api/extract", json=payload)
    second = client.post("/api/extract", json=payload)

    assert first.status_code == 200
    assert second.status_code == 429
    assert second.get_json()["error"]["code"] == "rate_limited"
    assert calls == [True]


def test_missing_file_is_rejected(client):
    response = post_audio(client, include_file=False)

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "missing_file"


def test_empty_upload_is_rejected(client):
    response = post_audio(client, audio=b"")

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "empty_file"


def test_unsupported_mime_type_is_rejected(client):
    response = post_audio(client, mime_type="text/plain")

    assert response.status_code == 415
    assert response.get_json()["error"]["code"] == "unsupported_audio_type"


def test_oversized_upload_is_rejected(app, client):
    app.config["MAX_AUDIO_BYTES"] = 8
    response = post_audio(client, audio=b"123456789")

    assert response.status_code == 413
    assert response.get_json()["error"]["code"] == "file_too_large"


def test_invalid_language_is_rejected(client):
    response = post_audio(client, language_code="en-US")

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_language"


def test_missing_consent_is_rejected_without_provider_call(app, client, monkeypatch):
    app.config["SARVAM_API_KEY"] = "server-only-test-key"

    def unexpected_request(*args, **kwargs):
        pytest.fail("The provider must not be called without explicit consent.")

    monkeypatch.setattr("naapani.speech.requests.post", unexpected_request)
    response = post_audio(client, consent=False)

    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "consent_required"


def test_missing_csrf_token_is_rejected(client):
    response = post_audio(client, include_csrf=False)

    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "csrf_failed"


def test_provider_timeout_is_mapped_to_gateway_timeout(app, client, monkeypatch):
    app.config["SARVAM_API_KEY"] = "server-only-test-key"

    def timeout(*args, **kwargs):
        raise requests.Timeout("private provider details")

    monkeypatch.setattr("naapani.speech.requests.post", timeout)
    response = post_audio(client)

    assert response.status_code == 504
    assert response.get_json()["error"]["code"] == "provider_timeout"
    assert "private provider details" not in response.get_data(as_text=True)


@pytest.mark.parametrize(
    ("provider_status", "expected_status", "expected_code"),
    [
        (400, 422, "invalid_audio"),
        (403, 502, "invalid_api_key"),
        (429, 429, "provider_rate_limited"),
        (503, 503, "provider_unavailable"),
    ],
)
def test_provider_http_errors_are_mapped_safely(
    app,
    client,
    monkeypatch,
    provider_status,
    expected_status,
    expected_code,
):
    app.config["SARVAM_API_KEY"] = "server-only-test-key"

    def fake_post(*args, **kwargs):
        return FakeResponse(
            status_code=provider_status,
            payload={"error": {"message": "provider details and secret"}},
        )

    monkeypatch.setattr("naapani.speech.requests.post", fake_post)
    response = post_audio(client)

    assert response.status_code == expected_status
    assert response.get_json()["error"]["code"] == expected_code
    assert "provider details" not in response.get_data(as_text=True)
    assert "server-only-test-key" not in response.get_data(as_text=True)


def test_provider_network_error_is_mapped(app, client, monkeypatch):
    app.config["SARVAM_API_KEY"] = "server-only-test-key"

    def connection_error(*args, **kwargs):
        raise requests.ConnectionError("private connection details")

    monkeypatch.setattr("naapani.speech.requests.post", connection_error)
    response = post_audio(client)

    assert response.status_code == 502
    assert response.get_json()["error"]["code"] == "provider_unavailable"


def test_malformed_provider_response_is_rejected(app, client, monkeypatch):
    app.config["SARVAM_API_KEY"] = "server-only-test-key"
    monkeypatch.setattr(
        "naapani.speech.requests.post",
        lambda *args, **kwargs: FakeResponse(
            json_error=ValueError("private malformed response")
        ),
    )

    response = post_audio(client)

    assert response.status_code == 502
    assert response.get_json()["error"]["code"] == "invalid_provider_response"
    assert "private malformed response" not in response.get_data(as_text=True)


def test_missing_transcript_in_provider_response_is_rejected(app, client, monkeypatch):
    app.config["SARVAM_API_KEY"] = "server-only-test-key"
    monkeypatch.setattr(
        "naapani.speech.requests.post",
        lambda *args, **kwargs: FakeResponse(payload={"language_code": "en-IN"}),
    )

    response = post_audio(client)

    assert response.status_code == 502
    assert response.get_json()["error"]["code"] == "invalid_provider_response"


def test_empty_transcript_is_reported_without_inventing_text(app, client, monkeypatch):
    app.config["SARVAM_API_KEY"] = "server-only-test-key"
    monkeypatch.setattr(
        "naapani.speech.requests.post",
        lambda *args, **kwargs: FakeResponse(
            payload={"transcript": "  ", "language_code": "en-IN"}
        ),
    )

    response = post_audio(client)

    assert response.status_code == 422
    assert response.get_json()["error"]["code"] == "empty_transcript"


def test_api_key_is_not_exposed_in_page_or_javascript(app, client):
    secret = "server-only-test-key"
    app.config["SARVAM_API_KEY"] = secret

    page = client.get("/").get_data(as_text=True)
    script = client.get("/static/app.js").get_data(as_text=True)

    assert secret not in page
    assert secret not in script
    assert "SARVAM_API_KEY" not in script
