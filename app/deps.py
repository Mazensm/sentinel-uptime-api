from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Monitor, User
from app.security import decode_access_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token")

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def get_current_user(
    session: SessionDep, token: Annotated[str, Depends(oauth2_scheme)]
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        user_id = decode_access_token(token)
    except (jwt.PyJWTError, KeyError, ValueError):
        raise unauthorized from None
    user = await session.get(User, user_id)
    if user is None:
        raise unauthorized
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_owned_monitor(monitor_id: int, session: SessionDep, user: CurrentUser) -> Monitor:
    monitor = await session.get(Monitor, monitor_id)
    # Return 404 (not 403) for other users' monitors so IDs can't be probed.
    if monitor is None or monitor.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Monitor not found")
    return monitor


OwnedMonitor = Annotated[Monitor, Depends(get_owned_monitor)]
