import uuid
from pathlib import Path
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import get_current_user
from app.config import settings
from app.database import get_db
from app.models import MessageTranslation, ProcessingStatus, User, VoiceMessage
from app.routers.events import broadcast_to_group
from app.routers.family import require_group_member
from app.schemas import (
    DeliveryStatusUpdateRequest,
    LanguageCorrectionRequest,
    MessageTranslationResponse,
    VoiceMessageResponse,
)
from app.services.job_worker import enqueue_job
from app.services.sarvam_service import SUPPORTED_LANGUAGES, validate_target_language

router = APIRouter(prefix="/api/messages", tags=["Messages"])

ALLOWED_AUDIO_MIME_TYPES: dict[str, str] = {
    "audio/webm": "webm",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/wave": "wav",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/mp4": "m4a",
    "audio/m4a": "m4a",
    "audio/ogg": "ogg",
    "audio/aac": "aac",
    "audio/flac": "flac",
}

ACTIVE_PROCESSING_STATUSES = {
    ProcessingStatus.transcribing,
    ProcessingStatus.translating,
    ProcessingStatus.synthesizing,
}


def _delete_file_if_exists(file_path: str | None) -> None:
    if not file_path:
        return
    try:
        path = Path(file_path)
        if path.exists() and path.is_file():
            path.unlink()
    except OSError:
        pass


def _to_response(msg: VoiceMessage, sender_name: str | None = None) -> VoiceMessageResponse:
    translations_map: dict[str, MessageTranslationResponse] = {}
    for tr in getattr(msg, "translations", None) or []:
        has_tr_audio = bool(tr.translated_audio_path and Path(tr.translated_audio_path).exists())
        translations_map[tr.language_code] = MessageTranslationResponse(
            language_code=tr.language_code,
            translated_text=tr.translated_text,
            translated_audio_url=(
                f"/api/messages/{msg.id}/translations/{tr.language_code}/audio"
                if has_tr_audio
                else None
            ),
            has_translated_audio=has_tr_audio,
            processing_status=tr.processing_status,
            error_details=tr.error_details,
        )

    # Backward-compatible fallback for legacy messages created before message_translations
    has_legacy_audio = bool(msg.translated_audio_path and Path(msg.translated_audio_path).exists())
    if not translations_map and msg.target_language and (msg.translated_text or has_legacy_audio):
        translations_map[msg.target_language] = MessageTranslationResponse(
            language_code=msg.target_language,
            translated_text=msg.translated_text,
            translated_audio_url=(
                f"/api/messages/{msg.id}/audio/translated" if has_legacy_audio else None
            ),
            has_translated_audio=has_legacy_audio,
            processing_status=msg.processing_status.value,
            error_details=msg.error_details,
        )

    return VoiceMessageResponse(
        id=msg.id,
        group_id=msg.group_id,
        sender_id=msg.sender_id,
        sender_name=sender_name,
        client_message_id=msg.client_message_id,
        original_language=msg.original_language,
        detected_language=msg.detected_language,
        language_confidence=msg.language_confidence,
        language_corrected_by_user=bool(msg.language_corrected_by_user),
        target_language=msg.target_language,
        original_transcript=msg.original_transcript,
        translated_text=msg.translated_text,
        original_audio_url=f"/api/messages/{msg.id}/audio/original",
        has_original_audio=bool(msg.original_audio_path and Path(msg.original_audio_path).exists()),
        has_translated_audio=has_legacy_audio or any(t.has_translated_audio for t in translations_map.values()),
        translations=translations_map,
        processing_status=msg.processing_status,
        delivery_status=msg.delivery_status,
        failure_count=msg.failure_count or 0,
        error_details=msg.error_details,
        created_at=msg.created_at,
    )


