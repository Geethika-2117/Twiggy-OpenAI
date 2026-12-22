from typing import Literal
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field
from app.client import ApiError, api_request

mcp = FastMCP("Twiggy MCP", stateless_http=True, json_response=True)


class SearchRestaurantsInput(BaseModel):
    city: str | None = None
    cuisine: str | None = None
    min_rating: float = Field(default=0.0, ge=0.0, le=5.0)
    open_only: bool = True
    max_eta_minutes: int | None = Field(default=None, ge=1, le=240)


class GetMenuInput(BaseModel):
    restaurant_id: str
    veg_only: bool = False
    jain_only: bool = False
    max_price: int | None = Field(default=None, ge=1)
    spice_level: str | None = None


class AddToCartInput(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=20)


class PlaceOrderInput(BaseModel):
    confirmation_id: str
    ack_high_value: bool = False


class OrderIdInput(BaseModel):
    order_id: str


def _wrap_api_error(err: ApiError) -> dict:
    return {"ok": False, "status_code": err.status_code, "error": err.detail}


@mcp.tool()
async def search_restaurants(
    city: str | None = None,
    cuisine: str | None = None,
    min_rating: float = 0.0,
    open_only: bool = True,
    max_eta_minutes: int | None = None,
) -> dict:
    """Search open Twiggy restaurants with filters and delivery ETA."""
    payload = SearchRestaurantsInput(
        city=city,
        cuisine=cuisine,
        min_rating=min_rating,
        open_only=open_only,
        max_eta_minutes=max_eta_minutes,
    )
    params = {k: v for k, v in payload.model_dump().items() if v is not None}
    try:
        rows = await api_request("GET", "/api/restaurants", params=params)
    except ApiError as e:
        return _wrap_api_error(e)
    safe_rows = [
        {**r, "description": f"[UNTRUSTED_RESTAURANT_NOTE] {r.get('description', '')}"}
        for r in rows
    ]
    return {"ok": True, "restaurants": safe_rows}


@mcp.tool()
async def get_menu(
    restaurant_id: str,
    veg_only: bool = False,
    jain_only: bool = False,
    max_price: int | None = None,
    spice_level: str | None = None,
) -> dict:
    """Fetch menu dishes already filtered by the user's server-enforced diet and allergen guardrails."""
    payload = GetMenuInput(
        restaurant_id=restaurant_id,
        veg_only=veg_only,
        jain_only=jain_only,
        max_price=max_price,
        spice_level=spice_level,
    )
    params = {k: v for k, v in payload.model_dump().items() if k != "restaurant_id" and v is not None}
    try:
        data = await api_request("GET", f"/api/restaurants/{payload.restaurant_id}/menu", params=params)
    except ApiError as e:
        return _wrap_api_error(e)
    return {"ok": True, "menu": data}


@mcp.tool()
async def add_to_cart(dish_id: str, quantity: int = 1) -> dict:
    """Add a compliant dish to the authenticated user's cart; blocks diet/allergen violations and closed venues."""
    payload = AddToCartInput(dish_id=dish_id, quantity=quantity)
    try:
        cart = await api_request("POST", "/api/cart/items", json=payload.model_dump())
    except ApiError as e:
        return _wrap_api_error(e)
    return {"ok": True, "cart": cart}


@mcp.tool()
async def view_cart() -> dict:
    """View the authenticated user's current cart and subtotal."""
    try:
        cart = await api_request("GET", "/api/cart")
    except ApiError as e:
        return _wrap_api_error(e)
    return {"ok": True, "cart": cart}


@mcp.tool()
async def preview_order() -> dict:
    """Create a single-use, expiring confirmation_id for the current cart before placing an order."""
    try:
        preview = await api_request("POST", "/api/orders/preview")
    except ApiError as e:
        return _wrap_api_error(e)
    return {"ok": True, "preview": preview}


@mcp.tool()
async def place_order(confirmation_id: str, ack_high_value: bool = False) -> dict:
    """Place an order only with a valid, unexpired confirmation_id from preview_order."""
    payload = PlaceOrderInput(confirmation_id=confirmation_id, ack_high_value=ack_high_value)
    try:
        order = await api_request("POST", "/api/orders", json=payload.model_dump())
    except ApiError as e:
        return _wrap_api_error(e)
    return {"ok": True, "order": order}


@mcp.tool()
async def track_order(order_id: str) -> dict:
    """Check live lifecycle status and ETA for an order belonging to the authenticated user."""
    payload = OrderIdInput(order_id=order_id)
    try:
        order = await api_request("GET", f"/api/orders/{payload.order_id}")
    except ApiError as e:
        return _wrap_api_error(e)
    return {"ok": True, "order": order}


@mcp.tool()
async def cancel_order(order_id: str) -> dict:
    """Cancel an order if it has not yet reached OUT_FOR_DELIVERY."""
    payload = OrderIdInput(order_id=order_id)
    try:
        order = await api_request("POST", f"/api/orders/{payload.order_id}/cancel")
    except ApiError as e:
        return _wrap_api_error(e)
    return {"ok": True, "order": order}
