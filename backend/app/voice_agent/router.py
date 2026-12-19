from __future__ import annotations

import hmac
import json
import logging
import os
import secrets
import time
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import ValidationError

from ..telephony.exotel import exotel_bidirectional_stream, normalize_exotel_event, verify_exotel_event_auth
from . import database
from .conversation import VoiceSession
from .gemini_service import LIVE_MODEL
from .schemas import StartSessionRequest, StartSessionResponse, SubmitConfirmedRequest, TelephonyWebhookEvent
from .service import SESSIONS, authenticate, cleanup_expired, token_hash, websocket_session

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/voice", tags=["voice-agent"])
security = HTTPBearer(auto_error=False)
SESSION_STARTS: dict[str, list[float]] = {}
START_RATE_LIMIT = 8
START_RATE_WINDOW_SECONDS = 60


def admin_guard(credentials: HTTPAuthorizationCredentials | None = Depends(security)) -> None:
    expected = os.getenv("VOICE_ADMIN_TOKEN")
    if not expected or credentials is None or not hmac.compare_digest(credentials.credentials, expected):
        raise HTTPException(status_code=401, detail="Admin authorization required.")


@router.post("/sessions", response_model=StartSessionResponse)
def start_session(payload: StartSessionRequest, request: Request) -> StartSessionResponse:
    client_ip = request.client.host if request.client else "unknown"
    now = time.time()
    recent = [stamp for stamp in SESSION_STARTS.get(client_ip, []) if now - stamp < START_RATE_WINDOW_SECONDS]
    if len(recent) >= START_RATE_LIMIT:
        raise HTTPException(status_code=429, detail="Too many calls started from this connection. Please wait a minute and try again.")
    recent.append(now)
    SESSION_STARTS[client_ip] = recent
    cleanup_expired()
    session_id, token = str(uuid4()), secrets.token_urlsafe(32)
    session = VoiceSession(session_id=session_id, token_hash=token_hash(token), language=payload.language,
                           transcript_consent=payload.transcript_consent)
    try:
        database.create_call(session_id, None, payload.transcript_consent, channel="browser")
    except Exception as exc:
        logger.exception("Unable to initialize voice call storage")
        raise HTTPException(status_code=503, detail="Secure call storage is unavailable; no call was started.") from exc
    SESSIONS[session_id] = session
    return StartSessionResponse(session_id=session_id, session_token=token,
                                websocket_path=f"/api/voice/sessions/{session_id}/stream",
                                model=LIVE_MODEL, transcript_consent=payload.transcript_consent)


@router.websocket("/sessions/{session_id}/stream")
async def live_stream(websocket: WebSocket, session_id: str) -> None:
    session = SESSIONS.get(session_id)
    if session is None or session.ended:
        await websocket.close(code=4404, reason="Invalid or expired voice session")
        return
    await websocket_session(websocket, session)


@router.post("/sessions/{session_id}/confirmed")
def submit_confirmed(session_id: str, payload: SubmitConfirmedRequest,
                     authorization: str | None = Header(default=None)) -> dict[str, str]:
    session = SESSIONS.get(session_id)
    token = authorization.removeprefix("Bearer ") if authorization else ""
    if session is None or session.ended or not authenticate(session, token):
        raise HTTPException(status_code=401, detail="Invalid, ended, or expired call session.")
    if session.pending_details is None:
        raise HTTPException(status_code=409, detail="The assistant has not prepared a confirmed summary yet.")
    if payload.details != session.pending_details:
        raise HTTPException(status_code=409, detail="Details changed. Ask the assistant to read back the corrected summary before saving.")
    if not payload.details.contact_consent:
        raise HTTPException(status_code=400, detail="Explicit save/contact consent is required.")
    try:
        saved = database.save_farmer_details(session_id, payload.details.model_dump())
    except Exception as exc:
        logger.exception("Confirmed farmer detail save failed")
        try:
            database.record_save_error(session_id, "Confirmed details were not saved; storage failure.")
        except Exception:
            pass
        raise HTTPException(status_code=503, detail="Details were not saved. Keep this page open and retry; nothing was silently discarded.") from exc
    session.pending_details = None
    return {"status": saved["status"], "message": "Confirmed farmer and residue listing saved securely.",
            "farmer_id": saved["farmer_id"], "listing_id": saved["listing_id"]}


