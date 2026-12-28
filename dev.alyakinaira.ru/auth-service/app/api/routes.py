from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.logging import bind_user_context, extract_jwt_claims, logger
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import (
    MessageResponse,
    RefreshTokenRequest,
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
    VerifyEmailRequest,
)
from app.services import auth_service

router = APIRouter()


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register(
    data: UserRegisterRequest,
    db: AsyncSession = Depends(get_db),
) -> User:
    user = await auth_service.register_user(db, data)
    bind_user_context(user_id=str(user.id), user_email=user.email)
    logger.info(
        f"Зарегистрирован новый пользователь {user.email}",
        extra={"event": "user_registered"},
    )
    return user


@router.post("/login", response_model=TokenResponse)
async def login(
    data: UserLoginRequest,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    tokens = await auth_service.login_user(db, data)
    uid, email = extract_jwt_claims(f"Bearer {tokens.access_token}")
    bind_user_context(user_id=uid, user_email=email or data.email)
    logger.info(
        f"Пользователь {email or data.email} выполнил вход",
        extra={"event": "user_logged_in"},
    )
    return tokens


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    data: RefreshTokenRequest,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    tokens = await auth_service.refresh_tokens(db, data.refresh_token)
    uid, email = extract_jwt_claims(f"Bearer {tokens.access_token}")
    bind_user_context(user_id=uid, user_email=email)
    logger.info("Обновлена пара токенов доступа", extra={"event": "token_refreshed"})
    return tokens


@router.post("/logout", response_model=MessageResponse)
async def logout(
    data: RefreshTokenRequest,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    await auth_service.logout_user(db, data.refresh_token)
    logger.info("Пользователь вышел из личного кабинета", extra={"event": "user_logged_out"})
    return MessageResponse(message="Successfully logged out")


@router.post("/verify-email", response_model=MessageResponse)
async def verify_email(
    data: VerifyEmailRequest,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    await auth_service.verify_email(db, data.token)
    logger.info("Email пользователя успешно подтвержден", extra={"event": "email_verified"})
    return MessageResponse(message="Email successfully verified")


@router.get("/me", response_model=UserResponse)
async def get_me(
    current_user: User = Depends(get_current_user),
) -> User:
    bind_user_context(user_id=str(current_user.id), user_email=current_user.email)
    return current_user
