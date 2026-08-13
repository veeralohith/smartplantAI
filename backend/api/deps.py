"""API dependencies: auth + role-based authorization."""
from __future__ import annotations

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from backend.database.engine import get_db
from backend.database.models import User
from backend.utils.security import decode_token

ROLE_RANK = {"viewer": 0, "analyst": 1, "manager": 2, "admin": 3}


def get_current_user(
    authorization: str = Header(default=""),
    db: Session = Depends(get_db),
) -> User:
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = authorization.removeprefix("Bearer ").strip()
    try:
        payload = decode_token(token)
        user_id = int(payload["sub"])
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=401, detail="Invalid or expired token") from None
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="User not found or inactive")
    return user


def require_role(min_role: str = "analyst"):
    """Factory for role-gated dependencies."""

    def dep(user: User = Depends(get_current_user)) -> User:
        if ROLE_RANK.get(user.role, 0) < ROLE_RANK.get(min_role, 0):
            raise HTTPException(status_code=403, detail=f"Requires role '{min_role}' or higher")
        return user

    return dep
