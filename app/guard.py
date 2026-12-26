"""Safety rules enforced in code. The LLM cannot override anything here."""
from datetime import datetime, timedelta, timezone

DIETS = {"veg": {"veg"}, "jain": {"veg"}, "eggetarian": {"veg", "egg"}, "nonveg": {"veg", "egg", "nonveg"}}
ALLERGENS = {"dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"}
HIGH_VALUE = 2000
IST = timezone(timedelta(hours=5, minutes=30))

class Refused(Exception):
    """A rule blocked the action; the message is safe to show the user."""

def clean_allergens(values):
    out = set()
    for v in values:
        key = v.strip().lower().replace(" ", "_").replace("-", "_")
        key = key if key in ALLERGENS else key.removesuffix("s")
        if key not in ALLERGENS:  # fail closed: never silently drop an allergy
            raise Refused(f"Unknown allergen '{v}'. Supported: {sorted(ALLERGENS)}")
        out.add(key)
    return sorted(out)

def violations(user, dish):
    bad = []
    if dish.veg_type not in DIETS[user.diet] or (user.diet == "jain" and not dish.jain_friendly):
        bad.append(f"not allowed on a {user.diet} diet")
    hit = set(user.allergens) & set(dish.allergens)
    if hit:
        bad.append("contains " + ", ".join(sorted(hit)))
    return bad

def is_open(r, now=None):
    now = (now or datetime.now(IST)).strftime("%H:%M")
    start, end = r.open_hours.split("-")
    inside = start <= now < end if start < end else now >= start or now < end  # 18:00-02:00 wraps
    return r.is_open and inside
