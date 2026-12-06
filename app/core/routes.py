"""Auth + audit routes. Owner: A. (The login PAGE itself is rendered by app/ui — D.)"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import log_event, verify_chain
from app.core.db import get_db
from app.core.models import User
from app.core.security import (
    actor_of,
    csrf_protect,
    csrf_token,
    current_user,
    login_allowed,
    record_failed_login,
    require_accountant,
    start_session,
    verify_password,
)

router = APIRouter()


@router.post("/login", dependencies=[Depends(csrf_protect)])
def login(request: Request, username: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    key = f"{username.lower()}|{request.client.host if request.client else '-'}"
    if not login_allowed(key):
        return RedirectResponse("/login?error=locked", status_code=303)
    user = db.execute(select(User).where(User.username == username.strip().lower())).scalar_one_or_none()
    if user is None or not verify_password(password, user.password_hash):
        record_failed_login(key)
        log_event(db, actor="system", action="auth.login_failed", inputs={"username": username[:64]})
        db.commit()
        return RedirectResponse("/login?error=1", status_code=303)
    start_session(request, user)
    log_event(db, actor=actor_of(user), action="auth.login", inputs={"role": user.role})
    db.commit()
    return RedirectResponse("/", status_code=303)


@router.post("/logout", dependencies=[Depends(csrf_protect)])
def logout(request: Request, db: Session = Depends(get_db)):
    uid = request.session.get("uid")
    if uid:
        log_event(db, actor=f"user:{uid}", action="auth.logout")
        db.commit()
    request.session.clear()
    return RedirectResponse("/login?logout=1", status_code=303)


@router.get("/api/me")
def me(request: Request, user: User = Depends(current_user)):
    return {"id": user.id, "username": user.username, "display_name": user.display_name,
            "role": user.role, "client_id": user.client_id, "lang": user.lang,
            "csrf_token": csrf_token(request)}


@router.get("/api/audit/verify")
def audit_verify(user: User = Depends(require_accountant), db: Session = Depends(get_db)):
    """Recompute the hash chain of the whole audit log (cabinet only)."""
    return verify_chain(db)
