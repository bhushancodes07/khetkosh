from __future__ import annotations

import os
from collections.abc import Generator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy import event, text


class Base(DeclarativeBase):
    pass


def _database_url() -> str:
    raw = os.getenv("DATABASE_URL", "").strip()
    if not raw:
        raise RuntimeError("DATABASE_URL is required. Configure the Supabase PostgreSQL connection in backend .env.")
    url = make_url(raw)
    if url.get_backend_name() not in {"postgresql", "postgres"}:
        raise RuntimeError("DATABASE_URL must point to PostgreSQL; SQLite is not supported as the application database.")
    if url.drivername in {"postgresql", "postgres"}:
        url = url.set(drivername="postgresql+psycopg")
    return url.render_as_string(hide_password=False)


@lru_cache(maxsize=1)
def get_engine():
    url = _database_url()
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
        max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "5")),
        pool_recycle=int(os.getenv("DB_POOL_RECYCLE_SECONDS", "1800")),
        connect_args={"connect_timeout": int(os.getenv("DB_CONNECT_TIMEOUT_SECONDS", "10")), "prepare_threshold": 0},
    )


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


@contextmanager
def get_service_session() -> Generator[Session, None, None]:
    """Open a session for trusted backend repository work with explicit service RLS context."""
    session = get_session_factory()()
    try:
        set_rls_context(session, user_id=None, role="service")
        yield session
    finally:
        session.close()


def set_rls_context(session: Session, *, user_id: str | None, role: str) -> None:
    """Set transaction-local identity values consumed by PostgreSQL RLS policies."""
    session.execute(text("SELECT set_config('app.user_id', :user_id, true), set_config('app.user_role', :role, true)"),
                    {"user_id": user_id or "", "role": role})


@event.listens_for(Session, "after_begin")
def _set_service_context(session: Session, transaction, connection) -> None:
    # Fail closed. Trusted repository code and validated JWT dependencies explicitly
    # replace this per-transaction context before issuing application queries.
    connection.execute(text("SELECT set_config('app.user_id', '', true), set_config('app.user_role', 'anonymous', true)"))


def check_database_connection() -> None:
    from sqlalchemy import text

    with get_engine().connect() as connection:
        connection.execute(text("SELECT 1"))


def verify_schema() -> None:
    from sqlalchemy import text

    with get_engine().connect() as connection:
        revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
        if revision not in {"20261218_0001", "20261219_0002"}:
            raise RuntimeError("Supabase schema is missing required Alembic migrations. Run `alembic -c backend/alembic.ini upgrade head` first.")