@router.post("/upload", response_model=VoiceMessageResponse, status_code=status.HTTP_201_CREATED)
async def upload_voice_message(
    group_id: int = Form(...),
    target_language: str = Form(...),
    source_language: str | None = Form(default=None),
    client_message_id: str | None = Form(default=None),
    duration_seconds: float | None = Form(default=None),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await require_group_member(db, group_id, current_user.id)

    if client_message_id:
        existing_res = await db.execute(
            select(VoiceMessage)
            .options(selectinload(VoiceMessage.translations))
            .where(VoiceMessage.client_message_id == client_message_id)
        )
        existing_msg = existing_res.scalar_one_or_none()
        if existing_msg is not None:
            if existing_msg.group_id != group_id or existing_msg.sender_id != current_user.id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Duplicate client_message_id.",
                )
            return _to_response(existing_msg, sender_name=current_user.name)

    try:
        validate_target_language(target_language)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    base_mime = (file.content_type or "").split(";")[0].strip().lower()
    if base_mime not in ALLOWED_AUDIO_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported audio MIME type '{file.content_type}'.",
        )

    content = await file.read()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded audio file is empty.",
        )
    if len(content) > settings.MAX_AUDIO_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Audio file exceeds the 25 MB size limit.",
        )

    ext = ALLOWED_AUDIO_MIME_TYPES[base_mime]
    originals_dir = settings.storage_path / "originals"
    originals_dir.mkdir(parents=True, exist_ok=True)
    file_path = originals_dir / f"{uuid.uuid4().hex}.{ext}"
    file_path.write_bytes(content)

    msg = VoiceMessage(
        group_id=group_id,
        sender_id=current_user.id,
        client_message_id=client_message_id,
        original_language=source_language if source_language and source_language != "auto" else None,
        target_language=target_language,
        original_audio_path=str(file_path),
        processing_status=ProcessingStatus.uploaded,
    )
    db.add(msg)
    await db.commit()

    # Re-fetch with translations eager-loaded to avoid lazy-load outside async context
    refreshed = await db.execute(
        select(VoiceMessage)
        .options(selectinload(VoiceMessage.translations))
        .where(VoiceMessage.id == msg.id)
    )
    msg = refreshed.scalar_one()

    await broadcast_to_group(
        group_id,
        {
            "type": "message_created",
            "message_id": msg.id,
            "group_id": group_id,
            "sender_id": current_user.id,
            "sender_name": current_user.name,
            "processing_status": "uploaded",
            "created_at": msg.created_at.isoformat(),
        },
    )

    await enqueue_job(
        message_id=msg.id,
        duration_seconds=duration_seconds,
        target_language=target_language,
        source_language=source_language,
    )
    return _to_response(msg, sender_name=current_user.name)


