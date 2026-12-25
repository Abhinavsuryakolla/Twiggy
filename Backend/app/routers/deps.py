from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pymongo.asynchronous.database import AsyncDatabase

from app.core.exceptions import NotFoundError, UnauthorizedError
from app.core.security import decode_access_token
from app.db.mongo import get_db
from app.schemas.auth import UserProfileResponse
from app.services import auth_service

_bearer_scheme = HTTPBearer(auto_error=False)


async def get_bearer_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> str:
    """Return the raw Bearer JWT token from the Authorization header."""
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials
    ):
        raise UnauthorizedError("Missing or invalid Bearer token.")
    return credentials.credentials


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: AsyncDatabase = Depends(get_db),
) -> UserProfileResponse:
    """Validate Bearer JWT and return the fresh user profile from MongoDB."""
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials
    ):
        raise UnauthorizedError("Missing or invalid Bearer token.")

    user_id = decode_access_token(credentials.credentials)
    try:
        return await auth_service.get_user_by_id(db, user_id)
    except NotFoundError as exc:
        raise UnauthorizedError("Authenticated user no longer exists.") from exc
