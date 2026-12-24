"""FastAPI dependencies for auth, tenant scoping, and RBAC."""

from __future__ import annotations

from typing import Callable

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.database import get_db
from backend.app.core.errors import APIError
from backend.app.core.security import decode_access_token
from backend.app.models import User

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise APIError(401, "unauthorized", "Missing Bearer access token")
    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.PyJWTError as exc:
        raise APIError(401, "invalid_token", f"Invalid or expired token: {exc}") from exc

    user_id = payload.get("sub")
    if not user_id:
        raise APIError(401, "invalid_token", "Token missing subject")

    stmt = select(User).where(User.id == user_id, User.is_active.is_(True))
    user = (await db.execute(stmt)).scalar_one_or_none()
    if user is None:
        raise APIError(401, "unauthorized", "User not found or inactive")
    return user


def require_roles(*allowed_roles: str) -> Callable:
    async def _checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed_roles:
            raise APIError(
                403,
                "forbidden",
                f"Role '{user.role}' lacks permission. Required: {list(allowed_roles)}",
            )
        return user

    return _checker


require_writer = require_roles("admin", "member")
require_admin = require_roles("admin")
