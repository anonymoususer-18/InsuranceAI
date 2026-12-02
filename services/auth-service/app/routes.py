from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.models import User
from app.passwords import dummy_verify, hash_password, verify_password
from app.schemas import LoginRequest, RegisterRequest, TokenResponse, UserOut
from insurehub_common.auth import ROLE_CUSTOMER, CurrentUser, create_access_token, get_current_user

router = APIRouter(prefix="/api/auth", tags=["auth"])

DbDep = Annotated[Session, Depends(get_db)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def _token_response(user: User, settings: Settings) -> TokenResponse:
    token = create_access_token(
        user_id=user.id, email=user.email, role=user.role, settings=settings
    )
    return TokenResponse(
        access_token=token,
        expires_in=settings.jwt_expire_minutes * 60,
        user=UserOut.model_validate(user),
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, db: DbDep, settings: SettingsDep) -> TokenResponse:
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="email_already_registered")
    user = User(
        email=email,
        full_name=body.full_name,
        phone=body.phone,
        password_hash=hash_password(body.password, settings.password_hash_iterations),
        role=ROLE_CUSTOMER,  # role is never taken from the request body
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:  # race on the unique index
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "email_already_registered") from exc
    return _token_response(user, settings)


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: DbDep, settings: SettingsDep) -> TokenResponse:
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None:
        dummy_verify(settings.password_hash_iterations)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid_credentials")
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid_credentials")
    return _token_response(user, settings)


@router.get("/me", response_model=UserOut)
def me(current: Annotated[CurrentUser, Depends(get_current_user)], db: DbDep) -> User:
    user = db.get(User, current.id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "user_not_found")
    return user
