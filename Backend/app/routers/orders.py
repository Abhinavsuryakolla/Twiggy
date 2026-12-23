from fastapi import APIRouter, Depends, Query, status
from pymongo.asynchronous.database import AsyncDatabase

from app.db.mongo import get_db
from app.routers.deps import get_current_user
from app.schemas.auth import UserProfileResponse
from app.schemas.order import (
    OrderListResponse,
    OrderPreviewResponse,
    OrderResponse,
    PlaceOrderRequest,
)
from app.services import order_service

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.post("/preview", response_model=OrderPreviewResponse)
async def preview_order(
    current_user: UserProfileResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> OrderPreviewResponse:
    return await order_service.preview_order(db, current_user)


@router.post(
    "",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
)
async def place_order(
    payload: PlaceOrderRequest,
    current_user: UserProfileResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> OrderResponse:
    return await order_service.place_order(
        db=db,
        user=current_user,
        confirmation_id=payload.confirmation_id,
        confirm_high_value=payload.confirm_high_value,
    )


@router.get("", response_model=OrderListResponse)
async def list_orders(
    limit: int = Query(default=20, ge=1, le=100),
    current_user: UserProfileResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> OrderListResponse:
    return await order_service.list_orders(db, current_user, limit=limit)


@router.get("/{order_id}", response_model=OrderResponse)
async def track_order(
    order_id: str,
    current_user: UserProfileResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> OrderResponse:
    return await order_service.track_order(db, current_user, order_id)


@router.post("/{order_id}/cancel", response_model=OrderResponse)
async def cancel_order(
    order_id: str,
    current_user: UserProfileResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> OrderResponse:
    return await order_service.cancel_order(db, current_user, order_id)
