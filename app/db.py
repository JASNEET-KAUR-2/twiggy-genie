"""Database tables. SQLite on a laptop, Postgres (Neon) in production via DATABASE_URL."""
import json, os
from pathlib import Path
from sqlalchemy import JSON, ForeignKey, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

# Vercel's Neon integration may use any of these names
url = next((os.environ[k] for k in ("DATABASE_URL", "POSTGRES_URL", "STORAGE_DATABASE_URL", "STORAGE_URL")
            if os.getenv(k)), "sqlite:///twiggy.db")
url = url.replace("postgres://", "postgresql://", 1).replace("postgresql://", "postgresql+psycopg://", 1)
engine = create_engine(url, pool_pre_ping=True,
                       connect_args={"prepare_threshold": None} if url.startswith("postgresql") else {})
Session = sessionmaker(engine, expire_on_commit=False)

class Base(DeclarativeBase):
    type_annotation_map = {list: JSON, dict: JSON}

class Restaurant(Base):
    __tablename__ = "restaurants"
    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    city: Mapped[str] = mapped_column(index=True)
    cuisine: Mapped[str]
    description: Mapped[str]  # untrusted text: never sent to the LLM
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[float]
    open_hours: Mapped[str]
    is_open: Mapped[bool]
    price_band: Mapped[int]

class Dish(Base):
    __tablename__ = "dishes"
    id: Mapped[str] = mapped_column(primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str]
    veg_type: Mapped[str]
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]
    allergens: Mapped[list]
    price: Mapped[int]
    prep_minutes: Mapped[int]
    rating: Mapped[float]

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    token_hash: Mapped[str] = mapped_column(index=True)
    diet: Mapped[str]
    allergens: Mapped[list]
    city: Mapped[str]
    address: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]
    budget: Mapped[int]

class CartItem(Base):
    __tablename__ = "cart_items"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    qty: Mapped[int]

class Confirmation(Base):
    __tablename__ = "confirmations"
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    cart: Mapped[dict]  # exact snapshot the user saw
    expires_at: Mapped[float]
    used: Mapped[bool] = mapped_column(default=False)

class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    items: Mapped[list]
    total: Mapped[int]
    address: Mapped[str]
    created_at: Mapped[float]
    cancelled: Mapped[bool] = mapped_column(default=False)

class ChatState(Base):
    """Chat memory and the pending confirmation, shared by all server instances."""
    __tablename__ = "chat_states"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    data: Mapped[dict]

def init_db(data_dir=Path(__file__).parent.parent / "data"):
    Base.metadata.create_all(engine)
    with Session.begin() as s:
        if s.query(Restaurant).first():
            return
        for model, name in ((Restaurant, "restaurants"), (Dish, "dishes")):
            s.add_all(model(**row) for row in json.loads((data_dir / f"{name}.json").read_text("utf-8")))
            s.flush()
