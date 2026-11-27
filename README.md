# NaaPani

**Your Work. Your Record.**

NaaPani is a voice-first work and wage record for daily-wage and migrant workers. This project is a clean rebuild for Build for Bharat 2026 and is intentionally isolated at `C:\NaaPani-V2`; it does not reuse the archived application.

## Current scope

The voice workflow uses browser `MediaRecorder`, a Flask upload endpoint, and the Sarvam Saaras V4 REST API. Reviewed transcripts can be sent separately to Sarvam's `sarvam-105b` model for structured suggestions. It does not use browser `SpeechRecognition` or `webkitSpeechRecognition`.

- Recordings are limited to 25 seconds and 10 MB. Audio is held for processing and is not saved in SQLite or as a permanent audio file.
- Recording requires explicit consent. Choosing structured extraction also sends the reviewed transcript to Sarvam; the consent copy explains that Sarvam may retain submitted audio or text.
- The transcript and extracted details remain editable. Missing details are not invented, and nothing is saved until the worker explicitly confirms.
- The five selectable languages are Telugu (`te-IN`), Hindi (`hi-IN`), English (India) (`en-IN`), Tamil (`ta-IN`), and Kannada (`kn-IN`).
- Without `SARVAM_API_KEY`, the home page, manual notes, and record management continue to work; transcription and extraction report that server configuration is missing.
- Saved records show wage earned (`daily wage × days worked`) and pending balance (`earned − received`). Overtime is recorded separately and has no assumed rate. A negative pending balance is shown as a credit/advance.
- Record amounts use whole rupees. Days and reported overtime support up to two decimal places. Wage calculations use exact decimal arithmetic.

## Run locally

On Windows PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
$env:HOST = "127.0.0.1"
$env:PORT = "5051"
$env:FLASK_DEBUG = "true"
python app.py
```

Open `http://127.0.0.1:5051/`. The health endpoint is `http://127.0.0.1:5051/health`.

The app loads `.env` from the project root and the adjacent `NaaPani-V2.env` using `python-dotenv` without overriding values already loaded from an earlier source or set in the process environment. The process environment takes precedence, followed by project-root `.env`, then the adjacent file. Keep credentials in an ignored project-root `.env`, the adjacent local config file, or the process environment; do not commit them. Set `SECRET_KEY` to a generated secret for a stable session/CSRF key. The app creates an ephemeral secret when `SECRET_KEY` is absent, which is suitable for local development only.

The database defaults to `instance/naapani.sqlite3`. Startup migrates the previous work-record schema to schema version 2 without dropping existing work records. Day and overtime decimals are stored as decimal text; calculated monetary values preserve exact decimal precision and display at least two decimal places. Set `DATABASE_PATH` to choose another location. `HOST` defaults to `127.0.0.1` and `PORT` defaults to `5051`, keeping the V2 app separate from the older Desktop app.

## Run with Docker

Use an existing `.env` without overwriting it. If needed, add a random `SECRET_KEY` while preserving any existing `SARVAM_API_KEY`; do not commit `.env`. Docker binds to `127.0.0.1:5052` by default, leaving ports 5000 and 5051 alone. Set `HOST_PORT` to a different free local port if needed.

```sh
docker compose up --build
```

Open `http://127.0.0.1:5052/`. SQLite data is stored in the `naapani_data` named volume. The container runs as a non-root user and has a `/health`-based health check.

Windows Docker Desktop setup and safe commands are documented in [docs/docker_windows.md](docs/docker_windows.md).

## Tests

```sh
python -m pip install -r requirements-dev.txt
python -m pytest
```

Provider requests are mocked in automated tests; running them does not require a Sarvam key or make paid requests. Tests do not verify real microphone access or real Sarvam transcription/extraction.

## Configuration

`SARVAM_API_KEY` is read only by the Flask backend and is never included in the page, JavaScript, or API response. It may come from the process environment, project-root `.env`, or adjacent `NaaPani-V2.env`; earlier sources take precedence. The upload endpoint validates the file, MIME type, size, consent, CSRF token, and selected language before making one provider request. The extraction endpoint is a separate, explicit call after transcript review. It uses constrained structured output and leaves uncertain values blank. Neither endpoint stores audio.

The app is intended for single-worker local use. The Sarvam transcription and extraction endpoints are limited to 5 requests per minute and 20 per hour, per endpoint and client IP, using in-memory storage. Limits reset on restart and are not shared across multiple processes. The app has no user authentication or per-worker data isolation; do not expose it to a LAN, public network, or shared host. A hosted deployment needs authentication and per-worker access controls, HTTPS, managed secrets, persistent distributed rate limiting, backup/retention controls, and a deployment security review.

The transcription request uses `POST https://api.sarvam.ai/speech-to-text`, multipart field `file`, `model=saaras:v4`, `mode=transcribe`, the selected `language_code`, and the `api-subscription-key` header. Structured extraction uses the Sarvam SDK with `sarvam-105b`. The API key must be configured by the operator; no real key is included in this repository.

## Work records API

All write requests require the session CSRF token. Creating a work record also requires `"confirmed": true` and a UUIDv4 `request_id`; replaying the same request is idempotent and reuse with different values is rejected.

- `POST /api/work-records`, `GET /api/work-records`, `GET /api/work-records/<id>`
- `PUT` or `PATCH /api/work-records/<id>`, `DELETE /api/work-records/<id>`
- Filter list, CSV export, and employer summaries with `employer`, `date_from`, and `date_to` query parameters.
- `GET /api/work-records.csv`, `GET /api/employers/summary`, `GET /api/pending-balance?employer=Ravi`

Wage values and payments are whole rupees; days worked and reported overtime have up to two decimal places. Overtime is not included in earnings. Overpayments remain negative balances instead of being clamped.

## Milestones

1. Clean scaffold — approved.
2. MediaRecorder and Sarvam Saaras V4 transcription — complete.
3. Confirmed work records, wage calculations, history, filters, summaries, CSV, and balance lookup — current.
4. Quality, accessibility, security, and Docker verification.
5. Hackathon packaging.

No milestone automatically submits, pushes, or deploys the project.

## Demo materials

- [Demo script](docs/demo_script.md)
- [Pitch deck PDF](docs/pitch_deck.pdf)
- [Editable pitch deck source](docs/pitch_deck.html)
- [Pitch deck content outline](docs/pitch_deck.md)
- [Windows Docker Desktop instructions](docs/docker_windows.md)
- [Final readiness report](docs/final_readiness_report.md)

## Brand assets

- [Application logo PNG](naapani/static/img/naapani-logo.png)
- [SVG wrapper](naapani/static/img/naapani-logo.svg) embeds the supplied PNG to preserve its appearance; it is not vector artwork.
