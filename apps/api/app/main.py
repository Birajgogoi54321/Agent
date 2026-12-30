import logging
from datetime import datetime

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import current_user, require_same_origin
from app.api.agents import router as agents_router
from app.api.memory import router as memory_router
from app.api.orchestrator import router as orchestrator_router
from app.api.providers import router as providers_router
from app.api.settings import router as settings_router
from app.api.workflows import router as workflows_router
from app.api.seo import router as seo_router
from app.api.appwrite import router as appwrite_router
from app.api.content import router as content_router
from app.api.images import router as images_router
from app.api.wordpress import router as wordpress_router
from app.core.config import get_settings
from app.core.database import get_db
from app.models import Organization, User, UserSettings
from app.schemas import CredentialsInput, UserOutput
from app.security import (
    create_session,
    hash_password,
    revoke_session,
    verify_password,
)

logging.basicConfig(level=logging.INFO)
settings = get_settings()

app = FastAPI(title=settings.app_name, version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_web_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
)
app.include_router(providers_router)
app.include_router(settings_router)
app.include_router(agents_router)
app.include_router(memory_router)
app.include_router(orchestrator_router)
app.include_router(workflows_router)
app.include_router(seo_router)
app.include_router(appwrite_router)
app.include_router(content_router)
app.include_router(images_router)
app.include_router(wordpress_router)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    errors = [{key: value for key, value in error.items() if key != "input"} for error in exc.errors()]
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={"detail": jsonable_encoder(errors)},
    )


def set_session_cookie(response: Response, token: str, expires_at: datetime) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        expires=expires_at,
        path="/",
    )


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "api"}


@app.post("/api/auth/register", response_model=UserOutput, status_code=status.HTTP_201_CREATED)
def register(
    payload: CredentialsInput,
    response: Response,
    _: None = Depends(require_same_origin),
    db: Session = Depends(get_db),
) -> User:
    email = str(payload.email).lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists")

    organization = Organization(name=f"{email.split('@', maxsplit=1)[0][:105]} workspace")
    db.add(organization)
    db.flush()
    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        organization_id=organization.id,
    )
    db.add(user)
    try:
        db.flush()
        db.add(UserSettings(user_id=user.id))
        db.flush()
        token, expires_at = create_session(db, user)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        ) from exc
    set_session_cookie(response, token, expires_at)
    return user


@app.post("/api/auth/login", response_model=UserOutput)
def login(
    payload: CredentialsInput,
    response: Response,
    _: None = Depends(require_same_origin),
    db: Session = Depends(get_db),
) -> User:
    user = db.scalar(select(User).where(User.email == str(payload.email).lower()))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Email or password is incorrect")
    token, expires_at = create_session(db, user)
    set_session_cookie(response, token, expires_at)
    return user


@app.get("/api/auth/me", response_model=UserOutput)
def me(user: User = Depends(current_user)) -> User:
    return user


@app.post("/api/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    _: None = Depends(require_same_origin),
    db: Session = Depends(get_db),
) -> Response:
    revoke_session(db, request.cookies.get(settings.session_cookie_name))
    response.delete_cookie(
        key=settings.session_cookie_name,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    response.status_code = status.HTTP_204_NO_CONTENT
    return response

