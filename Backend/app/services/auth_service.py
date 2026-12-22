from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from pymongo import ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.core.exceptions import ConflictError, NotFoundError, UnauthorizedError
from app.core.geo import get_city_coords
from app.core.security import create_access_token, hash_password, verify_password
from app.schemas.auth import (
    EvalTokenRequest,
    EvalTokenResponse,
    LoginRequest,
    ProfileUpdateRequest,
    SignupRequest,
    TokenResponse,
    UserProfileResponse,
)


def _resolve_coords(
    city: str, lat: float | None, lng: float | None
) -> tuple[float, float]:
    default_lat, default_lng = get_city_coords(city)
    return (
        lat if lat is not None else default_lat,
        lng if lng is not None else default_lng,
    )


def _doc_to_profile(doc: dict[str, Any]) -> UserProfileResponse:
    return UserProfileResponse(
        id=doc["_id"],
        email=doc.get("email"),
        name=doc["name"],
        city=doc["city"],
        address=doc.get("address", ""),
        lat=doc["lat"],
        lng=doc["lng"],
        diet=doc["diet"],
        allergens=doc.get("allergens", []),
        budget=doc["budget"],
    )


async def signup(db: AsyncDatabase, payload: SignupRequest) -> TokenResponse:
    """Register a new user account and return a signed JWT + user profile."""
    existing = await db["users"].find_one({"email": payload.email}, {"_id": 1})
    if existing is not None:
        raise ConflictError("An account with this email already exists.")

    lat, lng = _resolve_coords(payload.city, payload.lat, payload.lng)
    user_id = f"U_{uuid4().hex[:12]}"
    user_doc: dict[str, Any] = {
        "_id": user_id,
        "email": payload.email,
        "password_hash": hash_password(payload.password),
        "name": payload.name,
        "city": payload.city,
        "address": payload.address,
        "lat": lat,
        "lng": lng,
        "diet": payload.diet,
        "allergens": payload.allergens,
        "budget": payload.budget,
        "is_eval_user": False,
        "created_at": datetime.now(timezone.utc),
    }

    try:
        await db["users"].insert_one(user_doc)
    except DuplicateKeyError as exc:
        raise ConflictError("An account with this email already exists.") from exc

    token = create_access_token(user_id)
    return TokenResponse(token=token, user=_doc_to_profile(user_doc))


async def login(db: AsyncDatabase, payload: LoginRequest) -> TokenResponse:
    """Authenticate an existing user with email/password and return a JWT."""
    user_doc = await db["users"].find_one({"email": payload.email})
    if user_doc is None or not verify_password(
        payload.password, user_doc.get("password_hash", "")
    ):
        raise UnauthorizedError("Invalid email or password.")

    token = create_access_token(user_doc["_id"])
    return TokenResponse(token=token, user=_doc_to_profile(user_doc))


async def create_eval_user_token(
    db: AsyncDatabase, payload: EvalTokenRequest
) -> EvalTokenResponse:
    """Provision an ephemeral eval user profile and return its Bearer JWT."""
    lat, lng = _resolve_coords(payload.city, payload.lat, payload.lng)
    user_id = f"U_{uuid4().hex[:12]}"
    # Omit `email` field completely so MongoDB's unique sparse index on `email`
    # does not collide on multiple eval users.
    user_doc: dict[str, Any] = {
        "_id": user_id,
        "name": f"Eval User ({payload.city})",
        "city": payload.city,
        "address": payload.address,
        "lat": lat,
        "lng": lng,
        "diet": payload.diet,
        "allergens": payload.allergens,
        "budget": payload.budget,
        "is_eval_user": True,
        "created_at": datetime.now(timezone.utc),
    }

    await db["users"].insert_one(user_doc)
    token = create_access_token(user_id)
    return EvalTokenResponse(token=token)


async def get_user_by_id(db: AsyncDatabase, user_id: str) -> UserProfileResponse:
    """Fetch a user profile by its string _id."""
    user_doc = await db["users"].find_one({"_id": user_id})
    if user_doc is None:
        raise NotFoundError("User not found.")
    return _doc_to_profile(user_doc)


async def update_profile(
    db: AsyncDatabase, user_id: str, payload: ProfileUpdateRequest
) -> UserProfileResponse:
    """Update allowed profile fields for the authenticated user."""
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        return await get_user_by_id(db, user_id)

    if "city" in updates and "lat" not in updates and "lng" not in updates:
        default_lat, default_lng = get_city_coords(updates["city"])
        updates["lat"] = default_lat
        updates["lng"] = default_lng

    updates["updated_at"] = datetime.now(timezone.utc)

    updated_doc = await db["users"].find_one_and_update(
        {"_id": user_id},
        {"$set": updates},
        return_document=ReturnDocument.AFTER,
    )
    if updated_doc is None:
        raise NotFoundError("User not found.")
    return _doc_to_profile(updated_doc)
