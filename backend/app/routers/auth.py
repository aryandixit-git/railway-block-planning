"""
Auth router — /auth/login issues a short-lived JWT (Phase 8).
Login uses the OAuth2 password form so Swagger's "Authorize" button works.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
import pyotp
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.schemas import Token, UserOut
from app.security.auth import (
    create_access_token,
    get_current_user,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=Token)
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == form.username).first()
    if not user or not verify_password(form.password, user.hashed_password):
        # Same message for both cases — don't leak which usernames exist.
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Bad credentials")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User inactive")

    role = user.role.value if hasattr(user.role, "value") else user.role
    token = create_access_token(sub=user.username, role=role, department=user.department)
    # mfa_required tells the client to prompt for a TOTP code before approving.
    return Token(access_token=token, mfa_required=user.mfa_enabled)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.get("/mfa-setup")
def mfa_setup(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Provisioning URI for the caller's own authenticator app (Google Authenticator,
    Authy). Enrols the user on first call if they have no secret yet. Authenticated
    and self-scoped — it can only ever return the calling user's secret."""
    if not user.mfa_secret:
        user.mfa_secret = pyotp.random_base32()
        user.mfa_enabled = True
        db.commit()

    totp = pyotp.TOTP(user.mfa_secret)
    uri = totp.provisioning_uri(name=user.username, issuer_name="SIH26027 Block Planning")
    return {"uri": uri, "secret": user.mfa_secret}
