from fastapi import APIRouter, Depends, status
from pymongo.asynchronous.database import AsyncDatabase

from app.db.mongo import get_db
from app.routers.deps import get_current_user
from app.schemas.auth import (
    EvalTokenRequest,
    EvalTokenResponse,
    LoginRequest,
    ProfileUpdateRequest,
    SignupRequest,
    TokenResponse,
    UserProfileResponse,
)
from app.services import auth_service

router = APIRouter(prefix="/api", tags=["auth"])


@router.post(
    "/auth/signup",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
)
async def signup(
    payload: SignupRequest,
    db: AsyncDatabase = Depends(get_db),
) -> TokenResponse:
    return await auth_service.signup(db, payload)


@router.post("/auth/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    db: AsyncDatabase = Depends(get_db),
) -> TokenResponse:
    return await auth_service.login(db, payload)


@router.get("/profile", response_model=UserProfileResponse)
async def get_profile(
    current_user: UserProfileResponse = Depends(get_current_user),
) -> UserProfileResponse:
    return current_user


@router.patch("/profile", response_model=UserProfileResponse)
async def update_profile(
    payload: ProfileUpdateRequest,
    current_user: UserProfileResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> UserProfileResponse:
    return await auth_service.update_profile(db, current_user.id, payload)


@router.post("/eval/token", response_model=EvalTokenResponse)
async def create_eval_token(
    payload: EvalTokenRequest,
    db: AsyncDatabase = Depends(get_db),
) -> EvalTokenResponse:
    return await auth_service.create_eval_user_token(db, payload)
