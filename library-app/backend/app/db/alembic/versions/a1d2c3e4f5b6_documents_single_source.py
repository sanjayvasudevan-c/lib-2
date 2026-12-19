"""app data lives in `documents` only: drop the unused typed tables, index the common body filters

Revision ID: a1d2c3e4f5b6
Revises: ff7cbb9b4e6b
"""
from __future__ import annotations

from alembic import op

revision = "a1d2c3e4f5b6"
down_revision = "ff7cbb9b4e6b"
branch_labels = None
depends_on = None

# children before parents (book_request_voters references book_requests)
DROPPED = (
    "book_request_voters", "book_requests", "titles", "books", "availability", "book_custody", "borrow_locks",
    "active_requests", "loans", "notifications", "mail_log", "read_later", "feedback", "reviews", "review_votes",
    "review_reports", "shelves", "reshelve_tasks", "placement_runs", "shelf_model", "location_events", "user_stats",
    "leaderboards", "audit_log", "user_private_docs",
)

INDEXES = {
    "ix_documents_student": "(collection, (body ->> 'studentUid'))",
    "ix_documents_title": "(collection, (body ->> 'titleId'))",
    "ix_documents_shelf": "(collection, (body ->> 'shelfId'))",
    "ix_documents_accno": "(collection, (body -> 'accNo'), id)",
}


def upgrade() -> None:
    for table in DROPPED:
        op.drop_table(table)
    for name, columns in INDEXES.items():
        op.execute(f"CREATE INDEX {name} ON documents {columns}")


def downgrade() -> None:
    # The dropped tables held no data any code read; restoring them is not supported.
    raise NotImplementedError("downgrade past the single-source migration is not supported")
