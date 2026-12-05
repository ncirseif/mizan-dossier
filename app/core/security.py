"""Authentication, sessions, CSRF and per-case access control. Owner: A.

The ONLY way to load a case in a route is `load_case_for(user, case_id, db)`:
- accountant: any case of the firm (single-firm demo)
- client: only cases of their own client company
- anything else: the same 404 as a non-existent case (no information leak)
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.models import Case, Role, User

PBKDF2_ITERATIONS = 240_000


# ---- Passwords ---------------------------------------------------------------------------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iters, salt_hex, dk_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iters))
        return hmac.compare_digest(dk.hex(), dk_hex)
    except (ValueError, TypeError):
        return False


# ---- Login rate limit (in memory, per username+ip) ---------------------------------------
_attempts: dict[str, deque] = defaultdict(deque)
MAX_ATTEMPTS, WINDOW_S = 8, 300


def login_allowed(key: str) -> bool:
    q = _attempts[key]
    now = time.monotonic()
    while q and now - q[0] > WINDOW_S:
        q.popleft()
    return len(q) < MAX_ATTEMPTS


def record_failed_login(key: str) -> None:
    _attempts[key].append(time.monotonic())


# ---- Session helpers ---------------------------------------------------------------------
def start_session(request: Request, user: User) -> None:
    request.session.clear()
    request.session["uid"] = user.id
    request.session["csrf"] = secrets.token_urlsafe(32)


def csrf_token(request: Request) -> str:
    tok = request.session.get("csrf")
    if not tok:
        tok = secrets.token_urlsafe(32)
        request.session["csrf"] = tok
    return tok


async def csrf_protect(request: Request) -> None:
    """Dependency for every state-changing route (POST/PUT/PATCH/DELETE).
    HTML forms send a hidden field `csrf_token`; fetch()/API clients send header X-CSRF-Token."""
    expected = request.session.get("csrf")
    sent = request.headers.get("x-csrf-token")
    if not sent:
        ctype = request.headers.get("content-type", "")
        if "form" in ctype:
            form = await request.form()
            sent = form.get("csrf_token")
    if not expected or not sent or not hmac.compare_digest(str(expected), str(sent)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Jeton CSRF invalide ou absent")


def current_user_optional(request: Request, db: Session = Depends(get_db)) -> User | None:
    uid = request.session.get("uid")
    if not uid:
        return None
    return db.get(User, uid)


def current_user(user: User | None = Depends(current_user_optional)) -> User:
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Connexion requise")
    return user


def require_accountant(user: User = Depends(current_user)) -> User:
    if user.role != Role.ACCOUNTANT:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Réservé au cabinet")
    return user


def require_client(user: User = Depends(current_user)) -> User:
    if user.role != Role.CLIENT or user.client_id is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Réservé aux clients")
    return user


# ---- Access control on cases -------------------------------------------------------------
def can_access_case(user: User, case: Case) -> bool:
    if user.role == Role.ACCOUNTANT:
        return True
    return user.role == Role.CLIENT and user.client_id is not None and case.client_id == user.client_id


def load_case_for(user: User, case_id: int, db: Session) -> Case:
    case = db.get(Case, case_id)
    if case is None or not can_access_case(user, case):
        # Same answer for "does not exist" and "not yours"
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dossier introuvable")
    return case


def actor_of(user: User | None) -> str:
    return f"user:{user.id}" if user else "system"
