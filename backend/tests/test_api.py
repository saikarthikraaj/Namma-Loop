import pytest

from app.models import ProcessingStatus, VoiceMessage
from app.services.job_worker import _job_queue
from tests.conftest import make_test_wav


@pytest.mark.asyncio
async def test_auth_family_upload_idempotency_correction_and_deletion(client, db_session):
    # 1. Register user 1 (Tamil), user 2 (Hindi), user 3 (outsider)
    r1 = await client.post(
        "/api/auth/register",
        json={
            "name": "Meenakshi",
            "email": "meenakshi@example.com",
            "password": "password123",
            "preferred_language": "ta-IN",
        },
    )
    assert r1.status_code == 201
    h1 = {"Authorization": f"Bearer {r1.json()['access_token']}"}

    r2 = await client.post(
        "/api/auth/register",
        json={
            "name": "Aarav",
            "email": "aarav@example.com",
            "password": "password123",
            "preferred_language": "hi-IN",
        },
    )
    assert r2.status_code == 201
    h2 = {"Authorization": f"Bearer {r2.json()['access_token']}"}

    r3 = await client.post(
        "/api/auth/register",
        json={
            "name": "Stranger",
            "email": "stranger@example.com",
            "password": "password123",
            "preferred_language": "en-IN",
        },
    )
    assert r3.status_code == 201
    h3 = {"Authorization": f"Bearer {r3.json()['access_token']}"}

    # 2. Create family group & invite user 2
    grp_resp = await client.post("/api/family", json={"group_name": "Chennai-Delhi Loop"}, headers=h1)
    assert grp_resp.status_code == 201
    group_id = grp_resp.json()["id"]

    inv_resp = await client.post("/api/family/invite", json={"group_id": group_id}, headers=h1)
    assert inv_resp.status_code == 201
    code = inv_resp.json()["invitation_code"]

    join_resp = await client.post("/api/family/join", json={"invitation_code": code}, headers=h2)
    assert join_resp.status_code == 200

    # 3. Invalid MIME upload rejected
    bad_upload = await client.post(
        "/api/messages/upload",
        data={"group_id": str(group_id), "target_language": "hi-IN"},
        files={"file": ("bad.txt", b"not audio", "text/plain")},
        headers=h1,
    )
    assert bad_upload.status_code == 415

    # 4. Async upload returns immediately with status=uploaded, idempotency prevents duplicate
    wav_bytes = make_test_wav(0.5)
    up1 = await client.post(
        "/api/messages/upload",
        data={
            "group_id": str(group_id),
            "target_language": "hi-IN",
            "client_message_id": "client-uuid-123",
        },
        files={"file": ("voice.wav", wav_bytes, "audio/wav")},
        headers=h1,
    )
    assert up1.status_code == 201
    msg = up1.json()
    assert msg["processing_status"] == "uploaded"
    assert msg["client_message_id"] == "client-uuid-123"
    assert _job_queue.qsize() == 1

    up2 = await client.post(
        "/api/messages/upload",
        data={
            "group_id": str(group_id),
            "target_language": "hi-IN",
            "client_message_id": "client-uuid-123",
        },
        files={"file": ("voice.wav", wav_bytes, "audio/wav")},
        headers=h1,
    )
    assert up2.status_code == 201
    assert up2.json()["id"] == msg["id"]
    assert _job_queue.qsize() == 1  # no duplicate job enqueued

    # 5. Non-member (user 3) gets 403
    assert (await client.get(f"/api/messages/{group_id}", headers=h3)).status_code == 403
    assert (await client.get(f"/api/messages/{msg['id']}/audio/original", headers=h3)).status_code == 403

    # 6. Manual language correction persists without re-transcription
    corr = await client.patch(
        f"/api/messages/{msg['id']}/language",
        json={"original_language": "ta-IN"},
        headers=h1,
    )
    assert corr.status_code == 200
    assert corr.json()["original_language"] == "ta-IN"
    assert corr.json()["language_corrected_by_user"] is True

    # 7. Deletion blocked while actively processing (409) and for non-sender (403)
    db_msg = await db_session.get(VoiceMessage, msg["id"])
    db_msg.processing_status = ProcessingStatus.transcribing
    db_msg.processing_lock = True
    await db_session.commit()

    assert (await client.delete(f"/api/messages/{msg['id']}", headers=h2)).status_code == 403
    assert (await client.delete(f"/api/messages/{msg['id']}", headers=h1)).status_code == 409
    assert (
        await client.post("/api/ai/process-message", json={"message_id": msg["id"]}, headers=h1)
    ).status_code == 409

    # 8. Once completed, sender can delete (removes DB row + files)
    db_msg.processing_status = ProcessingStatus.completed
    db_msg.processing_lock = False
    await db_session.commit()

    del_resp = await client.delete(f"/api/messages/{msg['id']}", headers=h1)
    assert del_resp.status_code == 200
    assert (await client.get(f"/api/messages/detail/{msg['id']}", headers=h1)).status_code == 404
