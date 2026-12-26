from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import get_current_user
from app.database import get_db
from app.models import ProcessingStatus, User, VoiceMessage
from app.routers.family import require_group_member
from app.routers.messages import _to_response
from app.schemas import ProcessMessageRequest, VoiceMessageResponse
from app.services.job_worker import enqueue_job
from app.services.sarvam_service import SUPPORTED_LANGUAGES, validate_target_language

router = APIRouter(prefix="/api/ai", tags=["AI Pipeline"])


@router.get("/languages")
async def list_supported_languages():
    return {
        "languages": [
            {"code": code, "name": name}
            for code, name in SUPPORTED_LANGUAGES.items()
        ]
    }


@router.post("/process-message", response_model=VoiceMessageResponse)
async def trigger_or_retry_pipeline(
    payload: ProcessMessageRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(VoiceMessage, User.name)
        .options(selectinload(VoiceMessage.translations))
        .join(User, User.id == VoiceMessage.sender_id)
        .where(VoiceMessage.id == payload.message_id)
    )
    row = result.first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found.")

    msg, sender_name = row
    await require_group_member(db, msg.group_id, current_user.id)

    if msg.processing_lock or msg.processing_status in (
        ProcessingStatus.transcribing,
        ProcessingStatus.translating,
        ProcessingStatus.synthesizing,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Message is already being processed.",
        )

    if payload.target_language:
        try:
            validate_target_language(payload.target_language)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    await enqueue_job(
        message_id=msg.id,
        target_language=payload.target_language,
        source_language=payload.source_language,
    )
    return _to_response(msg, sender_name=sender_name)
