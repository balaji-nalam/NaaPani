from io import BytesIO

import requests


SARVAM_ENDPOINT = "https://api.sarvam.ai/speech-to-text"
MAX_AUDIO_BYTES = 10 * 1024 * 1024
MAX_REQUEST_BYTES = MAX_AUDIO_BYTES + 64 * 1024
REQUEST_TIMEOUT = (5, 35)

SUPPORTED_LANGUAGES = frozenset({"te-IN", "hi-IN", "en-IN", "ta-IN", "kn-IN"})
SUPPORTED_AUDIO_TYPES = {
    "audio/webm": "webm",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/wave": "wav",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/aac": "aac",
    "audio/aiff": "aiff",
    "audio/x-aiff": "aiff",
    "audio/ogg": "ogg",
    "audio/opus": "opus",
    "audio/flac": "flac",
    "audio/x-flac": "flac",
    "audio/mp4": "m4a",
    "audio/m4a": "m4a",
    "audio/x-m4a": "m4a",
    "audio/amr": "amr",
    "audio/3gpp": "3gp",
    "audio/wma": "wma",
    "audio/x-ms-wma": "wma",
}


class TranscriptionError(Exception):
    def __init__(self, code, message, status_code):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def transcribe_audio(audio_bytes, mime_type, language_code, api_key):
    extension = SUPPORTED_AUDIO_TYPES[mime_type]
    request_data = {
        "model": "saaras:v4",
        "mode": "transcribe",
        "language_code": language_code,
    }
    request_files = {
        "file": (
            f"recording.{extension}",
            BytesIO(audio_bytes),
            mime_type,
        )
    }

    try:
        response = requests.post(
            SARVAM_ENDPOINT,
            headers={"api-subscription-key": api_key},
            data=request_data,
            files=request_files,
            timeout=REQUEST_TIMEOUT,
            allow_redirects=False,
        )
    except requests.Timeout as error:
        raise TranscriptionError(
            "provider_timeout",
            "Speech transcription timed out. Please try recording again.",
            504,
        ) from error
    except requests.RequestException as error:
        raise TranscriptionError(
            "provider_unavailable",
            "The speech transcription service could not be reached. Please try again later.",
            502,
        ) from error

    if response.status_code == 400:
        raise TranscriptionError(
            "invalid_audio",
            "The speech service could not process this audio. Try recording again.",
            422,
        )
    if response.status_code in {401, 403}:
        raise TranscriptionError(
            "invalid_api_key",
            "The speech service rejected its configured API key. Contact the app administrator.",
            502,
        )
    if response.status_code == 429:
        raise TranscriptionError(
            "provider_rate_limited",
            "Speech transcription is temporarily rate-limited. Please try again later.",
            429,
        )
    if response.status_code == 503:
        raise TranscriptionError(
            "provider_unavailable",
            "The speech transcription service is temporarily unavailable.",
            503,
        )
    if response.status_code >= 500 or response.status_code != 200:
        raise TranscriptionError(
            "provider_error",
            "The speech transcription service returned an unexpected response.",
            502,
        )

    try:
        response_data = response.json()
    except ValueError as error:
        raise TranscriptionError(
            "invalid_provider_response",
            "The speech service returned an unreadable response. Please try again.",
            502,
        ) from error

    if not isinstance(response_data, dict):
        raise TranscriptionError(
            "invalid_provider_response",
            "The speech service returned an unreadable response. Please try again.",
            502,
        )

    transcript = response_data.get("transcript")
    if not isinstance(transcript, str):
        raise TranscriptionError(
            "invalid_provider_response",
            "The speech service returned an incomplete response. Please try again.",
            502,
        )
    if not transcript.strip():
        raise TranscriptionError(
            "empty_transcript",
            "No speech was transcribed. Try speaking clearly and recording again.",
            422,
        )

    detected_language = response_data.get("language_code")
    if detected_language is None:
        detected_language = language_code
    elif not isinstance(detected_language, str) or not detected_language.strip():
        raise TranscriptionError(
            "invalid_provider_response",
            "The speech service returned an invalid language value. Please try again.",
            502,
        )

    return {
        "transcript": transcript.strip(),
        "language_code": detected_language.strip(),
    }
