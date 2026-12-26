from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BeforeValidator
from pymongo.asynchronous.database import AsyncDatabase

from app.db.mongo import get_db
from app.routers.deps import get_current_user
from app.schemas.auth import DietType, UserProfileResponse, normalize_diet
from app.schemas.catalog import MenuResponse, RestaurantSearchResponse
from app.services import catalog_service

router = APIRouter(prefix="/api/restaurants", tags=["restaurants"])

NormalizedDietQuery = Annotated[DietType | None, BeforeValidator(normalize_diet)]


@router.get("", response_model=RestaurantSearchResponse)
async def search_restaurants(
    city: str | None = None,
    cuisine: str | None = None,
    query: str | None = None,
    veg_only: bool = False,
    diet: NormalizedDietQuery = None,
    max_price: float | None = Query(default=None, gt=0),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta: int | None = Query(default=None, gt=0),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    only_open: bool = True,
    limit: int = Query(default=20, ge=1, le=100),
    current_user: UserProfileResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> RestaurantSearchResponse:
    return await catalog_service.search_restaurants(
        db=db,
        user=current_user,
        city=city,
        cuisine=cuisine,
        query=query,
        veg_only=veg_only,
        diet=diet,
        max_price=max_price,
        min_rating=min_rating,
        max_eta=max_eta,
        min_spice=min_spice,
        max_spice=max_spice,
        only_open=only_open,
        limit=limit,
    )


@router.get("/{restaurant_id}/menu", response_model=MenuResponse)
async def get_restaurant_menu(
    restaurant_id: str,
    max_price: float | None = Query(default=None, gt=0),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    safe_only: bool = False,
    current_user: UserProfileResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> MenuResponse:
    return await catalog_service.get_menu(
        db=db,
        user=current_user,
        restaurant_id=restaurant_id,
        max_price=max_price,
        min_spice=min_spice,
        max_spice=max_spice,
        safe_only=safe_only,
    )
