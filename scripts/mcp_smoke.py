"""End-to-end check with a real MCP client:  python scripts/mcp_smoke.py http://localhost:8000"""
import asyncio, sys, httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

async def main(base):
    profile = {"diet": "veg", "allergens": ["peanut"], "city": "Pune", "budget": 500}
    token = httpx.post(f"{base}/api/eval/token", json=profile, timeout=60).json()["token"]
    async with streamablehttp_client(f"{base}/mcp", headers={"Authorization": f"Bearer {token}"}) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            print([t.name for t in (await s.list_tools()).tools])
            found = (await s.call_tool("search_restaurants", {"limit": 1})).structuredContent
            if not found["restaurants"]:
                return print("No restaurant is open right now (IST).")
            dish = found["restaurants"][0]["dishes"][0]
            print((await s.call_tool("add_to_cart", {"dish_id": dish["dish_id"]})).structuredContent)
            bad = await s.call_tool("place_order", {"confirmation_id": "fake"})
            print("fake id refused:", bad.isError)
            cid = (await s.call_tool("preview_order", {})).structuredContent["confirmation_id"]
            print((await s.call_tool("place_order", {"confirmation_id": cid})).structuredContent["status"])

asyncio.run(main(sys.argv[1]))
