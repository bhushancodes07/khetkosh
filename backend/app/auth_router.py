from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .auth import get_current_user, issue_access_token, verify_password
from .db import get_db, set_rls_context
from .models import Farmer, User
from .registration import normalize_phone, register_farmer

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["authentication"])


class FarmerRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=2, max_length=120)
    mobile_number: str = Field(min_length=10, max_length=20)
    village: str = Field(min_length=1, max_length=120)
    district: str = Field(min_length=1, max_length=120)
    state: str = Field(min_length=1, max_length=120)
    preferred_language: str = "en"
    contact_consent: bool = False

    @field_validator("preferred_language")
    @classmethod
    def language_supported(cls, value: str) -> str:
        if value not in {"hi", "mr", "en"}:
            raise ValueError("Choose Hindi, Marathi, or English.")
        return value

    @field_validator("mobile_number")
    @classmethod
    def mobile_is_valid(cls, value: str) -> str:
        normalize_phone(value)
        return value


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    role: str
    farmer_id: str | None = None


@router.post("/register/farmer", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def farmer_registration(payload: FarmerRegistration, db: Annotated[Session, Depends(get_db)]) -> AuthResponse:
    set_rls_context(db, user_id=None, role="service")
    email = str(payload.email).strip().lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    mobile = normalize_phone(payload.mobile_number)
    if mobile and db.scalar(select(Farmer.id).where(Farmer.normalized_mobile == mobile)):
        raise HTTPException(status_code=409, detail="This mobile number is already registered. Sign in or contact support.")
    try:
        user, farmer = register_farmer(db, payload)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with these details already exists.") from exc
    except Exception:
        db.rollback()
        logger.exception("Farmer registration failed")
        raise HTTPException(status_code=503, detail="Registration could not be saved. No account was created; please retry.")
    try:
        token = issue_access_token(user)
    except RuntimeError as exc:
        # Do not silently leave a newly registered account with no way to sign in.
        db.delete(farmer)
        db.delete(user)
        db.commit()
        raise HTTPException(status_code=503, detail="Backend SECRET_KEY is not configured.") from exc
    return AuthResponse(access_token=token, user_id=str(user.id), role=user.role, farmer_id=str(farmer.id))


@router.post("/login", response_model=AuthResponse)
def login(payload: LoginRequest, db: Annotated[Session, Depends(get_db)]) -> AuthResponse:
    set_rls_context(db, user_id=None, role="service")
    email = str(payload.email).strip().lower()
    user = db.scalar(select(User).where(User.email == email, User.is_active.is_(True)))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.", headers={"WWW-Authenticate": "Bearer"})
    farmer = db.scalar(select(Farmer).where(Farmer.user_id == user.id)) if user.role == "farmer" else None
    try:
        token = issue_access_token(user)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Backend SECRET_KEY is not configured.") from exc
    return AuthResponse(access_token=token, user_id=str(user.id), role=user.role,
                        farmer_id=str(farmer.id) if farmer else None)


@router.get("/me")
def current_account(user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]) -> dict[str, str | None]:
    farmer = db.scalar(select(Farmer).where(Farmer.user_id == user.id)) if user.role == "farmer" else None
    return {"user_id": str(user.id), "email": user.email, "role": user.role,
            "farmer_id": str(farmer.id) if farmer else None}