@router.get("/{group_id}", response_model=list[VoiceMessageResponse])
async def list_group_messages(
    group_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await require_group_member(db, group_id, current_user.id)
    result = await db.execute(
        select(VoiceMessage, User.name)
        .options(selectinload(VoiceMessage.translations))
        .join(User, User.id == VoiceMessage.sender_id)
        .where(VoiceMessage.group_id == group_id)
        .order_by(VoiceMessage.created_at.asc())
    )
    return [_to_response(msg, sender_name=sender_name) for msg, sender_name in result.all()]


@router.get("/detail/{message_id}", response_model=VoiceMessageResponse)
async def get_single_message(
    message_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(VoiceMessage, User.name)
        .options(selectinload(VoiceMessage.translations))
        .join(User, User.id == VoiceMessage.sender_id)
        .where(VoiceMessage.id == message_id)
    )
    row = result.first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found.")
    msg, sender_name = row
    await require_group_member(db, msg.group_id, current_user.id)
    return _to_response(msg, sender_name=sender_name)


@router.patch("/{message_id}/language", response_model=VoiceMessageResponse)
async def correct_detected_language(
    message_id: int,
    payload: LanguageCorrectionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Manually correct detected language without re-transcribing the audio."""
    if payload.original_language not in SUPPORTED_LANGUAGES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported language '{payload.original_language}'.",
        )

    result = await db.execute(
        select(VoiceMessage, User.name)
        .options(selectinload(VoiceMessage.translations))
        .join(User, User.id == VoiceMessage.sender_id)
        .where(VoiceMessage.id == message_id)
    )
    row = result.first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found.")

    msg, sender_name = row
    await require_group_member(db, msg.group_id, current_user.id)

    msg.original_language = payload.original_language
    msg.language_corrected_by_user = True
    await db.commit()
    await db.refresh(msg)
    return _to_response(msg, sender_name=sender_name)


@router.patch("/{message_id}/delivery", response_model=VoiceMessageResponse)
async def update_delivery_status(
    message_id: int,
    payload: DeliveryStatusUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(VoiceMessage, User.name)
        .options(selectinload(VoiceMessage.translations))
        .join(User, User.id == VoiceMessage.sender_id)
        .where(VoiceMessage.id == message_id)
    )
    row = result.first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found.")

    msg, sender_name = row
    await require_group_member(db, msg.group_id, current_user.id)
    msg.delivery_status = payload.delivery_status
    await db.commit()
    await db.refresh(msg)
    return _to_response(msg, sender_name=sender_name)


@router.delete("/{message_id}", status_code=status.HTTP_200_OK)
async def delete_message(
    message_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(VoiceMessage)
        .options(selectinload(VoiceMessage.translations))
        .where(VoiceMessage.id == message_id)
    )
    msg = result.scalar_one_or_none()
    if msg is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found.")
    if msg.sender_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the sender can delete this message.",
        )
    if msg.processing_lock or msg.processing_status in ACTIVE_PROCESSING_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Message is still processing. Try again later.",
        )

    _delete_file_if_exists(msg.original_audio_path)
    _delete_file_if_exists(msg.translated_audio_path)
    for tr in msg.translations or []:
        _delete_file_if_exists(tr.translated_audio_path)

    group_id = msg.group_id
    await db.delete(msg)
    await db.commit()
    await broadcast_to_group(
        group_id,
        {"type": "message_deleted", "message_id": message_id, "group_id": group_id},
    )
    return {"deleted": True, "message_id": message_id}


@router.get("/{message_id}/audio/original")
async def get_original_audio(
    message_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(VoiceMessage).where(VoiceMessage.id == message_id))
    msg = result.scalar_one_or_none()
    if msg is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found.")
    await require_group_member(db, msg.group_id, current_user.id)

    path = Path(msg.original_audio_path)
    if not path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Original audio file missing.")
    return FileResponse(path)


@router.get("/{message_id}/audio/translated")
async def get_translated_audio(
    message_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(VoiceMessage)
        .options(selectinload(VoiceMessage.translations))
        .where(VoiceMessage.id == message_id)
    )
    msg = result.scalar_one_or_none()
    if msg is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found.")
    await require_group_member(db, msg.group_id, current_user.id)

    # Prefer the translation matching the requesting user's preferred_language
    for tr in msg.translations or []:
        if tr.language_code == current_user.preferred_language and tr.translated_audio_path:
            tr_path = Path(tr.translated_audio_path)
            if tr_path.exists():
                return FileResponse(tr_path, media_type="audio/wav")

    if not msg.translated_audio_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Translated audio not available.")
    path = Path(msg.translated_audio_path)
    if not path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Translated audio file missing.")
    return FileResponse(path, media_type="audio/wav")


@router.get("/{message_id}/translations/{lang}/audio")
async def get_translation_audio(
    message_id: int,
    lang: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(VoiceMessage).where(VoiceMessage.id == message_id))
    msg = result.scalar_one_or_none()
    if msg is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found.")
    await require_group_member(db, msg.group_id, current_user.id)

    if current_user.preferred_language != lang:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This translation is not for your preferred language.",
        )

    tr_res = await db.execute(
        select(MessageTranslation).where(
            MessageTranslation.message_id == message_id,
            MessageTranslation.language_code == lang,
        )
    )
    translation = tr_res.scalar_one_or_none()
    if translation is None or not translation.translated_audio_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Translation audio not available.",
        )

    path = Path(translation.translated_audio_path)
    if not path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Translation audio file missing.",
        )
    return FileResponse(path, media_type="audio/wav")
