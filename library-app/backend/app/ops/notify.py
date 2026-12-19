# audit:allow-file Expo push and Brevo live here, but StoreNotifier is built only when edition is full (ops/deps.py); free uses InAppNotifier
"""Delivery of one notice: in-app doc always, Expo push and Brevo email when configured. Failures never raise."""
from __future__ import annotations

import logging
from typing import Protocol

import httpx

log = logging.getLogger("ops.notify")
EXPO_URL = "https://exp.host/--/api/v2/push/send"
BREVO_URL = "https://api.brevo.com/v3/smtp/email"


class Notifier(Protocol):
    def send(self, uid: str, kind: str, title: str, body: str, loan_id: str | None, email: bool) -> None: ...


class InAppNotifier:
    """Writes the in-app notice only. Never builds an HTTP client, never pushes or emails."""

    def __init__(self, store, now_iso):
        self.store, self.now_iso = store, now_iso

    def send(self, uid, kind, title, body, loan_id, email):
        at = self.now_iso()
        nid = f"{uid}-{kind}-{loan_id or 'x'}-{at}"
        self.store.set("notifications", nid, {
            "uid": uid, "type": kind, "loanId": loan_id, "title": title, "body": body, "createdAt": at, "readAt": None,
        })


class StoreNotifier:
    def __init__(self, store, now_iso, brevo_key: str = "", sender_email: str = "", http: httpx.Client | None = None):
        self.store, self.now_iso = store, now_iso
        self.brevo_key, self.sender_email = brevo_key, sender_email
        self.http = http or httpx.Client(timeout=10)

    def send(self, uid, kind, title, body, loan_id, email):
        at = self.now_iso()
        nid = f"{uid}-{kind}-{loan_id or 'x'}-{at}"
        self.store.set("notifications", nid, {
            "uid": uid, "type": kind, "loanId": loan_id, "title": title, "body": body, "createdAt": at, "readAt": None,
        })
        user = self.store.get("users", uid) or {}
        prefs = user.get("notificationPrefs") or {}
        tokens = [t for t in user.get("pushTokens", []) if isinstance(t, str)]
        if tokens and prefs.get("push", True):
            self._push(uid, user, tokens, title, body)
        if email and user.get("email") and prefs.get("email", True) and self.brevo_key:
            self._email(nid, user["email"], title, body, loan_id, at)

    def _push(self, uid, user, tokens, title, body):
        sent = tokens[:100]
        try:
            r = self.http.post(EXPO_URL, json=[{"to": t, "title": title, "body": body} for t in sent])
            r.raise_for_status()
            dead = {
                t for t, res in zip(sent, (r.json() or {}).get("data", []))
                if isinstance(res, dict) and (res.get("details") or {}).get("error") == "DeviceNotRegistered"
            }
            if dead:
                self.store.set("users", uid, {"pushTokens": [t for t in user.get("pushTokens", []) if t not in dead]}, merge=True)
        except Exception as exc:  # delivery is best effort; the in-app notice already exists
            log.warning("push failed: %s", type(exc).__name__)

    def _email(self, nid, to, title, body, loan_id, at):
        status, err = "sent", None
        try:
            r = self.http.post(
                BREVO_URL,
                headers={"api-key": self.brevo_key},
                json={"sender": {"email": self.sender_email}, "to": [{"email": to}], "subject": title, "textContent": body},
            )
            r.raise_for_status()
        except Exception as exc:
            status, err = "failed", type(exc).__name__
        self.store.set("mailLog", nid, {"to": to, "template": title, "loanId": loan_id, "status": status,
                                        "lastError": err, "at": at})
