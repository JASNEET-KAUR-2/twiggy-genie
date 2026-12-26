import os
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
import pytest
from app import service as sv
from app.db import Dish, Restaurant, Session, User, init_db
from app.guard import Refused

init_db()

@pytest.fixture
def ctx(monkeypatch):
    monkeypatch.setattr(sv, "is_open", lambda r: r.is_open)  # independent of time of day
    with Session() as s:
        u = User(email="t@x.in", password_hash="x", token_hash="x", diet="veg", allergens=["peanut"],
                 city="Bengaluru", address="MG Road", lat=12.97, lng=77.59, budget=500)
        s.add(u); s.flush()
        yield s, u
        s.rollback()

def safe_dish(s, u):
    return s.get(Dish, sv.search_restaurants(s, u)[0]["dishes"][0]["dish_id"])

def test_allergen_and_diet_blocked(ctx):
    s, u = ctx
    for d in s.query(Dish).join(Restaurant).filter(Restaurant.city == u.city):
        if "peanut" in d.allergens or d.veg_type != "veg":
            with pytest.raises(Refused): sv.add_to_cart(s, u, d.id)

def test_order_needs_valid_single_use_id(ctx):
    s, u = ctx
    sv.add_to_cart(s, u, safe_dish(s, u).id)
    with pytest.raises(Refused): sv.place_order(s, u, "made-up")
    cid = sv.preview_order(s, u)["confirmation_id"]
    assert sv.place_order(s, u, cid)["status"] == "PLACED"
    with pytest.raises(Refused): sv.place_order(s, u, cid)

def test_cart_change_voids_id_and_high_value(ctx):
    s, u = ctx
    d = safe_dish(s, u)
    sv.add_to_cart(s, u, d.id)
    cid = sv.preview_order(s, u)["confirmation_id"]
    sv.add_to_cart(s, u, d.id, 50)
    with pytest.raises(Refused): sv.place_order(s, u, cid)
    assert "confirmation_id" not in sv.preview_order(s, u)