@router.post("/sessions/{session_id}/end")
def end_session(session_id: str, authorization: str | None = Header(default=None)) -> dict[str, str]:
    session = SESSIONS.get(session_id)
    token = authorization.removeprefix("Bearer ") if authorization else ""
    if session is None or not authenticate(session, token):
        raise HTTPException(status_code=401, detail="Invalid call session.")
    if not session.ended:
        duration = int((datetime.now(timezone.utc) - session.started_at).total_seconds())
        try:
            database.finish_call(session_id, duration, session.transcript, session.transcript_consent)
        except Exception as exc:
            logger.exception("Could not finalize call metadata")
            raise HTTPException(status_code=503, detail="Call ended but metadata could not be finalized; contact the administrator.") from exc
        session.ended = True
    return {"status": "ended"}


@router.get("/history", dependencies=[Depends(admin_guard)])
def call_history(limit: int = 50) -> list[dict[str, Any]]:
    if not 1 <= limit <= 200:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 200")
    try:
        rows = database.list_calls(limit)
        return rows
    except Exception as exc:
        logger.exception("Call history retrieval failed")
        raise HTTPException(status_code=503, detail="Call history storage is unavailable.") from exc


@router.post("/telephony/incoming")
async def incoming_call_webhook(request: Request) -> dict[str, str]:
    """Provider-neutral webhook receiver; configure the provider's signed event adapter before production."""
    secret = os.getenv("TELEPHONY_WEBHOOK_SECRET")
    signature = request.headers.get("x-khetkosh-signature", "")
    body = await request.body()
    if not secret:
        raise HTTPException(status_code=503, detail="Telephony webhook is not configured.")
    expected = hmac.new(secret.encode(), body, "sha256").hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise HTTPException(status_code=401, detail="Invalid telephony webhook signature.")
    try:
        payload = TelephonyWebhookEvent.model_validate_json(body)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="Invalid inbound-call event.") from exc
    if payload.event.lower() in {"incoming", "ringing", "answered", "completed", "disconnected"}:
        database.record_telephony_event(payload.call_id, payload.event, payload.from_number, payload.to_number,
                                        payload.model_dump())
    return {"status": "received", "provider_call_id": payload.call_id}


@router.websocket("/telephony/exotel/stream")
async def exotel_stream(websocket: WebSocket) -> None:
    """Exotel AgentStream bidirectional endpoint; configure the Voicebot flow to use it."""
    await exotel_bidirectional_stream(websocket)


@router.post("/telephony/exotel/events")
async def exotel_events(request: Request, authorization: str | None = Header(default=None)) -> dict[str, str]:
    """Exotel ExoML/AgentStream lifecycle callback with its optional Basic Auth."""
    if not verify_exotel_event_auth(authorization):
        raise HTTPException(status_code=401, detail="Invalid Exotel event endpoint credentials.")
    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Expected an Exotel JSON event.") from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail="Expected a JSON event object.")
    event = normalize_exotel_event(body)
    if not event["call_id"]:
        raise HTTPException(status_code=422, detail="Exotel event is missing call or leg ID.")
    try:
        database.record_telephony_event(event["call_id"], event["event"], event["from_number"],
                                        event["to_number"], body)
    except Exception as exc:
        logger.exception("Could not store Exotel event")
        raise HTTPException(status_code=503, detail="Exotel event storage is unavailable.") from exc
    return {"status": "received", "provider_call_id": event["call_id"]}
