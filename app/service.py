"""Commerce logic. REST, MCP and the agent all call these, so rules live in one place."""
import math, os, secrets, time
from sqlalchemy import delete, select, update
from .db import CartItem, Confirmation, Dish, Order, Restaurant
from .guard import HIGH_VALUE, Refused, clean_allergens, is_open, violations

CONFIRM_TTL = 300
STEP = int(os.getenv("SIM_STEP_SECONDS", "30"))
STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]

def travel_minutes(user, r):
    p1, p2 = math.radians(user.lat), math.radians(r.lat)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(r.lng - user.lng) / 2) ** 2)
    return math.ceil(12742 * math.asin(math.sqrt(a)) * 3)  # km x 3 min (20 km/h)

def dish_out(d, user, r):
    return {"dish_id": d.id, "name": d.name, "price": d.price, "veg_type": d.veg_type,
            "spice_level": d.spice_level, "allergens": d.allergens, "rating": d.rating,
            "eta_minutes": d.prep_minutes + travel_minutes(user, r)}

def search_restaurants(s, user, cuisine=None, query=None, veg_only=False, max_price=None,
                       min_rating=0, max_eta=None, min_spice=1, limit=5, max_spice=5, exclude_allergens=()):
    q = select(Dish, Restaurant).join(Restaurant).where(
        Restaurant.city == user.city, Restaurant.rating >= min_rating, Dish.spice_level >= min_spice, Dish.spice_level <= max_spice)
    extra = set(clean_allergens(exclude_allergens))
    if cuisine: q = q.where(Restaurant.cuisine.ilike(cuisine))
    if query: q = q.where(Dish.name.icontains(query, autoescape=True))
    if veg_only: q = q.where(Dish.veg_type == "veg")
    if max_price: q = q.where(Dish.price <= max_price)
    found = {}
    for d, r in s.execute(q.order_by(Dish.rating.desc(), Dish.id)):
        if not is_open(r) or violations(user, d) or extra & set(d.allergens):
            continue
        item = dish_out(d, user, r)
        if max_eta and item["eta_minutes"] > max_eta:
            continue
        entry = found.setdefault(r.id, {"restaurant_id": r.id, "name": r.name,
                                        "cuisine": r.cuisine, "rating": r.rating, "dishes": []})
        if len(entry["dishes"]) < 3:
            entry["dishes"].append(item)
    return sorted(found.values(), key=lambda e: -e["rating"])[:limit]

def get_menu(s, user, restaurant_id):
    r = s.get(Restaurant, restaurant_id)
    if not r: raise Refused("Restaurant not found")
    dishes = s.scalars(select(Dish).where(Dish.restaurant_id == r.id).order_by(Dish.id))
    return {"restaurant_id": r.id, "name": r.name, "open_now": is_open(r),
            "dishes": [dish_out(d, user, r) | {"blocked_because": violations(user, d)} for d in dishes]}

def _rows(s, user):
    q = (select(CartItem, Dish, Restaurant).join(Dish, CartItem.dish_id == Dish.id)
         .join(Restaurant, Dish.restaurant_id == Restaurant.id)
         .where(CartItem.user_id == user.id).order_by(Dish.id))
    return s.execute(q).all()

def view_cart(s, user):
    rows = _rows(s, user)
    items = [{"dish_id": d.id, "name": d.name, "qty": c.qty, "price": d.price} for c, d, _ in rows]
    total = sum(i["qty"] * i["price"] for i in items)
    return {"restaurant_id": rows[0][2].id if rows else None,
            "restaurant": rows[0][2].name if rows else None,
            "items": items, "total": total, "over_budget": total > user.budget,
            "eta_minutes": max((d.prep_minutes + travel_minutes(user, r) for _, d, r in rows), default=0)}

