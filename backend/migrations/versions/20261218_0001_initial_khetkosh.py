"""Create the initial Khetkosh PostgreSQL schema and enable restrictive RLS.

Revision ID: 20261218_0001
Revises:
Create Date: 2026-12-18
"""
from __future__ import annotations

from alembic import op

try:
    from backend.app.db import Base
    from backend.app import models  # noqa: F401 - register every mapped table
except ModuleNotFoundError:
    from app.db import Base
    from app import models  # noqa: F401 - register every mapped table

revision = "20261218_0001"
down_revision = None
branch_labels = None
depends_on = None


TABLES_WITH_RLS = (
    "users", "farmers", "agents", "industries", "residue_types", "residue_listings",
    "industry_requirements", "orders", "order_items", "pickups", "vehicles", "payments",
    "farmer_passes", "calls", "call_transcripts", "notifications", "telephony_events",
)

POLICIES = {
    "users": "(id = nullif(current_setting('app.user_id', true), '')::uuid AND role = current_setting('app.user_role', true)) OR current_setting('app.user_role', true) IN ('admin','service')",
    "farmers": "user_id = nullif(current_setting('app.user_id', true), '')::uuid OR current_setting('app.user_role', true) IN ('admin','service')",
    "agents": "user_id = nullif(current_setting('app.user_id', true), '')::uuid OR current_setting('app.user_role', true) IN ('admin','service')",
    "industries": "user_id = nullif(current_setting('app.user_id', true), '')::uuid OR current_setting('app.user_role', true) IN ('admin','service')",
    "residue_types": "(is_active = true AND current_setting('app.user_id', true) IS NOT NULL) OR current_setting('app.user_role', true) IN ('admin','service')",
    "residue_listings": "farmer_id IN (SELECT id FROM farmers WHERE user_id = nullif(current_setting('app.user_id', true), '')::uuid) OR current_setting('app.user_role', true) IN ('admin','service')",
    "industry_requirements": "industry_id IN (SELECT id FROM industries WHERE user_id = nullif(current_setting('app.user_id', true), '')::uuid) OR current_setting('app.user_role', true) IN ('admin','service')",
    "orders": "industry_id IN (SELECT id FROM industries WHERE user_id = nullif(current_setting('app.user_id', true), '')::uuid) OR current_setting('app.user_role', true) IN ('admin','service')",
    "order_items": "order_id IN (SELECT o.id FROM orders o JOIN industries i ON i.id = o.industry_id WHERE i.user_id = nullif(current_setting('app.user_id', true), '')::uuid) OR listing_id IN (SELECT rl.id FROM residue_listings rl JOIN farmers f ON f.id = rl.farmer_id WHERE f.user_id = nullif(current_setting('app.user_id', true), '')::uuid) OR current_setting('app.user_role', true) IN ('admin','service')",
    "pickups": "farmer_id IN (SELECT id FROM farmers WHERE user_id = nullif(current_setting('app.user_id', true), '')::uuid) OR order_id IN (SELECT o.id FROM orders o JOIN industries i ON i.id = o.industry_id WHERE i.user_id = nullif(current_setting('app.user_id', true), '')::uuid) OR current_setting('app.user_role', true) IN ('admin','service')",
    "vehicles": "current_setting('app.user_role', true) IN ('admin','service')",
    "payments": "order_id IN (SELECT o.id FROM orders o JOIN industries i ON i.id = o.industry_id WHERE i.user_id = nullif(current_setting('app.user_id', true), '')::uuid) OR current_setting('app.user_role', true) IN ('admin','service')",
    "farmer_passes": "farmer_id IN (SELECT id FROM farmers WHERE user_id = nullif(current_setting('app.user_id', true), '')::uuid) OR current_setting('app.user_role', true) IN ('admin','service')",
    "calls": "farmer_id IN (SELECT id FROM farmers WHERE user_id = nullif(current_setting('app.user_id', true), '')::uuid) OR current_setting('app.user_role', true) IN ('admin','service')",
    "call_transcripts": "call_id IN (SELECT c.id FROM calls c JOIN farmers f ON f.id = c.farmer_id WHERE f.user_id = nullif(current_setting('app.user_id', true), '')::uuid) OR current_setting('app.user_role', true) IN ('admin','service')",
    "notifications": "user_id = nullif(current_setting('app.user_id', true), '')::uuid OR current_setting('app.user_role', true) IN ('admin','service')",
    "telephony_events": "current_setting('app.user_role', true) IN ('admin','service')",
}


def upgrade() -> None:
    # checkfirst makes the bootstrap safe for a second run and never drops existing data.
    Base.metadata.create_all(bind=op.get_bind(), checkfirst=True)
    for table in TABLES_WITH_RLS:
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
        policy = POLICIES[table]
        op.execute(f'DROP POLICY IF EXISTS "{table}_owner_access" ON "{table}"')
        if table == "residue_types":
            op.execute('DROP POLICY IF EXISTS "residue_types_active_read" ON "residue_types"')
            op.execute('CREATE POLICY "residue_types_active_read" ON "residue_types" FOR SELECT USING (is_active = true OR current_setting(\'app.user_role\', true) IN (\'admin\',\'service\'))')
            op.execute('CREATE POLICY "residue_types_owner_access" ON "residue_types" FOR ALL USING (current_setting(\'app.user_role\', true) IN (\'admin\',\'service\')) WITH CHECK (current_setting(\'app.user_role\', true) IN (\'admin\',\'service\'))')
        else:
            op.execute(
                f'CREATE POLICY "{table}_owner_access" ON "{table}" '
                f'FOR ALL USING ({policy}) WITH CHECK ({policy})'
            )


def downgrade() -> None:
    # This application migration is intentionally forward-only: downgrading could
    # destroy farmer, listing, payment, or consented call records.
    pass
