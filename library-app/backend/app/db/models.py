"""SQLAlchemy 2 models.

Typed tables only for identity: users, refresh tokens, email/reset tokens and rate limits. All app
data (catalog, lending, reviews, CMS content, ...) lives in `documents`, which `SqlStore` exposes
through the `CmsStore` protocol, so every service reads and writes the same rows.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

JsonCol = JSON().with_variant(JSONB(), "postgresql")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---- Identity & Auth ----

class User(Base):
    __tablename__ = "users"

    uid: Mapped[str] = mapped_column(String(100), primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="student", index=True)
    club_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    department: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    push_tokens: Mapped[list] = mapped_column(JsonCol, nullable=False, default=list)
    notification_prefs: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    disabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    user_uid: Mapped[str] = mapped_column(String(100), ForeignKey("users.uid", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    family_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    replaced_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class AuthActionToken(Base):
    """Email verification and password reset tokens (hashed at rest)."""
    __tablename__ = "auth_action_tokens"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    user_uid: Mapped[str] = mapped_column(String(100), ForeignKey("users.uid", ondelete="CASCADE"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # 'verify_email' | 'reset_password'
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class RateLimit(Base):
    __tablename__ = "rate_limits"

    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    data: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)


# ---- App data ----

class Document(Base):
    """Typed-key + JSONB body table powering `SqlStore` (`CmsStore` port).

    One row per (collection, id). The key columns mirror body fields that list queries filter on.
    """
    __tablename__ = "documents"

    collection: Mapped[str] = mapped_column(String(100), primary_key=True)
    id: Mapped[str] = mapped_column(String(200), primary_key=True)
    status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    kind: Mapped[str | None] = mapped_column(String(64), nullable=True)
    club_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    updated_at_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    published_at_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    body: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)

    __table_args__ = (
        Index("ix_documents_col_status_upd", "collection", "status", "updated_at_key"),
        Index("ix_documents_col_kind_upd", "collection", "kind", "updated_at_key"),
        Index("ix_documents_col_kind_status_upd", "collection", "kind", "status", "updated_at_key"),
        Index("ix_documents_col_club_upd", "collection", "club_id", "updated_at_key"),
        Index("ix_documents_col_club_status_pub", "collection", "club_id", "status", "published_at_key"),
        Index("ix_documents_col_kind_club_status_upd", "collection", "kind", "club_id", "status", "updated_at_key"),
        # body fields the lending and catalog queries filter or page on
        Index("ix_documents_student", "collection", text("(body ->> 'studentUid')")),
        Index("ix_documents_title", "collection", text("(body ->> 'titleId')")),
        Index("ix_documents_shelf", "collection", text("(body ->> 'shelfId')")),
        Index("ix_documents_accno", "collection", text("(body -> 'accNo')"), "id"),
    )
