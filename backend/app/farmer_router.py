from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import urllib.error
import urllib.request
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth import get_current_user
from .db import get_db, set_rls_context
from .models import Call, CallTranscript, Farmer, FarmerPass, ResidueListing, ResidueType, User
from .registration import slugify

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/farmer", tags=["farmer"])
security = HTTPBearer(auto_error=False)


class ProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    mobile_number: str | None = Field(default=None, min_length=10, max_length=20)
    village: str | None = Field(default=None, min_length=1, max_length=120)
    district: str | None = Field(default=None, min_length=1, max_length=120)
    state: str | None = Field(default=None, min_length=1, max_length=120)
    preferred_language: str | None = None


class ListingUpdate(BaseModel):
    residue_type: str | None = None
    quantity: Decimal | None = Field(default=None, gt=0)
    quantity_unit: str | None = None
    moisture_percent: Decimal | None = Field(default=None, ge=0, le=100)
    harvest_date: date | None = None
    available_from: date | None = None
    village: str | None = None
    district: str | None = None
    state: str | None = None
    pickup_location: str | None = None
    description: str | None = None
    status: str | None = None


class RetellCallRequest(BaseModel):
    preferred_language: str = "en"


class VapiCallRequest(BaseModel):
    preferred_language: str = "en"
    assistant_id: str | None = None


def _farmer(db: Session, user: User) -> Farmer:
    set_rls_context(db, user_id=str(user.id), role=user.role)
    farmer = db.scalar(select(Farmer).where(Farmer.user_id == user.id))
    if not farmer:
        raise HTTPException(status_code=404, detail="Farmer profile not found.")
    return farmer


