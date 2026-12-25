import asyncio
import json
import logging
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import StreamingResponse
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

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/orders", tags=["orders"])

ORDER_STREAM_POLL_SECONDS = 2.0
ORDER_STREAM_HEARTBEAT_SECONDS = 10.0
_TERMINAL_STATUSES = {"DELIVERED", "CANCELLED"}
_SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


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


@router.get("/{order_id}/stream")
async def stream_order_status(
    order_id: str,
    request: Request,
    current_user: UserProfileResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> StreamingResponse:
    """Stream real-time order status updates over SSE until DELIVERED or CANCELLED."""
    initial_order = await order_service.track_order(db, current_user, order_id)

    async def order_event_generator() -> AsyncIterator[str]:
        last_status = initial_order.status
        initial_payload = {
            "type": "order_status",
            "order": initial_order.model_dump(mode="json"),
        }
        yield f"data: {json.dumps(initial_payload, default=str)}\n\n"

        if last_status in _TERMINAL_STATUSES:
            return

        seconds_since_emit = 0.0
        try:
            while True:
                await asyncio.sleep(ORDER_STREAM_POLL_SECONDS)
                if await request.is_disconnected():
                    break

                seconds_since_emit += ORDER_STREAM_POLL_SECONDS
                current_order = await order_service.track_order(
                    db, current_user, order_id
                )
                if current_order.status != last_status:
                    last_status = current_order.status
                    seconds_since_emit = 0.0
                    payload = {
                        "type": "order_status",
                        "order": current_order.model_dump(mode="json"),
                    }
                    yield f"data: {json.dumps(payload, default=str)}\n\n"
                    if last_status in _TERMINAL_STATUSES:
                        break
                elif seconds_since_emit >= ORDER_STREAM_HEARTBEAT_SECONDS:
                    seconds_since_emit = 0.0
                    yield ": ping\n\n"
        except asyncio.CancelledError:
            return
        except Exception as exc:
            logger.exception("Error in order stream for order %s", order_id)
            err_payload = {"type": "error", "message": str(exc)}
            yield f"data: {json.dumps(err_payload)}\n\n"

    return StreamingResponse(
        order_event_generator(),
        media_type="text/event-stream",
        headers=_SSE_HEADERS,
    )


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
