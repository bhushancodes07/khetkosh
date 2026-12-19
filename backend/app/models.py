from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(24), nullable=False, default="farmer", server_default="farmer")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    farmer: Mapped[Farmer | None] = relationship(back_populates="user", uselist=False)
    agent: Mapped[Agent | None] = relationship(back_populates="user", uselist=False)
    industry: Mapped[Industry | None] = relationship(back_populates="user", uselist=False)

    __table_args__ = (
        CheckConstraint("role IN ('farmer','agent','industry','admin')", name="ck_users_role"),
        Index("uq_users_email_lower", func.lower(email), unique=True),
    )


class Farmer(Base):
    __tablename__ = "farmers"
    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), unique=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    mobile_number: Mapped[str | None] = mapped_column(String(20))
    normalized_mobile: Mapped[str | None] = mapped_column(String(15))
    village: Mapped[str] = mapped_column(String(120), nullable=False)
    district: Mapped[str] = mapped_column(String(120), nullable=False)
    state: Mapped[str] = mapped_column(String(120), nullable=False)
    preferred_language: Mapped[str] = mapped_column(String(2), nullable=False, default="en", server_default="en")
    registration_source: Mapped[str] = mapped_column(String(32), nullable=False, default="website", server_default="website")
    registration_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending_verification", server_default="pending_verification")
    contact_consent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
    user: Mapped[User | None] = relationship(back_populates="farmer")
    listings: Mapped[list[ResidueListing]] = relationship(back_populates="farmer")
    calls: Mapped[list[Call]] = relationship(back_populates="farmer")
    passes: Mapped[list[FarmerPass]] = relationship(back_populates="farmer")

    __table_args__ = (
        CheckConstraint("preferred_language IN ('hi','mr','en')", name="ck_farmers_language"),
        Index("uq_farmers_normalized_mobile", "normalized_mobile", unique=True, postgresql_where=text("normalized_mobile IS NOT NULL")),
        Index("ix_farmers_district_state", "district", "state"),
    )


class Agent(Base):
    __tablename__ = "agents"
    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    mobile_number: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)
    village: Mapped[str] = mapped_column(String(120), nullable=False)
    district: Mapped[str] = mapped_column(String(120), nullable=False)
    state: Mapped[str] = mapped_column(String(120), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", server_default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    user: Mapped[User] = relationship(back_populates="agent")


class Industry(Base):
    __tablename__ = "industries"
    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    legal_name: Mapped[str] = mapped_column(String(180), nullable=False)
    contact_name: Mapped[str] = mapped_column(String(120), nullable=False)
    contact_mobile: Mapped[str] = mapped_column(String(20), nullable=False)
    address: Mapped[str | None] = mapped_column(Text)
    district: Mapped[str | None] = mapped_column(String(120))
    state: Mapped[str | None] = mapped_column(String(120))
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", server_default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    user: Mapped[User] = relationship(back_populates="industry")


class ResidueType(Base):
    __tablename__ = "residue_types"
    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    slug: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    crop_name: Mapped[str | None] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ResidueListing(Base):
    __tablename__ = "residue_listings"
    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    farmer_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("farmers.id", ondelete="RESTRICT"), index=True)
    residue_type_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("residue_types.id", ondelete="RESTRICT"), index=True)
    source_call_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("calls.id", ondelete="SET NULL"), unique=True)
    crop_type: Mapped[str] = mapped_column(String(80), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    quantity_unit: Mapped[str] = mapped_column(String(12), nullable=False)
    availability_note: Mapped[str] = mapped_column(String(120), nullable=False)
    moisture_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    harvest_date: Mapped[date | None] = mapped_column(Date)
    available_from: Mapped[date | None] = mapped_column(Date)
    village: Mapped[str | None] = mapped_column(String(120))
    district: Mapped[str | None] = mapped_column(String(120))
    state: Mapped[str | None] = mapped_column(String(120))
    pickup_location: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending_verification", server_default="pending_verification")
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="website", server_default="website")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
    farmer: Mapped[Farmer] = relationship(back_populates="listings")
    residue_type: Mapped[ResidueType] = relationship()
    source_call: Mapped[Call | None] = relationship(back_populates="listing", foreign_keys=[source_call_id], uselist=False)

    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_residue_listings_positive_quantity"),
        CheckConstraint("quantity_unit IN ('kg','quintal','tonne')", name="ck_residue_listings_unit"),
        Index("ix_residue_listings_status_created", "status", "created_at"),
    )


class IndustryRequirement(Base):
    __tablename__ = "industry_requirements"
    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    industry_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("industries.id", ondelete="RESTRICT"), index=True)
    residue_type_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("residue_types.id", ondelete="SET NULL"))
    crop_type: Mapped[str | None] = mapped_column(String(80))
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    quantity_unit: Mapped[str] = mapped_column(String(12), nullable=False)
    district: Mapped[str | None] = mapped_column(String(120))
    state: Mapped[str | None] = mapped_column(String(120))
    target_date: Mapped[date | None] = mapped_column(Date)
    indicative_price_per_tonne: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open", server_default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    __table_args__ = (CheckConstraint("quantity > 0", name="ck_industry_requirements_positive_quantity"), CheckConstraint("quantity_unit IN ('kg','quintal','tonne')", name="ck_industry_requirements_unit"))


