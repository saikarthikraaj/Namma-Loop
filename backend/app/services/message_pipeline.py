import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import AsyncSessionLocal
from app.models import (
    DeliveryStatus,
    FamilyMember,
    MessageTranslation,
    ProcessingStatus,
    User,
    VoiceMessage,
)
from app.routers.events import broadcast_to_group
from app.services import sarvam_service
from app.services.sarvam_service import SarvamAPIError

logger = logging.getLogger("nammaloop.pipeline")


def save_generated_audio(audio_bytes: bytes, message_id: int, lang: str = "", ext: str = "wav") -> str:
    """Persist synthesized audio outside the web root and return its file path."""
    tts_dir = settings.storage_path / "translated"
    tts_dir.mkdir(parents=True, exist_ok=True)
    lang_tag = f"_{lang}" if lang else ""
    filename = f"msg_{message_id}{lang_tag}_{uuid.uuid4().hex[:8]}.{ext}"
    out_path = tts_dir / filename
    out_path.write_bytes(audio_bytes)
    return str(out_path)


async def acquire_processing_lock(db: AsyncSession, message_id: int) -> bool:
    """Atomically claim a VoiceMessage for processing using persistent DB state."""
    now = datetime.now(timezone.utc)
    result = await db.execute(
        update(VoiceMessage)
        .where(
            VoiceMessage.id == message_id,
            VoiceMessage.processing_lock == False,  # noqa: E712
        )
        .values(processing_lock=True, last_attempt_at=now)
    )
    await db.commit()
    return (result.rowcount or 0) > 0


async def _get_or_create_translation(
    db: AsyncSession, message_id: int, language_code: str
) -> MessageTranslation:
    res = await db.execute(
        select(MessageTranslation).where(
            MessageTranslation.message_id == message_id,
            MessageTranslation.language_code == language_code,
        )
    )
    existing = res.scalar_one_or_none()
    if existing is not None:
        return existing

    item = MessageTranslation(
        message_id=message_id,
        language_code=language_code,
        processing_status="pending",
    )
    db.add(item)
    try:
        await db.commit()
        await db.refresh(item)
        return item
    except IntegrityError:
        await db.rollback()
        res = await db.execute(
            select(MessageTranslation).where(
                MessageTranslation.message_id == message_id,
                MessageTranslation.language_code == language_code,
            )
        )
        return res.scalar_one()


async def _get_recipient_languages(
    db: AsyncSession, msg: VoiceMessage, explicit_target: str | None = None
) -> list[str]:
    """Collect distinct preferred_language values for group members excluding sender."""
    res = await db.execute(
        select(User.preferred_language)
        .join(FamilyMember, FamilyMember.user_id == User.id)
        .where(
            FamilyMember.group_id == msg.group_id,
            FamilyMember.user_id != msg.sender_id,
        )
    )
    langs: set[str] = set()
    for (pref_lang,) in res.all():
        if pref_lang and pref_lang != msg.original_language:
            try:
                sarvam_service.validate_target_language(pref_lang)
                langs.add(pref_lang)
            except ValueError:
                pass

    # Fallback: if no other members exist in group yet, honor explicit/message target_language
    if not langs and (explicit_target or msg.target_language):
        fallback = explicit_target or msg.target_language
        if fallback != msg.original_language:
            langs.add(fallback)

    return sorted(langs)


async def _broadcast_status(msg: VoiceMessage) -> None:
    await broadcast_to_group(
        msg.group_id,
        {
            "type": "message_updated",
            "message_id": msg.id,
            "group_id": msg.group_id,
            "processing_status": msg.processing_status.value,
        },
    )


