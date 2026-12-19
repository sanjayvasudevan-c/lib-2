"""SQLAlchemy 2 models covering every Library Navigator Firestore collection.

Core relational data (users, tokens, titles, books, availability, loans, requests,
borrow locks, custody, reviews, read later, notifications, shelves, placement,
reshelve tasks, book requests, stats, audit log) uses typed columns and constraints.

Document-shaped CMS collections (titleContent, topics, reels, roadmaps, weeklyIssues,
clubs, posts, config, meta, etc.) use the generic `documents` table with typed key
columns and a JSONB body column so `SqlStore` implements `CmsStore` with full parity.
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
    UniqueConstraint,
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


class UserPrivateDoc(Base):
    """Owner-only user private docs (`prefs`, `activity`, `roadmapProgress`, `requests`)."""
    __tablename__ = "user_private_docs"

    user_uid: Mapped[str] = mapped_column(String(100), ForeignKey("users.uid", ondelete="CASCADE"), primary_key=True)
    doc_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    data: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


# ---- Catalog & Availability ----

class Title(Base):
    __tablename__ = "titles"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    title: Mapped[str] = mapped_column(Text, nullable=False, default="")
    authors: Mapped[str] = mapped_column(Text, nullable=False, default="")
    department: Mapped[str] = mapped_column(String(100), nullable=False, default="", index=True)
    call_no: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    publisher: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    edition: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    isbn: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    category: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    topics: Mapped[list] = mapped_column(JsonCol, nullable=False, default=list)
    data: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


class Book(Base):
    """Individual physical copy (`books/{copyId}`)."""
    __tablename__ = "books"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    title_id: Mapped[str] = mapped_column(String(100), nullable=False, default="", index=True)
    acc_no: Mapped[str] = mapped_column(String(100), nullable=False, default="", index=True)
    department: Mapped[str] = mapped_column(String(100), nullable=False, default="", index=True)
    shelf_id: Mapped[str] = mapped_column(String(100), nullable=False, default="", index=True)
    bay: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    row: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="available", index=True)
    resource_type: Mapped[str] = mapped_column(String(32), nullable=False, default="issuable")
    title: Mapped[str] = mapped_column(Text, nullable=False, default="")
    author: Mapped[str] = mapped_column(Text, nullable=False, default="")
    data: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)

    __table_args__ = (
        Index("ix_books_title_acc", "title_id", "acc_no"),
        Index("ix_books_shelf_acc", "shelf_id", "acc_no"),
        Index("ix_books_dept_acc", "department", "acc_no"),
        Index("ix_books_loc_acc", "shelf_id", "bay", "row", "acc_no"),
    )


class Availability(Base):
    __tablename__ = "availability"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    data: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


# ---- Lending ----

class BookCustody(Base):
    """Admin-only borrower identity ledger (`bookCustody/{copyId}`)."""
    __tablename__ = "book_custody"

    book_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    uid: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    loan_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


class BorrowLock(Base):
    __tablename__ = "borrow_locks"

    book_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    student_uid: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    request_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class ActiveRequest(Base):
    __tablename__ = "active_requests"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    student_uid: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    book_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    type: Mapped[str] = mapped_column(String(32), nullable=False, default="borrow")  # 'borrow' | 'return'
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending", index=True)
    data: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


class Loan(Base):
    __tablename__ = "loans"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    student_uid: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    book_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    title_id: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active", index=True)
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    returned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    renewals: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    data: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)

    __table_args__ = (
        Index("ix_loans_student_updated", "student_uid", "updated_at"),
    )


# ---- Notifications, Mail Log, Read Later, Feedback ----

class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    uid: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(64), nullable=False, default="info")
    title: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    data: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        Index("ix_notifications_uid_created", "uid", "created_at"),
    )


class MailLog(Base):
    __tablename__ = "mail_log"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    recipient: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    subject: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="logged")
    data: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class ReadLater(Base):
    __tablename__ = "read_later"

    user_uid: Mapped[str] = mapped_column(String(100), primary_key=True)
    data: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


class Feedback(Base):
    __tablename__ = "feedback"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    uid: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    data: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


# ---- Reviews ----

class Review(Base):
    __tablename__ = "reviews"

    title_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    user_uid: Mapped[str] = mapped_column(String(100), primary_key=True, index=True)
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="visible", index=True)
    helpful_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    report_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    data: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


class ReviewVote(Base):
    __tablename__ = "review_votes"

    title_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    review_uid: Mapped[str] = mapped_column(String(100), primary_key=True)
    voter_uid: Mapped[str] = mapped_column(String(100), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class ReviewReport(Base):
    __tablename__ = "review_reports"

    title_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    review_uid: Mapped[str] = mapped_column(String(100), primary_key=True)
    reporter_uid: Mapped[str] = mapped_column(String(100), primary_key=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


# ---- Shelves & Placement ----

class Shelf(Base):
    __tablename__ = "shelves"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    data: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


class ReshelveTask(Base):
    __tablename__ = "reshelve_tasks"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    copy_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending", index=True)
    done_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    data: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        Index("ix_reshelve_status_created", "status", "created_at"),
    )


class PlacementRun(Base):
    __tablename__ = "placement_runs"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    data: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class ShelfModel(Base):
    __tablename__ = "shelf_model"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    data: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


class LocationEvent(Base):
    __tablename__ = "location_events"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    copy_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    title_id: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    actor_uid: Mapped[str] = mapped_column(String(100), nullable=False)
    reason: Mapped[str] = mapped_column(String(32), nullable=False)
    to_slot: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    data: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        Index("ix_location_events_title_at", "title_id", "at"),
        Index("ix_location_events_copy_at", "copy_id", "at"),
    )


# ---- Book Requests ----

class BookRequest(Base):
    __tablename__ = "book_requests"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    norm_title: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    author: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    topic: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    roadmap_stage_ref: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open", index=True)
    vote_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    admin_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    owner_uid: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)  # never exposed to students
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        Index("ix_book_requests_status_votes", "status", "vote_count"),
    )


class BookRequestVoter(Base):
    __tablename__ = "book_request_voters"

    request_id: Mapped[str] = mapped_column(String(100), ForeignKey("book_requests.id", ondelete="CASCADE"), primary_key=True)
    user_uid: Mapped[str] = mapped_column(String(100), primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


# ---- Stats, Leaderboard, Usage, Rate Limits, Insights, Audit ----

class UserStats(Base):
    __tablename__ = "user_stats"

    user_uid: Mapped[str] = mapped_column(String(100), primary_key=True)
    data: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


class Leaderboard(Base):
    __tablename__ = "leaderboards"

    period: Mapped[str] = mapped_column(String(64), primary_key=True)
    data: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


class RateLimit(Base):
    __tablename__ = "rate_limits"

    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    data: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    actor_uid: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    target: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    data: Mapped[dict] = mapped_column(JsonCol, nullable=False, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, index=True)


# ---- Generic CMS / Config / Meta / Insights / Usage Document Store ----

class Document(Base):
    """Typed-key + JSONB body table powering `SqlStore` (`CmsStore` port).

    Covers `titleContent`, `topics`, `reels`, `roadmaps`, `weeklyIssues`, `clubs`,
    `posts`, `config`, `meta`, `usage`, `insights`, `requestVoters`, `requestOwners`,
    and any other collection accessed through `CmsStore`.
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
        UniqueConstraint("collection", "id", name="uq_documents_col_id"),
        Index("ix_documents_col_status_upd", "collection", "status", "updated_at_key"),
        Index("ix_documents_col_kind_upd", "collection", "kind", "updated_at_key"),
        Index("ix_documents_col_kind_status_upd", "collection", "kind", "status", "updated_at_key"),
        Index("ix_documents_col_club_upd", "collection", "club_id", "updated_at_key"),
        Index("ix_documents_col_club_status_pub", "collection", "club_id", "status", "published_at_key"),
        Index("ix_documents_col_kind_club_status_upd", "collection", "kind", "club_id", "status", "updated_at_key"),
    )
