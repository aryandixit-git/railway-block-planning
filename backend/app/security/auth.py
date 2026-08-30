"""
JWT auth + RBAC + TOTP/MFA (Phase 8 / Master Plan §11).

- Short-lived access tokens carrying role + department claims.
- require_role(...) dependency enforces RBAC per endpoint.
- verify_totp(...) backs step-up MFA on the approval endpoint.
"""
from datetime import datetime, timedelta, timezone
from typing import List, Optional

import pyotp
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import User, UserRole

import bcrypt

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


# ------------------------------- Passwords ----------------------------------
def hash_password(plain: str) -> str:
    try:
        return pwd_context.hash(plain)
    except Exception:
        return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return pwd_context.verify(plain, hashed)
    except Exception:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))


# ------------------------------- Tokens -------------------------------------
def create_access_token(sub: str, role: str, department: Optional[str]) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {"sub": sub, "role": role, "dept": department, "exp": expire}
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")


# ------------------------------- MFA / TOTP ---------------------------------
def verify_totp(secret: Optional[str], code: Optional[str]) -> bool:
    if not secret:
        return False
    if not code:
        return False
    return pyotp.TOTP(secret).verify(code, valid_window=1)


# --------------------------- Current-user deps ------------------------------
def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    payload = decode_token(token)
    username = payload.get("sub")
    if not username:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed token")
    user = db.query(User).filter(User.username == username, User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive")
    return user


def require_role(*allowed: UserRole):
    """RBAC dependency factory — usage: Depends(require_role(UserRole.approver))."""
    allowed_values = {r.value if isinstance(r, UserRole) else r for r in allowed}

    def _checker(user: User = Depends(get_current_user)) -> User:
        role_value = user.role.value if isinstance(user.role, UserRole) else user.role
        if role_value not in allowed_values:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires one of roles: {sorted(allowed_values)}",
            )
        return user

    return _checker
