from __future__ import annotations

import uuid

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from loguru import logger

from src.auth.security import decode_access_token
from src.db.models import User
from src.db.queries import get_user_by_id
from src.db.session import get_session

_bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> User:
    """Resolve the currently authenticated user from the Authorization Bearer JWT."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        logger.debug("Auth rejected: missing bearer credentials")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = decode_access_token(credentials.credentials)
        sub = payload.get("sub")
        user_id = uuid.UUID(str(sub))
    except (jwt.InvalidTokenError, ValueError, TypeError) as exc:
        logger.warning("Auth rejected: invalid or expired JWT ({})", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    async with get_session() as db:
        user = await get_user_by_id(db, user_id)

    if user is None or not user.is_active:
        logger.warning("Auth rejected: user not found or inactive | user_id={}", user_id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found or inactive",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user
