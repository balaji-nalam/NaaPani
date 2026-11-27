import os
import csv
import io
import re
import secrets
import sqlite3
import uuid
from datetime import date
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request, session
from flask_limiter import Limiter
from flask_limiter.errors import RateLimitExceeded
from flask_limiter.util import get_remote_address
from werkzeug.exceptions import RequestEntityTooLarge

from .database import (
    check_database,
    create_work_record,
    delete_work_record,
    get_employer_balance,
    get_employer_summaries,
    get_work_record,
    get_work_records,
    initialize_database,
    update_work_record,
)
from .extraction import ExtractionError, extract_work_details
from .records import (
    MAX_TRANSCRIPT_CHARS,
    ValidationError,
    normalize_work_details,
    validate_transcript,
)
from .speech import (
    MAX_AUDIO_BYTES,
    MAX_REQUEST_BYTES,
    SUPPORTED_AUDIO_TYPES,
    SUPPORTED_LANGUAGES,
    TranscriptionError,
    transcribe_audio,
)


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def api_error(code, message, status_code):
    return jsonify(error={"code": code, "message": message}), status_code


def _validate_date_filter(value, field):
    if not value:
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ValidationError(f"{field} must use YYYY-MM-DD format.") from None
    if parsed.isoformat() != value:
        raise ValidationError(f"{field} must use YYYY-MM-DD format.")
    return value


def _validated_filters(args):
    employer = args.get("employer", "").strip()
    if len(employer) > 120:
        raise ValidationError("Employer filter must be 120 characters or fewer.")
    date_from = _validate_date_filter(args.get("date_from", ""), "Start date")
    date_to = _validate_date_filter(args.get("date_to", ""), "End date")
    if date_from and date_to and date_from > date_to:
        raise ValidationError("Start date must be on or before end date.")
    return {
        "employer": employer or None,
        "date_from": date_from,
        "date_to": date_to,
    }


def _csrf_valid(expected, supplied):
    return (
        isinstance(supplied, str)
        and bool(expected)
        and secrets.compare_digest(expected, supplied)
    )


def _request_data():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None
    return data


def _valid_request_id(value):
    if not isinstance(value, str):
        return False
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError):
        return False
    return parsed.version == 4 and str(parsed) == value.lower()


