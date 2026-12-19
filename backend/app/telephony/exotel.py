from __future__ import annotations

import asyncio
import base64
import binascii
import hmac
import json
import logging
import os
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import WebSocket, WebSocketDisconnect
from google.genai import types
from pydantic import ValidationError

from ..voice_agent import database
from ..voice_agent.conversation import VoiceSession
from ..voice_agent.gemini_service import create_client, live_config, tool_response
from ..voice_agent.schemas import FarmerDetails

logger = logging.getLogger(__name__)


def _constant_time_equal(left: str, right: str) -> bool:
    return bool(left and right and hmac.compare_digest(left.encode(), right.encode()))


def authorize_stream(websocket: WebSocket) -> bool:
    username = os.getenv("TELEPHONY_STREAM_USER", "")
    password = os.getenv("TELEPHONY_STREAM_PASSWORD", "")
    supplied = websocket.headers.get("authorization", "")
    if not username or not password or not supplied.startswith("Basic "):
        return False
    try:
        decoded = base64.b64decode(supplied[6:], validate=True).decode("utf-8")
        actual_user, separator, actual_password = decoded.partition(":")
    except (ValueError, UnicodeDecodeError, binascii.Error):
        return False
    return bool(separator and _constant_time_equal(actual_user, username) and _constant_time_equal(actual_password, password))


async def exotel_bidirectional_stream(websocket: WebSocket) -> None:
    """Bridge Exotel AgentStream linear16 media to/from a Gemini Live session.

    Configure the Exotel Voicebot/Stream applet for bidirectional WSS at this
    endpoint and a 24 kHz stream. A real Exotel account and ExoPhone are required.
    """
    if not authorize_stream(websocket):
        await websocket.close(code=4401, reason="Telephony stream credentials are not configured or invalid")
        return
    await websocket.accept()
    session: VoiceSession | None = None
    stream_sid = ""
    stop = asyncio.Event()
    output_playing = False
    barge_in_active = False
    try:
        # Exotel emits connected, then start with call and codec metadata.
        first = await asyncio.wait_for(websocket.receive_json(), timeout=5)
        if first.get("event") != "connected":
            await websocket.close(code=4400, reason="Expected Exotel connected event")
            return
        start = await asyncio.wait_for(websocket.receive_json(), timeout=5)
        if start.get("event") != "start" or not isinstance(start.get("start"), dict):
            await websocket.close(code=4400, reason="Expected Exotel start event")
            return
        metadata = start["start"]
        stream_sid = str(start.get("stream_sid") or metadata.get("stream_sid") or "")
        sample_rate = str(metadata.get("media_format", {}).get("sample_rate", ""))
        if sample_rate != "24000" or not stream_sid:
            logger.warning("Exotel stream must be configured at 24000 Hz; got %r", sample_rate)
            await websocket.close(code=4400, reason="Configure a 24000 Hz Exotel bidirectional stream")
            return
        call_sid = str(metadata.get("call_sid") or "")
        if not call_sid:
            await websocket.close(code=4400, reason="Exotel start event is missing call_sid")
            return

        session_id = str(uuid4())
        session = VoiceSession(session_id=session_id, token_hash="telephony", language="en", transcript_consent=False)
        database.initialize_database()
        database.create_call(session_id, None, False, channel="exotel", provider_call_id=call_sid)

        client = create_client()
        async with client.aio.live.connect(
            model=os.getenv("GEMINI_LIVE_MODEL", "gemini-2.5-flash-native-audio-preview-12-2025"),
            config=live_config(),
        ) as live:
            await live.send_client_content(
                turns=types.Content(role="user", parts=[types.Part(text=(
                    "This is an inbound Khetkosh phone call. Speak clearly and briefly for telephone audio. "
                    "Greet the caller and ask whether they prefer Hindi, Marathi, or English, then continue only in that language. "
                    "Tell them call audio is not stored. Ask whether they consent to retaining a text transcript; if yes or no is explicit, "
                    "call set_transcript_consent with that choice. Do not retain transcript unless they consent."
                ))]),
                turn_complete=True,
            )

            async def receive_exotel() -> None:
                nonlocal output_playing, barge_in_active
                while not stop.is_set():
                    event = await websocket.receive_json()
                    kind = event.get("event")
                    if kind == "stop":
                        stop.set()
                        return
                    if kind == "media":
                        try:
                            audio = base64.b64decode(event.get("media", {}).get("payload", ""), validate=True)
                        except (ValueError, TypeError):
                            continue
                        if audio and len(audio) <= 8192:
                            rms = 0.0
                            if len(audio) >= 2:
                                samples = memoryview(audio).cast("h")
                                rms = (sum(sample * sample for sample in samples) / len(samples)) ** 0.5
                            if rms > 900:
                                if output_playing and not barge_in_active:
                                    await websocket.send_json({"event": "clear", "stream_sid": stream_sid})
                                    output_playing = False
                                barge_in_active = True
                            elif rms < 450:
                                barge_in_active = False
                            await live.send_realtime_input(audio=types.Blob(data=audio, mime_type="audio/pcm;rate=24000"))
                    elif kind == "mark":
                        output_playing = False
                    elif kind == "dtmf":
                        digit = event.get("dtmf", {}).get("digit")
                        if digit:
                            await live.send_client_content(
                                turns=types.Content(role="user", parts=[types.Part(text=f"Caller entered keypad digit {str(digit)[:2]}.")]),
                                turn_complete=True,
                            )

            async def send_gemini() -> None:
                nonlocal output_playing
                async for response in live.receive():
                    if stop.is_set():
                        return
                    if response.data:
                        # Exotel AgentStream accepts base64 16-bit mono PCM. Send ~100 ms frames.
                        frame_bytes = 4800
                        for offset in range(0, len(response.data), frame_bytes):
                            chunk = response.data[offset:offset + frame_bytes]
                            if not chunk:
                                continue
                            await websocket.send_json({
                                "event": "media", "stream_sid": stream_sid,
                                "media": {"payload": base64.b64encode(chunk).decode("ascii")},
                            })
                            output_playing = True
                    server = response.server_content
                    if server and server.input_transcription and server.input_transcription.text:
                        text = server.input_transcription.text.strip()
                        if text and session.transcript_consent:
                            session.transcript.append({"role": "farmer", "text": text})
                    if server and server.output_transcription and server.output_transcription.text:
                        text = server.output_transcription.text.strip()
                        if text and session.transcript_consent:
                            session.transcript.append({"role": "assistant", "text": text})
                    if server and server.turn_complete and output_playing:
                        await websocket.send_json({"event": "mark", "stream_sid": stream_sid, "mark": {"name": f"turn-{uuid4().hex}"}})
                    if response.tool_call:
                        for call in response.tool_call.function_calls or []:
                            if call.name == "set_preferred_language":
                                language = str((call.args or {}).get("language", ""))
                                if language in {"hi", "mr", "en"}:
                                    try:
                                        database.set_preferred_language(session.session_id, language)
                                        session.language = language
                                        result = {"status": "updated", "language": language}
                                    except Exception:
                                        logger.exception("Could not persist Exotel language choice")
                                        result = {"status": "storage_error"}
                                else:
                                    result = {"status": "invalid_language"}
                                await live.send_tool_response(tool_response(call.id, result, call.name))
                            elif call.name == "set_transcript_consent":
                                consent = bool((call.args or {}).get("consent"))
                                try:
                                    database.set_transcript_consent(session.session_id, consent)
                                    session.transcript_consent = consent
                                    result = {"status": "updated", "consent": consent}
                                except Exception:
                                    logger.exception("Could not persist Exotel transcript consent")
                                    result = {"status": "storage_error", "consent": False}
                                await live.send_tool_response(tool_response(call.id, result, call.name))
                            elif call.name == "submit_confirmed_farmer_details":
                                try:
                                    details = FarmerDetails.model_validate(call.args or {})
                                    if not details.contact_consent:
                                        raise ValueError("Explicit consent to save details is required.")
                                    result = database.save_farmer_details(session.session_id, details.model_dump())
                                    await live.send_tool_response(tool_response(call.id, {"status": "saved", **result}, call.name))
                                except (ValidationError, ValueError, LookupError) as exc:
                                    await live.send_tool_response(tool_response(call.id, {"status": "not_saved", "message": str(exc)}, call.name))
                                except Exception:
                                    logger.exception("Confirmed Exotel farmer detail save failed")
                                    await live.send_tool_response(tool_response(call.id, {"status": "not_saved", "message": "Storage failure. Details were not saved; tell the caller clearly."}, call.name))

            tasks = [asyncio.create_task(receive_exotel()), asyncio.create_task(send_gemini())]
            try:
                done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in pending:
                    task.cancel()
                await asyncio.gather(*done, *pending, return_exceptions=True)
            finally:
                for task in tasks:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
    except WebSocketDisconnect:
        pass
    except asyncio.TimeoutError:
        logger.warning("Exotel stream did not send its start event in time")
    except Exception:
        logger.exception("Exotel/Gemini voice bridge failed")
        try:
            await websocket.close(code=1011, reason="Voice AI stream failed")
        except Exception:
            pass
    finally:
        if session is not None:
            session.ended = True
            try:
                duration = max(0, int((datetime.now(timezone.utc) - session.started_at).total_seconds()))
                database.finish_call(session.session_id, duration, session.transcript, session.transcript_consent)
            except Exception:
                logger.exception("Unable to finalize Exotel call metadata")


