from fastapi import APIRouter, Depends
from pymongo.asynchronous.database import AsyncDatabase

from app.db.mongo import get_db
from app.routers.deps import get_current_user
from app.schemas.auth import UserProfileResponse
from app.schemas.cart import AddToCartRequest, CartResponse, UpdateCartItemRequest
from app.services import cart_service

router = APIRouter(prefix="/api/cart", tags=["cart"])


@router.get("", response_model=CartResponse)
async def get_cart(
    current_user: UserProfileResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> CartResponse:
    return await cart_service.get_cart(db, current_user)


@router.post("/items", response_model=CartResponse)
async def add_cart_item(
    payload: AddToCartRequest,
    current_user: UserProfileResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> CartResponse:
    return await cart_service.add_item(
        db=db,
        user=current_user,
        dish_id=payload.dish_id,
        quantity=payload.quantity,
        replace_cart=payload.replace_cart,
    )


@router.patch("/items/{dish_id}", response_model=CartResponse)
async def update_cart_item(
    dish_id: str,
    payload: UpdateCartItemRequest,
    current_user: UserProfileResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> CartResponse:
    return await cart_service.update_item(
        db=db,
        user=current_user,
        dish_id=dish_id,
        quantity=payload.quantity,
    )


@router.delete("/items/{dish_id}", response_model=CartResponse)
async def remove_cart_item(
    dish_id: str,
    current_user: UserProfileResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> CartResponse:
    return await cart_service.remove_item(
        db=db,
        user=current_user,
        dish_id=dish_id,
    )


@router.delete("", response_model=CartResponse)
async def clear_cart(
    current_user: UserProfileResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> CartResponse:
    return await cart_service.clear_cart(db, current_user)
