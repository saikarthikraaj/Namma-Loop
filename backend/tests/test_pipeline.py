from datetime import datetime, timedelta, timezone
from pathlib import Path
import io
import wave

import pytest
from sarvamai.core.api_error import ApiError

from app.models import DeliveryStatus, FamilyGroup, ProcessingStatus, User, VoiceMessage
from app.services import sarvam_service
from app.services.job_worker import _job_queue, recover_stuck_jobs
from app.services.message_pipeline import acquire_processing_lock, process_message
from app.services.sarvam_service import (
    SarvamAPIError,
    TranscriptionResult,
    concatenate_wav_audio,
    map_api_error,
    split_by_sentence,
)
from tests.conftest import make_test_wav


@pytest.mark.asyncio
async def test_pipeline_tamil_to_hindi_success(session_factory, db_session, tmp_path, monkeypatch):
    user = User(name="Amma", email="amma@example.com", password_hash="x", preferred_language="ta-IN")
    db_session.add(user)
    await db_session.flush()

    group = FamilyGroup(group_name="Family", created_by=user.id)
    db_session.add(group)
    await db_session.flush()

    orig_audio = tmp_path / "orig.wav"
    orig_audio.write_bytes(make_test_wav(1.0))

    msg = VoiceMessage(
        group_id=group.id,
        sender_id=user.id,
        target_language="hi-IN",
        original_audio_path=str(orig_audio),
    )
    db_session.add(msg)
    await db_session.commit()
    await db_session.refresh(msg)

    async def mock_stt(path, language_code=None, duration_seconds=None):
        return TranscriptionResult(text="வணக்கம் குடும்பம்", language_code="ta-IN", language_probability=0.94)

    async def mock_translate(text, target_language_code, source_language_code="auto"):
        return "नमस्ते परिवार"

    async def mock_tts(text, language_code, speaker=None, sample_rate=22050, output_audio_codec="wav"):
        return make_test_wav(0.5)

    monkeypatch.setattr(sarvam_service, "saaras_transcribe", mock_stt)
    monkeypatch.setattr(sarvam_service, "mayura_translate", mock_translate)
    monkeypatch.setattr(sarvam_service, "bulbul_tts", mock_tts)

    result = await process_message(msg.id, session_factory=session_factory)

    assert result.processing_status == ProcessingStatus.completed
    assert result.delivery_status == DeliveryStatus.delivered
    assert result.original_language == "ta-IN"
    assert result.detected_language == "ta-IN"
    assert result.language_confidence == pytest.approx(0.94)
    assert result.original_transcript == "வணக்கம் குடும்பம்"
    assert result.translated_text == "नमस्ते परिवार"
    assert result.processing_lock is False
    assert Path(result.translated_audio_path).exists()
    assert Path(result.original_audio_path).exists()


@pytest.mark.asyncio
async def test_pipeline_partial_failure_and_retry_skips_completed_stt(
    session_factory, db_session, tmp_path, monkeypatch
):
    user = User(name="Appa", email="appa@example.com", password_hash="x", preferred_language="ta-IN")
    db_session.add(user)
    await db_session.flush()

    group = FamilyGroup(group_name="Family", created_by=user.id)
    db_session.add(group)
    await db_session.flush()

    orig_audio = tmp_path / "orig2.wav"
    orig_audio.write_bytes(make_test_wav(1.0))

    msg = VoiceMessage(
        group_id=group.id,
        sender_id=user.id,
        target_language="hi-IN",
        original_audio_path=str(orig_audio),
    )
    db_session.add(msg)
    await db_session.commit()
    await db_session.refresh(msg)

    stt_calls = 0

    async def mock_stt(path, language_code=None, duration_seconds=None):
        nonlocal stt_calls
        stt_calls += 1
        return TranscriptionResult(text="சாப்பிட்டீங்களா?", language_code="ta-IN", language_probability=0.9)

    async def fail_translate(text, target_language_code, source_language_code="auto"):
        raise SarvamAPIError("Mayura temporary timeout", status_code=503, retryable=True)

    monkeypatch.setattr(sarvam_service, "saaras_transcribe", mock_stt)
    monkeypatch.setattr(sarvam_service, "mayura_translate", fail_translate)

    failed_msg = await process_message(msg.id, session_factory=session_factory)
    assert failed_msg.processing_status == ProcessingStatus.partially_failed
    assert failed_msg.original_transcript == "சாப்பிட்டீங்களா?"
    assert failed_msg.failure_count == 1
    assert stt_calls == 1

    async def ok_translate(text, target_language_code, source_language_code="auto"):
        return "क्या आपने खाना खाया?"

    async def ok_tts(text, language_code, speaker=None, sample_rate=22050, output_audio_codec="wav"):
        return make_test_wav(0.5)

    monkeypatch.setattr(sarvam_service, "mayura_translate", ok_translate)
    monkeypatch.setattr(sarvam_service, "bulbul_tts", ok_tts)

    retried = await process_message(msg.id, session_factory=session_factory)
    assert retried.processing_status == ProcessingStatus.completed
    assert retried.translated_text == "क्या आपने खाना खाया?"
    assert stt_calls == 1  # STT was NOT re-run!


