from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.core.exceptions import TwiggyError
from app.db.mongo import close_db, connect_db, ensure_indexes, get_db
from app.mcp.server import get_mcp_asgi_app, mcp
from app.routers.auth import router as auth_router
from app.routers.cart import router as cart_router
from app.routers.chat import router as chat_router
from app.routers.orders import router as orders_router
from app.routers.restaurants import router as restaurants_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage MongoDB Atlas connection, indexes, and MCP session manager."""
    async with AsyncExitStack() as stack:
        db = await connect_db()
        await db.command("ping")
        await ensure_indexes(db)
        stack.push_async_callback(close_db)
        await stack.enter_async_context(mcp.session_manager.run())
        yield


app = FastAPI(
    title="Twiggy Commerce API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Mcp-Session-Id"],
)


@app.exception_handler(TwiggyError)
async def twiggy_error_handler(
    request: Request, exc: TwiggyError
) -> JSONResponse:
    """Serialize domain TwiggyError exceptions into structured JSON responses."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error_code": exc.error_code,
            "message": exc.message,
            "details": exc.details,
        },
    )


app.include_router(auth_router)
app.include_router(restaurants_router)
app.include_router(cart_router)
app.include_router(orders_router)
app.include_router(chat_router)


@app.get("/health")
async def health_check() -> dict[str, str | int]:
    """Verify MongoDB connectivity and return catalog document counts."""
    try:
        db = get_db()
        await db.command("ping")
        restaurants_count = await db["restaurants"].count_documents({})
        dishes_count = await db["dishes"].count_documents({})
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database health check failed: {exc}",
        ) from exc

    return {
        "status": "ok",
        "database": "connected",
        "restaurants_count": restaurants_count,
        "dishes_count": dishes_count,
    }


_BACKEND_ROOT = Path(__file__).resolve().parent.parent
_PACKAGED_FRONTEND_DIST = _BACKEND_ROOT / "frontend" / "dist"
_REPO_FRONTEND_DIST = _BACKEND_ROOT.parent / "frontend" / "dist"
FRONTEND_DIST = (
    _PACKAGED_FRONTEND_DIST
    if _PACKAGED_FRONTEND_DIST.exists()
    else _REPO_FRONTEND_DIST
)


def _make_static_file_handler(file_path: Path):
    async def _serve_static_file() -> FileResponse:
        return FileResponse(file_path)

    return _serve_static_file


if FRONTEND_DIST.exists():
    if (FRONTEND_DIST / "assets").exists():
        app.mount(
            "/assets",
            StaticFiles(directory=FRONTEND_DIST / "assets"),
            name="frontend-assets",
        )

    if (FRONTEND_DIST / "index.html").is_file():
        @app.get("/", include_in_schema=False)
        async def serve_frontend_index() -> FileResponse:
            return FileResponse(FRONTEND_DIST / "index.html")

    for _static_name in ("favicon.ico", "vite.svg", "robots.txt", "manifest.webmanifest"):
        _static_file = FRONTEND_DIST / _static_name
        if _static_file.is_file():
            app.add_api_route(
                f"/{_static_name}",
                _make_static_file_handler(_static_file),
                methods=["GET"],
                include_in_schema=False,
            )


app.mount("/", get_mcp_asgi_app())

if __name__ == "__main__":
    uvicorn.run("app.main:app", host="127.0.0.1", port=8880, reload=True)