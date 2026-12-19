from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db, set_rls_context
from .models import Farmer, ResidueListing, ResidueType

router = APIRouter(prefix="/api/public", tags=["public-marketplace"])


@router.get("/listings")
def public_listings(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    set_rls_context(db, user_id=None, role="service")
    rows = db.scalars(
        select(ResidueListing)
        .join(ResidueType, ResidueListing.residue_type_id == ResidueType.id)
        .join(Farmer, ResidueListing.farmer_id == Farmer.id)
        .order_by(ResidueListing.created_at.desc())
    ).all()
    results: list[dict[str, Any]] = []
    for row in rows:
        quantity_tonnes = float(row.quantity)
        if row.quantity_unit == "kg":
            quantity_tonnes /= 1000
        elif row.quantity_unit == "quintal":
            quantity_tonnes /= 10
        base_price = 2200
        name = row.residue_type.name.lower()
        if "rice" in name or "paddy" in name:
            base_price = 2300
        elif "wheat" in name:
            base_price = 2100
        elif "sugarcane" in name:
            base_price = 1900
        elif "cotton" in name:
            base_price = 2700
        elif "maize" in name:
            base_price = 2400
        elif "groundnut" in name or "shell" in name:
            base_price = 2600
        if row.moisture_percent is not None:
            if float(row.moisture_percent) > 20:
                base_price *= 0.85
            elif float(row.moisture_percent) > 15:
                base_price *= 0.92
        total_value = round(quantity_tonnes * base_price)
        results.append({
            "id": str(row.id),
            "farmer_name": row.farmer.full_name,
            "residue_type": row.residue_type.name,
            "crop_type": row.crop_type,
            "quantity": float(row.quantity),
            "quantity_unit": row.quantity_unit,
            "quantity_tonnes": round(quantity_tonnes, 3),
            "moisture_percent": float(row.moisture_percent) if row.moisture_percent is not None else None,
            "harvest_date": row.harvest_date.isoformat() if row.harvest_date else None,
            "available_from": row.available_from.isoformat() if row.available_from else None,
            "village": row.village or row.farmer.village,
            "district": row.district or row.farmer.district,
            "state": row.state or row.farmer.state,
            "pickup_location": row.pickup_location,
            "description": row.description,
            "image_url": row.image_url,
            "status": row.status,
            "estimated_price_per_tonne": round(base_price),
            "estimated_total_value": total_value,
            "created_at": row.created_at.isoformat(),
        })
    return results
