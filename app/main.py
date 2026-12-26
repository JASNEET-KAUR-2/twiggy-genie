"""One web service: REST API under /api, MCP at /mcp."""
import asyncio, json, secrets
from contextlib import asynccontextmanager
import logging
from pathlib import Path
from typing import Literal
from sqlalchemy.exc import IntegrityError
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel
from . import agent, auth, service
from .db import Session, init_db
from .guard import Refused
from .mcp_server import mcp

mcp_app = mcp.streamable_http_app()

@asynccontextmanager
async def lifespan(app):
    try:
        init_db()
    except IntegrityError:
        pass  # another instance seeded the database at the same moment
    try:  # public demo login for reviewers (listed in the README)
        with Session.begin() as s:
            auth.create_user(s, "demo@twiggy.test", "genie-demo-123", diet="veg", allergens=["peanut"],
                             city="Bengaluru", budget=500, address="MG Road, Bengaluru")
    except (Refused, IntegrityError):
        pass  # already created
    async with mcp.session_manager.run():  # a mounted MCP app needs this
        yield

app = FastAPI(title="Twiggy", lifespan=lifespan)

@app.exception_handler(Refused)
def refused(request: Request, exc: Refused):
    return JSONResponse({"error": str(exc)}, status_code=400)

def act(header, fn, *args, **kwargs):
    with Session.begin() as s:
        user = auth.user_from_header(s, header)
        if not user: raise HTTPException(401, "Invalid or missing token")
        return fn(s, user, *args, **kwargs)

class Profile(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[str] = []
    city: str
    budget: int = 500
    address: str = "Not set"

class Login(BaseModel):
    email: str
    password: str

class Signup(Profile, Login):
    pass

class CartChange(BaseModel):
    dish_id: str
    qty: int = 1

@app.get("/health")
def health():
    return {"ok": True}

@app.post("/api/signup")
def signup(body: Signup):
    with Session.begin() as s:
        return {"token": auth.create_user(s, **body.model_dump())}

@app.post("/api/login")
def login(body: Login):
    with Session.begin() as s:
        return {"token": auth.login(s, body.email, body.password)}

@app.post("/api/eval/token")
def eval_token(body: Profile):
    email = f"eval-{secrets.token_hex(8)}@twiggy.test"
    with Session.begin() as s:
        return {"token": auth.create_user(s, email, secrets.token_urlsafe(16), **body.model_dump())}

def profile_of(s, u):
    return {k: getattr(u, k) for k in ("email", *Profile.model_fields)}

def update_profile(s, u, body):
    auth.set_profile(s, u, **body.model_dump())
    return profile_of(s, u)

@app.get("/api/profile")
def get_profile(authorization: str = Header("")):
    return act(authorization, profile_of)

@app.put("/api/profile")
def put_profile(body: Profile, authorization: str = Header("")):
    return act(authorization, update_profile, body)

@app.get("/api/restaurants")
def restaurants(cuisine: str | None = None, query: str | None = None, veg_only: bool = False,
                max_price: int | None = None, min_rating: float = 0, max_eta: int | None = None,
                authorization: str = Header("")):
    return act(authorization, service.search_restaurants, cuisine=cuisine, query=query,
               veg_only=veg_only, max_price=max_price, min_rating=min_rating, max_eta=max_eta)

@app.get("/api/restaurants/{rid}/menu")
def menu(rid: str, authorization: str = Header("")):
    return act(authorization, service.get_menu, rid)

@app.get("/api/cart")
def cart(authorization: str = Header("")):
    return act(authorization, service.view_cart)

@app.post("/api/cart")
def change_cart(body: CartChange, authorization: str = Header("")):
    return act(authorization, service.add_to_cart, body.dish_id, body.qty)

@app.post("/api/orders/preview")
def preview(acknowledge_high_value: bool = False, authorization: str = Header("")):
    return act(authorization, service.preview_order, acknowledge_high_value)

@app.post("/api/orders")
def place(confirmation_id: str, authorization: str = Header("")):
    return act(authorization, service.place_order, confirmation_id)

@app.get("/api/orders/{order_id}")
def track(order_id: int, authorization: str = Header("")):
    return act(authorization, service.track_order, order_id)

@app.post("/api/orders/{order_id}/cancel")
def cancel(order_id: int, authorization: str = Header("")):
    return act(authorization, service.cancel_order, order_id)

async def guarded_mcp(scope, receive, send):
    """Reject /mcp calls without a valid token before they reach the MCP server."""
    if scope["type"] == "http":
        header = dict(scope["headers"]).get(b"authorization", b"").decode("latin-1")
        with Session() as s:
            if not auth.user_from_header(s, header):
                response = JSONResponse({"error": "Invalid or missing token"}, 401,
                                        {"WWW-Authenticate": "Bearer"})
                return await response(scope, receive, send)
    await mcp_app(scope, receive, send)

class Message(BaseModel):
    text: str

def sse(event, data):
    return f"data: {json.dumps({'type': event, 'data': data})}\n\n"

@app.post("/api/chat")
async def chat(body: Message, authorization: str = Header("")):
    user = act(authorization, lambda s, u: u.id)
    queue = asyncio.Queue()

    async def work():
        try:
            await agent.run_turn(guarded_mcp, authorization.split()[1], user, body.text[:1000],
                                 lambda e, d: queue.put((e, d)))
        except Exception:
            logging.exception("chat failed")
            await queue.put(("reply", "Sorry, something went wrong. Please try again."))
        await queue.put(None)

    async def stream():
        task = asyncio.create_task(work())
        while item := await queue.get():
            yield sse(*item)
        await task

    return StreamingResponse(stream(), media_type="text/event-stream")

@app.get("/api/orders/{order_id}/stream")
async def order_stream(order_id: int, authorization: str = Header("")):
    act(authorization, service.track_order, order_id)  # ownership check

    async def stream():
        last = None
        while last not in ("DELIVERED", "CANCELLED"):
            status = act(authorization, service.track_order, order_id)["status"]
            if status != last:
                last = status
                yield sse("status", status)
            await asyncio.sleep(3)

    return StreamingResponse(stream(), media_type="text/event-stream")

@app.get("/")
def home():
    return FileResponse(Path(__file__).parent / "static" / "index.html")

app.mount("/", guarded_mcp)
