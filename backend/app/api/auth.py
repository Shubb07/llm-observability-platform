from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.db import get_db
from app.core.email import send_password_reset_email
from app.core.google_auth import verify_google_id_token
from app.core.rate_limit import rate_limit_auth
from app.core.security import (
    ACCESS_TOKEN_COOKIE_NAME,
    create_access_token,
    generate_password_reset_token,
    hash_password,
    hash_reset_token,
    reset_token_expiry,
    verify_password,
)
from app.models.user import User
from app.schemas.auth import (
    ForgotPasswordRequest,
    GoogleSignInRequest,
    ResetPasswordRequest,
    Token,
    UserLogin,
    UserOut,
    UserRegister,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _set_access_token_cookie(response: Response, token: str) -> None:
    # HttpOnly so the dashboard's own JS can never read this value (that's
    # the whole point of the cookie over the old localStorage/JS-cookie
    # approach - an XSS payload that can read localStorage can equally read
    # a non-HttpOnly cookie). The dashboard never sets or parses this cookie
    # itself; the browser attaches it automatically on same-origin requests,
    # and deps.py reads it as a fallback when there's no Authorization header.
    response.set_cookie(
        key=ACCESS_TOKEN_COOKIE_NAME,
        value=token,
        max_age=settings.jwt_expire_minutes * 60,
        httponly=True,
        secure=settings.cookie_secure,
        # The dashboard and backend are deployed on different onrender.com
        # subdomains, so this is a cross-site request as far as the browser
        # is concerned - "strict" (or "lax") never sends the cookie there,
        # which silently 401s every request. "None" requires Secure, which
        # is exactly cookie_secure's existing true-in-prod/false-for-local-
        # http split, so tie samesite to it instead of adding a new setting.
        samesite="none" if settings.cookie_secure else "lax",
        path="/",
    )


@router.post(
    "/register",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_auth)],
)
def register(payload: UserRegister, db: Session = Depends(get_db)):
    existing = db.query(User).filter_by(email=payload.email).first()
    if existing is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Email already registered")

    try:
        hashed = hash_password(payload.password)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    user = User(email=payload.email, hashed_password=hashed)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        # Two requests for the same email can both pass the existence check
        # above before either commits - the email column's unique constraint
        # is the actual backstop. Without this, that race surfaced as an
        # unhandled 500 instead of the same 400 a non-racing duplicate
        # registration already gets.
        db.rollback()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Email already registered")
    db.refresh(user)
    return user


@router.post("/login", response_model=Token, dependencies=[Depends(rate_limit_auth)])
def login(payload: UserLogin, response: Response, db: Session = Depends(get_db)):
    user = db.query(User).filter_by(email=payload.email).first()
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")

    token = create_access_token(subject=user.id)
    # Set the browser's auth cookie here. The token is also returned in the
    # body below for non-browser callers (curl, the /docs UI, scripts) that
    # have no cookie jar and manage the bearer token themselves.
    _set_access_token_cookie(response, token)
    return Token(access_token=token)


@router.post("/google", response_model=Token, dependencies=[Depends(rate_limit_auth)])
def google_signin(payload: GoogleSignInRequest, response: Response, db: Session = Depends(get_db)):
    try:
        claims = verify_google_id_token(payload.id_token)
    except ValueError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid Google sign-in")

    # tokeninfo returns this as a literal string "true"/"false", not a JSON
    # bool - accept either so a real response and a test's canned dict both
    # work the same way.
    if claims.get("email_verified") not in (True, "true"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid Google sign-in")

    google_id = claims["sub"]
    email = claims["email"]

    user = db.query(User).filter_by(google_id=google_id).first()
    if user is None:
        # Not yet linked by google_id - but the email might already belong
        # to an existing password account. Google has already verified that
        # email, so linking it onto that row is safe; it's the same person
        # signing in a new way, not a new account.
        user = db.query(User).filter_by(email=email).first()
        if user is not None:
            user.google_id = google_id
            db.commit()
        else:
            user = User(email=email, hashed_password=None, google_id=google_id)
            db.add(user)
            try:
                db.commit()
            except IntegrityError:
                # Two Google sign-ins for the same brand-new email can both
                # pass the lookups above before either commits - same race
                # register() already guards against for the plain email
                # unique constraint. Fall back to the row the other request
                # just created instead of 500ing.
                db.rollback()
                user = db.query(User).filter_by(email=email).first()
                if user is None:
                    raise
                user.google_id = google_id
                db.commit()
        db.refresh(user)

    token = create_access_token(subject=user.id)
    _set_access_token_cookie(response, token)
    return Token(access_token=token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response) -> None:
    # The dashboard can't delete this cookie itself (HttpOnly), so logging
    # out has to be a real request the backend answers with a clearing
    # Set-Cookie, not a client-side document.cookie write.
    response.delete_cookie(
        key=ACCESS_TOKEN_COOKIE_NAME,
        path="/",
        secure=settings.cookie_secure,
        # Must match _set_access_token_cookie's attributes exactly - a
        # SameSite=None cookie needs Secure too, and without it here the
        # browser rejects this Set-Cookie outright (Chrome silently drops a
        # None-without-Secure cookie instruction). The deletion never
        # happened: the original cookie stayed valid, so "signing out" only
        # looked like it worked until the next reload logged the same
        # session straight back in.
        samesite="none" if settings.cookie_secure else "lax",
    )


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)):
    return current_user


@router.post(
    "/forgot-password",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(rate_limit_auth)],
)
def forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)) -> None:
    user = db.query(User).filter_by(email=payload.email).first()
    # Always a 204, whether or not the email is registered - responding
    # differently would let a caller enumerate which emails have accounts.
    if user is None:
        return

    raw_token = generate_password_reset_token()
    user.reset_token_hash = hash_reset_token(raw_token)
    user.reset_token_expires_at = reset_token_expiry()
    db.commit()

    reset_link = f"{settings.frontend_url}/reset-password?token={raw_token}"
    send_password_reset_email(user.email, reset_link)


@router.post(
    "/reset-password",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(rate_limit_auth)],
)
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)) -> None:
    token_hash = hash_reset_token(payload.token)
    user = db.query(User).filter_by(reset_token_hash=token_hash).first()

    if user is None or user.reset_token_expires_at is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired reset link")

    expires_at = user.reset_token_expires_at
    if expires_at.tzinfo is None:
        # SQLite (tests) hands back a naive datetime for a column written
        # with an aware one - Postgres doesn't lose the tzinfo, but compare
        # safely either way instead of a tz-aware/naive comparison crashing.
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < datetime.now(timezone.utc):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired reset link")

    try:
        user.hashed_password = hash_password(payload.new_password)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    # One-time use - clear the token regardless of outcome above so a reused
    # or leaked link can't be replayed.
    user.reset_token_hash = None
    user.reset_token_expires_at = None
    db.commit()
