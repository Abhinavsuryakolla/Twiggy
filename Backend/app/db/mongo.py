from pymongo import ASCENDING, DESCENDING, AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from app.config import settings

_client: AsyncMongoClient | None = None
_db: AsyncDatabase | None = None


async def connect_db() -> AsyncDatabase:
    """Initialize the shared AsyncMongoClient and database reference."""
    global _client, _db
    if _client is None:
        if not settings.MONGODB_URI:
            raise RuntimeError(
                "MONGODB_URI is not set. Configure it in .env or environment variables."
            )
        _client = AsyncMongoClient(settings.MONGODB_URI, tz_aware=True)
        _db = _client[settings.MONGODB_DB_NAME]
    return _db


async def close_db() -> None:
    """Close the shared AsyncMongoClient cleanly."""
    global _client, _db
    if _client is not None:
        await _client.close()
        _client = None
        _db = None


def get_db() -> AsyncDatabase:
    """Return the active AsyncDatabase instance."""
    if _db is None:
        raise RuntimeError("Database is not initialized. Call connect_db() first.")
    return _db


async def ensure_indexes(db: AsyncDatabase | None = None) -> None:
    """Create required MongoDB indexes idempotently."""
    target_db = db if db is not None else get_db()

    await target_db["restaurants"].create_index(
        [("city", ASCENDING), ("is_open", ASCENDING), ("rating", DESCENDING)]
    )
    await target_db["dishes"].create_index(
        [("restaurant_id", ASCENDING), ("veg_type", ASCENDING), ("price", ASCENDING)]
    )
    await target_db["users"].create_index(
        [("email", ASCENDING)],
        unique=True,
        sparse=True,
    )
    await target_db["order_confirmations"].create_index(
        [("expires_at", ASCENDING)],
        expireAfterSeconds=0,
    )
    await target_db["orders"].create_index(
        [("user_id", ASCENDING), ("placed_at", DESCENDING)]
    )
    await target_db["chat_sessions"].create_index(
        [("user_id", ASCENDING), ("updated_at", DESCENDING)]
    )
