from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .auth import hash_password
from .models import Call, Farmer, ResidueListing, ResidueType, TelephonyEvent


def normalize_phone(value: str | None) -> str | None:
    if not value:
        return None
    digits = "".join(character for character in value if character.isdigit())
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if not 10 <= len(digits) <= 13:
        raise ValueError("Enter a valid phone number.")
    return digits


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", normalized).strip("-")
    if not slug:
        import hashlib
        slug = "residue-" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]
    return slug[:100]


def register_farmer(db: Session, payload: Any) -> tuple[Any, Farmer]:
    from .models import User

    email = payload.email.strip().lower()
    mobile = normalize_phone(payload.mobile_number)
    user = User(email=email, password_hash=hash_password(payload.password), role="farmer")
    try:
        db.add(user)
        db.flush()
        farmer = Farmer(
            user_id=user.id,
            full_name=payload.full_name.strip(),
            mobile_number=payload.mobile_number.strip(),
            normalized_mobile=mobile,
            village=payload.village.strip(),
            district=payload.district.strip(),
            state=payload.state.strip(),
            preferred_language=payload.preferred_language,
            registration_source="website",
            registration_status="registered",
            contact_consent=payload.contact_consent,
        )
        db.add(farmer)
        db.commit()
        return user, farmer
    except Exception:
        db.rollback()
        raise


def create_call(db: Session, call_id: UUID, channel: str, transcript_consent: bool,
                provider_call_id: str | None = None, caller_phone: str | None = None) -> Call:
    call = Call(
        id=call_id,
        provider_call_id=provider_call_id,
        caller_phone_number=caller_phone,
        caller_phone_consent=False,
        channel=channel,
        transcript_consent=transcript_consent,
        status="in_progress",
    )
    db.add(call)
    db.commit()
    return call


def set_call_language(db: Session, call_id: UUID, language: str) -> None:
    call = db.get(Call, call_id)
    if call is None or call.status != "in_progress":
        raise LookupError("Call session no longer exists or has ended.")
    call.selected_language = language
    db.commit()


def set_transcript_consent(db: Session, call_id: UUID, consent: bool) -> None:
    call = db.get(Call, call_id)
    if call is None or call.status != "in_progress":
        raise LookupError("Call session no longer exists or has ended.")
    call.transcript_consent = consent
    if not consent:
        call.transcript_entries.clear()
    db.commit()


def _get_or_create_residue(db: Session, residue_name: str, crop_name: str) -> ResidueType:
    slug = slugify(residue_name)
    residue = db.scalar(select(ResidueType).where(ResidueType.slug == slug))
    if residue is None:
        residue = ResidueType(slug=slug, name=residue_name.strip(), crop_name=crop_name.strip(), is_active=True)
        db.add(residue)
        db.flush()
    return residue


