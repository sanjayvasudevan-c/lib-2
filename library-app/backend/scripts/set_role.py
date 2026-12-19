"""Set a user's role in PostgreSQL.

Usage (from library-app/backend):
    python scripts/set_role.py --email user@cit.edu.in --role admin
    python scripts/set_role.py --email lead@cit.edu.in --role club_owner --club coding-club
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select

from app.db.base import get_session_factory
from app.cms.audit import audit
from app.db.models import User
from app.db.sql_store import SqlStore


def main(argv=None, session_factory=None) -> int:
    parser = argparse.ArgumentParser(description="Assign a role to a user in PostgreSQL")
    parser.add_argument("--email", help="User email")
    parser.add_argument("--uid", help="User uid")
    parser.add_argument("--role", required=True, choices=["student", "admin", "editor", "club_owner"])
    parser.add_argument("--club", help="Club ID (required for club_owner)")
    args = parser.parse_args(argv)

    if not args.email and not args.uid:
        parser.error("Provide --email or --uid")
    if args.role == "club_owner" and not args.club:
        parser.error("--club is required when --role=club_owner")

    sf = session_factory or get_session_factory()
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
            uid, email, role, club = user.uid, user.email, user.role, user.club_id
    audit(SqlStore(sf), {"actorUid": "cli", "action": "role.set", "target": uid,
                         "summary": f"role={role}" + (f" club={club}" if club else "")})
    print(f"Updated {email} ({uid}) -> role={role}, club_id={club}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