def _csv_safe(value):
    text = "" if value is None else str(value)
    if text.lstrip(" \t\r\n").startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def create_app(test_config=None):
    load_dotenv(PROJECT_ROOT / ".env", override=False, interpolate=False)
    load_dotenv(
        PROJECT_ROOT.parent / f"{PROJECT_ROOT.name}.env",
        override=False,
        interpolate=False,
    )
    app = Flask(__name__, instance_relative_config=True)
    default_database = Path(app.instance_path) / "naapani.sqlite3"
    app.config.from_mapping(
        DATABASE_PATH=os.environ.get("DATABASE_PATH", str(default_database)),
        MAX_AUDIO_BYTES=MAX_AUDIO_BYTES,
        MAX_CONTENT_LENGTH=MAX_REQUEST_BYTES,
        RATELIMIT_STORAGE_URI=os.environ.get("RATELIMIT_STORAGE_URI", "memory://"),
        SARVAM_RATE_LIMITS=("5 per minute", "20 per hour"),
        SARVAM_API_KEY=os.environ.get("SARVAM_API_KEY", "").strip(),
        SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )

    if test_config:
        app.config.update(test_config)

    limiter = Limiter(
        key_func=get_remote_address,
        default_limits=[],
        headers_enabled=True,
        storage_uri=app.config["RATELIMIT_STORAGE_URI"],
    )
    limiter.init_app(app)

    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    initialize_database(app.config["DATABASE_PATH"])

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("Content-Security-Policy", (
            "default-src 'self'; base-uri 'self'; form-action 'self'; "
            "frame-ancestors 'none'; object-src 'none'; script-src 'self'; "
            "style-src 'self'; connect-src 'self'; img-src 'self' data:"
        ))
        response.headers.setdefault("Permissions-Policy", "camera=(), geolocation=(), microphone=(self)")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        return response

    @app.get("/")
    def home():
        csrf_token = session.get("csrf_token")
        if not csrf_token:
            csrf_token = secrets.token_urlsafe(32)
            session["csrf_token"] = csrf_token

        return render_template(
            "index.html",
            csrf_token=csrf_token,
            transcription_configured=bool(app.config["SARVAM_API_KEY"]),
        )

    @app.get("/health")
    def health():
        try:
            check_database(app.config["DATABASE_PATH"])
        except sqlite3.Error:
            app.logger.exception("Database health check failed")
            return jsonify(status="error"), 503

        return jsonify(status="ok", database="connected")

    @app.errorhandler(RequestEntityTooLarge)
    def handle_request_too_large(error):
        return api_error(
            "request_too_large",
            "The request is too large.",
            413,
        )

    @app.errorhandler(RateLimitExceeded)
    def handle_rate_limit(error):
        return api_error(
            "rate_limited",
            "Too many requests. Please try again later.",
            429,
        )

    @app.errorhandler(sqlite3.Error)
    def handle_database_error(error):
        app.logger.error("Database operation failed.")
        return api_error(
            "database_error",
            "The record request could not be completed. Please try again.",
            500,
        )

    @app.post("/api/transcribe")
    @limiter.limit(app.config["SARVAM_RATE_LIMITS"][0])
    @limiter.limit(app.config["SARVAM_RATE_LIMITS"][1])
    def transcribe():
        expected_token = session.get("csrf_token", "")
        supplied_token = request.form.get("csrf_token", "")
        if not expected_token or not secrets.compare_digest(
            expected_token, supplied_token
        ):
            return api_error(
                "csrf_failed",
                "Refresh the page and try again.",
                403,
            )

        if request.form.get("consent") != "true":
            return api_error(
                "consent_required",
                "Consent is required before audio can be transcribed.",
                403,
            )

        language_code = request.form.get("language_code", "")
        if language_code not in SUPPORTED_LANGUAGES:
            return api_error(
                "invalid_language",
                "Choose one of the supported speech languages.",
                400,
            )

        uploaded_file = request.files.get("file")
        if uploaded_file is None:
            return api_error(
                "missing_file",
                "Choose an audio recording before requesting transcription.",
                400,
            )

        mime_type = (uploaded_file.mimetype or "").lower()
        if mime_type not in SUPPORTED_AUDIO_TYPES:
            return api_error(
                "unsupported_audio_type",
                "This audio format is not supported. Record in a supported audio format.",
                415,
            )

        audio_bytes = uploaded_file.stream.read(app.config["MAX_AUDIO_BYTES"] + 1)
        if not audio_bytes:
            return api_error(
                "empty_file",
                "The recording is empty. Record audio before submitting.",
                400,
            )
        if len(audio_bytes) > app.config["MAX_AUDIO_BYTES"]:
            return api_error(
                "file_too_large",
                "Audio must be 10 MB or smaller.",
                413,
            )

        api_key = app.config["SARVAM_API_KEY"]
        if not api_key:
            return api_error(
                "transcription_not_configured",
                "Voice transcription is not configured on this server. You can keep editing notes or contact the app administrator.",
                503,
            )

        try:
            result = transcribe_audio(
                audio_bytes,
                mime_type,
                language_code,
                api_key,
            )
        except TranscriptionError as error:
            return api_error(error.code, error.message, error.status_code)

        return jsonify(result)

    @app.post("/api/extract")
    @limiter.limit(app.config["SARVAM_RATE_LIMITS"][0])
    @limiter.limit(app.config["SARVAM_RATE_LIMITS"][1])
    def extract():
        data = _request_data()
        if data is None:
            return api_error(
                "invalid_request",
                "Submit reviewed work notes before extracting details.",
                400,
            )
        if set(data) - {"csrf_token", "transcript", "language_code"}:
            return api_error("invalid_request", "Request contains unknown fields.", 400)
        if not _csrf_valid(session.get("csrf_token", ""), data.get("csrf_token")):
            return api_error("csrf_failed", "Refresh the page and try again.", 403)

        try:
            transcript = validate_transcript(data.get("transcript"))
        except ValidationError as error:
            return api_error("invalid_transcript", str(error), 400)
        language_code = data.get("language_code")
        if not isinstance(language_code, str) or language_code not in SUPPORTED_LANGUAGES:
            return api_error(
                "invalid_language",
                "Choose one of the supported speech languages.",
                400,
            )
        api_key = app.config["SARVAM_API_KEY"]
        if not api_key:
            return api_error(
                "extraction_not_configured",
                "Work-detail extraction is not configured on this server.",
                503,
            )
        try:
            details = extract_work_details(transcript, language_code, api_key)
            details = normalize_work_details(details)
        except ValidationError as error:
            app.logger.error("Sarvam returned invalid work details.")
            return api_error(
                "invalid_extraction_response",
                "The extraction service returned invalid work details. Please try again.",
                502,
            )
        except ExtractionError as error:
            return api_error(error.code, error.message, error.status_code)
        return jsonify(details)

    @app.get("/api/work-records")
    def list_work_records():
        try:
            filters = _validated_filters(request.args)
        except ValidationError as error:
            return api_error("invalid_filter", str(error), 400)
        records = get_work_records(app.config["DATABASE_PATH"], **filters)
        return jsonify({"records": records, "count": len(records)})

    @app.post("/api/work-records")
    def create_record():
        data = _request_data()
        if data is None:
            return api_error("invalid_request", "Submit a work record as JSON.", 400)
        if set(data) - {"csrf_token", "confirmed", "request_id", "transcript", "details"}:
            return api_error("invalid_request", "Request contains unknown fields.", 400)
        if not _csrf_valid(session.get("csrf_token", ""), data.get("csrf_token")):
            return api_error("csrf_failed", "Refresh the page and try again.", 403)
        if data.get("confirmed") is not True:
            return api_error(
                "confirmation_required",
                "Review the work details and confirm before saving.",
                400,
            )
        request_id = data.get("request_id")
        if not _valid_request_id(request_id):
            return api_error(
                "invalid_request_id",
                "A valid save request ID is required.",
                400,
            )
        try:
            transcript = validate_transcript(data.get("transcript"))
            details = normalize_work_details(
                data.get("details"),
                require_complete=True,
            )
        except ValidationError as error:
            return api_error("invalid_work_record", str(error), 400)

        record, duplicate = create_work_record(
            app.config["DATABASE_PATH"],
            details,
            transcript,
            request_id,
        )
        if record is None:
            return api_error(
                "duplicate_request_conflict",
                "This save request was already used for different work details.",
                409,
            )
        record["duplicate"] = duplicate
        return jsonify(record), 200 if duplicate else 201

    @app.route("/api/work-records/<int:record_id>", methods=["GET", "PUT", "PATCH", "DELETE"])
    def individual_work_record(record_id):
        if request.method == "GET":
            record = get_work_record(app.config["DATABASE_PATH"], record_id)
            if record is None:
                return api_error("record_not_found", "Work record not found.", 404)
            return jsonify(record)

        data = _request_data()
        if data is None:
            return api_error("invalid_request", "Submit a JSON request.", 400)
        if set(data) - {"csrf_token", "confirmed", "details", "transcript"}:
            return api_error("invalid_request", "Request contains unknown fields.", 400)
        if not _csrf_valid(session.get("csrf_token", ""), data.get("csrf_token")):
            return api_error("csrf_failed", "Refresh the page and try again.", 403)

        if request.method == "DELETE":
            if data.get("confirmed") is not True:
                return api_error(
                    "confirmation_required",
                    "Confirm before deleting this work record.",
                    400,
                )
            if not delete_work_record(app.config["DATABASE_PATH"], record_id):
                return api_error("record_not_found", "Work record not found.", 404)
            return jsonify({"deleted": True, "id": record_id})

        current = get_work_record(app.config["DATABASE_PATH"], record_id)
        if current is None:
            return api_error("record_not_found", "Work record not found.", 404)
        if data.get("confirmed") is not True:
            return api_error(
                "confirmation_required",
                "Review the edited details and confirm before updating.",
                400,
            )
        supplied_details = data.get("details")
        if not isinstance(supplied_details, dict):
            return api_error("invalid_work_record", "Work details are required.", 400)
        detail_fields = {
            "employer",
            "worksite",
            "work_date",
            "daily_wage",
            "days_worked",
            "overtime_hours",
            "amount_received",
        }
        if set(supplied_details) - detail_fields:
            return api_error(
                "invalid_work_record",
                "Work details contain unknown fields.",
                400,
            )
        if request.method == "PUT" and set(supplied_details) != detail_fields:
            return api_error(
                "invalid_work_record",
                "A full work record is required for PUT.",
                400,
            )

        merged_details = {
            field: supplied_details.get(field, current[field])
            for field in detail_fields
        }
        try:
            details = normalize_work_details(
                merged_details,
                require_complete=True,
            )
            transcript = validate_transcript(data.get("transcript", current["transcript"]))
        except ValidationError as error:
            return api_error("invalid_work_record", str(error), 400)
        record = update_work_record(
            app.config["DATABASE_PATH"],
            record_id,
            details,
            transcript,
        )
        if record is None:
            return api_error("record_not_found", "Work record not found.", 404)
        return jsonify(record)

    @app.get("/api/employers/summary")
    def employer_summary():
        try:
            filters = _validated_filters(request.args)
        except ValidationError as error:
            return api_error("invalid_filter", str(error), 400)
        summaries = get_employer_summaries(app.config["DATABASE_PATH"], **filters)
        return jsonify({"summaries": summaries})

    @app.get("/api/pending-balance")
    def pending_balance():
        employer = request.args.get("employer", "").strip()
        if not employer:
            question = request.args.get("question", "").strip()
            match = re.fullmatch(
                r"how much does\s+(.+?)\s+(?:still\s+)?owe me\??",
                question,
                flags=re.IGNORECASE,
            )
            employer = match.group(1).strip() if match else question
        if not employer:
            return api_error(
                "missing_employer",
                "Enter an employer name, such as Ravi.",
                400,
            )
        if len(employer) > 120:
            return api_error(
                "invalid_employer",
                "Employer name must be 120 characters or fewer.",
                400,
            )
        return jsonify(get_employer_balance(app.config["DATABASE_PATH"], employer))

    @app.get("/api/work-records.csv")
    def export_work_records():
        try:
            filters = _validated_filters(request.args)
        except ValidationError as error:
            return api_error("invalid_filter", str(error), 400)
        records = get_work_records(app.config["DATABASE_PATH"], **filters)
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(
            [
                "Employer",
                "Worksite",
                "Work date",
                "Daily wage (INR)",
                "Days worked",
                "Overtime hours",
                "Amount earned (INR)",
                "Amount received (INR)",
                "Pending balance (INR)",
                "Transcript",
                "Created at",
                "Updated at",
            ]
        )
        for record in records:
            writer.writerow(
                [
                    _csv_safe(record["employer"]),
                    _csv_safe(record["worksite"]),
                    record["work_date"],
                    record["daily_wage"],
                    record["days_worked"],
                    record["overtime_hours"],
                    record["total_earned"],
                    record["amount_received"],
                    record["pending_balance"],
                    _csv_safe(record["transcript"]),
                    record["created_at"],
                    record["updated_at"],
                ]
            )
        response = app.response_class(
            output.getvalue(),
            mimetype="text/csv; charset=utf-8",
            headers={"Content-Disposition": "attachment; filename=naapani-work-records.csv"},
        )
        return response

    return app
