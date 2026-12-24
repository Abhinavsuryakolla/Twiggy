from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from app.db.mongo import get_db
from app.mcp.auth import get_current_mcp_user
from app.mcp.errors import mcp_tool_errors
from app.schemas.cart import CartResponse
from app.services import cart_service


def register_cart_tools(mcp: FastMCP) -> None:
    """Register guardrailed cart management MCP tools onto the FastMCP server."""

    @mcp.tool(
        name="add_to_cart",
        description=(
            "Add a dish (e.g., 'D0001') to the authenticated user's cart. "
            "Enforces open-restaurant, allergen, diet, and single-restaurant cart guardrails."
        ),
        structured_output=True,
    )
    @mcp_tool_errors
    async def add_to_cart(
        dish_id: Annotated[
            str,
            Field(min_length=1, description="Exact dish ID to add (e.g., 'D0001')."),
        ],
        quantity: Annotated[
            int,
            Field(ge=1, le=20, description="Quantity to add (1-20)."),
        ] = 1,
        replace_cart: Annotated[
            bool,
            Field(
                description=(
                    "If true, replaces items from a different restaurant instead of raising "
                    "DIFFERENT_RESTAURANT."
                )
            ),
        ] = False,
    ) -> CartResponse:
        db = get_db()
        user = get_current_mcp_user()
        return await cart_service.add_item(
            db,
            user,
            dish_id=dish_id,
            quantity=quantity,
            replace_cart=replace_cart,
        )

    @mcp.tool(
        name="view_cart",
        description=(
            "View the authenticated user's current cart with live server-side prices, "
            "delivery fee, total, ETA, high-value confirmation flag, and budget status."
        ),
        structured_output=True,
    )
    @mcp_tool_errors
    async def view_cart() -> CartResponse:
        db = get_db()
        user = get_current_mcp_user()
        return await cart_service.get_cart(db, user)

    @mcp.tool(
        name="update_cart_item",
        description=(
            "Update the quantity of a dish in the user's cart (0 removes the item). "
            "Re-checks open-restaurant and dietary/allergen guardrails when quantity > 0."
        ),
        structured_output=True,
    )
    @mcp_tool_errors
    async def update_cart_item(
        dish_id: Annotated[
            str,
            Field(min_length=1, description="Exact dish ID currently in the cart."),
        ],
        quantity: Annotated[
            int,
            Field(ge=0, le=20, description="New item quantity (0 removes the item; max 20)."),
        ],
    ) -> CartResponse:
        db = get_db()
        user = get_current_mcp_user()
        return await cart_service.update_item(
            db,
            user,
            dish_id=dish_id,
            quantity=quantity,
        )

    @mcp.tool(
        name="remove_from_cart",
        description="Remove a specific dish from the authenticated user's cart.",
        structured_output=True,
    )
    @mcp_tool_errors
    async def remove_from_cart(
        dish_id: Annotated[
            str,
            Field(min_length=1, description="Exact dish ID to remove from the cart."),
        ],
    ) -> CartResponse:
        db = get_db()
        user = get_current_mcp_user()
        return await cart_service.remove_item(db, user, dish_id=dish_id)

    @mcp.tool(
        name="clear_cart",
        description="Clear all items from the authenticated user's cart.",
        structured_output=True,
    )
    @mcp_tool_errors
    async def clear_cart() -> CartResponse:
        db = get_db()
        user = get_current_mcp_user()
        return await cart_service.clear_cart(db, user)