async def process_message(
    message_id: int,
    target_language: str | None = None,
    source_language: str | None = None,
    duration_seconds: float | None = None,
    session_factory=None,
) -> VoiceMessage | None:
    """Execute or retry the STT -> Per-Recipient Translate -> TTS pipeline."""
    factory = session_factory or AsyncSessionLocal
    async with factory() as db:
        acquired = await acquire_processing_lock(db, message_id)
        if not acquired:
            logger.info("message_id=%s skipped (already locked)", message_id)
            return None

        msg: VoiceMessage | None = None
        try:
            result = await db.execute(select(VoiceMessage).where(VoiceMessage.id == message_id))
            msg = result.scalar_one_or_none()
            if msg is None:
                return None

            if target_language:
                sarvam_service.validate_target_language(target_language)
                msg.target_language = target_language

            msg.error_details = None

            # Stage 1: Transcribe once
            if not msg.original_transcript:
                msg.processing_status = ProcessingStatus.transcribing
                await db.commit()
                await _broadcast_status(msg)
                logger.info("message_id=%s status=transcribing", message_id)

                stt_lang = source_language or msg.original_language or "unknown"
                transcript = await sarvam_service.saaras_transcribe(
                    msg.original_audio_path,
                    language_code=stt_lang,
                    duration_seconds=duration_seconds,
                )
                msg.original_transcript = transcript.text
                msg.detected_language = transcript.language_code
                msg.language_confidence = transcript.language_probability
                if not msg.language_corrected_by_user:
                    if transcript.language_code:
                        msg.original_language = transcript.language_code
                    elif source_language and source_language != "unknown":
                        msg.original_language = source_language
                await db.commit()

            # Stage 2 & 3: Per-recipient translation + TTS
            recipient_langs = await _get_recipient_languages(db, msg, explicit_target=target_language)
            src = msg.original_language or msg.detected_language or "auto"

            for lang in recipient_langs:
                translation = await _get_or_create_translation(db, msg.id, lang)

                if not translation.translated_text:
                    msg.processing_status = ProcessingStatus.translating
                    translation.processing_status = "translating"
                    await db.commit()
                    await _broadcast_status(msg)
                    logger.info("message_id=%s lang=%s status=translating", message_id, lang)

                    translation.translated_text = await sarvam_service.mayura_translate(
                        msg.original_transcript,
                        target_language_code=lang,
                        source_language_code=src,
                    )
                    await db.commit()

                if not translation.translated_audio_path or not Path(translation.translated_audio_path).exists():
                    msg.processing_status = ProcessingStatus.synthesizing
                    translation.processing_status = "synthesizing"
                    await db.commit()
                    await _broadcast_status(msg)
                    logger.info("message_id=%s lang=%s status=synthesizing", message_id, lang)

                    audio_bytes = await sarvam_service.bulbul_tts(
                        translation.translated_text,
                        language_code=lang,
                    )
                    translation.translated_audio_path = save_generated_audio(
                        audio_bytes, msg.id, lang=lang, ext="wav"
                    )
                    translation.processing_status = "completed"
                    await db.commit()

                # Keep legacy fields populated with primary/first translation for backward compatibility
                if not msg.translated_text or lang == msg.target_language:
                    msg.translated_text = translation.translated_text
                    msg.translated_audio_path = translation.translated_audio_path
                    await db.commit()

            msg.processing_status = ProcessingStatus.completed
            msg.delivery_status = DeliveryStatus.delivered
            await db.commit()
            await _broadcast_status(msg)
            logger.info("message_id=%s status=completed", message_id)
        except SarvamAPIError as exc:
            if msg is not None:
                msg.processing_status = (
                    ProcessingStatus.partially_failed
                    if msg.original_transcript
                    else ProcessingStatus.failed
                )
                msg.error_details = str(exc)
                msg.failure_count = (msg.failure_count or 0) + 1
                await db.commit()
                await _broadcast_status(msg)
                logger.warning(
                    "message_id=%s status=%s error_code=%s",
                    message_id,
                    msg.processing_status.value,
                    exc.error_code or "api_error",
                )
        except Exception as exc:
            if msg is not None:
                msg.processing_status = (
                    ProcessingStatus.partially_failed
                    if msg.original_transcript
                    else ProcessingStatus.failed
                )
                msg.error_details = f"Pipeline error: {type(exc).__name__}"
                msg.failure_count = (msg.failure_count or 0) + 1
                await db.commit()
                await _broadcast_status(msg)
                logger.error(
                    "message_id=%s status=%s error_type=%s",
                    message_id,
                    msg.processing_status.value,
                    type(exc).__name__,
                )
        finally:
            if msg is not None:
                msg.processing_lock = False
                await db.commit()
                await db.refresh(msg)
            else:
                await db.execute(
                    update(VoiceMessage)
                    .where(VoiceMessage.id == message_id)
                    .values(processing_lock=False)
                )
                await db.commit()

        return msg