@router.get("/profile")
def profile(user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    farmer = _farmer(db, user)
    return {"user_id": str(user.id), "email": user.email, "farmer_id": str(farmer.id),
            "full_name": farmer.full_name, "mobile_number": farmer.mobile_number,
            "village": farmer.village, "district": farmer.district, "state": farmer.state,
            "preferred_language": farmer.preferred_language, "registration_status": farmer.registration_status}


@router.patch("/profile")
def update_profile(payload: ProfileUpdate, user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    farmer = _farmer(db, user)
    data = payload.model_dump(exclude_unset=True)
    if "preferred_language" in data:
        if data["preferred_language"] not in {"hi", "mr", "en"}:
            raise HTTPException(status_code=422, detail="Preferred language must be hi, mr, or en.")
    for field, value in data.items():
        if value is not None:
            setattr(farmer, field, value.strip() if isinstance(value, str) else value)
    db.commit()
    db.refresh(farmer)
    return profile(user, db)


@router.get("/listings")
def listings(user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]) -> list[dict[str, Any]]:
    farmer = _farmer(db, user)
    rows = db.scalars(select(ResidueListing).where(ResidueListing.farmer_id == farmer.id).order_by(ResidueListing.created_at.desc())).all()
    return [{
        "id": str(row.id), "residue_type": row.residue_type.name,
        "crop_type": row.crop_type, "quantity": float(row.quantity), "quantity_unit": row.quantity_unit,
        "moisture_percent": float(row.moisture_percent) if row.moisture_percent is not None else None,
        "harvest_date": row.harvest_date.isoformat() if row.harvest_date else None,
        "available_from": row.available_from.isoformat() if row.available_from else None,
        "village": row.village, "district": row.district, "state": row.state,
        "pickup_location": row.pickup_location, "description": row.description,
        "image_url": row.image_url, "status": row.status, "created_at": row.created_at.isoformat()
    } for row in rows]


@router.get("/pass")
def get_farmer_pass(user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    farmer = _farmer(db, user)
    farmer_pass = db.scalar(select(FarmerPass).where(FarmerPass.farmer_id == farmer.id))
    if farmer_pass is None:
        farmer_pass = FarmerPass(farmer_id=farmer.id, pass_code=f"KK-{farmer.id.hex[:12].upper()}")
        db.add(farmer_pass)
        db.commit()
        db.refresh(farmer_pass)
    return {
        "pass_code": farmer_pass.pass_code,
        "status": farmer_pass.status,
        "full_name": farmer.full_name,
        "village": farmer.village,
        "district": farmer.district,
        "state": farmer.state,
        "issued_at": farmer_pass.issued_at.isoformat() if farmer_pass.issued_at else None,
        "expires_at": farmer_pass.expires_at.isoformat() if farmer_pass.expires_at else None,
    }


def _upload_image(file: UploadFile) -> str:
    supabase_url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not supabase_url or not service_key:
        raise HTTPException(status_code=503, detail="Image storage is not configured. Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.")
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=415, detail="Residue image must be an image file.")
    data = file.file.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Residue image exceeds 5 MB.")
    ext = (file.filename.rsplit(".", 1)[-1].lower() if file.filename and "." in file.filename else "jpg")
    if ext not in {"jpg", "jpeg", "png", "webp"}:
        ext = "jpg"
    bucket = os.getenv("SUPABASE_RESIDUE_BUCKET", "residue-images")
    object_name = f"{uuid.uuid4()}.{ext}"
    url = f"{supabase_url}/storage/v1/object/{bucket}/{object_name}"
    req = urllib.request.Request(url, data=data, method="POST", headers={
        "Authorization": f"Bearer {service_key}", "apikey": service_key,
        "Content-Type": file.content_type,
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            if response.status not in {200, 201}:
                raise HTTPException(status_code=502, detail="Supabase image upload failed.")
    except urllib.error.HTTPError as exc:
        logger.warning("Supabase residue image upload failed with HTTP %s", exc.code)
        raise HTTPException(status_code=502, detail=f"Supabase Storage rejected the image (HTTP {exc.code}). Check that the configured bucket exists and is accessible to the service key.") from exc
    except urllib.error.URLError as exc:
        raise HTTPException(status_code=502, detail="Supabase Storage is unreachable.") from exc
    return f"{supabase_url}/storage/v1/object/public/{bucket}/{object_name}"


@router.post("/listings", status_code=201)
def create_listing(
    residue_type: Annotated[str, Form()], quantity: Annotated[Decimal, Form()], quantity_unit: Annotated[str, Form()],
    moisture_percent: Annotated[str | None, Form()] = None, harvest_date: Annotated[str | None, Form()] = None,
    available_from: Annotated[str | None, Form()] = None, village: Annotated[str | None, Form()] = None,
    district: Annotated[str | None, Form()] = None, state: Annotated[str | None, Form()] = None,
    pickup_location: Annotated[str | None, Form()] = None, description: Annotated[str | None, Form()] = None,
    image: UploadFile | None = File(default=None),
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> dict[str, str]:
    if quantity <= 0:
        raise HTTPException(status_code=422, detail="Quantity must be greater than zero.")
    if quantity_unit not in {"kg", "quintal", "tonne"}:
        raise HTTPException(status_code=422, detail="Quantity unit must be kg, quintal, or tonne.")
    farmer = _farmer(db, user)
    slug = slugify(residue_type)
    residue = db.scalar(select(ResidueType).where(ResidueType.slug == slug))
    if residue is None:
        residue = ResidueType(slug=slug, name=residue_type.strip(), crop_name=residue_type.strip(), is_active=True)
        db.add(residue)
        db.flush()
    image_url = _upload_image(image) if image else None
    listing = ResidueListing(
        farmer_id=farmer.id, residue_type_id=residue.id, crop_type=residue_type.strip(),
        quantity=quantity, quantity_unit=quantity_unit,
        moisture_percent=Decimal(moisture_percent) if moisture_percent else None,
        harvest_date=date.fromisoformat(harvest_date) if harvest_date else None,
        available_from=date.fromisoformat(available_from) if available_from else None,
        village=village.strip() if village else farmer.village,
        district=district.strip() if district else farmer.district,
        state=state.strip() if state else farmer.state,
        pickup_location=pickup_location.strip() if pickup_location else None,
        description=description.strip() if description else None, image_url=image_url,
        availability_note=(available_from or "Website submission"), status="pending_verification", source="website",
    )
    db.add(listing)
    db.commit()
    db.refresh(listing)
    return {"status": "created", "listing_id": str(listing.id)}


@router.patch("/listings/{listing_id}")
def update_listing(listing_id: str, payload: ListingUpdate, user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]) -> dict[str, str]:
    farmer = _farmer(db, user)
    listing = db.scalar(select(ResidueListing).where(ResidueListing.id == uuid.UUID(listing_id), ResidueListing.farmer_id == farmer.id))
    if not listing:
        raise HTTPException(status_code=404, detail="Listing not found or not owned by this farmer.")
    data = payload.model_dump(exclude_unset=True)
    if "residue_type" in data:
        residue_type = data.pop("residue_type")
        if residue_type:
            slug = slugify(residue_type)
            residue = db.scalar(select(ResidueType).where(ResidueType.slug == slug))
            if not residue:
                residue = ResidueType(slug=slug, name=residue_type, crop_name=residue_type, is_active=True)
                db.add(residue)
                db.flush()
            listing.residue_type_id = residue.id
            listing.crop_type = residue_type
    if "quantity_unit" in data and data["quantity_unit"] not in {"kg", "quintal", "tonne"}:
        raise HTTPException(status_code=422, detail="Invalid quantity unit.")
    if "status" in data and data["status"] not in {"pending_verification", "verified", "available", "sold"}:
        raise HTTPException(status_code=422, detail="Invalid listing status.")
    for field, value in data.items():
        setattr(listing, field, value)
    db.commit()
    return {"status": "updated", "listing_id": str(listing.id)}


@router.delete("/listings/{listing_id}")
def delete_listing(listing_id: str, user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]) -> dict[str, str]:
    farmer = _farmer(db, user)
    listing = db.scalar(select(ResidueListing).where(ResidueListing.id == uuid.UUID(listing_id), ResidueListing.farmer_id == farmer.id))
    if not listing:
        raise HTTPException(status_code=404, detail="Listing not found or not owned by this farmer.")
    db.delete(listing)
    db.commit()
    return {"status": "deleted", "listing_id": listing_id}


@router.post("/retell/create-call")
def create_retell_call(payload: RetellCallRequest, user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    farmer = _farmer(db, user)
    agent_id = os.getenv("RETELL_AGENT_ID", "").strip()
    api_key = os.getenv("RETELL_API_KEY", "").strip()
    if not agent_id or not api_key:
        raise HTTPException(status_code=503, detail="Retell is not configured. Set RETELL_API_KEY and RETELL_AGENT_ID in backend .env.")
    if api_key.startswith("public_key_"):
        raise HTTPException(status_code=503, detail="A public Retell key cannot create server-side web calls. Set RETELL_API_KEY to the private Retell API key from Retell's API Keys page.")
    if payload.preferred_language not in {"hi", "mr", "en"}:
        raise HTTPException(status_code=422, detail="Preferred language must be hi, mr, or en.")
    body = json.dumps({
        "agent_id": agent_id,
        "retell_llm_dynamic_variables": {
            "customer_name": farmer.full_name,
            "farmer_name": farmer.full_name,
            "mobile_number": farmer.mobile_number or "",
            "village": farmer.village,
            "district": farmer.district,
            "state": farmer.state,
            "preferred_language": payload.preferred_language,
        },
        "audio": {"captureDeviceId": "default", "playbackDeviceId": "default", "emitRawAudioSamples": True},
        "transcript": True,
    }).encode("utf-8")
    req = urllib.request.Request("https://api.retellai.com/v3/create-web-call", data=body, method="POST", headers={
        "Authorization": f"Bearer {api_key}", "Content-Type": "application/json"
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            upstream = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        logger.warning("Retell create-web-call failed: %s %s", exc.code, detail)
        safe_detail = "Retell could not create the call."
        if exc.code == 401:
            safe_detail = "Retell rejected the private API key. Verify RETELL_API_KEY."
        elif exc.code == 403:
            safe_detail = "Retell private API key is missing required Testing.Write scope."
        elif exc.code == 404:
            safe_detail = "Retell Agent ID was not found. Verify RETELL_AGENT_ID and ensure the agent is published."
        elif exc.code == 429:
            safe_detail = "Retell call limit reached. Try again later."
        raise HTTPException(status_code=502, detail=safe_detail) from exc
    except urllib.error.URLError as exc:
        raise HTTPException(status_code=502, detail="Retell API is unreachable.") from exc
    call_id = upstream.get("call_id")
    if not call_id:
        raise HTTPException(status_code=502, detail="Retell returned no call ID.")
    internal_id = uuid.uuid4()
    call = Call(id=internal_id, provider_call_id=call_id, farmer_id=farmer.id,
                agent_id=agent_id, call_type="web", channel="browser", selected_language=payload.preferred_language,
                status="in_progress", transcript_consent=True)
    db.add(call)
    db.commit()
    upstream["khetkosh_call_id"] = str(internal_id)
    return upstream


@router.post("/retell/webhook")
async def retell_webhook(request: Request, db: Annotated[Session, Depends(get_db)]) -> dict[str, str]:
    set_rls_context(db, user_id=None, role="service")
    raw = await request.body()
    secret = os.getenv("RETELL_WEBHOOK_SECRET", "").strip()
    signature = request.headers.get("x-retell-signature", "")
    if secret:
        expected = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
        if not signature or not hmac.compare_digest(signature.lower(), expected.lower()):
            raise HTTPException(status_code=401, detail="Invalid Retell webhook signature.")
    try:
        payload = json.loads(raw.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid Retell webhook JSON.")
    call_id = payload.get("call_id") or (payload.get("call") or {}).get("call_id")
    if not call_id:
        return {"status": "ignored", "reason": "missing call_id"}
    call = db.scalar(select(Call).where(Call.provider_call_id == str(call_id)))
    if call is None:
        call = Call(provider_call_id=str(call_id), agent_id=payload.get("agent_id"), call_type="web", channel="browser", status="in_progress")
        db.add(call)
        db.flush()
    call.status = str(payload.get("call_status") or payload.get("event") or call.status)
    if call.status in {"ended", "completed", "disconnected", "call_ended"}:
        call.ended_at = call.ended_at or datetime.now(timezone.utc)
    duration_ms = payload.get("duration_ms")
    call.duration_seconds = duration_ms // 1000 if isinstance(duration_ms, int) else payload.get("duration_seconds")
    call.failure_reason = payload.get("disconnection_reason") or payload.get("failure_reason")
    analysis = payload.get("call_analysis")
    call.summary = analysis.get("call_summary") if isinstance(analysis, dict) else payload.get("call_summary")
    call.analysis = analysis if isinstance(analysis, dict) else None
    collected = None
    if isinstance(analysis, dict):
        collected = analysis.get("custom_analysis_data") or analysis.get("collected_data") or analysis.get("content")
    if collected is None:
        collected = payload.get("collected_content") or payload.get("information_collected")
    if isinstance(collected, dict) and collected:
        existing = call.information_collected if isinstance(call.information_collected, dict) else {}
        call.information_collected = {**existing, **{key: value for key, value in collected.items() if value not in (None, "")}}
    call.recording_url = payload.get("recording_url") or (payload.get("call") or {}).get("recording_url")
    transcript = payload.get("transcript") or (payload.get("call") or {}).get("transcript")
    if call.transcript_consent and isinstance(transcript, list):
        call.transcript_entries.clear()
        for index, item in enumerate(transcript):
            role = item.get("role") if isinstance(item, dict) else None
            text = (item.get("content") or item.get("text")) if isinstance(item, dict) else None
            speaker = "farmer" if role in {"user", "customer", "farmer"} else "assistant" if role in {"agent", "assistant"} else "system"
            if text:
                call.transcript_entries.append(CallTranscript(sequence_number=index, speaker=speaker, content=str(text)))
    db.commit()
    return {"status": "received", "provider_call_id": str(call_id)}


@router.get("/calls")
def voice_history(user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]) -> list[dict[str, Any]]:
    farmer = _farmer(db, user)
    calls = db.scalars(select(Call).where(Call.farmer_id == farmer.id).order_by(Call.started_at.desc())).all()
    return [{
        "id": str(call.id), "provider_call_id": call.provider_call_id, "agent_id": call.agent_id,
        "call_type": call.call_type, "status": call.status, "started_at": call.started_at.isoformat() if call.started_at else None,
        "ended_at": call.ended_at.isoformat() if call.ended_at else None, "duration_seconds": call.duration_seconds,
        "summary": call.summary, "analysis": call.analysis, "recording_url": call.recording_url,
        "failure_reason": call.failure_reason, "information_collected": call.information_collected,
        "transcript": [{"role": entry.speaker, "text": entry.content} for entry in call.transcript_entries] if call.transcript_consent else None,
    } for call in calls]


@router.post("/retell/calls/{provider_call_id}/ended")
def retell_call_ended(provider_call_id: str, payload: dict[str, Any], user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]) -> dict[str, str]:
    farmer = _farmer(db, user)
    call = db.scalar(select(Call).where(Call.provider_call_id == provider_call_id, Call.farmer_id == farmer.id))
    if not call:
        raise HTTPException(status_code=404, detail="Call not found.")
    call.status = "failed" if payload.get("status") == "failed" else "ended"
    call.ended_at = datetime.now(timezone.utc)
    call.failure_reason = str(payload.get("failure_reason", ""))[:1000] if payload.get("failure_reason") else call.failure_reason
    db.commit()
    return {"status": "updated", "provider_call_id": provider_call_id}


@router.post("/vapi/calls/start")
def start_vapi_call(payload: VapiCallRequest, user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]) -> dict[str, str]:
    farmer = _farmer(db, user)
    if payload.preferred_language not in {"hi", "mr", "en"}:
        raise HTTPException(status_code=422, detail="Preferred language must be hi, mr, or en.")
    internal_id = uuid.uuid4()
    call = Call(id=internal_id, farmer_id=farmer.id, agent_id=(payload.assistant_id or os.getenv("VAPI_ASSISTANT_ID", "")).strip() or None,
                call_type="web", channel="browser", selected_language=payload.preferred_language,
                status="in_progress", transcript_consent=True)
    db.add(call)
    db.commit()
    return {"call_id": str(internal_id), "assistant_id": call.agent_id or ""}


@router.post("/vapi/calls/{call_id}/end")
def end_vapi_call(call_id: str, payload: dict[str, Any], user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]) -> dict[str, str]:
    farmer = _farmer(db, user)
    call = db.scalar(select(Call).where(Call.id == uuid.UUID(call_id), Call.farmer_id == farmer.id))
    if not call:
        raise HTTPException(status_code=404, detail="Vapi call not found.")
    call.status = "failed" if payload.get("status") == "failed" else "ended"
    call.ended_at = datetime.now(timezone.utc)
    call.duration_seconds = max(0, int((call.ended_at - call.started_at).total_seconds()))
    call.failure_reason = str(payload.get("failure_reason", ""))[:1000] if payload.get("failure_reason") else call.failure_reason
    transcript = payload.get("transcript")
    if call.transcript_consent and isinstance(transcript, list):
        call.transcript_entries.clear()
        for index, item in enumerate(transcript):
            text = str(item.get("text", "")).strip()
            role = item.get("role")
            speaker = "farmer" if role in {"user", "farmer"} else "assistant" if role in {"assistant", "agent"} else "system"
            if text:
                call.transcript_entries.append(CallTranscript(sequence_number=index, speaker=speaker, content=text))
    db.commit()
    return {"status": "updated", "call_id": call_id}


@router.post("/vapi/webhook")
async def vapi_webhook(request: Request, db: Annotated[Session, Depends(get_db)]) -> dict[str, str]:
    set_rls_context(db, user_id=None, role="service")
    raw = await request.body()
    secret = os.getenv("VAPI_WEBHOOK_SECRET", "").strip()
    if secret:
        signature = request.headers.get("x-vapi-secret", "")
        if not hmac.compare_digest(signature, secret):
            raise HTTPException(status_code=401, detail="Invalid Vapi webhook secret.")
    try:
        payload = json.loads(raw.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid Vapi webhook JSON.")
    call_payload = payload.get("call") if isinstance(payload.get("call"), dict) else payload
    provider_call_id = str(call_payload.get("id") or payload.get("callId") or "")
    if not provider_call_id:
        return {"status": "ignored", "reason": "missing call id"}
    call = db.scalar(select(Call).where(Call.provider_call_id == provider_call_id))
    if call is None:
        metadata = call_payload.get("metadata") if isinstance(call_payload.get("metadata"), dict) else {}
        internal_id = metadata.get("khetkosh_call_id")
        if internal_id:
            try:
                call = db.get(Call, uuid.UUID(str(internal_id)))
            except Exception:
                call = None
        if call is None:
            call = Call(provider_call_id=provider_call_id, agent_id=call_payload.get("assistantId") or os.getenv("VAPI_ASSISTANT_ID", ""), call_type="web", channel="browser", status="in_progress")
            db.add(call)
            db.flush()
    call.provider_call_id = provider_call_id
    event = str(payload.get("message", {}).get("type") or payload.get("type") or payload.get("event") or "")
    if event in {"end-of-call-report", "call-end", "call-ended", "hangup"}:
        call.status = "ended"
        call.ended_at = datetime.now(timezone.utc)
    artifact = call_payload.get("artifact") if isinstance(call_payload.get("artifact"), dict) else payload.get("artifact")
    analysis = call_payload.get("analysis") if isinstance(call_payload.get("analysis"), dict) else payload.get("analysis")
    if isinstance(analysis, dict):
        call.summary = analysis.get("summary") or analysis.get("call_summary")
        call.analysis = analysis
        data = analysis.get("structuredData") or analysis.get("custom_analysis_data")
        if isinstance(data, dict):
            existing = call.information_collected if isinstance(call.information_collected, dict) else {}
            call.information_collected = {**existing, **{key: value for key, value in data.items() if value not in (None, "")}}
    if isinstance(artifact, dict):
        call.recording_url = artifact.get("recordingUrl") or artifact.get("recording_url")
    transcript = None
    if isinstance(artifact, dict):
        transcript = artifact.get("transcript")
    if not isinstance(transcript, list):
        transcript = payload.get("transcript")
    if call.transcript_consent and isinstance(transcript, list):
        call.transcript_entries.clear()
        for index, item in enumerate(transcript):
            if isinstance(item, dict):
                role = item.get("role")
                text = item.get("text") or item.get("transcript") or item.get("content")
                speaker = "farmer" if role in {"user", "customer", "farmer"} else "assistant" if role in {"assistant", "agent", "bot"} else "system"
                if text:
                    call.transcript_entries.append(CallTranscript(sequence_number=index, speaker=speaker, content=str(text)))
    db.commit()
    return {"status": "received", "provider_call_id": provider_call_id}
