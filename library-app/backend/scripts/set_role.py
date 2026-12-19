"""Set a user's role in PostgreSQL (replaces Firebase custom claims).

Usage (from library-app/backend):
    python scripts/set_role.py --email user@cit.edu.in --role admin
    python scripts/set_role.py --email lead@cit.edu.in --role club_owner --club coding-club
"""
from __future__ import annotations

import argparse
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select

from app.db.base import get_session_factory
from app.db.models import AuditLog, User


def main() -> int:
    parser = argparse.ArgumentParser(description="Assign a role to a user in PostgreSQL")
    parser.add_argument("--email", help="User email")
    parser.add_argument("--uid", help="User uid")
    parser.add_argument("--role", required=True, choices=["student", "admin", "editor", "club_owner"])
    parser.add_argument("--club", help="Club ID (required for club_owner)")
    args = parser.parse_args()

    if not args.email and not args.uid:
        parser.error("Provide --email or --uid")
    if args.role == "club_owner" and not args.club:
        parser.error("--club is required when --role=club_owner")

    sf = get_session_factory()
    with sf() as session:
        with session.begin():
            user = session.get(User, args.uid) if args.uid else session.execute(
                select(User).where(User.email == args.email.strip().lower())
            ).scalar_one_or_none()
            if user is None:
                print("User not found.", file=sys.stderr)
                return 1
            user.role = args.role
            user.club_id = args.club if args.role == "club_owner" else None
            session.add(
                AuditLog(
                    id=str(uuid.uuid4()),
                    actor_uid="cli",
                    action="role.set",
                    target=user.uid,
                    summary=f"role={user.role}" + (f" club={user.club_id}" if user.club_id else ""),
                    data={"role": user.role, "clubId": user.club_id},
                    at=datetime.now(timezone.utc),
                )
            )
            print(f"Updated {user.email} ({user.uid}) -> role={user.role}, club_id={user.club_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
