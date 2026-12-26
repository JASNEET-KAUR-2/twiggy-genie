"""Passwords (scrypt), bearer tokens (only their sha256 is stored) and profiles."""
import hashlib, hmac, secrets
from sqlalchemy import func, select
from .db import Restaurant, User
from .guard import DIETS, Refused, clean_allergens

def _sha(token):
    return hashlib.sha256(token.encode()).hexdigest()

def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}:{key.hex()}"

def new_token(user):
    token = secrets.token_urlsafe(32)
    user.token_hash = _sha(token)
    return token

def user_from_header(s, header):
    scheme, _, token = (header or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    return s.scalar(select(User).where(User.token_hash == _sha(token.strip())))

def set_profile(s, user, diet, allergens, city, budget, address):
    if diet not in DIETS: raise Refused(f"diet must be one of {sorted(DIETS)}")
    if budget <= 0: raise Refused("budget must be positive")
    row = s.execute(select(Restaurant.city, func.avg(Restaurant.lat), func.avg(Restaurant.lng))
                    .where(func.lower(Restaurant.city) == city.strip().lower())
                    .group_by(Restaurant.city)).first()
    if not row: raise Refused("We do not deliver to that city")
    user.city, user.lat, user.lng = row  # demo: the address is placed at the city centre
    user.diet, user.allergens = diet, clean_allergens(allergens)
    user.budget, user.address = budget, address

def create_user(s, email, password, **profile):
    email = email.strip().lower()
    if len(password) < 8: raise Refused("Password needs at least 8 characters")
    if s.scalar(select(User).where(User.email == email)): raise Refused("Email already registered")
    user = User(email=email, password_hash=hash_password(password))
    set_profile(s, user, **profile)
    token = new_token(user)
    s.add(user)
    return token

def login(s, email, password):
    user = s.scalar(select(User).where(User.email == email.strip().lower()))
    salt = bytes.fromhex(user.password_hash.split(":")[0]) if user else None
    if not user or not hmac.compare_digest(hash_password(password, salt), user.password_hash):
        raise Refused("Wrong email or password")
    return new_token(user)  # a new login replaces the previous token
