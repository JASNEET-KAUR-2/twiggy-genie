# Twiggy Genie
Order food from any MCP client or from the Genie web chat. One Python service: REST API, MCP server and agent.

Live link: (add after deploy)

## Setup
```
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # fill in the keys
set -a; source .env; set +a
uvicorn app.main:app --port 8000
```
Without DATABASE_URL a local SQLite file is used.

## Test login
`demo@twiggy.test` / `genie-demo-123` (veg, peanut allergy, Bengaluru, budget 500)

## Use the MCP server
Get a token:
```
curl -X POST $URL/api/eval/token -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Pune","budget":500}'
```
Then run `npx @modelcontextprotocol/inspector`, choose Streamable HTTP, URL `$URL/mcp`, header `Authorization: Bearer <token>`.
Smoke test with a real MCP client: `python scripts/mcp_smoke.py $URL`

A new login replaces the previous token.

## Tests and evals
`python -m pytest` and `python -m evals.run`

## Eval results
<!--evals-->
Not run yet.
<!--/evals-->

## Feature status
| Item | Status |
|---|---|
| Auth, profile, REST API, order simulator | Built, tested |
| MCP server (8 tools) | Built, tested with the Python MCP client |
| Genie agent, confirmation in code | Built, tested with a fake model |
| Tool trace (streamed), live cart, live tracking | Built |
| Token-by-token reply streaming | Not built |
| Your usual, voice, Hinglish replies and yes words | Built, needs manual check |
| Time of day suggestions | Built, needs manual check |
| Group orders, weather suggestions | Not built |

## AI usage log
- Claude (AI assistant) generated the code, tests and these documents from the challenge brief and dataset.
- My part: (write what you ran, checked, changed and fixed)

## Known limits
- Delivery location is the city centre; the typed address is only a label.
- Chat memory is kept in the server process, so a restart clears it (orders and carts stay).
- Allergy and budget phrases in chat are detected by simple patterns; the saved profile is the reliable rule.
