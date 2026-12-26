import secrets
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.database import get_db
from app.models import FamilyGroup, FamilyMember, Invitation, User
from app.schemas import (
    FamilyCreateRequest,
    FamilyGroupResponse,
    FamilyMemberResponse,
    InviteRequest,
    InviteResponse,
    JoinFamilyRequest,
)

router = APIRouter(prefix="/api/family", tags=["Family"])


async def require_group_member(
    db: AsyncSession,
    group_id: int,
    user_id: int,
) -> FamilyMember:
    result = await db.execute(
        select(FamilyMember).where(
            FamilyMember.group_id == group_id,
            FamilyMember.user_id == user_id,
        )
    )
    member = result.scalar_one_or_none()
    if member is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this family group.",
        )
    return member


@router.post("", response_model=FamilyGroupResponse, status_code=status.HTTP_201_CREATED)
async def create_family_group(
    payload: FamilyCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    group = FamilyGroup(
        group_name=payload.group_name.strip(),
        created_by=current_user.id,
    )
    db.add(group)
    await db.flush()

    membership = FamilyMember(
        group_id=group.id,
        user_id=current_user.id,
        role="admin",
    )
    db.add(membership)
    await db.commit()
    await db.refresh(group)
    return FamilyGroupResponse.model_validate(group)


@router.get("", response_model=list[FamilyGroupResponse])
async def list_family_groups(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(FamilyGroup)
        .join(FamilyMember, FamilyMember.group_id == FamilyGroup.id)
        .where(FamilyMember.user_id == current_user.id)
        .order_by(FamilyGroup.created_at.desc())
    )
    groups = result.scalars().all()
    return [FamilyGroupResponse.model_validate(g) for g in groups]


@router.get("/{group_id}", response_model=FamilyGroupResponse)
async def get_family_group(
    group_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await require_group_member(db, group_id, current_user.id)
    result = await db.execute(select(FamilyGroup).where(FamilyGroup.id == group_id))
    group = result.scalar_one_or_none()
    if group is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Family group not found.")
    return FamilyGroupResponse.model_validate(group)


@router.post("/invite", response_model=InviteResponse, status_code=status.HTTP_201_CREATED)
async def create_invitation(
    payload: InviteRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await require_group_member(db, payload.group_id, current_user.id)
    code = secrets.token_urlsafe(8).upper()
    expires_at = datetime.now(timezone.utc) + timedelta(hours=payload.expires_in_hours)

    invitation = Invitation(
        group_id=payload.group_id,
        invitation_code=code,
        expires_at=expires_at,
    )
    db.add(invitation)
    await db.commit()
    await db.refresh(invitation)
    return InviteResponse(
        group_id=invitation.group_id,
        invitation_code=invitation.invitation_code,
        expires_at=invitation.expires_at,
    )


@router.post("/join", response_model=FamilyGroupResponse)
async def join_family_group(
    payload: JoinFamilyRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    code = payload.invitation_code.strip().upper()
    result = await db.execute(select(Invitation).where(Invitation.invitation_code == code))
    invitation = result.scalar_one_or_none()
    if invitation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid invitation code.")

    expires_at = invitation.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invitation code has expired.")

    existing = await db.execute(
        select(FamilyMember).where(
            FamilyMember.group_id == invitation.group_id,
            FamilyMember.user_id == current_user.id,
        )
    )
    if existing.scalar_one_or_none() is None:
        db.add(
            FamilyMember(
                group_id=invitation.group_id,
                user_id=current_user.id,
                role="member",
            )
        )
        await db.commit()

    group_res = await db.execute(select(FamilyGroup).where(FamilyGroup.id == invitation.group_id))
    group = group_res.scalar_one()
    return FamilyGroupResponse.model_validate(group)


@router.get("/{group_id}/members", response_model=list[FamilyMemberResponse])
async def list_family_members(
    group_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await require_group_member(db, group_id, current_user.id)
    result = await db.execute(
        select(FamilyMember, User)
        .join(User, User.id == FamilyMember.user_id)
        .where(FamilyMember.group_id == group_id)
        .order_by(FamilyMember.joined_at.asc())
    )
    rows = result.all()
    return [
        FamilyMemberResponse(
            id=member.id,
            user_id=user.id,
            name=user.name,
            email=user.email,
            preferred_language=user.preferred_language,
            role=member.role,
            joined_at=member.joined_at,
        )
        for member, user in rows
    ]
