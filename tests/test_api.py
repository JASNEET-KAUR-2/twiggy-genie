import pytest
from app import service

PROFILE = {"diet": "veg", "allergens": ["peanuts"], "city": "bengaluru", "budget": 500}
INIT = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}

def token(c):
    r = c.post("/api/eval/token", json=PROFILE)
    return {"Authorization": f"Bearer {r.json()['token']}"}

def test_auth_required(client):
    assert client.get("/api/cart").status_code == 401
    assert client.post("/mcp", json=INIT).status_code == 401

def test_users_are_isolated(client, monkeypatch):
    monkeypatch.setattr(service, "is_open", lambda r: r.is_open)
    a, b = token(client), token(client)
    dish = client.get("/api/restaurants", headers=a).json()[0]["dishes"][0]["dish_id"]
    client.post("/api/cart", json={"dish_id": dish}, headers=a)
    assert client.get("/api/cart", headers=b).json()["items"] == []
    cid = client.post("/api/orders/preview", headers=a).json()["confirmation_id"]
    assert client.post(f"/api/orders?confirmation_id={cid}", headers=b).status_code == 400
    order = client.post(f"/api/orders?confirmation_id={cid}", headers=a).json()
    assert client.get(f"/api/orders/{order['order_id']}", headers=b).status_code == 400
