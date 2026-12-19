"""Add farmer residue details and Retell call metadata.

Revision ID: 20261219_0002
Revises: 20261218_0001
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261219_0002"
down_revision = "20261218_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("residue_listings") as batch:
        batch.add_column(sa.Column("moisture_percent", sa.Numeric(5, 2), nullable=True))
        batch.add_column(sa.Column("harvest_date", sa.Date(), nullable=True))
        batch.add_column(sa.Column("available_from", sa.Date(), nullable=True))
        batch.add_column(sa.Column("village", sa.String(120), nullable=True))
        batch.add_column(sa.Column("district", sa.String(120), nullable=True))
        batch.add_column(sa.Column("state", sa.String(120), nullable=True))
        batch.add_column(sa.Column("pickup_location", sa.Text(), nullable=True))
        batch.add_column(sa.Column("description", sa.Text(), nullable=True))
        batch.add_column(sa.Column("image_url", sa.Text(), nullable=True))

    with op.batch_alter_table("calls") as batch:
        batch.add_column(sa.Column("agent_id", sa.String(200), nullable=True))
        batch.add_column(sa.Column("call_type", sa.String(32), nullable=False, server_default="web"))
        batch.add_column(sa.Column("summary", sa.Text(), nullable=True))
        batch.add_column(sa.Column("analysis", postgresql.JSONB(), nullable=True))
        batch.add_column(sa.Column("recording_url", sa.Text(), nullable=True))
        batch.add_column(sa.Column("failure_reason", sa.Text(), nullable=True))


def downgrade() -> None:
    pass
