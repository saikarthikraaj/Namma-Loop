import asyncio
import json
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.database import get_db
from app.models import FamilyMember, User

router = APIRouter(prefix="/api", tags=["Events"])

# In-memory pub-sub per group for single-worker deployments.
# Multi-worker deployments fall back to 3-second polling on the frontend.
_group_subscribers: dict[int, list[asyncio.Queue]] = {}


async def broadcast_to_group(group_id: int, event: dict) -> None:
    for q in list(_group_subscribers.get(group_id, [])):
        try:
            await q.put(event)
        except Exception:
            pass


@router.get("/groups/{group_id}/events")
async def group_events(
    group_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Stream real-time group message events via SSE using Authorization header auth."""
    member = await db.execute(
        select(FamilyMember).where(
            FamilyMember.group_id == group_id,
            FamilyMember.user_id == current_user.id,
        )
    )
    if member.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this family group.",
        )

    queue: asyncio.Queue = asyncio.Queue()
    _group_subscribers.setdefault(group_id, []).append(queue)

    async def event_stream():
        try:
            yield f"data: {json.dumps({'type': 'connected', 'group_id': group_id})}\n\n"
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=30.0)
                    yield f"data: {json.dumps(event)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            try:
                _group_subscribers[group_id].remove(queue)
            except (KeyError, ValueError):
                pass

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
