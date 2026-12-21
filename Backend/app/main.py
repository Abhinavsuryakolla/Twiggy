from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.db.mongo import close_db, connect_db, ensure_indexes, get_db

import uvicorn

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage MongoDB Atlas connection and index creation across app lifespan."""
    db = await connect_db()
    await db.command("ping")
    await ensure_indexes(db)
    try:
        yield
    finally:
        await close_db()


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
)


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

if __name__=="__main__":
    uvicorn.run("app.main:app", host="127.0.0.1", port=8880, reload=True)

  