from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from loguru import logger
from pydantic import BaseModel, EmailStr, Field

from src.auth import create_access_token, get_current_user, hash_password, verify_password
from src.db.models import User
from src.db.queries import create_user, get_user_by_email
from src.db.session import get_session

router = APIRouter()


class RegisterRequest(BaseModel):
    email: EmailStr
    username: str = Field(min_length=2, max_length=100)
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


def _serialize_user(user: User) -> dict[str, object]:
    return {
        "id": str(user.id),
        "email": user.email,
        "username": user.username,
        "created_at": user.created_at.isoformat(),
    }


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest) -> dict[str, object]:
    async with get_session() as db:
        existing = await get_user_by_email(db, payload.email)
        if existing is not None:
            logger.warning("Registration rejected (duplicate email) | email={}", payload.email.lower())
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists",
            )

        user = await create_user(
            db,
            email=payload.email,
            username=payload.username,
            password_hash=hash_password(payload.password),
        )
        await db.commit()
        await db.refresh(user)

    logger.info("User registered | user_id={} | email={}", user.id, user.email)

    token = create_access_token(user_id=user.id, email=user.email)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": _serialize_user(user),
    }


@router.post("/login")
async def login(payload: LoginRequest) -> dict[str, object]:
    async with get_session() as db:
        user = await get_user_by_email(db, payload.email)

    if user is None or not verify_password(payload.password, user.password_hash):
        logger.warning("Login failed (invalid credentials) | email={}", payload.email.lower())
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if not user.is_active:
        logger.warning("Login blocked (inactive user) | user_id={}", user.id)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )

    logger.info("User logged in | user_id={} | email={}", user.id, user.email)

    token = create_access_token(user_id=user.id, email=user.email)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": _serialize_user(user),
    }


@router.get("/me")
async def me(current_user: User = Depends(get_current_user)) -> dict[str, object]:
    return _serialize_user(current_user)
