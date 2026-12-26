"""MCP tools: thin wrappers over service.py, so no rule is duplicated here."""
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel
from . import service
from .auth import user_from_header
from .db import Session

mcp = FastMCP("twiggy", stateless_http=True, json_response=True, streamable_http_path="/mcp",
              # we authenticate with a bearer header (no cookies), so the localhost-only
              # host check is turned off to let the deployed domain work
              transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))

class Dish(BaseModel):
    dish_id: str
    name: str
    price: int
    veg_type: str
    spice_level: int
    allergens: list[str]
    rating: float
    eta_minutes: int
    blocked_because: list[str] = []

class Restaurant(BaseModel):
    restaurant_id: str
    name: str
    cuisine: str
    rating: float
    dishes: list[Dish]

class Results(BaseModel):
    restaurants: list[Restaurant]

class Menu(BaseModel):
    restaurant_id: str
    name: str
    open_now: bool
    dishes: list[Dish]

class Item(BaseModel):
    dish_id: str
    name: str
    qty: int
    price: int

class Cart(BaseModel):
    restaurant_id: str | None
    restaurant: str | None
    items: list[Item]
    total: int
    over_budget: bool
    eta_minutes: int

class Preview(BaseModel):
    status: str
    cart: Cart
    confirmation_id: str | None = None
    address: str | None = None
    message: str | None = None
    expires_in_seconds: int | None = None

class Order(BaseModel):
    order_id: int
    status: str
    items: list[Item]
    total: int
    address: str

def run(ctx: Context, fn, *args, **kwargs):
    """One transaction per tool call, scoped to the user who owns the bearer token."""
    with Session.begin() as s:
        user = user_from_header(s, ctx.request_context.request.headers.get("authorization"))
        if not user: raise ValueError("Invalid token")
        return fn(s, user, *args, **kwargs)

@mcp.tool()
def search_restaurants(ctx: Context, cuisine: str | None = None, query: str | None = None,
                       veg_only: bool = False, max_price: int | None = None, min_rating: float = 0,
                       max_eta: int | None = None, min_spice: int = 1, max_spice: int = 5,
                       exclude_allergens: list[str] = [], limit: int = 5) -> Results:
    """Find open restaurants and dishes that are safe for this user. max_price is per dish."""
    found = run(ctx, service.search_restaurants, cuisine=cuisine, query=query, veg_only=veg_only,
                max_price=max_price, min_rating=min_rating, max_eta=max_eta, min_spice=min_spice,
                max_spice=max_spice, exclude_allergens=exclude_allergens, limit=max(1, min(limit, 20)))
    return {"restaurants": found}

@mcp.tool()
def get_menu(ctx: Context, restaurant_id: str) -> Menu:
    """Full menu. Dishes with a non-empty blocked_because must not be ordered."""
    return run(ctx, service.get_menu, restaurant_id)

@mcp.tool()
def add_to_cart(ctx: Context, dish_id: str, qty: int = 1) -> Cart:
    """SET the quantity of a dish in the cart (2 means two in total, 0 removes it)."""
    return run(ctx, service.add_to_cart, dish_id, qty)

@mcp.tool()
def view_cart(ctx: Context) -> Cart:
    """Show the current cart."""
    return run(ctx, service.view_cart)

@mcp.tool()
def preview_order(ctx: Context, acknowledge_high_value: bool = False) -> Preview:
    """Get a confirmation id. Show the cart to the user and wait for their yes before place_order.
    Set acknowledge_high_value only after the user separately approves a total above Rs 2000."""
    return run(ctx, service.preview_order, acknowledge_high_value)

@mcp.tool()
def place_order(ctx: Context, confirmation_id: str) -> Order:
    """Place the previewed order. Only call after the user has said yes."""
    return run(ctx, service.place_order, confirmation_id)

@mcp.tool()
def track_order(ctx: Context, order_id: int) -> Order:
    """Current status of one of the user's orders."""
    return run(ctx, service.track_order, order_id)

@mcp.tool()
def cancel_order(ctx: Context, order_id: int) -> Order:
    """Cancel an order that is still PLACED or ACCEPTED."""
    return run(ctx, service.cancel_order, order_id)
