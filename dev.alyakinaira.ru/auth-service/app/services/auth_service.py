import uuid
from datetime import datetime, timezone

import jwt
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    create_verify_email_token,
    decode_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.user import RefreshToken, User
from app.schemas.auth import TokenResponse, UserLoginRequest, UserRegisterRequest
from app.services.kafka_producer import kafka_producer


async def _issue_token_pair(db: AsyncSession, user: User) -> TokenResponse:
    access_token = create_access_token(user.id, user.email, user.role)
    refresh_token, expires_at = create_refresh_token(user.id)

    db_refresh_token = RefreshToken(
        user_id=user.id,
        token_hash=hash_token(refresh_token),
        expires_at=expires_at,
    )
    db.add(db_refresh_token)
    await db.commit()

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
    )


async def register_user(db: AsyncSession, data: UserRegisterRequest) -> User:
    normalized_email = data.email.lower().strip()

    existing_user = await db.scalar(select(User).where(User.email == normalized_email))
    if existing_user is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User with this email already exists",
        )

    user = User(
        email=normalized_email,
        hashed_password=hash_password(data.password),
        full_name=data.full_name,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    verify_token = create_verify_email_token(user.id, user.email)
    verify_url = f"{settings.FRONTEND_URL.rstrip('/')}/verify-email?token={verify_token}"

    await kafka_producer.send_auth_event(
        event_type="user_registered",
        user_id=str(user.id),
        payload={
            "email": user.email,
            "full_name": user.full_name,
            "verify_url": verify_url,
        },
    )

    return user


async def login_user(db: AsyncSession, data: UserLoginRequest) -> TokenResponse:
    normalized_email = data.email.lower().strip()

    user = await db.scalar(select(User).where(User.email == normalized_email))
    if user is None or not verify_password(data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )

    return await _issue_token_pair(db, user)


async def refresh_tokens(db: AsyncSession, raw_refresh_token: str) -> TokenResponse:
    try:
        payload = decode_token(raw_refresh_token, expected_type="refresh")
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        )

    token_hash = hash_token(raw_refresh_token)
    db_token = await db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    )

    if (
        db_token is None
        or db_token.is_revoked
        or db_token.expires_at <= datetime.now(timezone.utc)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token is revoked or expired",
        )

    user = await db.scalar(select(User).where(User.id == user_id))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive",
        )

    # Ротация: отзываем использованный refresh-токен и выдаем новую пару
    db_token.is_revoked = True
    return await _issue_token_pair(db, user)


async def logout_user(db: AsyncSession, raw_refresh_token: str) -> None:
    token_hash = hash_token(raw_refresh_token)
    db_token = await db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    )
    if db_token is not None and not db_token.is_revoked:
        db_token.is_revoked = True
        await db.commit()


async def verify_email(db: AsyncSession, token: str) -> User:
    try:
        payload = decode_token(token, expected_type="verify_email")
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification token",
        )

    user = await db.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    if not user.is_verified:
        user.is_verified = True
        await db.commit()
        await db.refresh(user)

    return user
