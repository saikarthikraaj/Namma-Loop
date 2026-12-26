import asyncio
import base64
import io
import json
import re
import time
import wave
from dataclasses import dataclass
from pathlib import Path

from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError

from app.config import get_sarvam_api_key

SUPPORTED_LANGUAGES: dict[str, str] = {
    "ta-IN": "Tamil",
    "hi-IN": "Hindi",
    "en-IN": "English (India)",
    "bn-IN": "Bengali",
    "kn-IN": "Kannada",
    "ml-IN": "Malayalam",
    "mr-IN": "Marathi",
    "te-IN": "Telugu",
    "gu-IN": "Gujarati",
    "pa-IN": "Punjabi",
    "od-IN": "Odia",
}

# Verified against sarvamai==0.1.52 bulbul:v4-flash Voices catalog
SPEAKER_BY_LANGUAGE: dict[str, str] = {
    "hi-IN": "aparna_hi_customer",
    "ta-IN": "gokul_ta_narration",
    "en-IN": "simran_en_customer",
    "bn-IN": "roopa_bn_conversational",
    "gu-IN": "pooja_gu_conversational",
    "kn-IN": "chaitra_kn_conversation",
    "mr-IN": "ishita_mr_conversational",
    "pa-IN": "anand_pa_conversation",
    "te-IN": "kavitha_te_conversation",
    "ml-IN": "shubh_enhi_ads",
    "od-IN": "shubh_enhi_ads",
}

NON_RETRYABLE_STATUS_CODES = {400, 402, 403, 422}
NON_RETRYABLE_ERROR_CODES = {
    "invalid_api_key_error",
    "insufficient_quota_error",
    "seat_budget_exhausted_error",
}
RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503}

MAX_REST_STT_SECONDS = 30.0
MAX_BATCH_STT_SECONDS = 7200.0  # 2 hours


class SarvamAPIError(Exception):
    """Structured error raised for Sarvam AI failures without exposing secrets."""

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        error_code: str | None = None,
        retryable: bool = False,
        retry_after: float | None = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.retryable = retryable
        self.retry_after = retry_after


@dataclass
class TranscriptionResult:
    text: str
    language_code: str | None = None
    language_probability: float | None = None


def validate_target_language(language_code: str) -> None:
    if language_code not in SUPPORTED_LANGUAGES:
        raise ValueError(
            f"Unsupported target language '{language_code}'. "
            f"Supported: {', '.join(SUPPORTED_LANGUAGES.keys())}"
        )


def speaker_for(language_code: str) -> str:
    return SPEAKER_BY_LANGUAGE.get(language_code, "shubh_enhi_ads")


def _get_client() -> SarvamAI:
    api_key = get_sarvam_api_key()
    return SarvamAI(api_subscription_key=api_key)


def _extract_error_code(body: object) -> str | None:
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            return err.get("code")
        return body.get("code")
    if isinstance(body, str):
        try:
            parsed = json.loads(body)
            if isinstance(parsed, dict):
                err = parsed.get("error")
                if isinstance(err, dict):
                    return err.get("code")
                return parsed.get("code")
        except Exception:
            pass
    return None


def map_api_error(exc: ApiError) -> SarvamAPIError:
    status_code = getattr(exc, "status_code", None)
    body = getattr(exc, "body", None)
    headers = getattr(exc, "headers", {}) or {}
    error_code = _extract_error_code(body)

    retry_after: float | None = None
    raw_retry_after = headers.get("retry-after") or headers.get("Retry-After")
    if raw_retry_after is not None:
        try:
            retry_after = float(raw_retry_after)
        except (TypeError, ValueError):
            retry_after = None

    if status_code in NON_RETRYABLE_STATUS_CODES or error_code in NON_RETRYABLE_ERROR_CODES:
        retryable = False
    elif status_code in RETRYABLE_STATUS_CODES:
        retryable = True
    else:
        retryable = False

    safe_messages = {
        "invalid_api_key_error": "Sarvam API authentication failed (invalid_api_key_error).",
        "insufficient_quota_error": "Sarvam API credits exhausted (insufficient_quota_error).",
        "seat_budget_exhausted_error": "Sarvam API seat budget exhausted (seat_budget_exhausted_error).",
        "rate_limit_exceeded_error": "Sarvam API rate limit exceeded. Please retry shortly.",
        "model_rate_limit_exceeded_error": "Sarvam model rate limit exceeded. Please retry shortly.",
    }
    msg = safe_messages.get(
        error_code or "",
        f"Sarvam AI request failed (HTTP {status_code or 'unknown'}).",
    )
    return SarvamAPIError(
        message=msg,
        status_code=status_code,
        error_code=error_code,
        retryable=retryable,
        retry_after=retry_after,
    )


