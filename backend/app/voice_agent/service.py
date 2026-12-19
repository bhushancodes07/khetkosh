from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect
from google.genai import types
from pydantic import ValidationError

from . import database
from .conversation import VoiceSession
from .gemini_service import create_client, live_config, tool_response
from .schemas import FarmerDetails

logger = logging.getLogger(__name__)
SESSIONS: dict[str, VoiceSession] = {}
SESSION_TTL_SECONDS = int(os.getenv("VOICE_SESSION_TTL_SECONDS", "7200"))


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def authenticate(session: VoiceSession, token: str) -> bool:
    return hmac.compare_digest(session.token_hash, token_hash(token))


def cleanup_expired() -> None:
    cutoff = time.time() - SESSION_TTL_SECONDS
    for sid, session in list(SESSIONS.items()):
        if session.ended or session.started_at.timestamp() < cutoff:
            SESSIONS.pop(sid, None)


async def stream_live_session(websocket: WebSocket, session: VoiceSession) -> None:
    client = create_client()
    await websocket.send_json({"type": "status", "status": "connecting", "message": "Connecting securely to Gemini Live…"})
    async with client.aio.live.connect(model=os.getenv("GEMINI_LIVE_MODEL", "gemini-2.5-flash-native-audio-preview-12-2025"), config=live_config()) as live:
        await websocket.send_json({"type": "status", "status": "connected"})

        async def send_audio() -> None:
            while True:
                message = await websocket.receive_json()
                if message.get("type") == "audio":
                    try:
                        audio = base64.b64decode(message.get("data", ""), validate=True)
                    except (ValueError, TypeError):
                        await websocket.send_json({"type": "error", "message": "Invalid audio frame received."})
                        continue
                    if len(audio) > 64_000:
                        await websocket.send_json({"type": "error", "message": "Audio frame is too large."})
                        continue
                    await live.send_realtime_input(audio=types.Blob(data=audio, mime_type="audio/pcm;rate=16000"))
                    if not hasattr(session, "_diag_audio_chunks"):
                        session._diag_audio_chunks = 0
                        session._diag_audio_bytes = 0
                    session._diag_audio_chunks += 1
                    session._diag_audio_bytes += len(audio)
                    if session._diag_audio_chunks == 1 or session._diag_audio_chunks % 100 == 0:
                        logger.info("Voice audio stage: browser chunks=%d forwarded_bytes=%d mime=audio/pcm;rate=16000", session._diag_audio_chunks, session._diag_audio_bytes)
                    session.last_activity = datetime.now(timezone.utc)
                elif message.get("type") == "vad_start":
                    logger.info("Voice audio stage: browser speech start; Gemini automatic VAD enabled")
                elif message.get("type") == "vad_end":
                    logger.info("Voice audio stage: browser speech end; Gemini automatic VAD remains authoritative")
                elif message.get("type") == "end":
                    return
                elif message.get("type") == "ping":
                    await websocket.send_json({"type": "pong"})
                elif message.get("type") == "start":
                    language_name = {"hi": "Hindi", "mr": "Marathi", "en": "English"}.get(session.language, "English")
                    logger.info("Voice session stage: Gemini start trigger received in %s", language_name)
                    await live.send_client_content(
                        turns=types.Content(role="user", parts=[types.Part(
                            text=f"Begin the call now. Greet the farmer as Khetkosh Assistant and first ask whether they prefer Hindi, Marathi, or English. The browser language hint is {language_name}; still ask and honor the farmer's choice."
                        )]),
                        turn_complete=True,
                    )
                elif message.get("type") == "correction":
                    await live.send_client_content(
                        turns=types.Content(role="user", parts=[types.Part(
                            text="The farmer says the summary is not right. Continue the existing conversation in their selected language, ask which detail needs correction, one question at a time, then read the corrected full summary back and obtain explicit confirmation again. Do not greet again and do not save yet."
                        )]),
                        turn_complete=True,
                    )
                elif message.get("type") == "saved":
                    await live.send_client_content(
                        turns=types.Content(role="user", parts=[types.Part(
                            text="The confirmed farmer details have now been successfully saved. Acknowledge this accurately in the farmer's selected language, thank them, and do not claim a buyer, price, or pickup is confirmed."
                        )]),
                        turn_complete=True,
                    )

        async def receive_ai() -> None:
            while True:
                async for response in live.receive():
                    if response.data:
                        if not hasattr(session, "_diag_gemini_audio_chunks"):
                            session._diag_gemini_audio_chunks = 0
                            session._diag_gemini_audio_bytes = 0
                        session._diag_gemini_audio_chunks += 1
                        session._diag_gemini_audio_bytes += len(response.data)
                        await websocket.send_json({"type": "audio", "data": base64.b64encode(response.data).decode("ascii")})
                        if session._diag_gemini_audio_chunks == 1 or session._diag_gemini_audio_chunks % 25 == 0:
                            logger.info("Voice audio stage: Gemini chunks=%d bytes=%d forwarded_to_browser=true", session._diag_gemini_audio_chunks, session._diag_gemini_audio_bytes)
                    server = response.server_content
                    if server:
                        if server.input_transcription and server.input_transcription.text:
                            text = server.input_transcription.text.strip()
                            if text:
                                session.transcript.append({"role": "farmer", "text": text})
                                await websocket.send_json({"type": "transcript", "role": "farmer", "text": text})
                                logger.info("Voice turn stage: Gemini received farmer transcript text of %d characters", len(text))
                        if server.output_transcription and server.output_transcription.text:
                            text = server.output_transcription.text.strip()
                            if text:
                                session.transcript.append({"role": "assistant", "text": text})
                                await websocket.send_json({"type": "transcript", "role": "assistant", "text": text})
                        if server.turn_complete:
                            logger.info("Voice turn stage: Gemini turn complete; reopening receive iterator for the next turn")
                            await websocket.send_json({"type": "turn_complete"})
                    if response.tool_call:
                        for call in response.tool_call.function_calls or []:
                            if call.name == "set_preferred_language":
                                language = str((call.args or {}).get("language", ""))
                                if language not in {"hi", "mr", "en"}:
                                    result = {"status": "invalid_language"}
                                else:
                                    try:
                                        database.set_preferred_language(session.session_id, language)
                                        session.language = language
                                        await websocket.send_json({"type": "language", "language": language})
                                        result = {"status": "updated", "language": language}
                                    except Exception:
                                        logger.exception("Could not persist browser language choice")
                                        result = {"status": "storage_error"}
                                await live.send_tool_response(tool_response(call.id, result, call.name))
                            elif call.name == "present_farmer_summary":
                                try:
                                    details = FarmerDetails.model_validate(call.args or {})
                                    if not details.contact_consent:
                                        raise ValueError("The farmer has not consented to save the details.")
                                    session.pending_details = details
                                    await websocket.send_json({"type": "review", "details": details.model_dump()})
                                    result = {"status": "review_shown", "instruction": "Farmer must explicitly press Confirm & Save before any details are stored."}
                                except (ValidationError, ValueError) as exc:
                                    result = {"status": "not_ready", "message": str(exc)}
                                    await websocket.send_json({"type": "error", "message": "The information is incomplete or consent is missing. Please continue the conversation."})
                                await live.send_tool_response(tool_response(call.id, result, call.name))

        sending = asyncio.create_task(send_audio())
        receiving = asyncio.create_task(receive_ai())
        try:
            done, pending = await asyncio.wait({sending, receiving}, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            await asyncio.gather(*done, *pending, return_exceptions=True)
        finally:
            for task in (sending, receiving):
                if not task.done():
                    task.cancel()
            await asyncio.gather(sending, receiving, return_exceptions=True)


async def websocket_session(websocket: WebSocket, session: VoiceSession) -> None:
    await websocket.accept()
    try:
        auth = await asyncio.wait_for(websocket.receive_json(), timeout=10)
        if auth.get("type") != "auth" or not authenticate(session, str(auth.get("token", ""))):
            await websocket.send_json({"type": "error", "message": "Session authentication failed. Start a new call."})
            await websocket.close(code=4401)
            return
        logger.info("Voice session stage: WebSocket authenticated")
        try:
            await stream_live_session(websocket, session)
        except WebSocketDisconnect:
            pass
        except Exception as exc:
            logger.exception("Gemini Live session failed")
            message = str(exc) if isinstance(exc, RuntimeError) else "Live AI connection failed. Check the backend key/network and try a new call."
            with _suppress_websocket_errors():
                await websocket.send_json({"type": "error", "message": message})
    finally:
        with _suppress_websocket_errors():
            await websocket.close()


class _suppress_websocket_errors:
    def __enter__(self) -> None:
        return None

    def __exit__(self, *_: object) -> bool:
        return True