class MarketplaceOrder(Base):
    __tablename__ = "orders"
    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    industry_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("industries.id", ondelete="RESTRICT"), index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending", server_default="pending")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR", server_default="INR")
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0"), server_default="0")
    transport_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0"), server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
    items: Mapped[list[OrderItem]] = relationship(back_populates="order", cascade="all, delete-orphan")
    __table_args__ = (
        CheckConstraint("subtotal >= 0", name="ck_orders_nonnegative_subtotal"),
        CheckConstraint("transport_cost >= 0", name="ck_orders_nonnegative_transport"),
    )


class OrderItem(Base):
    __tablename__ = "order_items"
    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    listing_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("residue_listings.id", ondelete="RESTRICT"), index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    quantity_unit: Mapped[str] = mapped_column(String(12), nullable=False)
    agreed_price_per_tonne: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    order: Mapped[MarketplaceOrder] = relationship(back_populates="items")
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_order_items_positive_quantity"),
        CheckConstraint("quantity_unit IN ('kg','quintal','tonne')", name="ck_order_items_unit"),
        UniqueConstraint("order_id", "listing_id", name="uq_order_items_order_listing"),
    )


class Vehicle(Base):
    __tablename__ = "vehicles"
    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    registration_number: Mapped[str] = mapped_column(String(24), nullable=False, unique=True)
    vehicle_type: Mapped[str] = mapped_column(String(60), nullable=False)
    capacity_tonnes: Mapped[Decimal] = mapped_column(Numeric(10, 3), nullable=False)
    operator_name: Mapped[str | None] = mapped_column(String(120))
    operator_mobile: Mapped[str | None] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    __table_args__ = (CheckConstraint("capacity_tonnes > 0", name="ck_vehicles_positive_capacity"),)


class Pickup(Base):
    __tablename__ = "pickups"
    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("orders.id", ondelete="RESTRICT"), index=True)
    farmer_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("farmers.id", ondelete="RESTRICT"), index=True)
    vehicle_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("vehicles.id", ondelete="SET NULL"))
    agent_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("agents.id", ondelete="SET NULL"))
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pickup_address: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="scheduled", server_default="scheduled")
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Payment(Base):
    __tablename__ = "payments"
    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("orders.id", ondelete="RESTRICT"), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR", server_default="INR")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", server_default="pending")
    gateway: Mapped[str | None] = mapped_column(String(40))
    gateway_reference: Mapped[str | None] = mapped_column(String(160), unique=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    __table_args__ = (CheckConstraint("amount >= 0", name="ck_payments_nonnegative_amount"),)


class FarmerPass(Base):
    __tablename__ = "farmer_passes"
    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    farmer_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("farmers.id", ondelete="CASCADE"), unique=True, index=True)
    pass_code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active", server_default="active")
    farmer: Mapped[Farmer] = relationship(back_populates="passes")


class Call(Base):
    __tablename__ = "calls"
    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    provider_call_id: Mapped[str | None] = mapped_column(String(200), unique=True)
    caller_phone_number: Mapped[str | None] = mapped_column(String(20))
    caller_phone_consent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    farmer_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("farmers.id", ondelete="SET NULL"), index=True)
    channel: Mapped[str] = mapped_column(String(24), nullable=False, default="browser", server_default="browser")
    selected_language: Mapped[str | None] = mapped_column(String(2))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="in_progress", server_default="in_progress")
    transcript_consent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    confirmation_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", server_default="pending")
    information_collected: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    agent_id: Mapped[str | None] = mapped_column(String(200))
    call_type: Mapped[str] = mapped_column(String(32), nullable=False, default="web", server_default="web")
    summary: Mapped[str | None] = mapped_column(Text)
    analysis: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    recording_url: Mapped[str | None] = mapped_column(Text)
    failure_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    farmer: Mapped[Farmer | None] = relationship(back_populates="calls")
    listing: Mapped[ResidueListing | None] = relationship(back_populates="source_call", foreign_keys="ResidueListing.source_call_id", uselist=False)
    transcript_entries: Mapped[list[CallTranscript]] = relationship(back_populates="call", cascade="all, delete-orphan", order_by="CallTranscript.sequence_number")

    __table_args__ = (CheckConstraint("confirmation_status IN ('pending','confirmed','declined')", name="ck_calls_confirmation_status"), Index("ix_calls_started_at", started_at.desc()))


class CallTranscript(Base):
    __tablename__ = "call_transcripts"
    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    call_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("calls.id", ondelete="CASCADE"), index=True)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    speaker: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    call: Mapped[Call] = relationship(back_populates="transcript_entries")
    __table_args__ = (UniqueConstraint("call_id", "sequence_number", name="uq_call_transcripts_sequence"), CheckConstraint("speaker IN ('farmer','assistant','system')", name="ck_call_transcripts_speaker"))


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(String(40), nullable=False, default="general", server_default="general")
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class TelephonyEvent(Base):
    __tablename__ = "telephony_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider_call_id: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    event: Mapped[str] = mapped_column(String(80), nullable=False)
    from_number: Mapped[str | None] = mapped_column(String(40))
    to_number: Mapped[str | None] = mapped_column(String(40))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
