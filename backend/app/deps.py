"""Demo authentication (signed token, no passwords), sessions, audit and notification helpers."""
import base64
import hashlib
import hmac
import os
import secrets
import time
from contextlib import contextmanager

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import models as m

SECRET = os.getenv("SECRET_KEY") or secrets.token_hex(32)  # unset: tokens expire on restart
bearer = HTTPBearer(auto_error=False)


def _sign(body: str):
    return hmac.new(SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()


def make_token(user_id: int):
    body = base64.urlsafe_b64encode(f"{user_id}:{int(time.time()) + 43200}".encode()).decode()
    return f"{body}.{_sign(body)}"


def read_token(token: str):
    body, _, sig = token.partition(".")
    if not hmac.compare_digest(sig.encode(), _sign(body).encode()):
        return None
    user_id, expires = base64.urlsafe_b64decode(body).decode().split(":")
    return int(user_id) if int(expires) > time.time() else None


def get_db(request: Request):
    """Read-only use. Writes go through tx()."""
    with request.app.state.Session() as s:
        yield s


@contextmanager
def tx(request: Request):
    with request.app.state.Session() as s, s.begin():
        s.connection(execution_options={"immediate": True})
        yield s


def current_user(request: Request, cred: HTTPAuthorizationCredentials | None = Depends(bearer)):
    user_id = read_token(cred.credentials) if cred else None
    if user_id:
        with request.app.state.Session() as s:
            user = s.get(m.User, user_id)
        if user and user.is_active:
            return user
    raise HTTPException(401, "Sign in with a demo user")


def require(*roles):
    def check(user: m.User = Depends(current_user)):
        if user.role not in roles:
            raise HTTPException(403, "Your role cannot do this")
        return user
    return check


R, P, T, A = m.Role.RECRUITER, m.Role.PANEL_MEMBER, m.Role.TA_MANAGER, m.Role.ADMIN


def get_or_404(s, model, ident):
    obj = s.get(model, ident)
    if obj is None:
        raise HTTPException(404, f"{model.__name__} not found")
    return obj


def audit(s, actor, action, entity, entity_id=None, detail=""):
    s.add(m.AuditLog(actor_id=actor.id, action=action, entity=entity, entity_id=entity_id,
                     detail=str(detail)[:1000]))


def notify(s, user_id, kind, message, interview_id=None):
    s.add(m.Notification(user_id=user_id, kind=kind, message=message, interview_id=interview_id))