def add_to_cart(s, user, dish_id, qty=1):
    """Sets the quantity of a dish (so 'make it two' is qty=2). qty=0 removes it."""
    if not 0 <= qty <= 50: raise Refused("Quantity must be between 0 and 50")
    item = s.get(CartItem, (user.id, dish_id))
    if qty == 0:
        if item: s.delete(item)
    else:
        d = s.get(Dish, dish_id)
        if not d: raise Refused("Dish not found")
        bad = violations(user, d)
        if bad: raise Refused(f"Cannot add {d.name}: {'; '.join(bad)}")
        r = s.get(Restaurant, d.restaurant_id)
        if r.city != user.city: raise Refused("That restaurant does not deliver to your city")
        if not is_open(r): raise Refused(f"{r.name} is closed")
        if any(other.id != r.id for _, _, other in _rows(s, user)):
            raise Refused("Cart has another restaurant's items. Remove them first.")
        if item: item.qty = qty
        else: s.add(CartItem(user_id=user.id, dish_id=dish_id, qty=qty))
    s.flush()
    return view_cart(s, user)

def _checked_cart(s, user):
    rows = _rows(s, user)
    if not rows: raise Refused("Cart is empty")
    for _, d, r in rows:  # re-check: profile or opening hours may have changed
        if violations(user, d): raise Refused(f"{d.name} no longer fits your profile")
        if r.city != user.city or not is_open(r): raise Refused(f"{r.name} cannot take this order")
    return view_cart(s, user)

def _snapshot(cart, user):
    return {"items": cart["items"], "total": cart["total"], "address": user.address}

def preview_order(s, user, acknowledge_high_value=False):
    cart = _checked_cart(s, user)
    warned = s.scalars(select(Confirmation).where(
        Confirmation.user_id == user.id, Confirmation.id.startswith("warn-", autoescape=True),
        Confirmation.expires_at > time.time())).all()
    seen = any(w.cart == _snapshot(cart, user) for w in warned)
    if cart["total"] > HIGH_VALUE and not (acknowledge_high_value and seen):
        # remember the warning; used=True means this row can never place an order
        s.add(Confirmation(id="warn-" + secrets.token_urlsafe(12), user_id=user.id, used=True,
                           cart=_snapshot(cart, user), expires_at=time.time() + CONFIRM_TTL))
        return {"status": "needs_high_value_confirmation", "cart": cart,
                "message": f"Total Rs {cart['total']} is above Rs {HIGH_VALUE}. Ask the user again."}
    c = Confirmation(id=secrets.token_urlsafe(12), user_id=user.id,
                     cart=_snapshot(cart, user), expires_at=time.time() + CONFIRM_TTL)
    s.add(c)
    return {"status": "awaiting_user_yes", "confirmation_id": c.id, "cart": cart,
            "address": user.address, "expires_in_seconds": CONFIRM_TTL}

def place_order(s, user, confirmation_id):
    c = s.get(Confirmation, confirmation_id)
    if not c or c.user_id != user.id or c.used or c.expires_at < time.time():
        raise Refused("Invalid or expired confirmation id. Preview the order again.")
    cart = _checked_cart(s, user)
    if _snapshot(cart, user) != c.cart:
        raise Refused("Cart, price or address changed after preview. Preview again.")
    # atomic claim: two parallel calls cannot both use one id
    claim = update(Confirmation).where(Confirmation.id == c.id, Confirmation.used.is_(False))
    if s.execute(claim.values(used=True)).rowcount != 1:
        raise Refused("Confirmation id already used")
    order = Order(user_id=user.id, restaurant_id=cart["restaurant_id"], items=cart["items"],
                  total=cart["total"], address=user.address, created_at=time.time())
    s.add(order)
    s.execute(delete(CartItem).where(CartItem.user_id == user.id))
    s.flush()
    return track_order(s, user, order.id)

def _own_order(s, user, order_id):
    o = s.get(Order, order_id)
    if not o or o.user_id != user.id: raise Refused("Order not found")
    return o

def track_order(s, user, order_id):
    """Status is derived from elapsed time, so the simulator survives server restarts."""
    o = _own_order(s, user, order_id)
    stage = min(int((time.time() - o.created_at) // STEP), len(STAGES) - 1)
    return {"order_id": o.id, "status": "CANCELLED" if o.cancelled else STAGES[stage],
            "items": o.items, "total": o.total, "address": o.address}

def cancel_order(s, user, order_id):
    if track_order(s, user, order_id)["status"] not in ("PLACED", "ACCEPTED"):
        raise Refused("Order can no longer be cancelled")
    _own_order(s, user, order_id).cancelled = True
    return track_order(s, user, order_id)