def get_wav_duration_seconds(audio_path: str | Path) -> float | None:
    path = Path(audio_path)
    if path.suffix.lower() != ".wav":
        return None
    try:
        with wave.open(str(path), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            if rate > 0:
                return frames / float(rate)
    except Exception:
        return None
    return None


def split_long_sentence(sentence: str, max_len: int) -> list[str]:
    """Safely split a single sentence exceeding max_len on word boundaries."""
    words = sentence.split()
    if not words:
        return [sentence[i:i + max_len] for i in range(0, len(sentence), max_len)]

    chunks: list[str] = []
    current = ""
    for word in words:
        if len(word) > max_len:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(word[i:i + max_len] for i in range(0, len(word), max_len))
        elif not current:
            current = word
        elif len(current) + 1 + len(word) <= max_len:
            current = f"{current} {word}"
        else:
            chunks.append(current)
            current = word
    if current:
        chunks.append(current)
    return chunks


def split_by_sentence(text: str, max_len: int) -> list[str]:
    """Split text into sentence-based chunks of at most max_len characters."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_len:
        return [cleaned]

    sentences = re.split(r"(?<=[.!?।\n])\s+", cleaned)
    chunks: list[str] = []
    current = ""

    for sent in sentences:
        sent = sent.strip()
        if not sent:
            continue
        if len(sent) > max_len:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(split_long_sentence(sent, max_len))
        elif not current:
            current = sent
        elif len(current) + 1 + len(sent) <= max_len:
            current = f"{current} {sent}"
        else:
            chunks.append(current)
            current = sent

    if current:
        chunks.append(current)
    return chunks


def concatenate_wav_audio(audio_segments: list[bytes]) -> bytes:
    """Combine multiple WAV byte payloads into a single valid WAV file."""
    if not audio_segments:
        return b""
    if len(audio_segments) == 1:
        return audio_segments[0]

    out_buf = io.BytesIO()
    params = None
    with wave.open(out_buf, "wb") as out_wav:
        for idx, segment in enumerate(audio_segments):
            with wave.open(io.BytesIO(segment), "rb") as in_wav:
                if idx == 0:
                    params = in_wav.getparams()
                    out_wav.setparams(params)
                else:
                    if (
                        in_wav.getnchannels() != params.nchannels
                        or in_wav.getsampwidth() != params.sampwidth
                        or in_wav.getframerate() != params.framerate
                    ):
                        raise SarvamAPIError("Incompatible WAV parameters across synthesized chunks.")
                out_wav.writeframes(in_wav.readframes(in_wav.getnframes()))
    return out_buf.getvalue()


def _transcribe_rest_sync(audio_path: Path, language_code: str | None = None) -> TranscriptionResult:
    try:
        client = _get_client()
    except RuntimeError as exc:
        raise SarvamAPIError(str(exc), retryable=False) from exc

    try:
        with audio_path.open("rb") as f:
            response = client.speech_to_text.transcribe(
                file=f,
                model="saaras:v4",
                mode="transcribe",
                language_code=language_code or "unknown",
            )
    except ApiError as exc:
        raise map_api_error(exc) from exc

    transcript = (getattr(response, "transcript", None) or "").strip()
    if not transcript:
        raise SarvamAPIError("Saaras STT returned an empty transcript.", retryable=False)

    return TranscriptionResult(
        text=transcript,
        language_code=getattr(response, "language_code", None),
        language_probability=getattr(response, "language_probability", None),
    )


def _transcribe_batch_sync(audio_path: Path, language_code: str | None = None) -> TranscriptionResult:
    """Use Sarvam Batch STT API for recordings longer than 30 seconds."""
    import tempfile

    try:
        client = _get_client()
    except RuntimeError as exc:
        raise SarvamAPIError(str(exc), retryable=False) from exc

    try:
        job = client.speech_to_text_job.create_job(
            model="saaras:v4",
            mode="transcribe",
            language_code=language_code or "unknown",
        )
        job.upload_files(file_paths=[str(audio_path)])
        job.start()
        job.wait_until_complete(poll_interval=3, timeout=300)

        with tempfile.TemporaryDirectory() as tmpdir:
            job.download_outputs(output_dir=tmpdir)
            json_files = list(Path(tmpdir).glob("*.json"))
            if not json_files:
                raise SarvamAPIError("Batch STT completed without output transcript.", retryable=False)
            payload = json.loads(json_files[0].read_text(encoding="utf-8"))
    except ApiError as exc:
        raise map_api_error(exc) from exc
    except SarvamAPIError:
        raise
    except Exception as exc:
        raise SarvamAPIError(f"Batch STT failed: {type(exc).__name__}", retryable=False) from exc

    transcript = (payload.get("transcript") or "").strip()
    if not transcript:
        raise SarvamAPIError("Batch STT returned an empty transcript.", retryable=False)
    return TranscriptionResult(
        text=transcript,
        language_code=payload.get("language_code"),
        language_probability=payload.get("language_probability"),
    )


async def saaras_transcribe(
    audio_path: str | Path,
    language_code: str | None = None,
    duration_seconds: float | None = None,
) -> TranscriptionResult:
    """Transcribe audio using Sarvam Saaras v4 (auto-routes >30s audio to Batch API)."""
    path = Path(audio_path)
    if not path.exists():
        raise SarvamAPIError(f"Audio file not found: {path.name}", retryable=False)

    detected_duration = duration_seconds if duration_seconds is not None else get_wav_duration_seconds(path)
    if detected_duration is not None:
        if detected_duration > MAX_BATCH_STT_SECONDS:
            raise SarvamAPIError(
                "Recording exceeds the 2-hour maximum audio duration.",
                status_code=400,
                retryable=False,
            )
        if detected_duration > MAX_REST_STT_SECONDS:
            return await asyncio.to_thread(_transcribe_batch_sync, path, language_code)

    return await asyncio.to_thread(_transcribe_rest_sync, path, language_code)


def _translate_single_sync(text: str, source_language_code: str, target_language_code: str) -> str:
    try:
        client = _get_client()
    except RuntimeError as exc:
        raise SarvamAPIError(str(exc), retryable=False) from exc

    try:
        response = client.text.translate(
            input=text,
            source_language_code=source_language_code or "auto",
            target_language_code=target_language_code,
            model="mayura:v1",
            mode="modern-colloquial",
        )
    except ApiError as exc:
        raise map_api_error(exc) from exc

    translated = (getattr(response, "translated_text", None) or "").strip()
    if not translated:
        raise SarvamAPIError("Mayura returned empty translated_text.", retryable=False)
    return translated


async def mayura_translate(
    text: str,
    target_language_code: str,
    source_language_code: str = "auto",
) -> str:
    """Translate text using Sarvam Mayura v1 (modern-colloquial) with sentence chunking <=1000 chars."""
    validate_target_language(target_language_code)
    cleaned = text.strip()
    if not cleaned:
        raise SarvamAPIError("Cannot translate empty text.", retryable=False)

    if source_language_code != "auto" and source_language_code == target_language_code:
        return cleaned

    chunks = split_by_sentence(cleaned, 1000)
    translated_parts: list[str] = []
    for chunk in chunks:
        part = await asyncio.to_thread(
            _translate_single_sync,
            chunk,
            source_language_code,
            target_language_code,
        )
        translated_parts.append(part)
    return " ".join(translated_parts)


def _tts_single_sync(
    text: str,
    language_code: str,
    speaker: str | None = None,
    sample_rate: int = 22050,
    output_audio_codec: str = "wav",
) -> bytes:
    try:
        client = _get_client()
    except RuntimeError as exc:
        raise SarvamAPIError(str(exc), retryable=False) from exc

    chosen_speaker = speaker or speaker_for(language_code)
    try:
        response = client.text_to_speech.convert(
            text=text,
            language_code=language_code,
            speaker=chosen_speaker,
            model="bulbul:v4-flash",
            speech_sample_rate=sample_rate,
            output_audio_codec=output_audio_codec,
        )
    except ApiError as exc:
        raise map_api_error(exc) from exc

    audios = getattr(response, "audios", None) or []
    if not audios:
        raise SarvamAPIError("Bulbul TTS returned no audio data.", retryable=False)
    return base64.b64decode(audios[0])


async def bulbul_tts(
    text: str,
    language_code: str,
    speaker: str | None = None,
    sample_rate: int = 22050,
    output_audio_codec: str = "wav",
) -> bytes:
    """Synthesize speech using Sarvam Bulbul v4 Flash, chunking >2500 chars and combining WAVs."""
    validate_target_language(language_code)
    cleaned = text.strip()
    if not cleaned:
        raise SarvamAPIError("Cannot synthesize empty text.", retryable=False)

    chunks = split_by_sentence(cleaned, 2500)
    segments: list[bytes] = []
    for chunk in chunks:
        audio_bytes = await asyncio.to_thread(
            _tts_single_sync,
            chunk,
            language_code,
            speaker,
            sample_rate,
            output_audio_codec,
        )
        segments.append(audio_bytes)
    return concatenate_wav_audio(segments)
