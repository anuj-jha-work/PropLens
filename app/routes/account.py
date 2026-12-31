import secrets
from typing import Annotated

from authlib.integrations.base_client import OAuthError
from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import User

router = APIRouter()
oauth = OAuth()
settings = get_settings()
if settings.google_client_id and settings.google_client_secret:
    oauth.register(
        name="google", client_id=settings.google_client_id,
        client_secret=settings.google_client_secret.get_secret_value(),
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile"},
    )


def login_enabled() -> bool:
    secret = settings.session_secret.get_secret_value() if settings.session_secret else ""
    return bool(settings.google_client_id and settings.google_client_secret and len(secret) >= 32 and settings.public_base_url)


def current_user(request: Request, session: Session) -> User:
    user_id = request.session.get("user_id")
    user = session.get(User, user_id) if user_id else None
    if user is None:
        raise HTTPException(status_code=401, detail="Please sign in to continue")
    return user


def is_admin(user: User) -> bool:
    admins = {email.strip().lower() for email in settings.admin_emails.split(",") if email.strip()}
    return user.email.lower() in admins


def csrf_token(request: Request) -> str:
    if "csrf" not in request.session:
        request.session["csrf"] = secrets.token_urlsafe(32)
    return request.session["csrf"]


def verify_csrf(request: Request, token: str) -> None:
    saved = request.session.get("csrf", "")
    if not saved or not secrets.compare_digest(saved, token):
        raise HTTPException(status_code=403, detail="Invalid form token")


@router.get("/login")
async def login(request: Request):
    if not login_enabled():
        raise HTTPException(status_code=503, detail="Google sign-in is not configured yet")
    callback = f"{settings.public_base_url.rstrip('/')}/auth/google/callback"
    return await oauth.google.authorize_redirect(request, callback)


@router.get("/auth/google/callback")
async def callback(request: Request, session: Annotated[Session, Depends(get_db)]):
    if not login_enabled():
        raise HTTPException(status_code=503, detail="Google sign-in is not configured yet")
    try:
        token = await oauth.google.authorize_access_token(request)
        profile = token.get("userinfo") or {}
    except OAuthError as error:
        raise HTTPException(status_code=400, detail="Google sign-in failed") from error
    subject, email = profile.get("sub"), profile.get("email")
    if not subject or not email or not profile.get("email_verified"):
        raise HTTPException(status_code=403, detail="A verified Google email is required")
    user = session.get(User, subject)
    if user is None:
        user = User(id=subject, email=email.lower(), name=str(profile.get("name") or email)[:200])
        session.add(user)
    else:
        user.email = email.lower()
        user.name = str(profile.get("name") or email)[:200]
    session.commit()
    request.session.clear()
    request.session["user_id"] = subject
    csrf_token(request)
    return RedirectResponse("/dashboard", status_code=303)


@router.post("/logout")
def logout(request: Request, csrf: Annotated[str, Form()]):
    verify_csrf(request, csrf)
    request.session.clear()
    return RedirectResponse("/", status_code=303)
