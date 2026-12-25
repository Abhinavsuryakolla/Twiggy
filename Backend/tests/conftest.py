import asyncio
import os
import socket
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio
import uvicorn
from dotenv import load_dotenv
from httpx import ASGITransport, AsyncClient
from pymongo import AsyncMongoClient, ReplaceOne
from pymongo.asynchronous.database import AsyncDatabase

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

from app.config import settings  # noqa: E402
from app.db import mongo as mongo_module  # noqa: E402
from app.db.mongo import ensure_indexes, get_db  # noqa: E402
from app.main import app  # noqa: E402
from scripts.seed import load_and_validate_catalog  # noqa: E402

TEST_DB_NAME = os.getenv("TEST_MONGODB_DB_NAME", "twiggy_test")


@pytest_asyncio.fixture(scope="session")
async def test_db() -> AsyncIterator[AsyncDatabase]:
    """Connect to dedicated twiggy_test DB, seed catalog once, and yield db."""
    if not settings.MONGODB_URI:
        pytest.fail("MONGODB_URI is required in Backend/.env to run integration tests.")
    if TEST_DB_NAME == settings.MONGODB_DB_NAME or "test" not in TEST_DB_NAME.lower():
        pytest.fail(
            f"Refusing to run destructive test cleanup on non-test DB '{TEST_DB_NAME}'."
        )

    client = AsyncMongoClient(settings.MONGODB_URI, tz_aware=True)
    db = client[TEST_DB_NAME]

    await db.command("ping")

    restaurant_docs, dish_docs, _ = load_and_validate_catalog()
    await db["restaurants"].bulk_write(
        [ReplaceOne({"_id": d["_id"]}, d, upsert=True) for d in restaurant_docs],
        ordered=False,
    )
    await db["dishes"].bulk_write(
        [ReplaceOne({"_id": d["_id"]}, d, upsert=True) for d in dish_docs],
        ordered=False,
    )
    await ensure_indexes(db)

    app.dependency_overrides[get_db] = lambda: db
    try:
        yield db
    finally:
        app.dependency_overrides.clear()
        await client.close()


@pytest_asyncio.fixture(autouse=True)
async def clean_mutable_collections(test_db: AsyncDatabase) -> AsyncIterator[None]:
    """Clean per-user mutable collections before and after each test."""
    for name in ("users", "carts", "orders", "order_confirmations", "chat_sessions"):
        await test_db[name].delete_many({})
    yield
    for name in ("users", "carts", "orders", "order_confirmations", "chat_sessions"):
        await test_db[name].delete_many({})


@pytest_asyncio.fixture
async def client(test_db: AsyncDatabase) -> AsyncIterator[AsyncClient]:
    """Provide an AsyncClient wired directly to the FastAPI ASGI app."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client


@pytest_asyncio.fixture(scope="session")
async def mcp_server_url(test_db: AsyncDatabase) -> AsyncIterator[str]:
    """Run one session-scoped in-process Uvicorn server against twiggy_test."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    port = sock.getsockname()[1]

    async def _connect_test_db() -> AsyncDatabase:
        mongo_module._db = test_db
        return test_db

    async def _close_noop() -> None:
        return None

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(mongo_module, "_db", test_db)
        mp.setattr("app.main.connect_db", _connect_test_db)
        mp.setattr("app.main.close_db", _close_noop)

        config = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            log_level="warning",
        )
        server = uvicorn.Server(config)
        serve_task = asyncio.create_task(server.serve(sockets=[sock]))

        try:
            while not server.started:
                if serve_task.done():
                    await serve_task
                    raise RuntimeError("In-process Uvicorn test server exited early.")
                await asyncio.sleep(0.05)

            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            await serve_task
            sock.close()
