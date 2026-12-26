from app import service
from app.agent import read_limits, unsafe
from app.db import Session, User
from app.guard import HIGH_VALUE

def test_chat_allergy_lists_and_hinglish():
    for text, want in [("no peanuts or dairy please", {"peanut", "dairy"}),
                       ("mujhe soy se allergy hai", {"soy"}),
                       ("I am allergic to egg and shellfish", {"egg", "shellfish"}),
                       ("egg fried rice please", set())]:
        st = {"allergens": set(), "max_total": None, "max_eta": None, "veg": False}
        read_limits(st, text)
        assert st["allergens"] == want, text

def test_high_value_needs_two_previews(client, monkeypatch):
    monkeypatch.setattr(service, "is_open", lambda r: r.is_open)
    with Session() as s:
        u = User(email="hv@x.in", password_hash="x", token_hash="hv", diet="veg", allergens=[],
                 city="Pune", address="x", lat=18.52, lng=73.85, budget=500)
        s.add(u); s.flush()
        dish = service.search_restaurants(s, u)[0]["dishes"][0]
        service.add_to_cart(s, u, dish["dish_id"], HIGH_VALUE // dish["price"] + 1)
        assert "confirmation_id" not in service.preview_order(s, u, True)  # flag alone is not enough
        assert "confirmation_id" in service.preview_order(s, u, True)
        st = {"allergens": set(dish["allergens"]), "veg": False}
        assert bool(unsafe(st, service.view_cart(s, u))) == bool(dish["allergens"])
        s.rollback()
