import logging
import secrets
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException

from app.auth_security import decode_access_token
from app.db.base import get_session_factory
from app.db.models import User
from app.settings import Settings, get_settings

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class CurrentUser:
    uid: str
    email: str
    role: str  # 'student' | 'admin' | 'editor' | 'club_owner'
    club_id: str | None = None


def email_in_domain(email: str, domain: str) -> bool:
    """Exact match of the part after the last '@', case-insensitive. Empty domain denies all."""
    if not email or not domain or "@" not in email:
        return False
    return email.rpartition("@")[2].strip().lower() == domain.strip().lower()


def verify_token(token: str, secret: str) -> dict:
    """Verify our signed JWT access token."""
    return decode_access_token(token, secret)


def load_account(database_url: str, uid: str) -> dict | None:
    """The account as it is now, so a disabled user or a changed role takes effect before the token expires."""
    with get_session_factory(database_url)() as session:
        user = session.get(User, uid)
        if user is None:
            return None
        return {"email": user.email, "role": user.role, "clubId": user.club_id, "disabled": user.disabled,
                "email_verified": user.email_verified}


def _bearer_token(authorization: str | None) -> str:
    if not authorization:
        raise HTTPException(status_code=401, detail="missing_token")
    parts = authorization.split(" ")
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise HTTPException(status_code=401, detail="invalid_authorization_header")
    return parts[1].strip()


def require_user(
    authorization: str | None = Header(None),
    settings: Settings = Depends(get_settings),
) -> CurrentUser:
    token = _bearer_token(authorization)
    try:
        claims = verify_token(token, settings.jwt_secret)
    except Exception as exc:
        log.warning("jwt token rejected: %s", type(exc).__name__)
        raise HTTPException(status_code=401, detail="invalid_token")

    uid = str(claims.get("uid") or claims.get("sub") or "")
    if not uid:
        raise HTTPException(status_code=401, detail="invalid_token")
    account = load_account(settings.database_url, uid)
    if account is None:
        raise HTTPException(status_code=401, detail="invalid_token")
    if account.get("disabled"):
        raise HTTPException(status_code=401, detail="user_disabled")
    claims = account

    if claims.get("email_verified") is not True:
        raise HTTPException(status_code=403, detail="email_not_verified")
    email = claims.get("email")
    if not isinstance(email, str) or not email_in_domain(email, settings.college_domain):
        raise HTTPException(status_code=403, detail="domain_not_allowed")

    role = claims.get("role") if claims.get("role") in ("admin", "editor", "club_owner") else "student"
    club_id = claims.get("clubId") if isinstance(claims.get("clubId"), str) and claims.get("clubId") else None
    if role == "club_owner" and not club_id:
        role = "student"  # fail closed: an owner without a club has no rights
    if role != "club_owner":
        club_id = None
    return CurrentUser(uid=uid, email=email, role=role, club_id=club_id)


def require_admin(user: CurrentUser = Depends(require_user)) -> CurrentUser:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="admin_required")
    return user


def require_roles(*allowed: str):
    """Dependency factory: the user's role must be one of `allowed` (403 role_required)."""

    def dep(user: CurrentUser = Depends(require_user)) -> CurrentUser:
        if user.role not in allowed:
            raise HTTPException(status_code=403, detail="role_required")
        return user

    return dep


require_content_team = require_roles("admin", "editor", "club_owner")


def require_internal_secret(
    x_internal_secret: str | None = Header(None, alias="X-Internal-Secret"),
    settings: Settings = Depends(get_settings),
) -> dict:
    expected = settings.internal_job_secret
    if not expected or not x_internal_secret or not secrets.compare_digest(x_internal_secret, expected):
        raise HTTPException(status_code=403, detail="forbidden")
    return {"actor": "internal"}


# Backward-compatible alias for internal job routes.
require_google_oidc = require_internal_secret
