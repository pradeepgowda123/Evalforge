"""Authentication and organization registration service."""

from __future__ import annotations

import re
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.errors import APIError
from backend.app.core.security import create_access_token, hash_password, verify_password
from backend.app.models import Organization, User
from backend.app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserResponse


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "org"
    return f"{base}-{uuid.uuid4().hex[:6]}"


def _to_user_resp(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        organization_id=user.organization_id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
    )


async def register_user(db: AsyncSession, payload: RegisterRequest) -> TokenResponse:
    email = payload.email.lower()
    existing = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if existing is not None:
        raise APIError(409, "email_exists", f"Email '{email}' is already registered")

    org = Organization(name=payload.organization_name.strip(), slug=_slugify(payload.organization_name))
    db.add(org)
    await db.flush()

    user = User(
        organization_id=org.id,
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(
        subject=user.id,
        organization_id=user.organization_id,
        role=user.role,
        email=user.email,
    )
    return TokenResponse(access_token=token, user=_to_user_resp(user))


async def login_user(db: AsyncSession, payload: LoginRequest) -> TokenResponse:
    email = payload.email.lower()
    user = (
        await db.execute(select(User).where(User.email == email, User.is_active.is_(True)))
    ).scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise APIError(401, "invalid_credentials", "Invalid email or password")

    token = create_access_token(
        subject=user.id,
        organization_id=user.organization_id,
        role=user.role,
        email=user.email,
    )
    return TokenResponse(access_token=token, user=_to_user_resp(user))
