"""First-party authentication routes."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.auth import CurrentUser, email_in_domain, require_user
from app.auth_security import (
    ACTION_TOKEN_TTL_HOURS,
    REFRESH_TOKEN_TTL_DAYS,
    create_access_token,
    hash_password,
    hash_token,
    new_opaque_token,
    verify_password,
)
from app.db.base import get_db
from app.db.models import AuthActionToken, RateLimit, RefreshToken, User
from app.settings import Settings, get_settings

router = APIRouter()


class RegisterBody(BaseModel):
    email: str
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(default="", max_length=200)
    department: str = Field(default="", max_length=100)


class LoginBody(BaseModel):
    email: str
    password: str = Field(min_length=1, max_length=128)


class RefreshBody(BaseModel):
    refreshToken: str = Field(min_length=10, max_length=512)


class TokenBody(BaseModel):
    token: str = Field(min_length=10, max_length=512)


class EmailBody(BaseModel):
    email: str


class ResetPasswordBody(BaseModel):
    token: str = Field(min_length=10, max_length=512)
    newPassword: str = Field(min_length=8, max_length=128)


@lru_cache
def _dummy_hash() -> str:
    return hash_password("no-such-account-password")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _norm_email(email: str) -> str:
    return email.strip().lower()


def _check_rate_limit(db: Session, bucket: str, max_hits: int = 20, window_seconds: int = 60) -> None:
    """Counted in its own committed transaction, so a request that later fails still uses up its attempt."""
    with Session(db.get_bind()) as own, own.begin():
        now = _utcnow()
        if own.get_bind().dialect.name == "postgresql":
            own.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"rl/{bucket}"})
        row = own.get(RateLimit, bucket)
        if row is None:
            own.add(RateLimit(key=bucket, count=1, window_start=now, data={}))
            return
        start = row.window_start if row.window_start.tzinfo else row.window_start.replace(tzinfo=timezone.utc)
        if (now - start).total_seconds() >= window_seconds:
            row.count, row.window_start = 1, now
            return
        if row.count >= max_hits:
            raise HTTPException(status_code=429, detail="rate_limited")
        row.count += 1


def _clear_rate_limit(db: Session, bucket: str) -> None:
    with Session(db.get_bind()) as own, own.begin():
        row = own.get(RateLimit, bucket)
        if row is not None:
            own.delete(row)


def _dev_log(settings: Settings, what: str, email: str, token: str) -> None:
    """No mail provider locally: the link goes to the console in dev only. Tokens are never logged elsewhere."""
    if settings.is_dev:
        print(f"[LOCAL EMAIL] {what} for {email}: token={token}")


def _issue_session_tokens(db: Session, user: User, settings: Settings, family_id: str | None = None,
                          refresh_id: str | None = None) -> dict:
    raw_refresh = new_opaque_token()
    refresh_id = refresh_id or str(uuid.uuid4())
    fam = family_id or str(uuid.uuid4())
    db.add(
        RefreshToken(
            id=refresh_id,
            user_uid=user.uid,
            token_hash=hash_token(raw_refresh),
            family_id=fam,
            expires_at=_utcnow() + timedelta(days=REFRESH_TOKEN_TTL_DAYS),
        )
    )
    access = create_access_token(
        uid=user.uid,
        email=user.email,
        role=user.role,
        club_id=user.club_id,
        secret=settings.jwt_secret,
    )
    return {
        "accessToken": access,
        "refreshToken": raw_refresh,
        "tokenType": "bearer",
        "user": _user_payload(user),
    }


def _user_payload(user: User) -> dict:
    out = {
        "uid": user.uid,
        "email": user.email,
        "role": user.role,
        "emailVerified": user.email_verified,
        "name": user.name,
        "department": user.department,
    }
    if user.club_id:
        out["clubId"] = user.club_id
    return out


def _create_action_token(db: Session, user_uid: str, kind: str) -> str:
    raw = new_opaque_token()
    db.add(
        AuthActionToken(
            id=str(uuid.uuid4()),
            user_uid=user_uid,
            kind=kind,
            token_hash=hash_token(raw),
            expires_at=_utcnow() + timedelta(hours=ACTION_TOKEN_TTL_HOURS),
        )
    )
    return raw


@router.post("/register", status_code=201)
def register(body: RegisterBody, request: Request, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    client_ip = request.client.host if request.client else "unknown"
    _check_rate_limit(db, f"auth:register:{client_ip}", max_hits=15, window_seconds=60)
    email = _norm_email(body.email)
    if not email_in_domain(email, settings.college_domain):
        raise HTTPException(status_code=403, detail="domain_not_allowed")

    existing = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail="email_already_registered")

    user = User(
        uid=str(uuid.uuid4()),
        email=email,
        password_hash=hash_password(body.password),
        role="student",
        club_id=None,
        email_verified=False,
        name=body.name.strip(),
        department=body.department.strip(),
    )
    db.add(user)
    db.flush()
    raw_token = _create_action_token(db, user.uid, "verify_email")
    db.commit()

    _dev_log(settings, "Verify email", email, raw_token)
    resp: dict = {"ok": True, "user": _user_payload(user), "message": "verification_sent"}
    if settings.is_dev:
        resp["devVerificationToken"] = raw_token
    return resp


@router.post("/login")
def login(body: LoginBody, request: Request, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    client_ip = request.client.host if request.client else "unknown"
    _check_rate_limit(db, f"auth:login:{client_ip}", max_hits=30, window_seconds=60)
    email = _norm_email(body.email)
    account_bucket = f"auth:login-account:{hash_token(email)}"
    _check_rate_limit(db, account_bucket, max_hits=10, window_seconds=300)
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    # An unknown email costs the same password hash as a wrong password.
    password_ok = verify_password(body.password, user.password_hash if user else _dummy_hash())
    if user is None or user.disabled or not password_ok:
        raise HTTPException(status_code=401, detail="invalid_credentials")
    _clear_rate_limit(db, account_bucket)
    if not email_in_domain(user.email, settings.college_domain):
        raise HTTPException(status_code=403, detail="domain_not_allowed")
    if not user.email_verified:
        raise HTTPException(status_code=403, detail="email_not_verified")

    tokens = _issue_session_tokens(db, user, settings)
    db.commit()
    return tokens


@router.post("/refresh")
def refresh(body: RefreshBody, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    token_hash = hash_token(body.refreshToken)
    stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    if db.bind and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    row = db.execute(stmt).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=401, detail="invalid_refresh_token")

    now = _utcnow()
    if row.revoked_at is not None:
        # Refresh-token reuse detected: revoke the entire family!
        family_rows = db.execute(select(RefreshToken).where(RefreshToken.family_id == row.family_id)).scalars().all()
        for fr in family_rows:
            if fr.revoked_at is None:
                fr.revoked_at = now
        db.commit()
        raise HTTPException(status_code=401, detail="refresh_token_reused")

    if row.expires_at < now:
        raise HTTPException(status_code=401, detail="refresh_token_expired")

    user = db.get(User, row.user_uid)
    if user is None or user.disabled:
        raise HTTPException(status_code=401, detail="user_disabled")

    next_id = str(uuid.uuid4())
    tokens = _issue_session_tokens(db, user, settings, family_id=row.family_id, refresh_id=next_id)
    row.revoked_at = now
    row.replaced_by = next_id  # the row id, never any part of the token
    db.commit()
    return tokens


@router.post("/logout")
def logout(body: RefreshBody, db: Session = Depends(get_db)):
    token_hash = hash_token(body.refreshToken)
    row = db.execute(select(RefreshToken).where(RefreshToken.token_hash == token_hash)).scalar_one_or_none()
    if row is not None and row.revoked_at is None:
        row.revoked_at = _utcnow()
        db.commit()
    return {"ok": True}


@router.post("/verify-email")
def verify_email(body: TokenBody, db: Session = Depends(get_db)):
    th = hash_token(body.token)
    row = db.execute(
        select(AuthActionToken).where(AuthActionToken.token_hash == th, AuthActionToken.kind == "verify_email")
    ).scalar_one_or_none()
    now = _utcnow()
    if row is None or row.used_at is not None or row.expires_at < now:
        raise HTTPException(status_code=400, detail="invalid_or_expired_token")
    user = db.get(User, row.user_uid)
    if user is None:
        raise HTTPException(status_code=404, detail="user_not_found")
    user.email_verified = True
    row.used_at = now
    db.commit()
    return {"ok": True, "email": user.email}


@router.post("/resend-verification")
def resend_verification(body: EmailBody, request: Request, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    client_ip = request.client.host if request.client else "unknown"
    _check_rate_limit(db, f"auth:resend:{client_ip}", max_hits=10, window_seconds=60)
    email = _norm_email(body.email)
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    raw_token = None
    if user is not None and not user.email_verified:
        raw_token = _create_action_token(db, user.uid, "verify_email")
        db.commit()
        _dev_log(settings, "Re-verify email", email, raw_token)
    resp: dict = {"ok": True}
    if settings.is_dev and raw_token:
        resp["devVerificationToken"] = raw_token
    return resp


@router.post("/forgot-password")
def forgot_password(body: EmailBody, request: Request, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    client_ip = request.client.host if request.client else "unknown"
    _check_rate_limit(db, f"auth:forgot:{client_ip}", max_hits=10, window_seconds=60)
    email = _norm_email(body.email)
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    raw_token = None
    if user is not None and not user.disabled:
        raw_token = _create_action_token(db, user.uid, "reset_password")
        db.commit()
        _dev_log(settings, "Reset password", email, raw_token)
    resp: dict = {"ok": True}
    if settings.is_dev and raw_token:
        resp["devResetToken"] = raw_token
    return resp


@router.post("/reset-password")
def reset_password(body: ResetPasswordBody, db: Session = Depends(get_db)):
    th = hash_token(body.token)
    row = db.execute(
        select(AuthActionToken).where(AuthActionToken.token_hash == th, AuthActionToken.kind == "reset_password")
    ).scalar_one_or_none()
    now = _utcnow()
    if row is None or row.used_at is not None or row.expires_at < now:
        raise HTTPException(status_code=400, detail="invalid_or_expired_token")
    user = db.get(User, row.user_uid)
    if user is None:
        raise HTTPException(status_code=404, detail="user_not_found")
    user.password_hash = hash_password(body.newPassword)
    row.used_at = now
    # Revoke all existing refresh tokens for safety.
    for rt in db.execute(select(RefreshToken).where(RefreshToken.user_uid == user.uid)).scalars().all():
        if rt.revoked_at is None:
            rt.revoked_at = now
    db.commit()
    return {"ok": True}


@router.get("/me")
def auth_me(user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    row = db.get(User, user.uid)
    if row is None:
        return {"uid": user.uid, "email": user.email, "role": user.role, **({"clubId": user.club_id} if user.club_id else {})}
    return _user_payload(row)