def normalize_exotel_event(payload: dict[str, Any]) -> dict[str, Any]:
    event_data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    event_name = str(payload.get("event_name") or payload.get("event") or "unknown")
    call_id = str(event_data.get("call_sid") or event_data.get("leg_sid") or payload.get("call_sid") or payload.get("leg_sid") or "")
    return {
        "event": event_name[:80],
        "call_id": call_id[:200],
        "from_number": str(event_data.get("from") or event_data.get("contact_uri") or "")[:40] or None,
        "to_number": str(event_data.get("to") or event_data.get("exophone") or "")[:40] or None,
        "occurred_at": str(payload.get("event_timestamp") or "")[:80] or None,
    }


def verify_exotel_event_auth(authorization: str | None) -> bool:
    username = os.getenv("TELEPHONY_STREAM_USER", "")
    password = os.getenv("TELEPHONY_STREAM_PASSWORD", "")
    if not authorization or not authorization.startswith("Basic ") or not username or not password:
        return False
    try:
        decoded = base64.b64decode(authorization[6:], validate=True).decode("utf-8")
        actual_user, separator, actual_password = decoded.partition(":")
    except (ValueError, UnicodeDecodeError, binascii.Error):
        return False
    return bool(separator and _constant_time_equal(actual_user, username) and _constant_time_equal(actual_password, password))
