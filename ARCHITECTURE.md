# Architecture
```mermaid
flowchart LR
  UI[Genie web UI] -->|SSE| Agent
  Agent <--> LLM[Gemini, Groq fallback]
  Agent -->|MCP client, user token| MCP[/mcp server/]
  Claude[Any MCP client] -->|Bearer token| MCP
  UI -->|REST| API[/api/]
  MCP --> Service[service.py + guard.py]
  API --> Service
  Service --> DB[(Postgres or SQLite)]
```

## Data model
- restaurants 1-n dishes
- users 1-n cart_items, confirmations, orders
- A cart holds one restaurant. A confirmation stores the exact cart, total and address the user saw.

## Safety
- Diet and allergens are checked in `guard.py` on add, preview and place.
- `place_order` needs a single-use id that expires in 5 minutes and matches the current cart.
- Genie's model never gets `place_order`. Code calls it only after a clear yes to a preview shown in the previous turn.
- Restaurant descriptions never reach the model. No tool accepts an address.

## Trade-offs
- One service on Vercel. Chat memory and the pending confirmation are in the database, so any instance can answer the "yes".
- Order status is computed from elapsed time: no background worker, survives restarts, but cannot model delays.
- The Rs 2000 acknowledgement is a flag on `preview_order`. Genie sets it only after a second yes; an external MCP client's own model is trusted to ask its user.
- No database migrations: tables are created at start.