def save_confirmed_voice_intake(db: Session, call_id: UUID, details: dict[str, Any]) -> dict[str, str]:
    """Atomically match/create the farmer, add one pending listing, and confirm the call."""
    call = db.scalar(select(Call).where(Call.id == call_id).with_for_update())
    if call is None:
        raise LookupError("Call does not exist.")
    if call.confirmation_status == "confirmed":
        listing = db.scalar(select(ResidueListing).where(ResidueListing.source_call_id == call_id))
        if listing is None:
            raise RuntimeError("Confirmed call is missing its listing; contact support.")
        return {"farmer_id": str(call.farmer_id), "listing_id": str(listing.id), "status": "already_saved"}
    if call.status != "in_progress":
        raise LookupError("Call session has ended; details were not saved.")
    if not details.get("contact_consent"):
        raise ValueError("The farmer must consent to save the details and use the provided number for follow-up.")

    mobile = normalize_phone(details.get("mobile_number"))
    normalized_name = " ".join(str(details["full_name"]).casefold().split())
    if len(normalized_name) < 2:
        raise ValueError("Farmer name is incomplete.")
    farmer = db.scalar(select(Farmer).where(Farmer.normalized_mobile == mobile)) if mobile else None
    if farmer is None:
        farmer = Farmer(
            full_name=str(details["full_name"]).strip(),
            mobile_number=str(details["mobile_number"]).strip() if mobile else None,
            normalized_mobile=mobile,
            village=str(details["village"]).strip(),
            district=str(details["district"]).strip(),
            state=str(details["state"]).strip(),
            preferred_language=details["preferred_language"],
            registration_source="ai_voice_call",
            registration_status="pending_verification",
            contact_consent=True,
        )
        db.add(farmer)
        db.flush()
    else:
        farmer.preferred_language = details["preferred_language"]
        farmer.contact_consent = True
        if not farmer.mobile_number and mobile:
            farmer.mobile_number = str(details["mobile_number"]).strip()

    residue = _get_or_create_residue(db, str(details["residue_type"]), str(details["crop_type"]))
    quantity = details.get("quantity")
    if quantity is None or float(quantity) <= 0:
        raise ValueError("Residue quantity must be greater than zero.")
    listing = ResidueListing(
        farmer_id=farmer.id,
        residue_type_id=residue.id,
        source_call_id=call.id,
        crop_type=str(details["crop_type"]).strip(),
        quantity=quantity,
        quantity_unit=details["quantity_unit"],
        availability_note=str(details["availability_period"]).strip(),
        status="pending_verification",
        source="ai_voice_call",
    )
    db.add(listing)
    call.farmer_id = farmer.id
    call.caller_phone_number = str(details["mobile_number"]).strip() if mobile else None
    call.caller_phone_consent = bool(mobile)
    call.selected_language = details["preferred_language"]
    call.information_collected = details
    call.confirmation_status = "confirmed"
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        # The unique source_call_id and unique normalized phone are the final duplicate guards.
        call = db.get(Call, call_id)
        if call and call.confirmation_status == "confirmed":
            listing = db.scalar(select(ResidueListing).where(ResidueListing.source_call_id == call_id))
            if listing:
                return {"farmer_id": str(call.farmer_id), "listing_id": str(listing.id), "status": "already_saved"}
        raise
    return {"farmer_id": str(farmer.id), "listing_id": str(listing.id), "status": "saved"}


def finish_call(db: Session, call_id: UUID, duration: int, transcript: list[dict[str, str]]) -> None:
    call = db.get(Call, call_id)
    if call is None:
        raise LookupError("Call session does not exist.")
    call.ended_at = datetime.now(timezone.utc)
    call.duration_seconds = max(0, duration)
    call.status = "completed" if call.confirmation_status == "confirmed" else "ended"
    if call.transcript_consent:
        call.transcript_entries.clear()
        for index, entry in enumerate(transcript):
            speaker = entry.get("role")
            if speaker not in {"farmer", "assistant", "system"}:
                continue
            text_content = str(entry.get("text", "")).strip()
            if text_content:
                call.transcript_entries.append(CallTranscript(sequence_number=index, speaker=speaker, content=text_content))
    else:
        call.transcript_entries.clear()
    db.commit()


def record_call_error(db: Session, call_id: UUID, message: str) -> None:
    call = db.get(Call, call_id)
    if call is not None:
        call.save_error = message[:1000]
        db.commit()


def record_telephony_event(db: Session, provider_call_id: str, event: str,
                           from_number: str | None, to_number: str | None,
                           payload: dict[str, Any]) -> None:
    db.add(TelephonyEvent(provider_call_id=provider_call_id, event=event[:80],
                          from_number=from_number, to_number=to_number, payload=payload))
    db.commit()


def list_calls(db: Session, limit: int) -> list[dict[str, Any]]:
    calls = db.scalars(select(Call).order_by(Call.started_at.desc()).limit(limit)).all()
    results = []
    for call in calls:
        result: dict[str, Any] = {
            "session_id": str(call.id),
            "provider_call_id": call.provider_call_id,
            "started_at": call.started_at.isoformat() if call.started_at else None,
            "ended_at": call.ended_at.isoformat() if call.ended_at else None,
            "duration_seconds": call.duration_seconds,
            "channel": call.channel,
            "preferred_language": call.selected_language,
            "transcript_consent": call.transcript_consent,
            "confirmed": call.confirmation_status == "confirmed",
            "farmer_id": str(call.farmer_id) if call.farmer_id else None,
            "status": call.status,
            "save_error": call.save_error,
            "farmer_details": call.information_collected,
            "transcript": [{"role": entry.speaker, "text": entry.content} for entry in call.transcript_entries] if call.transcript_consent else None,
        }
        results.append(result)
    return results


# Imported late to resolve forward references used by SQLAlchemy relationships.
from .models import CallTranscript  # noqa: E402
