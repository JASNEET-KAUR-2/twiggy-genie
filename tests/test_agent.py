"""The model is faked, so these prove what the CODE allows."""
import json
import pytest
from app import llm, service

def call(name, **args):
    return {"role": "assistant", "tool_calls": [{"id": name, "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)}}]}

def test_only_a_clear_yes_places_the_order(client, monkeypatch):
    monkeypatch.setattr(service, "is_open", lambda r: r.is_open)
    script = []
    async def fake(messages, tools):
        assert "place_order" not in [t["function"]["name"] for t in tools]
        return script.pop(0), {}
    monkeypatch.setattr(llm, "chat", fake)
    c = client
    r = c.post("/api/eval/token", json={"diet": "veg", "city": "Pune"})
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    dish = c.get("/api/restaurants", headers=h).json()[0]["dishes"][0]["dish_id"]
    def say(text):
        return c.post("/api/chat", json={"text": text}, headers=h).text
    script += [call("add_to_cart", dish_id=dish), call("place_order", confirmation_id="x"),
               {"role": "assistant", "content": "done"}]
    assert "Reply yes" in say("get me this")
    script += [{"role": "assistant", "content": "Sure?"}]
    assert "placed" not in say("hmm yes maybe later")
    script += [{"role": "assistant", "content": "What next?"}]
    assert "placed" not in say("yes")  # the earlier preview was cancelled
    script += [call("preview_order")]
    assert "Reply yes" in say("show my cart")
    assert "placed" in say("yes")