@pytest.mark.asyncio
async def test_concurrent_processing_lock(session_factory, db_session, tmp_path):
    user = User(name="U", email="u@example.com", password_hash="x", preferred_language="ta-IN")
    db_session.add(user)
    await db_session.flush()
    group = FamilyGroup(group_name="G", created_by=user.id)
    db_session.add(group)
    await db_session.flush()
    orig = tmp_path / "lock.wav"
    orig.write_bytes(make_test_wav(0.2))
    msg = VoiceMessage(
        group_id=group.id,
        sender_id=user.id,
        target_language="hi-IN",
        original_audio_path=str(orig),
    )
    db_session.add(msg)
    await db_session.commit()
    await db_session.refresh(msg)

    async with session_factory() as s1, session_factory() as s2:
        first = await acquire_processing_lock(s1, msg.id)
        second = await acquire_processing_lock(s2, msg.id)
    assert first is True
    assert second is False


@pytest.mark.asyncio
async def test_recover_stuck_jobs_after_restart(session_factory, db_session, tmp_path):
    user = User(name="R", email="r@example.com", password_hash="x", preferred_language="ta-IN")
    db_session.add(user)
    await db_session.flush()
    group = FamilyGroup(group_name="G", created_by=user.id)
    db_session.add(group)
    await db_session.flush()
    orig = tmp_path / "stuck.wav"
    orig.write_bytes(make_test_wav(0.2))

    stale_time = datetime.now(timezone.utc) - timedelta(minutes=10)
    m_retry = VoiceMessage(
        group_id=group.id,
        sender_id=user.id,
        target_language="hi-IN",
        original_audio_path=str(orig),
        processing_status=ProcessingStatus.translating,
        processing_lock=True,
        failure_count=1,
        last_attempt_at=stale_time,
    )
    m_exhausted = VoiceMessage(
        group_id=group.id,
        sender_id=user.id,
        target_language="hi-IN",
        original_audio_path=str(orig),
        original_transcript="hello",
        processing_status=ProcessingStatus.synthesizing,
        processing_lock=True,
        failure_count=3,
        last_attempt_at=stale_time,
    )
    db_session.add_all([m_retry, m_exhausted])
    await db_session.commit()

    recovered = await recover_stuck_jobs(session_factory=session_factory, stale_minutes=5)
    assert recovered == 1
    assert not _job_queue.empty()

    async with session_factory() as check_db:
        refreshed_retry = await check_db.get(VoiceMessage, m_retry.id)
        refreshed_ex = await check_db.get(VoiceMessage, m_exhausted.id)
        assert refreshed_retry.processing_lock is False
        assert refreshed_retry.failure_count == 2
        assert refreshed_ex.processing_status == ProcessingStatus.partially_failed
        assert refreshed_ex.processing_lock is False


def test_long_translation_chunking_and_wav_concatenation():
    long_text = " ".join([f"Sentence number {i} is here." for i in range(80)])
    assert len(long_text) > 1000
    chunks = split_by_sentence(long_text, 1000)
    assert len(chunks) >= 2
    assert all(len(c) <= 1000 for c in chunks)

    wav1 = make_test_wav(0.3, 22050)
    wav2 = make_test_wav(0.4, 22050)
    combined = concatenate_wav_audio([wav1, wav2])
    with wave.open(io.BytesIO(combined), "rb") as wf:
        duration = wf.getnframes() / wf.getframerate()
    assert duration == pytest.approx(0.7, abs=0.02)


@pytest.mark.asyncio
async def test_long_tts_chunking_over_2500_chars(monkeypatch):
    long_text = " ".join([f"यह परिवार के लिए एक लंबा संदेश {i} है।" for i in range(120)])
    assert len(long_text) > 2500

    tts_calls = []

    def fake_tts_sync(text, language_code, speaker=None, sample_rate=22050, output_audio_codec="wav"):
        tts_calls.append(len(text))
        assert len(text) <= 2500
        return make_test_wav(0.2, 22050)

    monkeypatch.setattr(sarvam_service, "_tts_single_sync", fake_tts_sync)
    combined = await sarvam_service.bulbul_tts(long_text, "hi-IN")
    assert len(tts_calls) >= 2
    assert len(combined) > 44


@pytest.mark.asyncio
async def test_long_audio_routes_to_batch_and_rejects_over_2h(tmp_path, monkeypatch):
    wav_file = tmp_path / "long.wav"
    wav_file.write_bytes(make_test_wav(0.2))

    batch_called = False

    def fake_batch(path, language_code=None):
        nonlocal batch_called
        batch_called = True
        return TranscriptionResult(text="batch ok", language_code="ta-IN")

    monkeypatch.setattr(sarvam_service, "_transcribe_batch_sync", fake_batch)
    res = await sarvam_service.saaras_transcribe(wav_file, duration_seconds=45.0)
    assert batch_called is True
    assert res.text == "batch ok"

    with pytest.raises(SarvamAPIError) as exc_info:
        await sarvam_service.saaras_transcribe(wav_file, duration_seconds=8000.0)
    assert exc_info.value.status_code == 400


def test_error_mapping_and_missing_key(monkeypatch):
    err_403 = map_api_error(
        ApiError(status_code=403, body={"error": {"code": "invalid_api_key_error"}})
    )
    assert err_403.retryable is False
    assert err_403.error_code == "invalid_api_key_error"

    err_402 = map_api_error(
        ApiError(status_code=402, body={"error": {"code": "insufficient_quota_error"}})
    )
    assert err_402.retryable is False

    err_429 = map_api_error(
        ApiError(
            status_code=429,
            headers={"Retry-After": "12"},
            body={"error": {"code": "model_rate_limit_exceeded_error"}},
        )
    )
    assert err_429.retryable is True
    assert err_429.retry_after == 12.0

    err_500 = map_api_error(ApiError(status_code=500, body={}))
    assert err_500.retryable is True

    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    with pytest.raises(SarvamAPIError):
        sarvam_service._translate_single_sync("hi", "en-IN", "hi-IN")
