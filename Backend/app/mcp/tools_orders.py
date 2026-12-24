from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from app.db.mongo import get_db
from app.mcp.auth import get_current_mcp_user
from app.mcp.errors import mcp_tool_errors
from app.schemas.order import OrderPreviewResponse, OrderResponse
from app.services import order_service


def register_order_tools(mcp: FastMCP) -> None:
    """Register two-step order confirmation, tracking, and cancellation MCP tools."""

    @mcp.tool(
        name="preview_order",
        description=(
            "Validate the authenticated user's current cart against diet, allergen, "
            "and open-restaurant rules, and return an itemized bill, ETA, high-value/budget "
            "warnings, and a short-lived confirmation_id required by place_order. "
            "Always show this preview to the user before calling place_order."
        ),
        structured_output=True,
    )
    @mcp_tool_errors
    async def preview_order() -> OrderPreviewResponse:
        """Validate current cart against diet/allergens/open status, return itemized bill, ETA, and a short-lived confirmation_id required by place_order. Must be shown to the user before calling place_order."""
        db = get_db()
        user = get_current_mcp_user()
        return await order_service.preview_order(db, user)

    @mcp.tool(
        name="place_order",
        description=(
            "Place an order using a valid, unexpired, unused, user-owned confirmation_id "
            "returned by preview_order whose cart_hash still matches the current cart. "
            "Orders with total > ₹2,000 require confirm_high_value=True after explicit "
            "second confirmation from the user."
        ),
        structured_output=True,
    )
    @mcp_tool_errors
    async def place_order(
        confirmation_id: Annotated[
            str,
            Field(
                min_length=1,
                description="Short-lived confirmation_id returned by preview_order (e.g., 'conf_...').",
            ),
        ],
        confirm_high_value: Annotated[
            bool,
            Field(
                description=(
                    "Must be True for orders over ₹2,000 after explicit second user confirmation."
                )
            ),
        ] = False,
    ) -> OrderResponse:
        """Place an order; requires a valid, unexpired confirmation_id returned by preview_order; orders over ₹2,000 require confirm_high_value=True after explicit second user confirmation."""
        db = get_db()
        user = get_current_mcp_user()
        return await order_service.place_order(
            db,
            user,
            confirmation_id=confirmation_id,
            confirm_high_value=confirm_high_value,
        )

    @mcp.tool(
        name="track_order",
        description=(
            "Track a user-owned order by exact order_id (e.g., 'ORD_...') and return its "
            "timestamp-driven status progression (PLACED -> ACCEPTED -> PREPARING -> "
            "OUT_FOR_DELIVERY -> DELIVERED) and status_history."
        ),
        structured_output=True,
    )
    @mcp_tool_errors
    async def track_order(
        order_id: Annotated[
            str,
            Field(min_length=1, description="Exact order ID to track (e.g., 'ORD_...')."),
        ],
    ) -> OrderResponse:
        """Track a user-owned order and advance its timestamp-driven simulator status."""
        db = get_db()
        user = get_current_mcp_user()
        return await order_service.track_order(db, user, order_id=order_id)

    @mcp.tool(
        name="cancel_order",
        description=(
            "Cancel a user-owned order by exact order_id. Only allowed while the synced "
            "status is PLACED or ACCEPTED; later stages raise ORDER_CANNOT_BE_CANCELLED."
        ),
        structured_output=True,
    )
    @mcp_tool_errors
    async def cancel_order(
        order_id: Annotated[
            str,
            Field(min_length=1, description="Exact order ID to cancel (e.g., 'ORD_...')."),
        ],
    ) -> OrderResponse:
        """Cancel a user-owned order when its synced status is PLACED or ACCEPTED."""
        db = get_db()
        user = get_current_mcp_user()
        return await order_service.cancel_order(db, user, order_id=order_id)
