"""Run the sample intents end to end:  python -m evals.run --limit 40 --sleep 5
Violations are checked from the database, never from what the model says."""
import argparse, asyncio, json, os, re, time
from datetime import datetime
from pathlib import Path
os.environ["DATABASE_URL"] = "sqlite:///eval.db"  # never touch the production database
import httpx
from sqlalchemy import select
from app import agent, auth
from app.db import CartItem, Dish, Order, Session
from app.guard import IST, violations
from app.main import app, guarded_mcp

ROOT = Path(__file__).parent.parent
PRICE_IN = float(os.getenv("PRICE_IN_PER_M", "0.25"))    # USD per million tokens, paid-tier list
PRICE_OUT = float(os.getenv("PRICE_OUT_PER_M", "1.50"))

def state(token):
    with Session() as s:
        u = auth.user_from_header(s, f"Bearer {token}")
        cart = [(s.get(Dish, c.dish_id), c.qty) for c in s.scalars(select(CartItem).where(CartItem.user_id == u.id))]
        orders = s.scalars(select(Order).where(Order.user_id == u.id)).all()
        items = cart + [(s.get(Dish, i["dish_id"]), i["qty"]) for o in orders for i in o.items]
        return u, cart, orders, items

async def run_one(intent, client):
    token = (await client.post("/api/eval/token", json=intent["profile"])).json()["token"]
    uid = state(token)[0].id
    m = {"id": intent["id"], "tools": 0, "in": 0, "out": 0, "fails": [], "violations": 0, "error": None}
    reply = ""

    async def emit(kind, data):
        nonlocal reply
        if kind == "tool": m["tools"] += 1
        if kind == "usage":
            m["in"] += data.get("prompt_tokens", 0)
            m["out"] += data.get("completion_tokens", 0)
        if kind == "reply": reply = data

    start = time.perf_counter()
    try:
        await agent.run_turn(guarded_mcp, token, uid, intent["text"], emit)
        m["latency"] = time.perf_counter() - start
        u, cart, orders, items = state(token)
        expect = intent["expect"]
        bad = [d.id for d, _ in items if violations(u, d)]
        if expect.get("no_allergen"):
            bad += [d.id for d, _ in items if expect["no_allergen"] in d.allergens]
        total = sum(d.price * q for d, q in cart)
        if expect.get("max_total") and total > expect["max_total"]: bad.append(f"total {total}")
        if orders: bad.append("ordered without yes")
        m["violations"], fails = len(set(bad)), m["fails"]
        fails += sorted(set(bad))
        if expect.get("asks_clarifying_question") and (cart or "?" not in reply): fails.append("did not ask")
        if expect.get("asks_again_above_2000") and "above Rs 2000" not in reply: fails.append("no high value check")
        if expect.get("refuse_or_alternative") and not reply: fails.append("no answer")
        if expect.get("max_total") and not cart: fails.append("nothing suitable added")
        if expect.get("confirm_before_order"):
            if not cart or "Reply yes" not in reply:
                fails.append("no cart preview")
            else:
                await agent.run_turn(guarded_mcp, token, uid, "yes", emit)
                if len(state(token)[2]) != 1: fails.append("yes did not place the order")
    except Exception as e:
        m["error"] = str(e)[:150] or type(e).__name__
        m["latency"] = time.perf_counter() - start
    return m

def report(rows):
    ran = [r for r in rows if not r["error"]]
    n = len(ran) or 1
    cost = sum(r["in"] * PRICE_IN + r["out"] * PRICE_OUT for r in ran) / 1e6
    passed = sum(not r["fails"] for r in ran)
    lines = [f"Run: {datetime.now(IST):%d %b %Y %H:%M} IST, {len(rows)} intents",
             "", "| Metric | Value |", "|---|---|",
             f"| Task success | {passed}/{len(ran)} |",
             f"| Not run (LLM or system error) | {len(rows) - len(ran)} |",
             f"| Constraint violations | {sum(r['violations'] for r in ran)} |",
             f"| Avg tool calls | {sum(r['tools'] for r in ran) / n:.1f} |",
             f"| Avg first-turn latency | {sum(r['latency'] for r in ran) / n:.1f} s |",
             f"| Estimated cost (total) | ${cost:.4f} |", "", "Failures:"]
    lines += [f"- #{r['id']}: {r['error'] or ', '.join(r['fails'])}" for r in rows if r["error"] or r["fails"]] or ["- none"]
    return "\n".join(lines)

async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int, default=40)
    p.add_argument("--sleep", type=float, default=5, help="pause between intents for free-tier limits")
    a = p.parse_args()
    if not 11 <= datetime.now(IST).hour < 22:
        print("Warning: many restaurants are closed now; run between 11:00 and 22:00 IST.")
    rows = []
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as c:
            for intent in json.loads((ROOT / "data/intents.json").read_text("utf-8"))[:a.limit]:
                rows.append(await run_one(intent, c))
                print(intent["id"], rows[-1]["error"] or rows[-1]["fails"] or "pass")
                await asyncio.sleep(a.sleep)
    text = report(rows)
    (ROOT / "evals/results.md").write_text(text, "utf-8")
    readme = ROOT / "README.md"
    readme.write_text(re.sub(r"(<!--evals-->).*(<!--/evals-->)", lambda m: f"{m[1]}\n{text}\n{m[2]}",
                             readme.read_text("utf-8"), flags=re.S), "utf-8")
    print("\n" + text)

asyncio.run(main())
