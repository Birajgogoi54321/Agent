from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.models import User
from app.security import get_session_user


def require_same_origin(request: Request) -> None:
    if request.headers.get("origin") not in get_settings().allowed_web_origins:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Request origin is not allowed",
        )


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    settings = get_settings()
    user = get_session_user(db, request.cookies.get(settings.session_cookie_name))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    return user

