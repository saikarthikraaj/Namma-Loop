from datetime import datetime
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models import DeliveryStatus, ProcessingStatus


# --- Auth ---
class UserRegisterRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(..., min_length=6, max_length=128)
    preferred_language: str = Field(default="en-IN", max_length=16)


class UserLoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: EmailStr
    preferred_language: str
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


# --- Family ---
class FamilyCreateRequest(BaseModel):
    group_name: str = Field(..., min_length=1, max_length=150)


class FamilyGroupResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    group_name: str
    created_by: int
    created_at: datetime


class FamilyMemberResponse(BaseModel):
    id: int
    user_id: int
    name: str
    email: EmailStr
    preferred_language: str
    role: str
    joined_at: datetime


class InviteRequest(BaseModel):
    group_id: int
    expires_in_hours: int = Field(default=72, ge=1, le=720)


class InviteResponse(BaseModel):
    group_id: int
    invitation_code: str
    expires_at: datetime


class JoinFamilyRequest(BaseModel):
    invitation_code: str = Field(..., min_length=4, max_length=64)


# --- Messages ---
class MessageTranslationResponse(BaseModel):
    language_code: str
    translated_text: str | None = None
    translated_audio_url: str | None = None
    has_translated_audio: bool = False
    processing_status: str = "pending"
    error_details: str | None = None


class VoiceMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    group_id: int
    sender_id: int
    sender_name: str | None = None
    client_message_id: str | None = None
    original_language: str | None
    detected_language: str | None = None
    language_confidence: float | None = None
    language_corrected_by_user: bool = False
    target_language: str
    original_transcript: str | None
    translated_text: str | None
    original_audio_url: str | None = None
    has_original_audio: bool = True
    has_translated_audio: bool = False
    translations: dict[str, MessageTranslationResponse] = Field(default_factory=dict)
    processing_status: ProcessingStatus
    delivery_status: DeliveryStatus = DeliveryStatus.pending
    failure_count: int = 0
    error_details: str | None
    created_at: datetime


class LanguageCorrectionRequest(BaseModel):
    original_language: str = Field(..., min_length=2, max_length=16)


class DeliveryStatusUpdateRequest(BaseModel):
    delivery_status: DeliveryStatus


# --- AI Pipeline ---
class ProcessMessageRequest(BaseModel):
    message_id: int
    target_language: str | None = None
    source_language: str | None = None
